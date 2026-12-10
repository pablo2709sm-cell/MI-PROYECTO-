"""Genera la planilla en PDF y Excel (formato ejecutivo) y el consolidado de RRHH."""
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
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .calculos import con_total_dia, totales_por_dia
from .imagenes import tamano

TITULO = "PLANILLA DE GASTOS DE MOVILIDAD"
SUBTITULO = "Por trabajador · DS 159-2007-EF, Art. 37 inc. a1) literal V del LIR"
AZUL = "1F3864"
AZUL_MEDIO = "2F5597"
AZUL_CLARO = "EEF2F8"
GRIS_LINEA = "C9D3E3"
GRIS_TEXTO = "5B6575"
ROJO = "B42318"


# ------------------------------------------------------------------ utilidades
def observacion(tope: Decimal) -> str:
    return f"La movilidad diaria y por persona no puede ser superior al 4% de la RMV = S/ {Decimal(tope):,.2f}"


def nombre_archivo(p, ext: str) -> str:
    return f"PLANILLA_MOVILIDAD_{p.codigo}.{ext}"


def _fmt(v: Decimal | None) -> str:
    return "" if v is None else f"{Decimal(v):,.2f}"


def _escalar(data: bytes, max_w: float, max_h: float) -> tuple[float, float]:
    w, h = tamano(data)
    f = min(max_w / w, max_h / h)
    return w * f, h * f


def _periodo(p) -> str:
    fechas = [l.fecha for l in p.lineas]
    if not fechas:
        return ""
    a, b = min(fechas), max(fechas)
    return f"{a:%d/%m/%Y}" if a == b else f"{a:%d/%m/%Y} al {b:%d/%m/%Y}"


def _ceco_txt(p) -> str:
    return f"{p.ceco} - {p.ceco_desc}" if p.ceco_desc else p.ceco


_UNIDADES = ["", "UNO", "DOS", "TRES", "CUATRO", "CINCO", "SEIS", "SIETE", "OCHO", "NUEVE", "DIEZ", "ONCE", "DOCE",
             "TRECE", "CATORCE", "QUINCE", "DIECISÉIS", "DIECISIETE", "DIECIOCHO", "DIECINUEVE", "VEINTE",
             "VEINTIUNO", "VEINTIDÓS", "VEINTITRÉS", "VEINTICUATRO", "VEINTICINCO", "VEINTISÉIS", "VEINTISIETE",
             "VEINTIOCHO", "VEINTINUEVE"]
_DECENAS = ["", "", "", "TREINTA", "CUARENTA", "CINCUENTA", "SESENTA", "SETENTA", "OCHENTA", "NOVENTA"]
_CENTENAS = ["", "CIENTO", "DOSCIENTOS", "TRESCIENTOS", "CUATROCIENTOS", "QUINIENTOS", "SEISCIENTOS", "SETECIENTOS",
             "OCHOCIENTOS", "NOVECIENTOS"]


def _menor_mil(n: int) -> str:
    if n == 100:
        return "CIEN"
    c, r = divmod(n, 100)
    partes = [_CENTENAS[c]] if c else []
    if r < 30:
        partes.append(_UNIDADES[r])
    else:
        d, u = divmod(r, 10)
        partes.append(_DECENAS[d] + (f" Y {_UNIDADES[u]}" if u else ""))
    return " ".join(x for x in partes if x)


def _entero_a_letras(n: int) -> str:
    if n == 0:
        return "CERO"
    millones, resto = divmod(n, 1_000_000)
    miles, unidades = divmod(resto, 1000)
    partes = []
    if millones:
        partes.append("UN MILLÓN" if millones == 1 else f"{_entero_a_letras(millones)} MILLONES")
    if miles:
        partes.append("MIL" if miles == 1 else f"{_menor_mil(miles)} MIL")
    if unidades:
        partes.append(_menor_mil(unidades))
    texto = " ".join(partes)
    return texto.replace("VEINTIUNO MIL", "VEINTIÚN MIL").replace("UNO MIL", "UN MIL")


def monto_en_letras(v: Decimal) -> str:
    v = Decimal(v).quantize(Decimal("0.01"))
    entero = int(v)
    cent = int((v - entero) * 100)
    texto = _entero_a_letras(entero)
    return f"SON: {texto} CON {cent:02d}/100 SOLES"


