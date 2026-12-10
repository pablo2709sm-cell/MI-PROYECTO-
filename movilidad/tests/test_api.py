import io
from concurrent.futures import ThreadPoolExecutor

from openpyxl import Workbook, load_workbook

LINEAS = [
    {"fecha": "2026-03-05", "motivo": "CIERRE CONTABLE FEBRERO - Salida 9.00 pm",
     "origen": "Oficina Principal - Av. EL Derby 250 - Surco",
     "destino": "Av Miguel Iglesias 500 - San juan de Miraflores", "monto": 22},
    {"fecha": "2026-03-18", "motivo": "Preparación PLE FEBRERO, CIERRE FEBRERO - Salida 9.10 pm",
     "origen": "Oficina Principal - Av. EL Derby 250 - Surco",
     "destino": "Av Miguel Iglesias 500 - San juan de Miraflores", "monto": 26},
]


def base_excel():
    """Excel con el mismo formato que la base de RRHH (encabezado en la fila 2)."""
    wb = Workbook()
    ws = wb.active
    ws.append([None])
    ws.append(["EMP ACTUAL", "CODIGO\nIR", "D.N.I.", "TIPO\nPLANILLA", "APELLIDOS Y NOMBRES", "CODIGO\nPUESTO",
               "CARGO EN IR", "CODIGO\nCECO", "DESCRIPCIÓN CENTRO DE COSTO", "CODIGO\nSEDE", "SEDE", "FECHA\nINGRESO",
               "FECHA\nCESE", "MOTIVO CESE"])
    ws.append(["INTEGRA RETAIL", "099008", "42014716", "ADM", "MACHACCA AGREDA PABLO", "420", "ANALISTA CONTABLE",
               "11100", "CONTABILIDAD", "0001", "OFICINA PRINCIPAL", None, None, None])
    ws.append(["INTEGRA RETAIL SELVA ", "1", "41931003", "SDC", "GONZALES SOTO YUDER", "1", "SUPERVISOR",
               "50103", "PDV - REGIONAL", "1", "SEDE", None, None, None])
    ws.append(["INTEGRA RETAIL", "2", "07491972", "ADM", "REYES LAZO GLORIA MARIA", "1", "ASISTENTE",
               "10200", "GERENCIA GENERAL", "1", "OF", None, "2025-01-01", "RENUNCIA"])
    ws.append([None] * 14)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def registrar(c, usuario, dni="42014716", nombres=""):
    r = c.post("/api/registro", json={"usuario": usuario, "password": "clave-segura", "dni": dni, "nombres": nombres})
    assert r.status_code == 200, r.text
    return r.json()


def cargar_base(c):
    r = c.post("/api/admin/empleados", files={"archivo": ("base.xlsx", base_excel())})
    assert r.status_code == 200, r.text
    return r.json()


def planilla(u, lineas=LINEAS, fecha="2026-04-16", **extra):
    d = {"dni": u["dni"], "nombres": u["nombres"], "tipo_planilla": u["tipo_planilla"], "cargo": u["cargo"],
         "empresa_id": u["empresa_id"], "ceco": u["ceco"] or "11100", "ceco_desc": u["ceco_desc"],
         "fecha_emision": fecha, "lineas": lineas}
    d.update(extra)
    return d


