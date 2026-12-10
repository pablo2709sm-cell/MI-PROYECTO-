"""Genera la planilla en PDF y Excel con el diseño del modelo de RRHH."""
from __future__ import annotations

import io
from datetime import datetime
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XLImage
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import landscape, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from reportlab.platypus.flowables import KeepTogether

from .calculos import con_total_dia
from .imagenes import tamano

TITULO = "PLANILLA DE GASTOS DE MOVILIDAD POR TRABAJADOR"
BASE_LEGAL = "DS 159-2007-EF Art. 37 inc a1) literal V del LIR"
AZUL = "2F5597"
FILAS_MINIMAS = 12


def correlativo_txt(n: int) -> str:
    return f"{n:04d}"


def observacion(tope: Decimal) -> str:
    return f"La movilidad diaria y por persona no puede ser superior al 4% de la RMV = S/ {Decimal(tope):,.2f}"


def nombre_archivo(p, ext: str) -> str:
    base = "".join(c if c.isalnum() else "_" for c in (p.nombres or "trabajador").upper()).strip("_")
    return f"PLANILLA_MOVILIDAD_{correlativo_txt(p.correlativo)}_{base}.{ext}"


def _fmt(v: Decimal | None) -> str:
    return "" if v is None else f"{Decimal(v):,.2f}"


def _escalar(data: bytes, max_w: float, max_h: float) -> tuple[float, float]:
    w, h = tamano(data)
    f = min(max_w / w, max_h / h)
    return w * f, h * f


# ------------------------------------------------------------------ PDF
def generar_pdf(p, firma: bytes) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=12 * mm, bottomMargin=12 * mm,
                            title=f"Planilla de movilidad {correlativo_txt(p.correlativo)}", author=p.nombres)
    ancho = doc.width
    azul = colors.HexColor("#" + AZUL)
    st = ParagraphStyle("n", fontName="Helvetica", fontSize=7, leading=8.5)
    st_b = ParagraphStyle("b", parent=st, fontName="Helvetica-Bold", fontSize=7.5, leading=10)
    st_c = ParagraphStyle("c", parent=st_b, alignment=TA_CENTER)
    st_r = ParagraphStyle("r", parent=st_b, alignment=TA_RIGHT)
    st_hdr = ParagraphStyle("h", parent=st_b, alignment=TA_CENTER, textColor=colors.white, fontSize=7)
    linea = 0.5

    # --- Encabezado
    logo = ""
    if p.empresa.logo:
        w, h = _escalar(p.empresa.logo, 42 * mm, 15 * mm)
        logo = Image(io.BytesIO(p.empresa.logo), width=w, height=h)
    empresa = f"{p.empresa.razon_social} - {p.empresa.ruc}"
    der = Table(
        [["", "CECO", "CORRELATIVO"],
         ["", p.ceco, correlativo_txt(p.correlativo)],
         ["", "", ""],
         [Paragraph("APELLIDOS Y NOMBRES", st_r), Paragraph(p.nombres, st), ""],
         [Paragraph("D.N.I.", st_r), Paragraph(p.dni, st), ""]],
        colWidths=[40 * mm, 30 * mm, 30 * mm], rowHeights=[11, 11, 6, 11, 11],
    )
    der.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, 1), "Helvetica-Bold", 7), ("FONT", (1, 1), (1, 1), "Helvetica", 7),
        ("ALIGN", (1, 0), (2, 1), "CENTER"), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BOX", (1, 1), (1, 1), linea, colors.black), ("BOX", (2, 1), (2, 1), linea, colors.black),
        ("SPAN", (1, 3), (2, 3)), ("SPAN", (1, 4), (2, 4)),
        ("BOX", (1, 3), (2, 3), linea, colors.black), ("BOX", (1, 4), (2, 4), linea, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 0), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    centro = Table([[Paragraph(TITULO, st_b)], [Paragraph(BASE_LEGAL, st_b)], [""], [Paragraph(empresa, st_b)]],
                   rowHeights=[11, 11, 14, 11])
    centro.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("TOPPADDING", (0, 0), (-1, -1), 0)]))
    enc = Table([[logo, centro, der]], colWidths=[55 * mm, ancho - 55 * mm - 100 * mm, 100 * mm])
    enc.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (0, 0), (0, 0), "CENTER")]))

    # --- Detalle
    prop = [11.3, 59.4, 39.7, 45.1, 16.1, 15.0]
    cols = [ancho * x / sum(prop) for x in prop]
    data = [
        [Paragraph("FECHA", st_hdr), Paragraph("DESPLAZAMIENTO", st_hdr), "", "", Paragraph("MONTO GASTADO POR:", st_hdr), ""],
        ["", Paragraph("Motivo", st_hdr), Paragraph("Origen", st_hdr), Paragraph("Destino", st_hdr),
         Paragraph("Viaje S/", st_hdr), Paragraph("Total del<br/>día S/", st_hdr)],
    ]
    filas = con_total_dia(p.lineas)
    for l, tdia in filas:
        data.append([l.fecha.strftime("%d-%m-%y"), Paragraph(l.motivo, st), Paragraph(l.origen, st),
                     Paragraph(l.destino, st), _fmt(l.monto), _fmt(tdia)])
    for _ in range(max(0, FILAS_MINIMAS - len(filas))):
        data.append([""] * 6)
    n = len(data)
    data.append(["", "", "", "", "TOTAL S/.", _fmt(p.total)])
    alturas = [13, 21] + [None] * len(filas) + [15] * (n - 2 - len(filas)) + [13]
    det = Table(data, colWidths=cols, repeatRows=2, rowHeights=alturas)
    det.setStyle(TableStyle([
        ("SPAN", (0, 0), (0, 1)), ("SPAN", (1, 0), (3, 0)), ("SPAN", (4, 0), (5, 0)),
        ("BACKGROUND", (0, 0), (-1, 1), azul),
        ("LINEBELOW", (1, 0), (-1, 0), linea, colors.white),
        ("FONT", (0, 2), (-1, -1), "Helvetica", 7),
        ("ALIGN", (0, 2), (0, -1), "CENTER"), ("ALIGN", (4, 2), (5, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("GRID", (0, 2), (-1, n - 1), linea, colors.black),
        ("BOX", (0, 0), (-1, n - 1), 1, colors.black),
        ("BOX", (4, n), (5, n), linea, colors.black), ("LINEBEFORE", (5, n), (5, n), linea, colors.black),
        ("FONT", (4, n), (5, n), "Helvetica-Bold", 7.5),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]))

    # --- Firmas
    w, h = _escalar(firma, 62 * mm, 17 * mm)
    img_firma = Image(io.BytesIO(firma), width=w, height=h)
    firmas = Table([[Paragraph("V.B. Gerencia responsable", ParagraphStyle("f", parent=st, alignment=TA_CENTER)), "",
                     Paragraph("Firma del empleado", ParagraphStyle("f2", parent=st, alignment=TA_CENTER)), img_firma]],
                   colWidths=[62 * mm, 32 * mm, 52 * mm, 68 * mm], rowHeights=[20 * mm])
    firmas.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), linea, colors.black), ("LINEAFTER", (0, 0), (1, 0), linea, colors.black),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (3, 0), (3, 0), "CENTER"),
    ]))
    firmas.hAlign = "LEFT"

    elems = [enc, Spacer(1, 3 * mm), det, Spacer(1, 7 * mm),
             KeepTogether([firmas, Spacer(1, 4 * mm), Paragraph("OBSERVACIÓN:", st_b),
                           Paragraph(observacion(p.tope_diario), st)])]
    doc.build(elems)
    return buf.getvalue()


