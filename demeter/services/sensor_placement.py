"""Colocación óptima de sensores según los m² y el alcance de cada tipo (idea #57).

Dada una parcela con sus zonas de cultivo y los sensores que ya tiene, propone **dónde poner
sensores nuevos** para cubrir el cultivo con el menor número posible, y dice qué porcentaje de
la superficie queda cubierta antes y después.

Cómo funciona (explicable al agricultor):

1. Cada tipo de sensor «ve» un círculo alrededor de donde está (``RANGE_M``): un sensor de
   humedad del suelo solo dice algo de la tierra que tiene cerca; uno de temperatura vale para
   bastante más superficie.
2. Las zonas de cultivo se cubren con una rejilla de puntos (uno cada tercio del alcance). La
   cobertura es el porcentaje de esos puntos que quedan dentro del círculo de algún sensor.
3. Los sensores que ya hay cuentan: sus puntos ya están cubiertos.
4. Se elige, una y otra vez, el sitio que cubre más puntos todavía sin cubrir (algoritmo voraz
   de *cobertura de conjuntos*: no garantiza el mínimo absoluto, pero en la práctica se queda
   muy cerca y es rápido), hasta llegar al objetivo (95 % por defecto).
5. La humedad del suelo se reparte **por zona**: el consejo de riego mira el sensor que cae
   dentro de cada zona, así que cada zona de cultivo tiene al menos uno propio.

Todo son funciones puras: reciben zonas y sensores y no tocan la base de datos.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Optional

from demeter.api import schemas as s

EARTH_RADIUS_M = 6_371_008.8

# Alcance orientativo (radio en metros) de lo que representa cada tipo de sensor.
RANGE_M: dict[str, float] = {
    "humedad_suelo": 15.0,  # la tierra cambia de un bancal a otro
    "temperatura": 60.0,
    "humedad_ambiente": 60.0,
    "luminosidad": 80.0,
}
PER_ZONE_TYPES = {"humedad_suelo"}  # cada zona de cultivo necesita el suyo
DEFAULT_TARGET_PCT = 95.0
MAX_NEW = 50  # tope de sensores propuestos de una vez
GRID_FRACTION = 1 / 3  # separación de la rejilla respecto al alcance
MAX_GRID_POINTS = 6000  # si la parcela es enorme, la rejilla se ensancha para no pasar de aquí


@dataclass(frozen=True)
class Proposal:
    lon: float
    lat: float
    zone_id: Optional[int]
    covers_pct: float  # porcentaje de la superficie de cultivo que añade este sensor


@dataclass
class Placement:
    sensor_type: str
    radius_m: float
    target_pct: float
    existing: int
    coverage_before_pct: float
    coverage_after_pct: float
    proposals: list[Proposal] = field(default_factory=list)


# ------------------------------------------------------------------ geometría local (metros)


class _Proj:
    """Proyección equirrectangular alrededor de un punto: lon/lat ↔ metros (x este, y norte)."""

    def __init__(self, lon0: float, lat0: float):
        self.lon0, self.lat0 = lon0, lat0
        self.k = math.cos(math.radians(lat0))

    def to_xy(self, lon: float, lat: float) -> tuple[float, float]:
        return (EARTH_RADIUS_M * math.radians(lon - self.lon0) * self.k,
                EARTH_RADIUS_M * math.radians(lat - self.lat0))

    def to_lonlat(self, x: float, y: float) -> tuple[float, float]:
        return (self.lon0 + math.degrees(x / (EARTH_RADIUS_M * self.k)),
                self.lat0 + math.degrees(y / EARTH_RADIUS_M))


def _inside(x: float, y: float, ring: list[tuple[float, float]]) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _grid(rings: dict[int, list[tuple[float, float]]], step: float) -> list[tuple[float, float, int]]:
    """Puntos de la rejilla dentro de cada zona: ``(x, y, zone_id)``."""
    points = []
    for zid, ring in rings.items():
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        x = min(xs) + step / 2
        while x < max(xs):
            y = min(ys) + step / 2
            while y < max(ys):
                if _inside(x, y, ring):
                    points.append((x, y, zid))
                y += step
            x += step
    return points


def _covered(points, centers, r2) -> list[bool]:
    return [any((px - cx) ** 2 + (py - cy) ** 2 <= r2 for cx, cy in centers) for px, py, _ in points]


def _neighbours(points, radius: float) -> list[list[int]]:
    """Para cada punto, los índices de los puntos a menos de ``radius`` (rejilla espacial: así no se
    compara cada punto con todos y el coste crece con el número de puntos, no con su cuadrado)."""
    cell = radius
    buckets: dict[tuple[int, int], list[int]] = {}
    for i, (x, y, _) in enumerate(points):
        buckets.setdefault((int(x // cell), int(y // cell)), []).append(i)
    r2 = radius * radius
    out = []
    for x, y, _ in points:
        gx, gy = int(x // cell), int(y // cell)
        near = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for j in buckets.get((gx + dx, gy + dy), ()):
                    px, py, _ = points[j]
                    if (px - x) ** 2 + (py - y) ** 2 <= r2:
                        near.append(j)
        out.append(near)
    return out


# ------------------------------------------------------------------ algoritmo


def _greedy(neigh, candidates, covered, target_n, max_new):
    """Elige puntos candidatos (índices) hasta cubrir ``target_n`` puntos.

    Devuelve ``([(índice, puntos añadidos)], cubiertos)``."""
    chosen = []
    covered = list(covered)
    n_cov = sum(covered)
    while n_cov < target_n and len(chosen) < max_new:
        best, best_gain = None, 0
        for c in candidates:
            gain = sum(1 for j in neigh[c] if not covered[j])
            if gain > best_gain:
                best, best_gain = c, gain
        if best is None:
            break
        for j in neigh[best]:
            covered[j] = True
        n_cov += best_gain
        chosen.append((best, best_gain))
    return chosen, covered


def plan(
    zones: Iterable[s.Zone],
    sensors: Iterable[s.Sensor],
    sensor_type: str = "humedad_suelo",
    *,
    radius_m: Optional[float] = None,
    target_pct: float = DEFAULT_TARGET_PCT,
    max_new: int = MAX_NEW,
) -> Placement:
    """Dónde poner sensores de ``sensor_type`` para cubrir las zonas de cultivo.

    Solo cuentan las zonas de tipo ``crop`` con contorno y los sensores activos del mismo tipo
    con posición. Sin zonas de cultivo, no se propone nada (cobertura 0 %).
    """
    radius = float(radius_m if radius_m is not None else RANGE_M.get(sensor_type, 30.0))
    if radius <= 0:
        raise ValueError("el alcance debe ser mayor que 0")
    target = min(100.0, max(0.0, target_pct))
    crop = [z for z in zones if z.type == "crop" and z.boundary and len(z.boundary.coordinates[0]) >= 4]
    existing = [x for x in sensors if x.type == sensor_type and x.is_active
                and x.latitude is not None and x.longitude is not None]
    if not crop:
        return Placement(sensor_type, radius, target, len(existing), 0.0, 0.0)

    all_pts = [p for z in crop for p in z.boundary.coordinates[0]]
    proj = _Proj(sum(p[0] for p in all_pts) / len(all_pts), sum(p[1] for p in all_pts) / len(all_pts))
    rings = {z.id: [proj.to_xy(p[0], p[1]) for p in z.boundary.coordinates[0]] for z in crop}
    area = sum(z.area_m2 or 0 for z in crop) or 1.0
    step = max(radius * GRID_FRACTION, math.sqrt(area / MAX_GRID_POINTS))
    points = _grid(rings, step)
    if not points:  # zonas diminutas: un punto en el centro de cada una
        points = [(sum(p[0] for p in r) / len(r), sum(p[1] for p in r) / len(r), zid) for zid, r in rings.items()]
    r2 = radius * radius
    centers = [proj.to_xy(x.longitude, x.latitude) for x in existing]
    covered = _covered(points, centers, r2)
    before = 100.0 * sum(covered) / len(points)

    neigh = _neighbours(points, radius)
    chosen: list[tuple[int, int]] = []
    if sensor_type in PER_ZONE_TYPES:
        # Una zona que no tiene ningún sensor dentro recibe uno propio, en su mejor sitio.
        for zid, ring in rings.items():
            placed = centers + [points[i][:2] for i, _ in chosen]
            if any(_inside(cx, cy, ring) for cx, cy in placed):
                continue
            idx = [i for i, p in enumerate(points) if p[2] == zid]
            got, covered = _greedy(neigh, idx, covered, len(points) + 1, 1)
            chosen += got
    target_n = math.ceil(target / 100.0 * len(points))
    got, covered = _greedy(neigh, range(len(points)), covered, target_n, max(0, max_new - len(chosen)))
    chosen += got

    proposals = []
    for i, gain in chosen:
        cx, cy, zid = points[i]
        lon, lat = proj.to_lonlat(cx, cy)
        proposals.append(Proposal(round(lon, 7), round(lat, 7), zid, round(100.0 * gain / len(points), 1)))
    after = 100.0 * sum(covered) / len(points)
    return Placement(sensor_type, radius, target, len(existing), round(before, 1), round(after, 1), proposals)