def test_base_de_trabajadores_y_autocompletado(nuevo_cliente):
    admin = nuevo_cliente()
    registrar(admin, "rrhh", dni="99999999", nombres="Recursos Humanos")
    res = cargar_base(admin)
    assert res == {"importados": 3, "cesados": 1}

    d = admin.get("/api/empleados/42014716").json()
    assert d["nombres"] == "MACHACCA AGREDA PABLO" and d["tipo_planilla"] == "ADM" and d["ceco"] == "11100"
    assert d["ceco_desc"] == "CONTABILIDAD" and d["cargo"] == "ANALISTA CONTABLE"
    empresas = {e["id"]: e["razon_social"] for e in admin.get("/api/empresas").json()}
    assert empresas[d["empresa_id"]] == "INTEGRA RETAIL S.A.C."
    selva = admin.get("/api/empleados/41931003").json()
    assert empresas[selva["empresa_id"]] == "INTEGRA RETAIL SELVA S.A.C."  # aunque venga con espacio al final
    assert admin.get("/api/empleados/7491972").json()["cesado"] is True  # cero a la izquierda
    assert admin.get("/api/empleados/12345678").status_code == 404
    assert admin.get("/api/admin/empleados?q=machacca").json()["resultados"][0]["dni"] == "42014716"

    # Al registrarse con su DNI se completan sus datos; luego puede editarlos
    c = nuevo_cliente()
    u = registrar(c, "pablo")
    assert (u["nombres"], u["tipo_planilla"], u["ceco"]) == ("MACHACCA AGREDA PABLO", "ADM", "11100")
    assert u["siguiente_codigo"] == "42014716-000001"
    u = c.patch("/api/yo", json={"ceco": "11200", "ceco_desc": "Tesorería"}).json()
    assert u["ceco"] == "11200" and u["ceco_desc"] == "TESORERÍA"

    # DNI fuera de la base: se ingresan los datos a mano
    assert nuevo_cliente().post("/api/registro", json={"usuario": "x", "password": "clave-segura",
                                                       "dni": "12345678"}).status_code == 400
    m = registrar(nuevo_cliente(), "maria", dni="12345678", nombres="Maria Lopez")
    assert m["nombres"] == "MARIA LOPEZ" and m["tipo_planilla"] == ""


def test_codigo_y_descargas(nuevo_cliente, firma_png):
    a = nuevo_cliente()
    registrar(a, "rrhh", dni="99999999", nombres="Recursos Humanos")
    cargar_base(a)
    c = nuevo_cliente()
    u = registrar(c, "pablo")

    r = c.post("/api/planillas", json=planilla(u))
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["codigo"] == "42014716-000001"
    assert p["total"] == 48 and p["cargo"] == "ANALISTA CONTABLE" and p["tipo_planilla"] == "ADM"
    assert c.get("/api/correlativo?dni=42014716").json()["codigo"] == "42014716-000002"

    assert c.get(f"/api/planillas/{p['id']}/pdf").status_code == 400  # sin firma
    assert c.put("/api/yo/firma", files={"archivo": ("f.jpg", firma_png, "image/jpeg")}).json()["tiene_firma"]
    pdf = c.get(f"/api/planillas/{p['id']}/pdf")
    assert pdf.content.startswith(b"%PDF") and "42014716-000001" in pdf.headers["content-disposition"]
    ws = load_workbook(io.BytesIO(c.get(f"/api/planillas/{p['id']}/excel").content)).active
    assert ws["F2"].value == "42014716-000001"
    assert ws["C7"].value == "MACHACCA AGREDA PABLO"
    assert len(ws._images) == 1

    # siguiente, borrado sin reutilizar; la secuencia NO se reinicia por año
    p2 = c.post("/api/planillas", json=planilla(u)).json()
    assert p2["codigo"] == "42014716-000002"
    c.delete(f"/api/planillas/{p2['id']}")
    assert c.post("/api/planillas", json=planilla(u)).json()["codigo"] == "42014716-000003"
    assert c.post("/api/planillas", json=planilla(u, fecha="2027-01-05")).json()["codigo"] == "42014716-000004"

    # al editar el código no cambia; el tipo y la fecha sí se pueden cambiar, el DNI no
    r = c.put(f"/api/planillas/{p['id']}", json=planilla(u, cargo="Contador", tipo_planilla="VEN", fecha="2027-02-01"))
    assert r.status_code == 200 and r.json()["codigo"] == p["codigo"] and r.json()["tipo_planilla"] == "VEN"
    assert c.put(f"/api/planillas/{p['id']}", json=planilla(u, dni="12345678")).status_code == 400

    # empezar en un número dado (para quien ya emitía planillas)
    registrar(nuevo_cliente(), "m", dni="12345678", nombres="Maria Lopez")
    cm = nuevo_cliente()
    cm.post("/api/login", json={"usuario": "m", "password": "clave-segura"})
    cm.patch("/api/yo", json={"siguiente_correlativo": 6})
    m = cm.get("/api/yo").json()
    assert m["siguiente_codigo"] == "12345678-000006"
    assert cm.post("/api/planillas", json=planilla(m)).json()["codigo"] == "12345678-000006"
    assert cm.patch("/api/yo", json={"siguiente_correlativo": 3}).status_code == 400