# ------------------------------------------------------------------ Excel
def _xl_img(data: bytes, max_w: int, max_h: int) -> XLImage:
    img = XLImage(io.BytesIO(data))
    w, h = _escalar(data, max_w, max_h)
    img.width, img.height = int(w), int(h)
    return img


def generar_excel(p, firma: bytes | None) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = f"PLANILLA {correlativo_txt(p.correlativo)}"
    for col, w in zip("ABCDEFG", [11.33, 36, 23.44, 39.66, 45.11, 16.11, 15]):
        ws.column_dimensions[col].width = w

    b = Font(name="Arial", size=9, bold=True)
    nrm = Font(name="Arial", size=9)
    blanco = Font(name="Arial", size=9, bold=True, color="FFFFFF")
    fino = Side(style="thin", color="000000")
    borde = Border(left=fino, right=fino, top=fino, bottom=fino)
    relleno = PatternFill("solid", fgColor=AZUL)
    centro = Alignment(horizontal="center", vertical="center", wrap_text=True)

    def put(ref, valor, font=nrm, align=None, border=None, fmt=None):
        c = ws[ref]
        c.value = valor
        c.font = font
        if align:
            c.alignment = align
        if border:
            c.border = border
        if fmt:
            c.number_format = fmt
        return c

    if p.empresa.logo:
        ws.add_image(_xl_img(p.empresa.logo, 160, 55), "A2")
    put("F2", "CECO", b, centro)
    put("G2", "CORRELATIVO", b, centro)
    put("C3", TITULO, b)
    put("F3", int(p.ceco) if p.ceco.isdigit() else p.ceco, nrm, centro, borde)
    put("G3", p.correlativo, b, centro, borde, "0000")
    put("C4", BASE_LEGAL, b)
    put("E5", "APELLIDOS Y NOMBRES", b, Alignment(horizontal="right"))
    ws.merge_cells("F5:G5")
    put("F5", p.nombres, nrm)
    put("C6", f"{p.empresa.razon_social} - {p.empresa.ruc}", b)
    put("E6", "D.N.I.", b, Alignment(horizontal="right"))
    ws.merge_cells("F6:G6")
    put("F6", int(p.dni) if p.dni.isdigit() and not p.dni.startswith("0") else p.dni, nrm, Alignment(horizontal="left"))
    for r in (5, 6):
        for c in "FG":
            ws[f"{c}{r}"].border = borde

    # Cabecera de la tabla
    ws.merge_cells("A8:A9"); ws.merge_cells("B8:E8"); ws.merge_cells("F8:G8"); ws.merge_cells("B9:C9")
    for ref, v in {"A8": "FECHA", "B8": "DESPLAZAMIENTO", "F8": "MONTO GASTADO POR:", "B9": "Motivo",
                   "D9": "Origen", "E9": "Destino", "F9": "Viaje S/", "G9": "Total del\ndía S/"}.items():
        put(ref, v, blanco, centro)
    for r in (8, 9):
        for c in "ABCDEFG":
            ws[f"{c}{r}"].fill = relleno
            ws[f"{c}{r}"].border = borde
    ws.row_dimensions[9].height = 24

    filas = con_total_dia(p.lineas)
    total_filas = max(FILAS_MINIMAS, len(filas))
    r0 = 10
    for i in range(total_filas):
        r = r0 + i
        ws.merge_cells(f"B{r}:C{r}")
        for c in "ABCDEFG":
            ws[f"{c}{r}"].border = borde
            ws[f"{c}{r}"].font = nrm
        if i < len(filas):
            l, tdia = filas[i]
            largo = max(len(l.motivo) / 60, len(l.origen) / 40, len(l.destino) / 45)
            ws.row_dimensions[r].height = 15 * max(1, min(4, int(largo) + 1))
            put(f"A{r}", l.fecha, nrm, Alignment(horizontal="center", vertical="center"), borde, "dd-mm-yy")
            put(f"B{r}", l.motivo, nrm, Alignment(vertical="center", wrap_text=True), borde)
            put(f"D{r}", l.origen, nrm, Alignment(vertical="center", wrap_text=True), borde)
            put(f"E{r}", l.destino, nrm, Alignment(vertical="center", wrap_text=True), borde)
            put(f"F{r}", float(l.monto), nrm, Alignment(vertical="center"), borde, "#,##0.00")
            put(f"G{r}", float(tdia) if tdia is not None else None, nrm, Alignment(vertical="center"), borde, "#,##0.00")
    rt = r0 + total_filas
    put(f"F{rt}", "TOTAL S/.", b, Alignment(horizontal="right"), borde)
    put(f"G{rt}", f"=SUM(G{r0}:G{rt - 1})", b, None, borde, "#,##0.00")

    rf = rt + 4
    ws.row_dimensions[rf].height = 50
    ws.merge_cells(f"A{rf}:B{rf}")
    put(f"A{rf}", "V.B. Gerencia responsable", nrm, centro)
    put(f"D{rf}", "Firma del empleado", nrm, centro)
    for c in "ABCDE":
        ws[f"{c}{rf}"].border = borde
    if firma:
        ws.add_image(_xl_img(firma, 230, 62), f"E{rf}")
    put(f"A{rf + 2}", "OBSERVACIÓN:", b)
    put(f"A{rf + 3}", observacion(p.tope_diario), nrm)

    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_area = f"A1:G{rf + 3}"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generar_consolidado(planillas) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Consolidado"
    cab = ["Usuario", "Apellidos y nombres", "DNI", "Empresa", "RUC", "CECO", "Correlativo", "Fecha emisión",
           "Fecha", "Motivo", "Origen", "Destino", "Viaje S/", "Total planilla S/"]
    ws.append(cab)
    for c in range(1, len(cab) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=AZUL)
    for p in planillas:
        for l in sorted(p.lineas, key=lambda x: (x.fecha, x.orden)):
            ws.append([p.usuario.usuario, p.nombres, p.dni, p.empresa.razon_social, p.empresa.ruc, p.ceco,
                       correlativo_txt(p.correlativo), p.fecha_emision, l.fecha, l.motivo, l.origen, l.destino,
                       float(l.monto), float(p.total)])
    for row in ws.iter_rows(min_row=2):
        row[7].number_format = row[8].number_format = "dd-mm-yyyy"
        row[12].number_format = row[13].number_format = "#,##0.00"
    for i, w in enumerate([14, 32, 11, 30, 13, 9, 11, 13, 11, 45, 40, 40, 11, 14], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    ws2 = wb.create_sheet("Resumen")
    ws2.append(["Generado", datetime.now().strftime("%d-%m-%Y %H:%M")])
    ws2.append(["Planillas", len(planillas)])
    ws2.append(["Total S/", float(sum((Decimal(p.total) for p in planillas), Decimal("0")))])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
