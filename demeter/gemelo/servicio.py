"""El gemelo digital visto desde la API: GeoJSON ``[lon, lat]`` por fuera, UTM por dentro.

El motor (:mod:`.deteccion`, :mod:`.relieve`) trabaja en metros, en ETRS89 / UTM 30N
(EPSG:25830), igual que la ortofoto y el MDT del IGN. La API y el navegador hablan en grados,
como el resto de Demeter (contornos de parcela en GeoJSON). Aquí se hace la traducción y se
validan los límites:

- **Tamaño**: el detector trabaja con zonas de hasta ``LADO_MAX_M`` de lado (con el margen
  incluido). Más grande tarda demasiado y gasta demasiada memoria → :class:`ZonaGrande`.
- **Huso**: siempre EPSG:25830 (el IGN lo sirve para toda la península). Fuera del huso 30 la
  proyección se deforma un poco más, pero sigue siendo de sobra para una finca.

Errores que la API traduce a HTTP: :class:`ZonaGrande` (422), :class:`SinRelieve` (409),
:class:`ServicioIGN` (502).
"""

from __future__ import annotations

import base64
import io
import math
import threading
import time

MARGEN_M = 5.0      # alrededor del contorno, como la demo: el borde del muro puede quedar justo fuera
LADO_MAX_M = 450.0  # lado máximo de la zona que se analiza (con el margen)
ANCHO_ORTO_MAX = 2048
MAX_DETECCIONES = 2  # detecciones a la vez: cada una usa ~1-2 GB de memoria y varios núcleos


class ZonaGrande(ValueError):
    """La zona supera ``LADO_MAX_M`` de lado."""


class SinRelieve(LookupError):
    """No hay hojas del MDT02 que cubran la zona (el relieve fino es opcional)."""


class ServicioIGN(RuntimeError):
    """El IGN no ha respondido (ortofoto o MDT)."""


class Ocupado(RuntimeError):
    """Ya hay ``MAX_DETECCIONES`` cálculos en marcha."""


_turnos = threading.BoundedSemaphore(MAX_DETECCIONES)


class _Turno:
    """Limita los cálculos pesados simultáneos; espera un poco antes de rendirse."""

    def __init__(self, espera_s: float = 45.0):
        self.espera_s = espera_s

    def __enter__(self):
        if not _turnos.acquire(timeout=self.espera_s):
            raise Ocupado("El detector está ocupado con otras parcelas. Vuelve a intentarlo en un momento.")
        return self

    def __exit__(self, *exc):
        _turnos.release()
        return False


# ---------------------------------------------------------------------------------- coordenadas
def a_utm(puntos_lonlat) -> list[list[float]]:
    """``[[lon, lat], ...]`` → ``[[x, y], ...]`` en EPSG:25830."""
    import numpy as np

    from demeter.gemelo.relieve import ll_to_utm

    p = np.asarray(puntos_lonlat, np.float64).reshape(-1, 2)
    x, y = ll_to_utm(p[:, 1], p[:, 0])
    return [[float(a), float(b)] for a, b in zip(np.atleast_1d(x), np.atleast_1d(y))]


def a_lonlat(puntos_utm, decimales: int = 7) -> list[list[float]]:
    """``[[x, y], ...]`` en EPSG:25830 → ``[[lon, lat], ...]``."""
    import numpy as np

    from demeter.gemelo.deteccion import utm_to_ll

    p = np.asarray(puntos_utm, np.float64).reshape(-1, 2)
    lat, lon = utm_to_ll(p[:, 0], p[:, 1])
    return [[round(float(a), decimales), round(float(b), decimales)] for a, b in zip(np.atleast_1d(lon), np.atleast_1d(lat))]


def anillo(boundary: dict) -> list[list[float]]:
    """El anillo exterior de un Polygon GeoJSON, sin el punto de cierre repetido."""
    if not isinstance(boundary, dict) or boundary.get("type") != "Polygon":
        raise ValueError("El contorno tiene que ser un Polygon GeoJSON")
    ring = [list(map(float, p[:2])) for p in boundary["coordinates"][0]]
    if len(ring) >= 2 and ring[0] == ring[-1]:
        ring = ring[:-1]
    if len(ring) < 3:
        raise ValueError("El contorno necesita al menos 3 vértices")
    return ring