def _resumen(p) -> dict:
    dias = totales_por_dia(p.lineas)
    tope = Decimal(p.tope_diario)
    return {"dias": len(dias), "viajes": len(p.lineas), "exceden": {d for d, t in dias.items() if t > tope}}


# ------------------------------------------------------------------ PDF
class _CanvasNumerado(rl_canvas.Canvas):
    """Agrega 'Página x de y' y el pie de página a todas las páginas."""

    pie_izq = ""
    pie_der = ""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._paginas = []

    def showPage(self):
        self._paginas.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._paginas)
        for estado in self._paginas:
            self.__dict__.update(estado)
            self._pie(total)
            super().showPage()
        super().save()

    def _pie(self, total):
        w, _ = self._pagesize
        self.setStrokeColor(colors.HexColor("#" + GRIS_LINEA))
        self.setLineWidth(0.5)
        self.line(12 * mm, 11 * mm, w - 12 * mm, 11 * mm)
        self.setFont("Helvetica", 6.5)
        self.setFillColor(colors.HexColor("#" + GRIS_TEXTO))
        self.drawString(12 * mm, 7.5 * mm, self.pie_izq)
        self.drawRightString(w - 12 * mm, 7.5 * mm, f"{self.pie_der}   ·   Página {self._pageNumber} de {total}")