def test_datos_editables_en_la_planilla(nuevo_cliente):
    c = nuevo_cliente()
    u = registrar(c, "pablo", nombres="Pablo M")
    # El tipo de planilla es opcional
    r = c.post("/api/planillas", json=planilla(u))
    assert r.status_code == 201 and r.json()["tipo_planilla"] == ""
    p = c.post("/api/planillas", json=planilla(u, tipo_planilla="adm", nombres="machacca agreda pablo",
                                               ceco_desc="Contabilidad")).json()
    assert p["codigo"] == "42014716-000002" and p["nombres"] == "MACHACCA AGREDA PABLO" and p["tipo_planilla"] == "ADM"


def test_privacidad_y_consolidado(nuevo_cliente):
    a, b = nuevo_cliente(), nuevo_cliente()
    ua = registrar(a, "ana", "11111111", "Ana Perez")
    ub = registrar(b, "beto", "22222222", "Beto Ruiz")
    assert ub["es_admin"] is False
    pa = a.post("/api/planillas", json=planilla(ua, tipo_planilla="ADM")).json()
    pb = b.post("/api/planillas", json=planilla(ub, tipo_planilla="VEN")).json()
    assert pb["codigo"] == "22222222-000001"
    assert b.get(f"/api/planillas/{pa['id']}").status_code == 404
    assert b.put(f"/api/planillas/{pa['id']}", json=planilla(ub, tipo_planilla="VEN")).status_code == 404
    assert b.get("/api/admin/planillas").status_code == 403
    assert b.post("/api/admin/empleados", files={"archivo": ("b.xlsx", base_excel())}).status_code == 403
    assert len(a.get("/api/admin/planillas").json()["planillas"]) == 2
    assert len(a.get("/api/admin/planillas?q=22222222-0000").json()["planillas"]) == 1
    cons = a.get("/api/admin/consolidado.xlsx")
    ws = load_workbook(io.BytesIO(cons.content)).active
    assert ws.max_row == 5 and ws["A2"].value.endswith("-000001")


def test_correlativos_concurrentes_sin_duplicados(nuevo_cliente):
    c = nuevo_cliente()
    u = registrar(c, "pablo", nombres="Pablo")
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda _: c.post("/api/planillas", json=planilla(u, tipo_planilla="ADM")), range(16)))
    assert all(r.status_code == 201 for r in res), [r.text for r in res if r.status_code != 201]
    assert sorted(r.json()["correlativo"] for r in res) == list(range(1, 17))


def test_validaciones(nuevo_cliente):
    c = nuevo_cliente()
    u = registrar(c, "pablo", nombres="Pablo")
    malas = [{"fecha": "2026-01-10", "motivo": "MOVILIDAD", "origen": "-", "destino": "", "monto": 0}]
    r = c.post("/api/planillas", json=planilla(u, malas, tipo_planilla="ADM"))
    assert r.status_code == 400
    assert "destino" in r.json()["detail"] and "importe" in r.json()["detail"]
    lineas = [
        {"fecha": "2026-01-10", "motivo": "MOVILIDAD", "origen": "Hotel Puno 126", "destino": "Tienda Cusco", "monto": 30},
        {"fecha": "2026-01-10", "motivo": "Visita tienda GMG Cusco", "origen": "Tienda Cusco", "destino": "Hotel", "monto": 20},
    ]
    p = c.post("/api/planillas", json=planilla(u, lineas, tipo_planilla="ADM")).json()
    av = " ".join(p["advertencias"])
    assert "genérico" in av and "supera el tope" in av
    assert [l["total_dia"] for l in p["lineas"]] == [None, 50]


