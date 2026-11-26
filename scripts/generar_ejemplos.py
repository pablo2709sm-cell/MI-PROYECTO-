"""Crea facturas de ejemplo (PDF + XML) en la carpeta indicada para probar la plataforma.

Uso:  python scripts/generar_ejemplos.py [carpeta]   (por defecto ./data/ejemplo_facturas)
Requiere: pip install reportlab
"""
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.fixtures import make_pdf_sunat, make_xml  # noqa: E402

CLIENTES = [
    ("20601234567", "COMERCIAL ANDINA S.A.C."),
    ("20509876543", "INVERSIONES DEL PACIFICO S.A."),
    ("20481112223", "CONSTRUCTORA LOS OLIVOS E.I.R.L."),
    ("20100070970", "DISTRIBUIDORA NORTE S.A."),
    ("10456789012", "PEREZ GOMEZ JUAN CARLOS"),
]


def main():
    carpeta = Path(sys.argv[1] if len(sys.argv) > 1 else "data/ejemplo_facturas")
    carpeta.mkdir(parents=True, exist_ok=True)
    random.seed(7)
    hoy = date.today()
    for i in range(1, 19):
        emision = hoy - timedelta(days=random.randint(0, 300))
        ruc, nombre = random.choice(CLIENTES)
        subtotal = round(random.uniform(300, 9000), 2)
        dolares = i % 6 == 0
        # servicios > S/ 700 con detracción del 12% (redondeada a entero, como SUNAT)
        detraccion = float(round(subtotal * 1.18 * 0.12)) if i % 4 == 0 and not dolares else None
        comunes = dict(serie="E001", numero=5700 + i, emision=emision, vence=emision + timedelta(days=30),
                       emisor_ruc="20123456789", emisor="MI EMPRESA DEMO S.A.C.", cliente_ruc=ruc, cliente=nombre,
                       subtotal=subtotal, detraccion=detraccion)
        base = carpeta / f"{emision:%Y-%m}" / f"PDF-DOC-E001-{5700 + i}20123456789"
        base.parent.mkdir(exist_ok=True)
        base.with_suffix(".pdf").write_bytes(
            make_pdf_sunat(**comunes, dolares=dolares, orden_compra=f"45000{i:05d}" if i % 5 == 0 else None))
        if i % 3 == 0:  # algunas también con XML
            base.with_suffix(".xml").write_bytes(make_xml(**comunes, moneda="USD" if dolares else "PEN"))
    print(f"Facturas de ejemplo creadas en {carpeta.resolve()}")


if __name__ == "__main__":
    main()
