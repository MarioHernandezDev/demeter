"""Qué umbral de alerta vale para un sensor (issue #176).

Hasta ahora el motor de alertas miraba solo ``threshold_low`` y ``threshold_high`` del propio sensor. Con el
cultivo plantado (#173 y #175) hay una segunda fuente: los rangos óptimos del cultivo. Este módulo decide
cuál manda, sin tocar la base de datos: recibe lo que hace falta y devuelve el umbral, así se prueba sin nada
más y la API y el motor de alertas lo usan cuando lo tengan a mano.

Reglas, por orden:

1. Si alguien cambió el umbral del sensor (``custom_thresholds``), manda el del sensor.
2. Si no, el rango del cultivo plantado donde está el sensor, si lo hay para su tipo.
3. Si no hay cultivo o no hay rango para ese tipo, el del sensor, como hasta ahora.

Hace falta ``custom_thresholds`` porque al dar de alta un sensor, y el seed, ya se rellenan los umbrales de
partida de su tipo (``sensores_catalogo``): sin ella, todos parecerían puestos a mano y el cultivo nunca se
aplicaría. ``es_umbral_propio`` dice si un par de valores se aparta del de partida de su tipo; es lo que
usa el servidor para marcarla al guardar.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Protocol

from demeter.api import schemas as s
from demeter.services import sensores_catalogo as catalogo
from demeter.services.irrigation import point_in_polygon

ORIGEN_SENSOR = "sensor"
ORIGEN_CULTIVO = "cultivo"


@dataclass(frozen=True)
class Umbral:
    """Margen con el que se compara una lectura. Un lado en ``None`` es un lado sin umbral."""

    low: Optional[float]
    high: Optional[float]
    origen: str  # ORIGEN_SENSOR o ORIGEN_CULTIVO: de dónde sale, para enseñarlo en el panel


class _ConContorno(Protocol):
    """Lo que se le pide a una zona: contorno y cultivo (vale ``schemas.Zone``)."""

    boundary: s.Polygon
    crop: Optional[str]
    area_m2: Optional[float]


# ------------------------------------------------------------------ el umbral de partida de un tipo


def umbral_de_partida(tipo: str) -> tuple[Optional[float], Optional[float]]:
    """Los umbrales con los que nace un sensor de ese tipo (``(None, None)`` si el tipo no se conoce)."""
    datos = catalogo.CATALOGO.get(tipo)
    if datos is None:
        return None, None
    return datos["umbral_bajo"], datos["umbral_alto"]


def es_umbral_propio(tipo: str, low: Optional[float], high: Optional[float]) -> bool:
    """¿Se aparta este par de valores del umbral de partida de su tipo? (lo que marca ``custom_thresholds``).

    Quien guarda el valor de partida tal cual (por ejemplo, con «Usar recomendado» en Ajustes) no ha puesto
    un umbral propio: el sensor sigue el del cultivo.
    """
    return (low, high) != umbral_de_partida(tipo)


# ------------------------------------------------------------------ dónde está plantado el sensor


def zona_del_sensor(
    latitude: Optional[float], longitude: Optional[float], zonas: Iterable[_ConContorno]
) -> Optional[_ConContorno]:
    """La zona con cultivo en la que cae el sensor. Si cae en varias, la más pequeña (la más concreta).

    Los sensores no tienen zona, solo coordenadas, y algunos ni eso: sin coordenadas no hay zona.
    """
    if latitude is None or longitude is None:
        return None
    dentro = [z for z in zonas if z.crop and point_in_polygon(longitude, latitude, z.boundary)]
    if not dentro:
        return None
    return min(dentro, key=lambda z: z.area_m2 if z.area_m2 is not None else float("inf"))


def cultivo_del_sensor(
    latitude: Optional[float],
    longitude: Optional[float],
    zonas: Iterable[_ConContorno],
    cultivo_finca: Optional[str],
) -> Optional[str]:
    """El cultivo que corresponde a un sensor: el de su zona, y si no tiene zona, el de la finca."""
    zona = zona_del_sensor(latitude, longitude, zonas)
    if zona is not None:
        return zona.crop
    return cultivo_finca or None


# ------------------------------------------------------------------ el umbral que vale


def umbral_efectivo(
    *,
    custom_thresholds: bool,
    sensor_low: Optional[float],
    sensor_high: Optional[float],
    rango_cultivo: Optional[tuple[Optional[float], Optional[float]]] = None,
) -> Umbral:
    """El umbral que se aplica a un sensor, con las reglas de arriba.

    ``rango_cultivo`` es ``(mínimo, máximo)`` del cultivo plantado para el tipo del sensor, o ``None`` si no
    hay cultivo o el catálogo no tiene rango para ese tipo. Un rango sin ningún lado cuenta como ausente.
    """
    if custom_thresholds or rango_cultivo is None or rango_cultivo == (None, None):
        return Umbral(sensor_low, sensor_high, ORIGEN_SENSOR)
    return Umbral(rango_cultivo[0], rango_cultivo[1], ORIGEN_CULTIVO)
