import io
from concurrent.futures import ThreadPoolExecutor

from openpyxl import load_workbook

LINEAS = [
    {"fecha": "2026-03-05", "motivo": "CIERRE CONTABLE FEBRERO - Salida 9.00 pm",
     "origen": "Oficina Principal - Av. EL Derby 250 - Surco",
     "destino": "Av Miguel Iglesias 500 - San juan de Miraflores", "monto": 22},
    {"fecha": "2026-03-18", "motivo": "Preparación PLE FEBRERO, CIERRE FEBRERO - Salida 9.10 pm",
     "origen": "Oficina Principal - Av. EL Derby 250 - Surco",
     "destino": "Av Miguel Iglesias 500 - San juan de Miraflores", "monto": 26},
]


def registrar(c, usuario, nombres="PABLO MACHACCA AGREDA", dni="42014716", ceco="11100"):
    r = c.post("/api/registro", json={"usuario": usuario, "password": "clave-segura", "nombres": nombres, "dni": dni})
    assert r.status_code == 200, r.text
    r = c.patch("/api/yo", json={"ceco": ceco})
    assert r.status_code == 200
    return r.json()


def planilla(u, lineas=LINEAS):
    return {"empresa_id": u["empresa_id"], "ceco": u["ceco"], "fecha_emision": "2026-04-16", "lineas": lineas}


def test_flujo_completo(nuevo_cliente, firma_png):
    c = nuevo_cliente()
    u = registrar(c, "pablo")
    assert u["es_admin"] is True  # el primero es administrador
    assert u["siguiente_correlativo"] == 1

    # Empieza en 0005 como en el modelo
    assert c.patch("/api/yo", json={"siguiente_correlativo": 5}).json()["siguiente_correlativo"] == 5

    r = c.post("/api/planillas", json=planilla(u))
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["correlativo_txt"] == "0005"
    assert p["total"] == 48
    assert any("firma" in a for a in p["advertencias"])

    # Sin firma no se descarga
    assert c.get(f"/api/planillas/{p['id']}/pdf").status_code == 400

    r = c.put("/api/yo/firma", files={"archivo": ("firma.jpg", firma_png, "image/jpeg")})
    assert r.status_code == 200 and r.json()["tiene_firma"]
    assert c.get("/api/yo/firma").headers["content-type"] == "image/png"

    pdf = c.get(f"/api/planillas/{p['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert "0005" in pdf.headers["content-disposition"]

    xl = c.get(f"/api/planillas/{p['id']}/excel")
    assert xl.status_code == 200
    ws = load_workbook(io.BytesIO(xl.content)).active
    assert ws["G3"].value == 5 and ws["G3"].number_format == "0000"
    assert ws["F5"].value == "PABLO MACHACCA AGREDA"
    assert ws["G11"].value == 26
    assert len(ws._images) == 1  # firma

    # Siguiente planilla -> 0006 ; al borrarla el correlativo no se reutiliza
    p2 = c.post("/api/planillas", json=planilla(u)).json()
    assert p2["correlativo"] == 6
    assert c.delete(f"/api/planillas/{p2['id']}").status_code == 200
    assert c.post("/api/planillas", json=planilla(u)).json()["correlativo"] == 7
    # No se puede bajar el correlativo por debajo de uno ya usado
    assert c.patch("/api/yo", json={"siguiente_correlativo": 6}).status_code == 400


def test_correlativo_independiente_por_usuario_y_privacidad(nuevo_cliente):
    a, b = nuevo_cliente(), nuevo_cliente()
    ua = registrar(a, "ana", "ANA PEREZ", "11111111")
    ub = registrar(b, "beto", "BETO RUIZ", "22222222")
    assert ub["es_admin"] is False
    pa = a.post("/api/planillas", json=planilla(ua)).json()
    pb = b.post("/api/planillas", json=planilla(ub)).json()
    assert pa["correlativo"] == pb["correlativo"] == 1
    assert pb["nombres"] == "BETO RUIZ"
    # beto no ve ni edita la planilla de ana
    assert b.get(f"/api/planillas/{pa['id']}").status_code == 404
    assert b.put(f"/api/planillas/{pa['id']}", json=planilla(ub)).status_code == 404
    assert len(b.get("/api/planillas").json()) == 1
    assert b.get("/api/admin/planillas").status_code == 403
    # ana (admin) ve todas
    assert len(a.get("/api/admin/planillas").json()["planillas"]) == 2
    assert a.get(f"/api/planillas/{pb['id']}").status_code == 200
    cons = a.get("/api/admin/consolidado.xlsx")
    assert cons.status_code == 200
    assert load_workbook(io.BytesIO(cons.content)).active.max_row == 5


def test_correlativos_concurrentes_sin_duplicados(nuevo_cliente):
    c = nuevo_cliente()
    u = registrar(c, "pablo")
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda _: c.post("/api/planillas", json=planilla(u)), range(16)))
    assert all(r.status_code == 201 for r in res), [r.text for r in res if r.status_code != 201]
    assert sorted(r.json()["correlativo"] for r in res) == list(range(1, 17))


