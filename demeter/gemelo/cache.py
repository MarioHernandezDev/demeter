"""Caché en disco de lo que se descarga del IGN (ortofoto PNOA y MDT de 5 m).

El IGN responde despacio y a veces con errores 502: una parcela que ya se ha mirado no debería
volver a pedirse cada vez que se detecta, se ajusta o se pinta en 3D. Cada recorte se guarda en
``rutas.cache()`` con una clave que sale de la zona (redondeada al centímetro) y de la resolución:

- ortofoto: ``orto-<clave>.png`` (RGB de 8 bits, sin pérdida respecto a lo que llegó);
- MDT: ``mdt-<clave>.npz`` (rejilla de alturas + esquina inferior izquierda + tamaño de celda).

La caché se poda sola por antigüedad de uso cuando pasa de ``MAX_MB`` (``DEMETER_GEMELO_CACHE_MB``).
Se desactiva con ``DEMETER_GEMELO_SIN_CACHE=1`` (p. ej. para medir tiempos reales de descarga).
"""

from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image

from demeter.gemelo import rutas

MAX_MB = float(os.environ.get("DEMETER_GEMELO_CACHE_MB", "1500"))
_cerrojo = threading.Lock()


def activa() -> bool:
    return os.environ.get("DEMETER_GEMELO_SIN_CACHE", "").strip().lower() not in ("1", "true", "si", "sí")


def clave(*partes: float) -> str:
    texto = ",".join(f"{float(p):.2f}" for p in partes)
    return hashlib.sha1(texto.encode()).hexdigest()[:20]


def _carpeta() -> Path:
    d = rutas.cache()
    d.mkdir(parents=True, exist_ok=True)
    return d


def _tocar(p: Path) -> None:
    try:
        os.utime(p, None)  # «usado ahora»: la poda borra primero lo que lleva más tiempo sin usarse
    except OSError:
        pass


def _guardar_atomico(destino: Path, escribir: Callable[[Path], None]) -> None:
    tmp = destino.with_name(f".{destino.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        escribir(tmp)
        os.replace(tmp, destino)
    finally:
        tmp.unlink(missing_ok=True)
    podar()


def podar(max_mb: float | None = None) -> int:
    """Borra lo usado hace más tiempo hasta quedar por debajo de ``max_mb``. Devuelve cuántos borró."""
    limite = (MAX_MB if max_mb is None else max_mb) * 1024 * 1024
    d = rutas.cache()
    if not d.exists():
        return 0
    with _cerrojo:
        ficheros = [p for p in d.iterdir() if p.is_file() and not p.name.startswith(".")]
        total = sum(p.stat().st_size for p in ficheros)
        borrados = 0
        for p in sorted(ficheros, key=lambda f: f.stat().st_mtime):
            if total <= limite:
                break
            total -= p.stat().st_size
            p.unlink(missing_ok=True)
            borrados += 1
        return borrados


def ortofoto(bbox: tuple[float, float, float, float], px: float, descargar: Callable[[], np.ndarray]) -> np.ndarray:
    """Ortofoto (H, W, 3) float32 en 0..1: de la caché o, si no está, ``descargar()`` y se guarda."""
    if not activa():
        return descargar()
    p = _carpeta() / f"orto-{clave(*bbox, px)}.png"
    if p.exists():
        try:
            img = np.asarray(Image.open(p).convert("RGB"), dtype=np.float32) / 255.0
            _tocar(p)
            return img
        except OSError:
            p.unlink(missing_ok=True)  # fichero a medias o dañado: se vuelve a descargar
    img = descargar()
    u8 = (np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)
    _guardar_atomico(p, lambda tmp: Image.fromarray(u8).save(tmp, "PNG"))
    # se devuelve lo mismo que se leerá la próxima vez (cuantizado a 8 bits): resultados idénticos
    return u8.astype(np.float32) / 255.0


def mdt(bbox: tuple[float, float, float, float], descargar: Callable[[], tuple]) -> tuple:
    """MDT ``(z, xll, yll, cs)`` de la caché o, si no está, ``descargar()`` y se guarda."""
    if not activa():
        return descargar()
    p = _carpeta() / f"mdt-{clave(*bbox)}.npz"
    if p.exists():
        try:
            with np.load(p) as d:
                r = (d["z"].astype(np.float32), float(d["xll"]), float(d["yll"]), float(d["cs"]))
            _tocar(p)
            return r
        except (OSError, KeyError, ValueError):
            p.unlink(missing_ok=True)
    z, xll, yll, cs = descargar()

    def escribir(tmp: Path) -> None:
        with open(tmp, "wb") as f:
            np.savez_compressed(f, z=np.asarray(z, np.float32), xll=xll, yll=yll, cs=cs)

    _guardar_atomico(p, escribir)
    return np.asarray(z, np.float32), float(xll), float(yll), float(cs)


def tamano_mb() -> float:
    d = rutas.cache()
    if not d.exists():
        return 0.0
    return sum(p.stat().st_size for p in d.iterdir() if p.is_file()) / 1024 / 1024


def limpiar() -> None:
    """Vacía la caché (pruebas y mantenimiento)."""
    d = rutas.cache()
    if d.exists():
        for p in d.iterdir():
            if p.is_file():
                p.unlink(missing_ok=True)


__all__ = ["activa", "clave", "limpiar", "mdt", "ortofoto", "podar", "tamano_mb"]