def zona(boundary: dict, margen_m: float = MARGEN_M) -> tuple[tuple[float, float, float, float], list[list[float]]]:
    """Caja UTM ``(x0, y0, x1, y1)`` con margen y el contorno en UTM. :class:`ZonaGrande` si no cabe."""
    poly = a_utm(anillo(boundary))
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    bbox = (min(xs) - margen_m, min(ys) - margen_m, max(xs) + margen_m, max(ys) + margen_m)
    lado = max(bbox[2] - bbox[0], bbox[3] - bbox[1])
    if lado > LADO_MAX_M:
        raise ZonaGrande(
            f"La parcela mide {lado:.0f} m de lado y el detector trabaja con terrenos de hasta "
            f"{LADO_MAX_M:.0f} m. Divide la finca en partes más pequeñas."
        )
    return bbox, poly


def caja_lonlat(s: float, w: float, n: float, e: float, margen_m: float = 0.0) -> tuple[float, float, float, float]:
    """Caja geográfica (sur, oeste, norte, este) → caja UTM que la contiene. :class:`ZonaGrande` si no cabe."""
    if not (-90 <= s < n <= 90 and -180 <= w < e <= 180):
        raise ValueError("Caja no válida: hace falta s < n y w < e")
    esq = a_utm([[w, s], [e, s], [w, n], [e, n]])
    xs, ys = [p[0] for p in esq], [p[1] for p in esq]
    bbox = (min(xs) - margen_m, min(ys) - margen_m, max(xs) + margen_m, max(ys) + margen_m)
    if max(bbox[2] - bbox[0], bbox[3] - bbox[1]) > LADO_MAX_M + 2 * margen_m + 1:
        raise ZonaGrande(f"La zona pedida pasa de {LADO_MAX_M:.0f} m de lado")
    return bbox


def _ign(func, *args, **kwargs):
    """Llama al motor y convierte los fallos de red del IGN en :class:`ServicioIGN`."""
    from urllib.error import URLError

    try:
        return func(*args, **kwargs)
    except (URLError, TimeoutError, ConnectionError) as e:  # no cualquier OSError: un disco lleno no es culpa del IGN
        raise ServicioIGN(f"El servicio de mapas del IGN no responde ({e}). Vuelve a intentarlo en un momento.") from e


# ---------------------------------------------------------------------------------- capacidades
def modelo_activo() -> str | None:
    """Versión del modelo entrenado que usa el detector, o ``None`` si usa solo reglas."""
    from demeter.gemelo import modelo

    if not modelo.MODELO_PATH.exists():
        return None
    return modelo.MODELO_PATH.stem


def capacidades(bbox_utm: tuple[float, float, float, float]) -> dict:
    """Qué herramientas tienen sentido en esa zona (para encender o apagar botones en el editor)."""
    from demeter.gemelo import mdt_fino

    x0, y0, x1, y1 = bbox_utm
    return {
        "mdt02": bool(mdt_fino.hojas()) and mdt_fino.disponible(x0, y0, x1, y1),
        "modelo": modelo_activo(),
        "lado_max_m": LADO_MAX_M,
    }


# ---------------------------------------------------------------------------------- detección
def detectar(boundary: dict, fuente: str = "orto") -> dict:
    """Muros de bancal dentro del contorno.

    Devuelve ``{"muros": [{"coordinates": [[lon, lat], ...], "conf": 0..1}], "segundos",
    "modelo", "fuente"}``. ``fuente="relieve"`` detecta solo con el MDT02 (:class:`SinRelieve` si
    no hay hojas para la zona).
    """
    from demeter.gemelo import deteccion

    if fuente not in ("orto", "relieve"):
        raise ValueError("fuente tiene que ser «orto» o «relieve»")
    bbox, poly = zona(boundary)
    t = time.time()
    with _Turno():
        try:
            muros = _ign(deteccion.detectar, *bbox, poly=poly, params={"fuente": fuente} if fuente == "relieve" else None)
        except ValueError as e:
            if "MDT02" in str(e):
                raise SinRelieve(str(e)) from e
            raise
    return {
        "muros": [
            {"coordinates": a_lonlat(m["pts"]), "conf": round(float(m.get("conf", 1.0)), 3)}
            for m in muros
            if len(m.get("pts", [])) >= 2
        ],
        "segundos": round(time.time() - t, 1),
        "modelo": None if fuente == "relieve" else modelo_activo(),
        "fuente": fuente,
    }


