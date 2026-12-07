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
    # versionado: «v3» (la carpeta); el modelo suelto de antes se llama por su fichero
    padre = modelo.MODELO_PATH.parent.name
    return padre if padre.startswith("v") and padre[1:].isdigit() else modelo.MODELO_PATH.stem


def capacidades(bbox_utm: tuple[float, float, float, float]) -> dict:
    """Qué herramientas tienen sentido en esa zona (para encender o apagar botones en el editor)."""
    from demeter.gemelo import mdt_fino

    x0, y0, x1, y1 = bbox_utm
    return {
        "mdt02": bool(mdt_fino.hojas()) and mdt_fino.disponible(x0, y0, x1, y1),
        "modelo": modelo_activo(),
        "lado_max_m": LADO_MAX_M,
        "pendiente_pct": pendiente_media(bbox_utm),
    }


def pendiente_media(bbox_utm: tuple[float, float, float, float]) -> float | None:
    """Pendiente media (%) del terreno en la caja, con el MDT de 5 m del IGN (mediana, robusta a taludes).

    En una finca casi plana (< 5 %) lo normal es que no haya bancales: el asistente lo avisa antes de
    detectar. ``None`` si el IGN no responde (no es motivo para fallar)."""
    import numpy as np

    from demeter.gemelo import deteccion

    x0, y0, x1, y1 = bbox_utm
    try:
        z, xll, yll, cs = _ign(deteccion.mdt, x0, y0, x1, y1)
    except (ServicioIGN, ValueError, OSError):
        return None
    z = np.asarray(z, np.float64)
    top = yll + z.shape[0] * cs
    c0, c1 = max(0, int((x0 - xll) // cs)), min(z.shape[1], int(np.ceil((x1 - xll) / cs)) + 1)
    r0, r1 = max(0, int((top - y1) // cs)), min(z.shape[0], int(np.ceil((top - y0) / cs)) + 1)
    zona_z = z[r0:r1, c0:c1]
    if min(zona_z.shape) < 2:
        return None
    gy, gx = np.gradient(zona_z, cs)
    return round(float(np.median(np.hypot(gx, gy))) * 100, 1)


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


# ---------------------------------------------------------------------------------- gemelo (fase 4)
def _relieve_para(rej) -> tuple:
    """MDT02 si cubre la zona; si no, el MDT de 5 m del IGN."""
    from demeter.gemelo import deteccion, mdt_fino

    fino = mdt_fino.cargar(rej.x0, rej.y0, rej.x1, rej.y1, margen=5) if mdt_fino.hojas() else None
    return fino if fino is not None else _ign(deteccion.mdt, rej.x0, rej.y0, rej.x1, rej.y1)


def punto_dentro(anillo_lonlat) -> list[float]:
    """Un punto ``[lon, lat]`` que cae seguro dentro del polígono (el más alejado de su borde)."""
    from demeter.gemelo import regiones

    poly = a_utm(anillo_lonlat)
    rej = regiones.rejilla_para(poly, margen_m=1.0, res=0.5)
    x, y = regiones.punto_interior(rej, regiones.mascara(rej, poly))
    return a_lonlat([[x, y]])[0]


def construir_gemelo(boundary: dict, muros: list[list[list[float]]], alturas: list[dict] | None = None):
    """El gemelo (:class:`demeter.gemelo.regiones.Gemelo`) de un contorno y sus muros ``[[lon, lat], ...]``.

    ``alturas``: ``[{"punto": [lon, lat], "cota_m": 2.5}]`` fijadas a mano."""
    from demeter.gemelo import regiones

    zona(boundary)  # mismo límite de tamaño que el detector
    poly = a_utm(anillo(boundary))
    rej = regiones.rejilla_para(poly)
    dem = _relieve_para(rej)
    muros_utm = [a_utm(m) for m in muros if len(m) >= 2]
    fijas = []
    for a in alturas or []:
        (x, y), = a_utm([a["punto"]])
        fijas.append((x, y, float(a["cota_m"])))
    with _Turno():
        return regiones.construir(poly, muros_utm, dem, fijas, res=rej.res)


def resumen_gemelo(gem, muros: list[dict]) -> dict:
    """El gemelo en ``[lon, lat]``: muros con su altura y bancales con su contorno y su cota."""
    return {
        "muros": [
            {"coordinates": m["coordinates"], "origen": m.get("origen", "manual"), "altura_m": h}
            for m, h in zip(muros, gem.alturas_muros)
        ],
        "bancales": [
            {
                "indice": b.indice,
                "contorno": {"type": "Polygon", "coordinates": [a_lonlat(b.anillo_utm)]},
                "area_m2": b.area_m2,
                "cota_m": b.cota_m,
                "manual": b.manual,
                "punto": a_lonlat([b.punto_utm])[0],
            }
            for b in gem.bancales
            if len(b.anillo_utm) >= 4
        ],
        "desnivel_m": gem.desnivel_m,
    }


def escena(gem) -> dict:
    """Lo que necesita el visor 3D: la superficie ya escalonada y qué bancal es cada celda.

    ``z`` (float32) y ``etiquetas`` (int16, −1 = muro o fuera) van en base64 little-endian, fila a
    fila de norte a sur; el nodo (fila r, columna c) está en ``(x0 + c·res, y1 − r·res)`` UTM.
    ``dentro`` (uint8) marca las celdas de la finca. La ortofoto de la misma caja sale de
    ``ortofoto_escena_jpeg``."""
    import numpy as np

    rej = gem.rejilla
    b64 = lambda a, t: base64.b64encode(np.ascontiguousarray(a, t).tobytes()).decode("ascii")  # noqa: E731
    return {
        "x0": rej.x0, "y1": rej.y1, "res": rej.res, "nx": rej.nx, "ny": rej.ny, "epsg": 25830,
        "z": b64(gem.z, "<f4"),
        "etiquetas": b64(gem.etiquetas, "<i2"),
        "dentro": b64(gem.mascara, "u1"),
        "zmin": float(gem.z.min()), "zmax": float(gem.z.max()),
        "desnivel_m": gem.desnivel_m,
        "bancales": [
            {"indice": b.indice, "cota_m": b.cota_m, "area_m2": b.area_m2, "manual": b.manual,
             "punto": a_lonlat([b.punto_utm])[0]}
            for b in gem.bancales
        ],
    }


def rejilla_de(boundary: dict):
    """La rejilla de la escena de un contorno (la misma que usa ``construir_gemelo``)."""
    from demeter.gemelo import regiones

    zona(boundary)
    return regiones.rejilla_para(a_utm(anillo(boundary)))


def ortofoto_escena_jpeg(rej, ancho: int = 2048, calidad: int = 86) -> bytes:
    """Ortofoto de exactamente la caja de la escena (de nodo a nodo): la textura del 3D."""
    import numpy as np
    from PIL import Image

    from demeter.gemelo import deteccion

    ancho = max(64, min(int(ancho), ANCHO_ORTO_MAX))
    w_m = rej.x1 - rej.x0
    px = max(w_m / ancho, 0.1)
    img = _ign(deteccion.ortho, rej.x0, rej.y0, rej.x1, rej.y1, px=px)
    buf = io.BytesIO()
    Image.fromarray((np.clip(img, 0, 1) * 255 + 0.5).astype(np.uint8)).save(buf, "JPEG", quality=calidad)
    return buf.getvalue()


# ---------------------------------------------------------------------------------- árboles (fase 7b)
def detectar_arboles(boundary: dict, separacion_m: float | None = None, progreso=None) -> dict:
    """Árboles dentro del contorno, buscando las copas en la ortofoto PNOA.

    ``{"arboles": [{"coordinates": [lon, lat], "conf": 0..1}], "segundos"}``, de más a menos seguros."""
    from PIL import Image, ImageDraw

    import numpy as np

    from demeter.gemelo import arboles, deteccion

    avisa = progreso or (lambda _paso, _p: None)
    bbox, poly = zona(boundary)
    x0, y0, x1, y1 = bbox
    t = time.time()
    with _Turno():
        avisa("Descargando la ortofoto", 0.1)
        img = _ign(deteccion.ortho, x0, y0, x1, y1, px=arboles.PX)
        avisa("Buscando las copas", 0.6)
        alto, ancho = img.shape[:2]
        im = Image.new("1", (ancho, alto), 0)
        ImageDraw.Draw(im).polygon([((x - x0) / arboles.PX, (y1 - y) / arboles.PX) for x, y in poly], fill=1)
        sep = min(10.0, max(1.5, float(separacion_m))) if separacion_m else arboles.SEPARACION_MIN_M
        # un par de píxeles hacia dentro: una copa partida por la linde no debe dar un árbol fuera
        from scipy import ndimage as ndi

        dentro = ndi.binary_erosion(np.asarray(im, dtype=bool), iterations=2)
        copas = arboles.detectar(img, dentro, arboles.PX, sep)
    utm = [[x0 + (c + 0.5) * arboles.PX, y1 - (f + 0.5) * arboles.PX] for f, c, _ in copas]
    lonlat = a_lonlat(utm) if utm else []
    return {
        "arboles": [{"coordinates": p, "conf": conf} for p, (_, _, conf) in zip(lonlat, copas)],
        "segundos": round(time.time() - t, 1),
    }


# ---------------------------------------------------------------------------------- dónde poner sensores
def recomendar_sensores(boundary: dict, zonas: list[dict], arboles=(), sensores=(), depositos=(),
                        cultivo: str = "") -> dict:
    """Propuestas de sensores con coordenadas (fase 9c). Ver ``demeter/gemelo/sensores_sitio.py``.

    ``zonas``: ``{nombre, tipo, boundary, cultivo?}``; ``arboles``: ``[lon, lat]``; ``sensores``:
    ``{tipo, codigo, lon, lat}``; ``depositos``: ``{nombre, lon, lat}`` (los que no tienen sensor). Sin zonas
    se usa la parcela entera. Si el IGN no responde se calcula sin relieve (y se dice)."""
    import numpy as np

    from demeter.gemelo import deteccion, mdt_fino, sensores_sitio as ss

    t = time.time()
    bbox, poly = zona(boundary)
    avisos = []
    lista = []
    for i, z in enumerate(zonas):
        anillo_utm = np.asarray(a_utm(anillo(z["boundary"])), float)
        lista.append(ss.Zona(str(z.get("nombre") or f"Zona {i + 1}"), z["tipo"], anillo_utm, str(z.get("cultivo") or "")))
    if not lista:
        tipo = ss.tipo_por_cultivo(cultivo)
        lista = [ss.Zona("Toda la parcela", tipo, np.asarray(poly, float), cultivo or "")]
        avisos.append("No hay zonas dibujadas: se ha usado la parcela entera. Dibuja las zonas para afinar.")
    relieve = None
    x0, y0, x1, y1 = bbox
    try:
        fino = mdt_fino.cargar(x0, y0, x1, y1) if mdt_fino.hojas() else None
        z_, xll, yll, cs = fino if fino is not None else _ign(deteccion.mdt, x0, y0, x1, y1)
        z_ = np.asarray(z_, np.float64)
        relieve = ss.Relieve(z_, float(xll), float(yll + z_.shape[0] * cs), float(cs), "MDT02" if fino is not None else "MDT05")
    except (ServicioIGN, ValueError, OSError):
        avisos.append("El IGN no ha respondido: se ha calculado sin el relieve (solo con la forma de las zonas).")

    def utm(pts):
        return a_utm(pts) if pts else []

    arb = utm([list(a[:2]) for a in arboles])
    sen_xy = utm([[s_["lon"], s_["lat"]] for s_ in sensores])
    sens = [(s_["tipo"], s_.get("codigo") or "", x, y) for s_, (x, y) in zip(sensores, sen_xy)]
    dep_xy = utm([[d["lon"], d["lat"]] for d in depositos])
    deps = [(d.get("nombre") or "Depósito", x, y) for d, (x, y) in zip(depositos, dep_xy)]
    props = ss.recomendar(lista, relieve, arb, sens, deps, cultivo)
    lonlat = a_lonlat([[p.x, p.y] for p in props]) if props else []
    return {
        "recomendaciones": [
            {"tipo": p.tipo, "coordinates": ll, "zona": p.zona, "prioridad": p.prioridad, "motivo": p.motivo,
             "colocacion": p.colocacion, "cota_m": None if p.cota_m is None else round(p.cota_m, 1),
             "representa_m2": p.representa_m2, "ya_hay": p.ya_hay}
            for p, ll in zip(props, lonlat)
        ],
        "relieve": relieve.fuente if relieve is not None else None,
        "avisos": avisos,
        "segundos": round(time.time() - t, 1),
    }
