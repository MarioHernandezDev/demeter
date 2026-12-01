"""Terreno sintético para probar el motor del gemelo sin red ni ficheros del IGN.

Una ladera que sube hacia el norte con bancales cada ``PASO`` metros (en coordenadas UTM
absolutas, así que las líneas no dependen de la caja que se pida):

- **ortofoto**: fondo verde con algo de ruido y, justo encima de cada escalón, la franja clara
  de 0,6 m que el detector busca (borde superior del muro);
- **MDT de 5 m**: un plano inclinado (da la dirección de la ladera);
- **MDT02** (opcional, :func:`escribir_mdt02`): un GeoTIFF de 2 m con escalones de verdad de
  ``ALTO_MURO`` metros, leído por :mod:`demeter.gemelo.mdt_fino` como una hoja del CNIG.
"""

from __future__ import annotations

import math
from pathlib import Path

import numpy as np

PASO = 6.0  # metros entre muros
ALTO_MURO = 1.5
X, Y = 452_000.0, 4_067_000.0  # cerca de Motril, EPSG:25830
FRANJA = 0.6


def lineas_y(y0: float, y1: float) -> list[float]:
    """Las ``y`` UTM de los escalones entre ``y0`` e ``y1``."""
    k0, k1 = math.ceil(y0 / PASO), math.floor(y1 / PASO)
    return [k * PASO for k in range(k0, k1 + 1)]


def ortofoto(x0, y0, x1, y1, px=0.25):
    w, h = round((x1 - x0) / px), round((y1 - y0) / px)
    filas = y1 - (np.arange(h) + 0.5) * px
    rng = np.random.default_rng(1)
    luz = 0.35 + 0.04 * rng.standard_normal((h, w))
    luz[np.mod(filas, PASO) < FRANJA, :] += 0.4
    return np.clip(np.stack([luz * 0.8, luz, luz * 0.7], -1), 0, 1).astype(np.float32)


def mdt5(x0, y0, x1, y1):
    x0m, y0m = math.floor(x0 / 5) * 5 - 20, math.floor(y0 / 5) * 5 - 20
    x1m, y1m = math.ceil(x1 / 5) * 5 + 20, math.ceil(y1 / 5) * 5 + 20
    nc, nr = int((x1m - x0m) / 5), int((y1m - y0m) / 5)
    yc = y1m - (np.arange(nr) + 0.5) * 5
    z = np.repeat((0.25 * (yc - Y))[:, None], nc, 1).astype(np.float32)
    return z, float(x0m), float(y0m), 5.0


def escribir_mdt02(carpeta: Path, celda: float = 1.0, lado_m: float = 600.0) -> Path:
    """GeoTIFF float32 con escalones de ``ALTO_MURO`` m cada ``PASO`` m alrededor de (X, Y)."""
    from PIL import Image, TiffImagePlugin

    carpeta.mkdir(parents=True, exist_ok=True)
    n = int(lado_m / celda)
    x0, y1 = X - lado_m / 3, Y + 2 * lado_m / 3
    yc = y1 - (np.arange(n) + 0.5) * celda
    z = (ALTO_MURO * (np.floor(yc / PASO) - math.floor(Y / PASO)) + 0.02 * (yc - Y)).astype(np.float32)
    z = np.ascontiguousarray(np.repeat(z[:, None], n, 1))
    ifd = TiffImagePlugin.ImageFileDirectory_v2()
    ifd[33550] = (celda, celda, 0.0)
    ifd.tagtype[33550] = 12  # DOUBLE
    ifd[33922] = (0.0, 0.0, 0.0, x0, y1, 0.0)
    ifd.tagtype[33922] = 12
    destino = carpeta / "hoja_sintetica.tif"
    Image.fromarray(z, "F").save(destino, tiffinfo=ifd)
    return destino


def rectangulo(dx: float = 90.0, dy: float = 70.0, x: float = X, y: float = Y) -> dict:
    """Polygon GeoJSON ``[lon, lat]`` de un rectángulo UTM con esquina inferior izquierda en (x, y)."""
    from demeter.gemelo import servicio

    ll = servicio.a_lonlat([[x, y], [x + dx, y], [x + dx, y + dy], [x, y + dy]])
    return {"type": "Polygon", "coordinates": [ll + [ll[0]]]}


def caja(boundary: dict) -> tuple[float, float, float, float]:
    """(s, w, n, e) del contorno."""
    ring = boundary["coordinates"][0]
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    return min(lats), min(lons), max(lats), max(lons)
