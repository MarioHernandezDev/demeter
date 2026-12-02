"""Geometría básica sin dependencias: superficie de un polígono en m² y utilidades de ejemplo.

La superficie se calcula proyectando latitud/longitud a metros alrededor del centro del
polígono (proyección equirrectangular) y aplicando la fórmula del área de Gauss. Para una
parcela (cientos de metros) el error es muy inferior al 0,1 %, de sobra para el editor 3D.
Si algún día hiciera falta precisión topográfica, se cambia esta función por una con
``pyproj`` sin tocar el resto de la API.
"""

import math

from demeter.api.schemas import Polygon

EARTH_RADIUS_M = 6_371_008.8


def polygon_area_m2(polygon: Polygon) -> float:
    """Superficie en m² del anillo exterior de un polígono GeoJSON (``[lon, lat]``)."""
    ring = polygon.coordinates[0]
    if len(ring) < 4:
        raise ValueError("un polígono necesita al menos 3 vértices distintos y el cierre")
    lat0 = math.radians(sum(p[1] for p in ring) / len(ring))
    xs = [EARTH_RADIUS_M * math.radians(p[0]) * math.cos(lat0) for p in ring]
    ys = [EARTH_RADIUS_M * math.radians(p[1]) for p in ring]
    twice_area = sum(xs[i] * ys[i + 1] - xs[i + 1] * ys[i] for i in range(len(ring) - 1))
    return round(abs(twice_area) / 2, 1)


def polygon_centroid(polygon: Polygon) -> tuple[float, float]:
    """Centro ``(latitud, longitud)`` del anillo exterior de un polígono GeoJSON.

    Es el centro de masas de la superficie (no la media de los vértices, que se desvía en cuanto
    el terreno tiene más vértices de un lado que de otro). Se calcula en metros alrededor de la
    media de los vértices, como ``polygon_area_m2``, y se devuelve en grados. Un polígono sin
    superficie (todos los puntos en línea) devuelve la media de los vértices.
    """
    ring = polygon.coordinates[0]
    if len(ring) < 4:
        raise ValueError("un polígono necesita al menos 3 vértices distintos y el cierre")
    lat0 = sum(p[1] for p in ring) / len(ring)
    lon0 = sum(p[0] for p in ring) / len(ring)
    k = math.cos(math.radians(lat0))
    xs = [EARTH_RADIUS_M * math.radians(p[0] - lon0) * k for p in ring]
    ys = [EARTH_RADIUS_M * math.radians(p[1] - lat0) for p in ring]
    twice_area = cx = cy = 0.0
    for i in range(len(ring) - 1):
        cross = xs[i] * ys[i + 1] - xs[i + 1] * ys[i]
        twice_area += cross
        cx += (xs[i] + xs[i + 1]) * cross
        cy += (ys[i] + ys[i + 1]) * cross
    # «Sin superficie» se mide con la escala del polígono: puntos en línea dejan un resto de
    # redondeo de float que depende de lo grande que sea, no un cero exacto.
    extent = max(max(map(abs, xs)), max(map(abs, ys)), 1.0)
    if abs(twice_area) < 1e-9 * extent * extent:
        return round(lat0, 7), round(lon0, 7)
    cx, cy = cx / (3 * twice_area), cy / (3 * twice_area)
    lat = lat0 + math.degrees(cy / EARTH_RADIUS_M)
    lon = lon0 + math.degrees(cx / (EARTH_RADIUS_M * k))
    return round(lat, 7), round(lon, 7)


def offset(lat: float, lon: float, dx_m: float, dy_m: float) -> list[float]:
    """Punto ``[lon, lat]`` situado ``dx_m`` metros al este y ``dy_m`` al norte de (lat, lon)."""
    dlat = math.degrees(dy_m / EARTH_RADIUS_M)
    dlon = math.degrees(dx_m / (EARTH_RADIUS_M * math.cos(math.radians(lat))))
    return [round(lon + dlon, 7), round(lat + dlat, 7)]


def rectangle(
    lat: float, lon: float, width_m: float, height_m: float, dx_m: float = 0.0, dy_m: float = 0.0
) -> Polygon:
    """Rectángulo de ``width_m`` (este-oeste) × ``height_m`` (norte-sur) centrado en (lat, lon) + desplazamiento."""
    cx, cy = dx_m, dy_m
    hw, hh = width_m / 2, height_m / 2
    corners = [(cx - hw, cy - hh), (cx + hw, cy - hh), (cx + hw, cy + hh), (cx - hw, cy + hh)]
    ring = [offset(lat, lon, x, y) for x, y in corners]
    ring.append(ring[0])
    return Polygon(coordinates=[ring])


def forma_medidas(
    lat: float, lon: float, ancho_m: float, largo_m: float, giro_grados: float = 0.0,
    hueco_ancho_m: float = 0.0, hueco_largo_m: float = 0.0,
) -> Polygon:
    """Contorno escrito a mano (editor de fincas, fase 2) centrado en (lat, lon).

    Rectángulo de ``ancho_m`` (este-oeste) × ``largo_m`` (norte-sur) girado ``giro_grados`` en el sentido
    de las agujas del reloj. Con hueco es una L: se quita la esquina noreste de ``hueco_ancho_m`` ×
    ``hueco_largo_m`` (tiene que ser más pequeño que el rectángulo en los dos lados).
    """
    if ancho_m <= 0 or largo_m <= 0:
        raise ValueError("el ancho y el largo tienen que ser mayores que 0")
    hw, hh = ancho_m / 2, largo_m / 2
    if hueco_ancho_m > 0 and hueco_largo_m > 0:
        if hueco_ancho_m >= ancho_m or hueco_largo_m >= largo_m:
            raise ValueError("el hueco de la L tiene que ser más pequeño que la finca")
        ha, hl = hueco_ancho_m, hueco_largo_m
        esquinas = [(-hw, -hh), (hw, -hh), (hw, hh - hl), (hw - ha, hh - hl), (hw - ha, hh), (-hw, hh)]
    else:
        esquinas = [(-hw, -hh), (hw, -hh), (hw, hh), (-hw, hh)]
    g = math.radians(giro_grados)
    c, s_ = math.cos(g), math.sin(g)
    ring = [offset(lat, lon, x * c + y * s_, -x * s_ + y * c) for x, y in esquinas]
    ring.append(ring[0])
    return Polygon(coordinates=[ring])
