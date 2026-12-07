"""
Descarga un reporte de Oracle APEX y lo guarda en una carpeta de red.

Flujo:
  1. Abre el navegador (Chromium, sin ventana) e inicia sesión en APEX.
  2. Entra a la página del reporte.
  3. Descarga el reporte (Acciones > Descargar > CSV/XLSX) o con un botón propio.
  4. Copia el archivo a la carpeta de red con la fecha en el nombre.
  5. Deja un log en logs/ para revisar qué pasó.

Se ejecuta desde GitHub Actions en el runner del servidor (ver README.md).
La configuración llega como variables de entorno (secretos y variables de GitHub).
Para probar a mano en el servidor también se puede usar un archivo .env (ver .env.example):
  python descargar_reporte.py --visible    # muestra el navegador
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import shutil
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from playwright.sync_api import TimeoutError as PWTimeout
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"

log = logging.getLogger("apex_reporte")


# --------------------------------------------------------------------------- config
def env(nombre: str, defecto: str | None = None, obligatorio: bool = False) -> str:
    valor = os.getenv(nombre, defecto)
    if obligatorio and not valor:
        raise SystemExit(f"Falta la variable {nombre} en el archivo .env")
    return valor or ""


def cargar_config(ruta_env: Path) -> dict:
    if ruta_env.exists():
        load_dotenv(ruta_env, override=False)  # lo que venga de GitHub tiene prioridad
    return {
        "login_url": env("APEX_LOGIN_URL", obligatorio=True),
        "reporte_url": env("APEX_REPORTE_URL", obligatorio=True),
        "usuario": env("APEX_USUARIO", obligatorio=True),
        "clave": env("APEX_CLAVE", obligatorio=True),
        # Selectores de la pantalla de login (los de APEX estándar funcionan por defecto)
        "sel_usuario": env("SEL_USUARIO", "input[name='P9999_USERNAME'], #P9999_USERNAME, input[type='text']"),
        "sel_clave": env("SEL_CLAVE", "input[name='P9999_PASSWORD'], #P9999_PASSWORD, input[type='password']"),
        "sel_ingresar": env("SEL_INGRESAR", "button:has-text('Sign In'), button:has-text('Iniciar'), button:has-text('Ingresar'), #B_LOGIN, button[type='submit']"),
        # Descarga
        "formato": env("FORMATO", "XLSX").upper(),
        "sel_boton_descarga": env("SEL_BOTON_DESCARGA", ""),  # si tu página tiene un botón propio
        # Destino
        "carpeta_red": env("CARPETA_RED", obligatorio=True),
        "nombre_archivo": env("NOMBRE_ARCHIVO", "Reporte_{fecha}"),
        "subcarpeta": env("SUBCARPETA", ""),  # p.ej. {anio}\{mes}
        "timeout_s": int(env("TIMEOUT_SEGUNDOS", "120")),
        "reintentos": int(env("REINTENTOS", "2")),
    }


def configurar_log() -> Path:
    LOG_DIR.mkdir(exist_ok=True)
    archivo = LOG_DIR / f"{datetime.now():%Y-%m-%d}.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s %(message)s",
        handlers=[logging.FileHandler(archivo, encoding="utf-8"), logging.StreamHandler(sys.stdout)],
    )
    return archivo


# --------------------------------------------------------------------------- APEX
def iniciar_sesion(page, cfg: dict) -> None:
    log.info("Abriendo login: %s", cfg["login_url"])
    page.goto(cfg["login_url"], wait_until="domcontentloaded")
    page.locator(cfg["sel_usuario"]).first.fill(cfg["usuario"])
    page.locator(cfg["sel_clave"]).first.fill(cfg["clave"])
    page.locator(cfg["sel_ingresar"]).first.click()
    page.wait_for_load_state("networkidle")
    if page.locator(cfg["sel_clave"]).count() and page.locator(cfg["sel_clave"]).first.is_visible():
        raise RuntimeError("No se pudo iniciar sesión (¿usuario/clave incorrectos?)")
    log.info("Sesión iniciada")


def url_con_sesion(page, url: str) -> str:
    """Agrega a la URL del reporte la sesión obtenida al iniciar sesión.

    Soporta URLs amigables (.../r/app/pagina?session=123) y clásicas (f?p=APP:PAGINA:SESION).
    """
    if "/r/" in url:
        m = re.search(r"[?&]session=(\d+)", page.url)
        if not m:
            return url
        url = re.sub(r"([?&])session=\d*&?", r"\1", url).rstrip("?&")
        return url + ("&" if "?" in url else "?") + f"session={m.group(1)}"
    if "f?p=" not in url:
        return url
    m = re.search(r"f\?p=[^:]+:[^:]+:(\d+)", page.url)
    if not m:
        return url
    sesion = m.group(1)
    partes = url.split("f?p=", 1)
    campos = partes[1].split(":")
    while len(campos) < 3:
        campos.append("")
    if not campos[2]:
        campos[2] = sesion
    return partes[0] + "f?p=" + ":".join(campos)


def descargar(page, cfg: dict, carpeta_tmp: Path) -> Path:
    url = url_con_sesion(page, cfg["reporte_url"])
    log.info("Abriendo reporte: %s", url)
    page.goto(url, wait_until="networkidle")

    with page.expect_download(timeout=cfg["timeout_s"] * 1000) as info:
        if cfg["sel_boton_descarga"]:
            page.locator(cfg["sel_boton_descarga"]).first.click()
        else:
            descargar_reporte_interactivo(page, cfg["formato"])
    descarga = info.value
    destino = carpeta_tmp / descarga.suggested_filename
    descarga.save_as(destino)
    log.info("Descargado: %s (%.1f KB)", destino.name, destino.stat().st_size / 1024)
    return destino


def descargar_reporte_interactivo(page, formato: str) -> None:
    """Acciones > Descargar > formato > Descargar, en un Reporte Interactivo de APEX."""
    page.locator("button.a-IRR-button--actions, button[id$='_actions_button']").first.click()
    page.locator(
        "[role='menuitem']:has-text('Download'), [role='menuitem']:has-text('Descargar'), "
        "button:has-text('Download'), a:has-text('Descargar')"
    ).first.click()
    dialogo = page.locator(".ui-dialog:visible, [role='dialog']:visible").last
    dialogo.wait_for(timeout=15000)
    opcion = dialogo.locator(
        f"input[value='{formato}'], label:has-text('{formato}'), "
        f"[data-value='{formato}'], a:has-text('{formato}')"
    )
    if opcion.count():
        opcion.first.click()
    dialogo.locator("button:has-text('Download'), button:has-text('Descargar')").last.click()


# --------------------------------------------------------------------------- destino
def ruta_destino(cfg: dict, archivo: Path) -> Path:
    ahora = datetime.now()
    valores = {
        "fecha": f"{ahora:%Y-%m-%d}",
        "fechahora": f"{ahora:%Y-%m-%d_%H%M}",
        "anio": f"{ahora:%Y}",
        "mes": f"{ahora:%m}",
        "dia": f"{ahora:%d}",
    }
    carpeta = Path(cfg["carpeta_red"])
    if cfg["subcarpeta"]:
        carpeta = carpeta / cfg["subcarpeta"].format(**valores)
    nombre = cfg["nombre_archivo"].format(**valores) + archivo.suffix
    return carpeta / nombre


def guardar_en_red(origen: Path, destino: Path) -> None:
    destino.parent.mkdir(parents=True, exist_ok=True)
    temporal = destino.with_suffix(destino.suffix + ".tmp")
    shutil.copy2(origen, temporal)
    temporal.replace(destino)  # así nadie abre un archivo a medio copiar
    log.info("Guardado en red: %s", destino)


# --------------------------------------------------------------------------- main
def ejecutar(cfg: dict, visible: bool) -> Path:
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        navegador = pw.chromium.launch(headless=not visible)
        contexto = navegador.new_context(accept_downloads=True, ignore_https_errors=True)
        page = contexto.new_page()
        page.set_default_timeout(cfg["timeout_s"] * 1000)
        try:
            iniciar_sesion(page, cfg)
            archivo = descargar(page, cfg, Path(tmp))
            destino = ruta_destino(cfg, archivo)
            guardar_en_red(archivo, destino)
            return destino
        except Exception:
            captura = LOG_DIR / f"error_{datetime.now():%Y%m%d_%H%M%S}.png"
            try:
                page.screenshot(path=str(captura), full_page=True)
                log.error("Captura de pantalla del error: %s", captura)
            except Exception:
                pass
            raise
        finally:
            navegador.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="Descarga un reporte de APEX a una carpeta de red")
    parser.add_argument("--env", default=str(BASE_DIR / ".env"), help="archivo de configuración")
    parser.add_argument("--visible", action="store_true", help="mostrar el navegador")
    args = parser.parse_args()

    archivo_log = configurar_log()
    cfg = cargar_config(Path(args.env))

    for intento in range(1, cfg["reintentos"] + 2):
        try:
            log.info("=== Inicio (intento %d) ===", intento)
            ejecutar(cfg, args.visible)
            log.info("=== Terminado OK ===")
            return 0
        except (PWTimeout, RuntimeError, OSError) as e:
            log.error("Falló el intento %d: %s", intento, e)
            if intento <= cfg["reintentos"]:
                time.sleep(30)
    log.error("=== No se pudo completar. Revisa %s ===", archivo_log)
    return 1


if __name__ == "__main__":
    sys.exit(main())
