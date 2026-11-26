"""Crea facturas de ejemplo (PDF + XML) en la carpeta indicada para probar la plataforma.

Uso:  python scripts/generar_ejemplos.py [carpeta]   (por defecto ./data/ejemplo_facturas)
Requiere: pip install reportlab
"""
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tests.fixtures import make_pdf, make_xml  # noqa: E402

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
        kw = dict(serie="F001", numero=i, emision=emision, vence=emision + timedelta(days=30),
                  moneda="USD" if i % 6 == 0 else "PEN", cliente_ruc=ruc, cliente=nombre,
                  subtotal=round(random.uniform(300, 9000), 2))
        base = carpeta / f"{emision:%Y-%m}" / f"20123456789-01-F001-{i:08d}"
        base.parent.mkdir(exist_ok=True)
        base.with_suffix(".pdf").write_bytes(make_pdf(**kw))
        if i % 3:  # algunas solo con PDF, como llegan a veces por correo
            base.with_suffix(".xml").write_bytes(make_xml(**kw))
    print(f"Facturas de ejemplo creadas en {carpeta.resolve()}")


if __name__ == "__main__":
    main()
