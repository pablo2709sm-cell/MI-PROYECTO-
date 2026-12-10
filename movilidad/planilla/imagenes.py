"""Normaliza las imágenes subidas (firma y logos) a PNG de tamaño razonable."""
from __future__ import annotations

import io

from PIL import Image, ImageChops, ImageOps, UnidentifiedImageError

MAX_BYTES = 5 * 1024 * 1024


class ImagenInvalida(ValueError):
    pass


def _abrir(data: bytes) -> Image.Image:
    if not data:
        raise ImagenInvalida("El archivo está vacío.")
    if len(data) > MAX_BYTES:
        raise ImagenInvalida("La imagen supera 5 MB.")
    try:
        img = Image.open(io.BytesIO(data))
        img.load()
    except (UnidentifiedImageError, OSError):
        raise ImagenInvalida("Formato no reconocido. Sube una imagen PNG o JPG.") from None
    return ImageOps.exif_transpose(img).convert("RGBA")


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def procesar_firma(data: bytes, quitar_fondo: bool = True) -> bytes:
    """Vuelve transparente el fondo blanco (foto o escaneo de la firma) y recorta los márgenes."""
    img = _abrir(data)
    img.thumbnail((1600, 1600))
    if quitar_fondo:
        r, g, b, a = img.split()
        claro = ImageChops.darker(ImageChops.darker(r, g), b)  # mínimo de los 3 canales
        tinta = claro.point(lambda v: 0 if v > 200 else 255)
        img.putalpha(ImageChops.darker(a, tinta))
    caja = img.getbbox()
    if not caja:
        raise ImagenInvalida("La imagen parece estar en blanco.")
    img = img.crop(caja)
    img.thumbnail((900, 300))
    return _png(img)


def procesar_logo(data: bytes) -> bytes:
    img = _abrir(data)
    img.thumbnail((600, 240))
    return _png(img)


def tamano(data: bytes) -> tuple[int, int]:
    return Image.open(io.BytesIO(data)).size