def test_seguridad(nuevo_cliente):
    c = nuevo_cliente()
    registrar(c, "pablo", nombres="Pablo")
    from fastapi.testclient import TestClient
    from planilla.main import app
    with TestClient(app) as crudo:
        assert crudo.post("/api/login", json={"usuario": "pablo", "password": "clave-segura"}).status_code == 403
    otro = nuevo_cliente()
    assert otro.get("/api/planillas").status_code == 401
    assert otro.get("/api/empleados/42014716").status_code == 401  # la base no es pública
    for _ in range(5):
        assert otro.post("/api/login", json={"usuario": "pablo", "password": "mala"}).status_code == 401
    assert otro.post("/api/login", json={"usuario": "pablo", "password": "clave-segura"}).status_code == 429
    c.post("/api/logout")
    assert c.get("/api/yo").status_code == 401


def test_admin_usuarios_empresas_tope(nuevo_cliente):
    a = nuevo_cliente()
    registrar(a, "rrhh", "33333333", "Recursos Humanos")
    cargar_base(a)
    r = a.post("/api/admin/usuarios", json={"usuario": "pablo", "password": "inicial123", "dni": "42014716"})
    assert r.status_code == 201, r.text
    assert r.json()["nombres"] == "MACHACCA AGREDA PABLO"  # autocompletado desde la base
    e = a.post("/api/admin/empresas", json={"razon_social": "Nueva SAC", "ruc": "20999999999"})
    assert e.status_code == 201
    assert a.put("/api/admin/ajustes", json={"tope_diario": 46.5}).json()["tope_diario"] == 46.5
    j = nuevo_cliente()
    assert j.post("/api/login", json={"usuario": "pablo", "password": "inicial123"}).status_code == 200
    uj = j.get("/api/yo").json()
    assert j.post("/api/planillas", json=planilla(uj)).json()["tope_diario"] == 46.5
    assert a.patch(f"/api/admin/usuarios/{uj['id']}", json={"activo": False}).status_code == 200
    assert j.get("/api/yo").status_code == 401


def test_tope_49_20_avisa_pero_permite_guardar(nuevo_cliente, firma_png):
    c = nuevo_cliente()
    u = registrar(c, "pablo", nombres="Pablo")
    assert c.get("/api/ajustes").json()["tope_diario"] == 49.2
    lineas = [
        {"fecha": "2026-01-10", "motivo": "Cierre contable enero", "origen": "Oficina", "destino": "Casa", "monto": 49.20},
        {"fecha": "2026-01-11", "motivo": "Cierre contable enero", "origen": "Oficina", "destino": "Casa", "monto": 49.21},
    ]
    r = c.post("/api/planillas", json=planilla(u, lineas))
    assert r.status_code == 201
    av = [a for a in r.json()["advertencias"] if "tope" in a]
    assert len(av) == 1 and "11-01-2026" in av[0] and "49.20" in av[0]
    c.put("/api/yo/firma", files={"archivo": ("f.jpg", firma_png, "image/jpeg")})
    assert c.get(f"/api/planillas/{r.json()['id']}/pdf").status_code == 200


def test_modo_individual_sin_inicio_de_sesion(nuevo_cliente, monkeypatch):
    from planilla.config import settings
    monkeypatch.setattr(settings, "modo_individual", True)
    c = nuevo_cliente()
    assert c.get("/api/estado").json()["modo"] == "individual"
    yo = c.get("/api/yo").json()  # sin login
    assert yo["usuario"] == "local" and yo["es_admin"] is True
    assert c.post("/api/admin/empleados", files={"archivo": ("b.xlsx", base_excel())}).status_code == 200
    u = c.patch("/api/yo", json={"dni": "42014716"}).json()
    assert u["siguiente_codigo"] == "42014716-000001"
    d = c.get("/api/empleados/42014716").json()
    u = c.patch("/api/yo", json={k: d[k] for k in ("nombres", "ceco", "ceco_desc", "cargo", "empresa_id")}).json()
    p = c.post("/api/planillas", json=planilla(u)).json()
    assert p["codigo"] == "42014716-000001"
    assert len(c.get("/api/planillas").json()) == 1
    assert c.get("/api/admin/consolidado.xlsx").status_code == 200