def generar_pdf(p, firma: bytes) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(letter), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=10 * mm, bottomMargin=15 * mm,
                            title=f"Planilla de movilidad {p.codigo}", author=p.nombres, subject=TITULO)
    W = doc.width
    azul, azul_m = colors.HexColor("#" + AZUL), colors.HexColor("#" + AZUL_MEDIO)
    claro, linea = colors.HexColor("#" + AZUL_CLARO), colors.HexColor("#" + GRIS_LINEA)
    gris, rojo = colors.HexColor("#" + GRIS_TEXTO), colors.HexColor("#" + ROJO)

    base = ParagraphStyle("base", fontName="Helvetica", fontSize=7.5, leading=9.5)
    st = {
        "titulo": ParagraphStyle("t", parent=base, fontName="Helvetica-Bold", fontSize=15, leading=18, textColor=azul),
        "sub": ParagraphStyle("s", parent=base, fontSize=7.5, textColor=gris),
        "empresa": ParagraphStyle("e", parent=base, fontName="Helvetica-Bold", fontSize=10, leading=12, textColor=azul),
        "lbl": ParagraphStyle("l", parent=base, fontSize=6, leading=7.5, textColor=gris),
        "val": ParagraphStyle("v", parent=base, fontName="Helvetica-Bold", fontSize=8, leading=10),
        "sec": ParagraphStyle("sec", parent=base, fontName="Helvetica-Bold", fontSize=7.5, textColor=azul),
        "th": ParagraphStyle("th", parent=base, fontName="Helvetica-Bold", fontSize=7, textColor=colors.white,
                             alignment=TA_CENTER, leading=8.5),
        "td": ParagraphStyle("td", parent=base, fontSize=7.2, leading=9),
        "tdc": ParagraphStyle("tdc", parent=base, fontSize=7.2, leading=9, alignment=TA_CENTER),
        "tdr": ParagraphStyle("tdr", parent=base, fontSize=7.2, leading=9, alignment=TA_RIGHT),
        "box_l": ParagraphStyle("bl", parent=base, fontSize=6.5, textColor=colors.white, alignment=TA_CENTER),
        "box_v": ParagraphStyle("bv", parent=base, fontName="Helvetica-Bold", fontSize=11.5, leading=14,
                                textColor=colors.white, alignment=TA_CENTER),
        "firma": ParagraphStyle("f", parent=base, fontSize=7.5, alignment=TA_CENTER, leading=9.5),
        "firma_b": ParagraphStyle("fb", parent=base, fontName="Helvetica-Bold", fontSize=7.5, alignment=TA_CENTER),
        "nota": ParagraphStyle("n", parent=base, fontSize=6.8, textColor=gris, leading=8.5),
    }
    P = Paragraph

    # --- Encabezado: logo | título | recuadro con código
    if p.empresa.logo:
        w, h = _escalar(p.empresa.logo, 48 * mm, 17 * mm)
        izq = Image(io.BytesIO(p.empresa.logo), width=w, height=h)
    else:
        izq = P(p.empresa.razon_social, st["empresa"])
    centro = [P(TITULO, st["titulo"]), Spacer(1, 1.5), P(SUBTITULO, st["sub"])]
    caja = Table([[P("N° DE PLANILLA", st["box_l"])], [P(p.codigo, st["box_v"])],
                  [P(f"Emisión: {p.fecha_emision:%d/%m/%Y}", st["box_l"])]], colWidths=[62 * mm],
                 cornerRadii=[3, 3, 3, 3])
    caja.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), azul), ("TOPPADDING", (0, 0), (-1, -1), 1.5),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5)]))
    enc = Table([[izq, centro, caja]], colWidths=[55 * mm, W - 55 * mm - 64 * mm, 64 * mm])
    enc.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ALIGN", (2, 0), (2, 0), "RIGHT"),
                             ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                             ("LINEBELOW", (0, 0), (-1, 0), 1.6, azul), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))

    # --- Datos del trabajador
    def celda(lbl, val):
        return [P(lbl.upper(), st["lbl"]), P(val or "—", st["val"])]

    datos = [
        [celda("Apellidos y nombres", p.nombres), celda("D.N.I.", p.dni), celda("Tipo de planilla", p.tipo_planilla),
         celda("Cargo", p.cargo)],
        [celda("Empresa", f"{p.empresa.razon_social} · RUC {p.empresa.ruc}"), celda("Centro de costo (CECO)", _ceco_txt(p)),
         celda("Periodo", _periodo(p)), celda("Moneda", "Soles (S/)")],
    ]
    tw = [W * 0.34, W * 0.24, W * 0.17, W * 0.25]
    t_datos = Table(datos, colWidths=tw)
    t_datos.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 0.6, linea), ("INNERGRID", (0, 0), (-1, -1), 0.4, linea),
        ("BACKGROUND", (0, 0), (-1, -1), colors.white), ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))

    def seccion(texto):
        t = Table([[P(texto, st["sec"])]], colWidths=[W])
        t.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.6, azul_m), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 2)]))
        return t

    # --- Detalle
    res = _resumen(p)
    prop = [5, 11, 44, 33, 33, 11, 11]
    cols = [W * x / sum(prop) for x in prop]
    data = [[P(h, st["th"]) for h in ("N°", "Fecha", "Motivo", "Origen", "Destino", "Importe S/", "Total día S/")]]
    estilos = []
    filas = con_total_dia(p.lineas)
    for i, (l, tdia) in enumerate(filas, 1):
        excede = tdia is not None and l.fecha in res["exceden"]
        dia_txt = _fmt(tdia) + (" *" if excede else "")
        data.append([P(str(i), st["tdc"]), P(f"{l.fecha:%d/%m/%Y}", st["tdc"]), P(l.motivo, st["td"]),
                     P(l.origen, st["td"]), P(l.destino, st["td"]), P(_fmt(l.monto), st["tdr"]),
                     P(f'<font color="#{ROJO}"><b>{dia_txt}</b></font>' if excede else f"<b>{dia_txt}</b>", st["tdr"])])
        if i % 2 == 0:
            estilos.append(("BACKGROUND", (0, i), (-1, i), claro))
        if tdia is not None and i < len(filas):
            estilos.append(("LINEBELOW", (0, i), (-1, i), 0.6, azul_m))  # separa los días
    n = len(data)
    data.append(["", "", "", "", P("<b>TOTAL S/</b>", st["tdr"]), "", P(f"<b>{_fmt(p.total)}</b>", st["tdr"])])
    det = Table(data, colWidths=cols, repeatRows=1)
    det.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), azul), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LINEBELOW", (0, 1), (-1, n - 1), 0.3, linea), ("BOX", (0, 0), (-1, n - 1), 0.6, linea),
        ("TOPPADDING", (0, 0), (-1, -1), 3.2), ("BOTTOMPADDING", (0, 0), (-1, -1), 3.2),
        ("SPAN", (4, n), (5, n)), ("BACKGROUND", (4, n), (-1, n), claro),
        ("LINEABOVE", (4, n), (-1, n), 1.2, azul), ("LINEBELOW", (4, n), (-1, n), 1.2, azul),
        *estilos,
    ]))

    son = Table([[P(f"<b>{monto_en_letras(p.total)}</b>", st["td"]),
                  P(f"Días: <b>{res['dias']}</b> &nbsp;·&nbsp; Viajes: <b>{res['viajes']}</b> &nbsp;·&nbsp; "
                    f"Tope diario: <b>S/ {_fmt(p.tope_diario)}</b>", st["tdr"])]], colWidths=[W * 0.6, W * 0.4])
    son.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))

    # --- Firmas
    fw, fh = _escalar(firma, 60 * mm, 18 * mm)
    ancho_f = 78 * mm
    firmas = Table([
        [Image(io.BytesIO(firma), width=fw, height=fh), "", ""],
        [P("<b>Firma del trabajador</b>", st["firma"]), "", P("<b>V.B. Gerencia responsable</b>", st["firma"])],
        [P(f"{p.nombres}<br/>DNI {p.dni}", st["firma"]), "", P("Nombre, firma y sello", st["firma"])],
    ], colWidths=[ancho_f, W - 2 * ancho_f - 20 * mm, ancho_f], rowHeights=[20 * mm, None, None])
    firmas.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, 0), "CENTER"), ("VALIGN", (0, 0), (-1, 0), "BOTTOM"),
        ("LINEABOVE", (0, 1), (0, 1), 0.8, colors.black), ("LINEABOVE", (2, 1), (2, 1), 0.8, colors.black),
        ("TOPPADDING", (0, 1), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]))
    firmas.hAlign = "CENTER"

    notas = [P(f"<b>Observación:</b> {observacion(p.tope_diario)}.", st["nota"])]
    if res["exceden"]:
        notas.append(P(f'<font color="#{ROJO}">*</font> Total del día que excede el tope diario; '
                       "el exceso no es deducible.", st["nota"]))

    _CanvasNumerado.pie_izq = f"{p.empresa.razon_social} · RUC {p.empresa.ruc}"
    _CanvasNumerado.pie_der = f"{p.codigo} · Generado el {datetime.now():%d/%m/%Y %H:%M}"
    elems = [enc, Spacer(1, 5 * mm), seccion("DATOS DEL TRABAJADOR"), Spacer(1, 2), t_datos, Spacer(1, 5 * mm),
             seccion("DETALLE DE DESPLAZAMIENTOS"), Spacer(1, 2), det, Spacer(1, 2.5 * mm), son,
             KeepTogether([Spacer(1, 9 * mm), firmas, Spacer(1, 5 * mm), *notas])]
    doc.build(elems, canvasmaker=_CanvasNumerado)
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
    ws.title = p.codigo[:31]
    ws.sheet_view.showGridLines = False
    anchos = {"A": 5, "B": 12, "C": 44, "D": 36, "E": 36, "F": 13, "G": 14}
    for col, w in anchos.items():
        ws.column_dimensions[col].width = w

    F = lambda **k: Font(name="Calibri", **{"size": 10, **k})  # noqa: E731
    fill = lambda c: PatternFill("solid", fgColor=c)  # noqa: E731
    lado = Side(style="thin", color=GRIS_LINEA)
    borde = Border(left=lado, right=lado, top=lado, bottom=lado)
    fuerte = Side(style="medium", color=AZUL)
    izq = Alignment(horizontal="left", vertical="center", wrap_text=True)
    cen = Alignment(horizontal="center", vertical="center", wrap_text=True)
    der = Alignment(horizontal="right", vertical="center")

    def put(ref, v, font=None, align=None, fmt=None, bg=None, border=None):
        c = ws[ref]
        c.value = v
        c.font = font or F()
        if align:
            c.alignment = align
        if fmt:
            c.number_format = fmt
        if bg:
            c.fill = fill(bg)
        if border:
            c.border = border
        return c

    def merge(rango, v, **k):
        ws.merge_cells(rango)
        c = put(rango.split(":")[0], v, **k)
        if "border" in k or "bg" in k:
            from openpyxl.utils.cell import range_boundaries
            c1, r1, c2, r2 = range_boundaries(rango)
            for r in range(r1, r2 + 1):
                for cc in range(c1, c2 + 1):
                    cell = ws.cell(row=r, column=cc)
                    if "border" in k:
                        cell.border = k["border"]
                    if "bg" in k:
                        cell.fill = fill(k["bg"])
        return c

    # --- Encabezado
    for r, h in ((1, 22), (2, 26), (3, 18)):
        ws.row_dimensions[r].height = h
    if p.empresa.logo:
        ws.add_image(_xl_img(p.empresa.logo, 118, 58), "A1")
    else:
        merge("A1:B3", p.empresa.razon_social, font=F(bold=True, color=AZUL, size=11), align=izq)
    merge("C1:E2", TITULO, font=F(bold=True, size=18, color=AZUL), align=Alignment(vertical="bottom"))
    merge("C3:E3", SUBTITULO, font=F(size=9, color=GRIS_TEXTO), align=Alignment(vertical="top"))
    merge("F1:G1", "N° DE PLANILLA", font=F(size=8, color="FFFFFF"), align=cen, bg=AZUL)
    merge("F2:G2", p.codigo, font=F(bold=True, size=13, color="FFFFFF"), align=cen, bg=AZUL)
    merge("F3:G3", f"Emisión: {p.fecha_emision:%d/%m/%Y}", font=F(size=8, color="FFFFFF"), align=cen, bg=AZUL)
    for c in "ABCDEFG":
        ws[f"{c}4"].border = Border(bottom=fuerte)
    ws.row_dimensions[4].height = 6

    # --- Datos del trabajador
    def seccion(r, texto):
        ws.row_dimensions[r].height = 18
        for c in "ABCDEFG":
            ws[f"{c}{r}"].border = Border(bottom=Side(style="thin", color=AZUL_MEDIO))
        put(f"A{r}", texto, font=F(bold=True, size=9, color=AZUL), align=Alignment(vertical="bottom"))

    seccion(6, "DATOS DEL TRABAJADOR")
    lbl = dict(font=F(size=8, bold=True, color=GRIS_TEXTO), align=izq, bg=AZUL_CLARO, border=borde)
    val = dict(font=F(bold=True), align=izq, border=borde)
    filas_datos = [
        (("APELLIDOS Y NOMBRES", p.nombres), ("D.N.I.", p.dni), ("TIPO PLANILLA", p.tipo_planilla)),
        (("EMPRESA", f"{p.empresa.razon_social} · RUC {p.empresa.ruc}"), ("CECO", _ceco_txt(p)), ("MONEDA", "Soles (S/)")),
        (("CARGO", p.cargo or "—"), ("PERIODO", _periodo(p)), ("FECHA EMISIÓN", f"{p.fecha_emision:%d/%m/%Y}")),
    ]
    for i, ((l1, v1), (l2, v2), (l3, v3)) in enumerate(filas_datos):
        r = 7 + i
        ws.row_dimensions[r].height = 18
        merge(f"A{r}:B{r}", l1, **lbl)
        put(f"C{r}", v1, **val)
        put(f"D{r}", l2, **{**lbl, "align": der})
        put(f"E{r}", v2, **val)
        put(f"F{r}", l3, **lbl)
        put(f"G{r}", v3, **val)

    # --- Detalle
    seccion(11, "DETALLE DE DESPLAZAMIENTOS")
    r0 = 12
    ws.row_dimensions[r0].height = 22
    for c, t in zip("ABCDEFG", ("N°", "Fecha", "Motivo", "Origen", "Destino", "Importe S/", "Total día S/")):
        put(f"{c}{r0}", t, font=F(bold=True, color="FFFFFF", size=9), align=cen, bg=AZUL, border=borde)
    res = _resumen(p)
    filas = con_total_dia(p.lineas)
    for i, (l, tdia) in enumerate(filas, 1):
        r = r0 + i
        bg = AZUL_CLARO if i % 2 == 0 else None
        largo = max(len(l.motivo) / 55, len(l.origen) / 42, len(l.destino) / 42)
        ws.row_dimensions[r].height = 16 * max(1, min(4, int(largo) + 1))
        excede = tdia is not None and l.fecha in res["exceden"]
        put(f"A{r}", i, align=cen, bg=bg, border=borde)
        put(f"B{r}", l.fecha, align=cen, fmt="dd/mm/yyyy", bg=bg, border=borde)
        put(f"C{r}", l.motivo, align=izq, bg=bg, border=borde)
        put(f"D{r}", l.origen, align=izq, bg=bg, border=borde)
        put(f"E{r}", l.destino, align=izq, bg=bg, border=borde)
        put(f"F{r}", float(l.monto), align=der, fmt="#,##0.00", bg=bg, border=borde)
        put(f"G{r}", float(tdia) if tdia is not None else None, align=der, fmt="#,##0.00", bg=bg, border=borde,
            font=F(bold=True, color=ROJO if excede else "000000"))
    rt = r0 + len(filas) + 1
    tot = Border(top=Side(style="medium", color=AZUL), bottom=Side(style="medium", color=AZUL), left=lado, right=lado)
    merge(f"E{rt}:F{rt}", "TOTAL S/", font=F(bold=True, color=AZUL), align=der, bg=AZUL_CLARO, border=tot)
    put(f"G{rt}", f"=SUM(F{r0 + 1}:F{rt - 1})", font=F(bold=True, color=AZUL, size=11), align=der,
        fmt="#,##0.00", bg=AZUL_CLARO, border=tot)
    ws.row_dimensions[rt].height = 20
    merge(f"A{rt + 1}:D{rt + 1}", monto_en_letras(p.total), font=F(bold=True, size=9))
    merge(f"E{rt + 1}:G{rt + 1}", f"Días: {res['dias']}  ·  Viajes: {res['viajes']}  ·  Tope diario: S/ "
          f"{_fmt(p.tope_diario)}", font=F(size=9, color=GRIS_TEXTO), align=der)

    # --- Firmas
    rf = rt + 6
    ws.row_dimensions[rf - 1].height = 50
    if firma:
        ws.add_image(_xl_img(firma, 230, 62), f"C{rf - 1}")
    linea_firma = Border(top=Side(style="thin", color="000000"))
    for col in ("C", "E"):
        ws[f"{col}{rf}"].border = linea_firma
    put(f"C{rf}", "Firma del trabajador", font=F(bold=True, size=9), align=cen, border=linea_firma)
    put(f"C{rf + 1}", p.nombres, font=F(size=9), align=cen)
    put(f"C{rf + 2}", f"DNI {p.dni}", font=F(size=9), align=cen)
    put(f"E{rf}", "V.B. Gerencia responsable", font=F(bold=True, size=9), align=cen, border=linea_firma)
    put(f"E{rf + 1}", "Nombre, firma y sello", font=F(size=9), align=cen)

    ro = rf + 4
    merge(f"A{ro}:G{ro}", f"Observación: {observacion(p.tope_diario)}.", font=F(size=8, color=GRIS_TEXTO))
    if res["exceden"]:
        merge(f"A{ro + 1}:G{ro + 1}", "Los totales del día en rojo exceden el tope diario; el exceso no es deducible.",
              font=F(size=8, color=ROJO))

    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_LETTER
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_margins.left = ws.page_margins.right = 0.4
    ws.print_area = f"A1:G{ro + 1}"
    ws.print_title_rows = f"{r0}:{r0}"
    ws.oddFooter.left.text = f"{p.codigo}"
    ws.oddFooter.right.text = "Página &P de &N"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generar_consolidado(planillas) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Consolidado"
    cab = ["Código planilla", "Tipo", "D.N.I.", "Apellidos y nombres", "Cargo", "Empresa", "RUC", "CECO",
           "Centro de costo", "Fecha emisión", "Fecha", "Motivo", "Origen", "Destino", "Importe S/",
           "Total planilla S/", "Creado por"]
    ws.append(cab)
    for c in range(1, len(cab) + 1):
        cell = ws.cell(row=1, column=c)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=AZUL)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for p in planillas:
        for l in sorted(p.lineas, key=lambda x: (x.fecha, x.orden)):
            ws.append([p.codigo, p.tipo_planilla, p.dni, p.nombres, p.cargo, p.empresa.razon_social, p.empresa.ruc,
                       p.ceco, p.ceco_desc, p.fecha_emision, l.fecha, l.motivo, l.origen, l.destino,
                       float(l.monto), float(p.total), p.usuario.usuario])
    for row in ws.iter_rows(min_row=2):
        row[9].number_format = row[10].number_format = "dd/mm/yyyy"
        row[14].number_format = row[15].number_format = "#,##0.00"
    for i, w in enumerate([22, 6, 11, 32, 26, 26, 13, 8, 24, 12, 11, 45, 38, 38, 11, 13, 14], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    ws2 = wb.create_sheet("Resumen")
    ws2.append(["Generado", datetime.now().strftime("%d/%m/%Y %H:%M")])
    ws2.append(["Planillas", len(planillas)])
    ws2.append(["Total S/", float(sum((Decimal(p.total) for p in planillas), Decimal("0")))])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