def test_validaciones(nuevo_cliente):
    c = nuevo_cliente()
    u = registrar(c, "pablo")
    malas = [{"fecha": "2026-01-10", "motivo": "MOVILIDAD", "origen": "-", "destino": "", "monto": 0}]
    r = c.post("/api/planillas", json=planilla(u, malas))
    assert r.status_code == 400
    assert "destino" in r.json()["detail"] and "importe" in r.json()["detail"]

    lineas = [
        {"fecha": "2026-01-10", "motivo": "MOVILIDAD", "origen": "Hotel Puno 126", "destino": "Tienda Cusco", "monto": 30},
        {"fecha": "2026-01-10", "motivo": "Visita tienda GMG Cusco", "origen": "Tienda Cusco", "destino": "Hotel", "monto": 20},
    ]
    p = c.post("/api/planillas", json=planilla(u, lineas)).json()
    av = " ".join(p["advertencias"])
    assert "genérico" in av and "supera el tope" in av
    # total del día solo en la última fila de la fecha
    assert [l["total_dia"] for l in p["lineas"]] == [None, 50]


def test_seguridad(nuevo_cliente):
    c = nuevo_cliente()
    registrar(c, "pablo")
    # Sin cabecera X-Mov se rechaza (CSRF)
    from fastapi.testclient import TestClient
    from planilla.main import app
    with TestClient(app) as crudo:
        assert crudo.post("/api/login", json={"usuario": "pablo", "password": "clave-segura"}).status_code == 403
    otro = nuevo_cliente()
    assert otro.get("/api/planillas").status_code == 401
    for _ in range(5):
        assert otro.post("/api/login", json={"usuario": "pablo", "password": "mala"}).status_code == 401
    assert otro.post("/api/login", json={"usuario": "pablo", "password": "clave-segura"}).status_code == 429
    c.post("/api/logout")
    assert c.get("/api/yo").status_code == 401


def test_admin_usuarios_empresas_tope(nuevo_cliente):
    a = nuevo_cliente()
    registrar(a, "rrhh", "RECURSOS HUMANOS", "33333333")
    r = a.post("/api/admin/usuarios", json={"usuario": "juan", "password": "inicial123", "nombres": "Juan Soto",
                                            "dni": "44444444", "ceco": "50103", "siguiente_correlativo": 28})
    assert r.status_code == 201, r.text
    assert r.json()["siguiente_correlativo"] == 28
    e = a.post("/api/admin/empresas", json={"razon_social": "Nueva SAC", "ruc": "20999999999"})
    assert e.status_code == 201
    assert a.put("/api/admin/ajustes", json={"tope_diario": 46.5}).json()["tope_diario"] == 46.5

    j = nuevo_cliente()
    assert j.post("/api/login", json={"usuario": "juan", "password": "inicial123"}).status_code == 200
    uj = j.get("/api/yo").json()
    p = j.post("/api/planillas", json=planilla(uj)).json()
    assert p["correlativo_txt"] == "0028" and p["tope_diario"] == 46.5

    # Desactivar usuario cierra su sesión
    assert a.patch(f"/api/admin/usuarios/{uj['id']}", json={"activo": False}).status_code == 200
    assert j.get("/api/yo").status_code == 401
