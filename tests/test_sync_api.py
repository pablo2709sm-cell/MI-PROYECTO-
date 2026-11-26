from .fixtures import make_pdf, make_xml


def test_sync_combina_pdf_y_xml_y_respeta_ediciones(client, folder):
    (folder / "nov").mkdir()
    (folder / "nov" / "F001-1.pdf").write_bytes(make_pdf(numero=1, subtotal=500))
    (folder / "nov" / "F001-1.xml").write_bytes(make_xml(numero=1, subtotal=500))
    (folder / "F001-2.pdf").write_bytes(make_pdf(numero=2, subtotal=100))
    (folder / "basura.pdf").write_bytes(b"no es un pdf")

    r = client.post("/api/sync").json()
    assert r["revisados"] == 4 and r["nuevos"] == 2 and r["errores"] == 1

    facturas = client.get("/api/facturas").json()
    assert len(facturas) == 2
    f1 = next(f for f in facturas if f["numero"] == "1")
    assert len(f1["archivos"]) == 2 and f1["total"] == 590.0 and f1["estado_lectura"] == "ok"

    # Edición manual + marcar pagada
    client.patch(f"/api/facturas/{f1['id']}", json={"cliente_nombre": "Nombre corregido", "estado": "pagada"})

    # Sin cambios => no reprocesa
    r = client.post("/api/sync").json()
    assert r["nuevos"] == 0 and r["actualizados"] == 0

    # El XML cambia (p. ej. reemplazado) => se actualiza pero se respeta lo editado
    (folder / "nov" / "F001-1.xml").write_bytes(make_xml(numero=1, subtotal=600, cliente="OTRO"))
    r = client.post("/api/sync").json()
    assert r["actualizados"] == 1
    f1 = client.get(f"/api/facturas/{f1['id']}").json()
    assert f1["total"] == 708.0
    assert f1["cliente_nombre"] == "Nombre corregido"
    assert f1["estado"] == "pagada" and f1["fecha_pago"]

    res = client.get("/api/resumen").json()
    assert res["totales"]["PEN"]["cobrado"] == 708.0
    assert res["totales"]["PEN"]["por_cobrar"] == 118.0

    assert len(client.get("/api/facturas", params={"estado": "pagada"}).json()) == 1
    assert len(client.get("/api/facturas", params={"q": "F001-2"}).json()) == 1
    csv = client.get("/api/exportar.csv").text
    assert "F001-1" in csv and "708,0" in csv


def test_subir_y_crear_manual(client):
    r = client.post("/api/subir", files=[("archivos", ("a.xml", make_xml(numero=77), "application/xml"))]).json()
    assert r[0]["nueva"] and r[0]["factura_id"]
    f = client.get(f"/api/facturas/{r[0]['factura_id']}").json()
    pdf_id = f["archivos"][0]["id"]
    assert client.get(f"/api/archivos/{pdf_id}").status_code == 200

    n = client.post("/api/facturas", json={"serie": "F002", "numero": "5", "total": 50, "fecha_emision": "2026-01-01"}).json()
    assert n["estado_lectura"] == "ok"
    assert n["estado_efectivo"] == "vencida"  # vence a los DIAS_CREDITO_DEFECTO días
    assert client.patch(f"/api/facturas/{n['id']}", json={"estado": "xx"}).status_code == 422
    assert client.delete(f"/api/facturas/{n['id']}").status_code == 204
