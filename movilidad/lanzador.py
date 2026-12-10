"""Punto de entrada del programa PlanillasMovilidad.exe (modo individual, sin Python instalado).

- Guarda los datos en la carpeta "data" junto al .exe.
- Solo escucha en este equipo (127.0.0.1): nadie más en la red puede entrar.
- Abre el navegador automáticamente. Si el programa ya está abierto, solo abre el navegador.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

PUERTOS = [8765, 8766, 8767, 8768, 8769]


def carpeta_programa() -> Path:
    if getattr(sys, "frozen", False):  # ejecutable generado con PyInstaller
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def ya_abierto(puerto: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{puerto}/api/estado", timeout=1) as r:
            return json.load(r).get("modo") == "individual"
    except Exception:
        return False


def puerto_libre(puerto: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", puerto)) != 0


def main() -> None:
    base = carpeta_programa()
    os.environ.setdefault("DATA_DIR", str(base / "data"))
    os.environ["MODO"] = "individual"
    os.chdir(base)

    for p in PUERTOS:
        if ya_abierto(p):
            print("El programa ya está abierto. Abriendo el navegador...", flush=True)
            webbrowser.open(f"http://127.0.0.1:{p}")
            time.sleep(2)
            return
    puerto = next((p for p in PUERTOS if puerto_libre(p)), None)
    if puerto is None:
        input("No hay un puerto libre (8765-8769). Cierra otros programas y vuelve a intentar. Enter para salir.")
        return

    import uvicorn

    from planilla.main import app

    url = f"http://127.0.0.1:{puerto}"
    print("=" * 62, flush=True)
    print("  PLANILLAS DE MOVILIDAD", flush=True)
    print(f"  Abierto en: {url}", flush=True)
    print(f"  Datos en:   {os.environ['DATA_DIR']}", flush=True)
    print("  No cierres esta ventana mientras uses el programa.", flush=True)
    print("=" * 62, flush=True)

    def abrir():
        for _ in range(50):
            if ya_abierto(puerto):
                webbrowser.open(url)
                return
            time.sleep(0.2)

    threading.Thread(target=abrir, daemon=True).start()
    uvicorn.run(app, host="127.0.0.1", port=puerto, log_level="warning", http="h11", loop="asyncio", ws="none")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # mostrar el error en vez de cerrar la ventana de golpe
        import traceback

        traceback.print_exc()
        input(f"\nOcurrió un error: {e}\nPresiona Enter para cerrar.")