def ajustar(boundary: dict, muros: list[list[list[float]]]) -> dict:
    """Imán: pega cada muro (``[[lon, lat], ...]``) a la arista del escalón real del MDT02.

    Devuelve ``{"muros": [{"coordinates", "movido_m"}], "movido_medio_m", "sin_escalon"}`` en el
    mismo orden. :class:`SinRelieve` si no hay MDT02 para la zona.
    """
    from demeter.gemelo import relieve

    bbox, _ = zona(boundary)
    with _Turno():
        r = relieve.ajustar_muros([{"pts": a_utm(m)} for m in muros], bbox)
    if r is None:
        raise SinRelieve("No hay relieve fino (MDT02) para esta zona")
    return {
        "muros": [{"coordinates": a_lonlat(m["pts"]), "movido_m": round(m["movido_m"], 2)} for m in r["muros"]],
        "movido_medio_m": round(r["movido_medio_m"], 2),
        "sin_escalon": int(r["sin_escalon"]),
    }


# ---------------------------------------------------------------------------------- imágenes y relieve
def ortofoto_jpeg(s: float, w: float, n: float, e: float, ancho: int = 1024, calidad: int = 88) -> bytes:
    """JPEG de la ortofoto PNOA de la caja (en UTM, norte arriba), ``ancho`` píxeles de ancho."""
    import numpy as np
    from PIL import Image

    from demeter.gemelo import deteccion

    ancho = max(64, min(int(ancho), ANCHO_ORTO_MAX))
    x0, y0, x1, y1 = caja_lonlat(s, w, n, e)
    px = max((x1 - x0) / ancho, 0.1)
    img = _ign(deteccion.ortho, x0, y0, x1, y1, px=px)
    buf = io.BytesIO()
    Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)).save(buf, "JPEG", quality=calidad)
    return buf.getvalue()


def relieve_png(s: float, w: float, n: float, e: float) -> bytes:
    """Capa PNG de escalones del MDT02 alineada con la caja. :class:`SinRelieve` si no hay MDT02."""
    from demeter.gemelo import relieve

    caja_lonlat(s, w, n, e)  # mismo límite de tamaño
    png = relieve.capa_escalones(s, w, n, e)
    if png is None:
        raise SinRelieve("No hay relieve fino (MDT02) para esta zona")
    return png


def rejilla_mdt(s: float, w: float, n: float, e: float) -> dict:
    """Alturas del terreno (MDT de 5 m del IGN, o MDT02 si lo hay) para levantar la malla 3D.

    ``datos`` es la rejilla en float32 little-endian codificada en base64, fila a fila de norte a
    sur; ``x0, y1`` es la esquina superior izquierda en UTM y ``celda_m`` el tamaño de celda.
    """
    import numpy as np

    from demeter.gemelo import deteccion, mdt_fino

    x0, y0, x1, y1 = caja_lonlat(s, w, n, e, margen_m=MARGEN_M)
    fino = mdt_fino.cargar(x0, y0, x1, y1, margen=0) if mdt_fino.hojas() else None
    z, xll, yll, cs = fino if fino is not None else _ign(deteccion.mdt, x0, y0, x1, y1)
    z = np.ascontiguousarray(np.asarray(z, "<f4"))
    return {
        "ancho": int(z.shape[1]),
        "alto": int(z.shape[0]),
        "celda_m": float(cs),
        "x0": float(xll),
        "y1": float(yll + z.shape[0] * cs),
        "epsg": 25830,
        "fuente": "MDT02" if fino is not None else "MDT05",
        "min": float(np.nanmin(z)) if z.size else 0.0,
        "max": float(np.nanmax(z)) if z.size else 0.0,
        "datos": base64.b64encode(z.tobytes()).decode("ascii"),
    }


def longitud_m(puntos_lonlat) -> float:
    """Longitud de una polilínea ``[[lon, lat], ...]`` en metros (útil para resúmenes y pruebas)."""
    p = a_utm(puntos_lonlat)
    return sum(math.dist(a, b) for a, b in zip(p, p[1:]))
