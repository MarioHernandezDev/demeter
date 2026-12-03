"""Repositorio del catálogo de cultivos (issue #173): cultivos, rangos óptimos y plantaciones.

Va aparte de ``repositorio.py`` para no crecer más un fichero que tocan varias personas, pero sigue sus
mismas reglas (ver la cabecera de ``repositorio.py``):

- Cada función abre y cierra su propia sesión.
- Lo devuelto sigue valiendo con la sesión cerrada. Aquí no son esquemas de la API (esos los define quien
  hace la API, ``demeter/api/schemas.py``), sino ``dataclass`` congeladas propias: datos sin conexión.
- Consultar algo que no existe devuelve ``None`` o una lista vacía, no un error.
- Errores de escritura: ``NotFoundError`` (apunta a algo que no existe), ``AlreadyExistsError`` (repetido)
  y ``ValueError`` (dato no válido). Son las mismas clases de ``repositorio.py``.

Quién usa qué:

- Motor de alertas (Alex, #176): ``crop_range(nombre_cultivo, tipo)``. Recibe el cultivo como TEXTO, que
  es lo que devuelve ``umbrales.cultivo_del_sensor`` (el ``crop`` de la zona o de la finca), y devuelve
  justo el ``rango_cultivo`` que espera ``umbrales.umbral_efectivo``.
- Buscador y ficha de cultivo (Nieto, #175): ``list_crops``, ``get_crop``, ``crop_ranges``.
- Migración de datos con los 30-50 cultivos (siguiente PR) y pruebas: ``create_crop``, ``set_crop_range``
  y las de plantaciones.
"""

from __future__ import annotations

import math
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime

from sqlmodel import Session, select

from demeter.db import conexion
from demeter.db.repositorio import AlreadyExistsError, NotFoundError
from demeter.models import Crop, CropRange, Parcel, Planting, Zone

# Límites razonables del coeficiente de cultivo (Kc). Los cultivos reales van de ~0,3 (recién
# plantado) a ~1,2 (pleno desarrollo); 2 deja margen sin admitir disparates como 15 por un error de coma.
KC_MAXIMO = 2.0

# La tilde de la «ñ» cuando se descompone (NFD): «ñ» = «n» + U+0303. Escrita como escape porque el carácter
# suelto es invisible en el editor.
TILDE_DE_LA_ENYE = "\u0303"


# ---------------------------------------------------------------------------------------
# Lo que devuelven las funciones
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Cultivo:
    """Un cultivo del catálogo, con los datos de su ficha."""

    id: int
    name: str
    key: str
    scientific_name: str | None
    kc: float | None
    description: str | None


@dataclass(frozen=True)
class Plantacion:
    """Una plantación. ``crop_name`` va incluido para no tener que buscar el cultivo aparte."""

    id: int
    crop_id: int
    crop_name: str
    parcel_id: int
    zone_id: int | None
    planted_at: date
    ended_at: date | None

    @property
    def activa(self) -> bool:
        """Sigue plantada (no tiene fecha de fin)."""
        return self.ended_at is None


def _cultivo(row: Crop) -> Cultivo:
    return Cultivo(row.id, row.name, row.key, row.scientific_name, row.kc, row.description)


def _plantacion(row: Planting, crop_name: str) -> Plantacion:
    return Plantacion(row.id, row.crop_id, crop_name, row.parcel_id, row.zone_id, row.planted_at, row.ended_at)


# ---------------------------------------------------------------------------------------
# El nombre normalizado
# ---------------------------------------------------------------------------------------


def crop_key(name: str) -> str:
    """Forma de un nombre de cultivo para compararlo: «  Piña  Tropical » -> «piña tropical».

    - Sin espacios de más y sin distinguir mayúsculas (``casefold`` entiende acentos; el ``lower()`` de
      SQLite solo entiende ASCII, por eso esto se hace en Python, como ``_name_key`` en ``repositorio``).
    - Sin tildes ni diéresis: «Maíz» y «Maiz» son el mismo cultivo, porque el cultivo de zonas y fincas es
      texto libre y se escribe de las dos formas.
    - La «ñ» SÍ se conserva: «piña» y «pina» no son lo mismo. Al descomponer (NFD), «ñ» es «n» + tilde
      (U+0303); esa tilde concreta detrás de una «n» no se quita.
    """
    texto = unicodedata.normalize("NFD", " ".join(name.split()).casefold())
    letras: list[str] = []
    for c in texto:
        if unicodedata.combining(c) and not (c == TILDE_DE_LA_ENYE and letras and letras[-1] == "n"):
            continue  # una tilde o diéresis: fuera
        letras.append(c)
    return unicodedata.normalize("NFC", "".join(letras))


# ---------------------------------------------------------------------------------------
# Validaciones comunes
# ---------------------------------------------------------------------------------------


def _numero(valor: float | None, que: str) -> float | None:
    """``None`` o un número finito (``ValueError`` si es NaN o infinito)."""
    if valor is None:
        return None
    if not math.isfinite(valor):
        raise ValueError(f"{que} no válido: {valor!r}")
    return float(valor)


def _fecha(valor: date, que: str) -> date:
    """Una fecha SIN hora. Se rechaza ``datetime`` (que también es ``date``) para no guardar una hora
    escondida ni dudar de en qué zona horaria cae el día."""
    if isinstance(valor, datetime) or not isinstance(valor, date):
        raise ValueError(f"{que} debe ser una fecha sin hora (date), no {valor!r}")
    return valor


def _texto_opcional(valor: str | None) -> str | None:
    """Texto sin espacios en los extremos; vacío cuenta como sin valor."""
    if valor is None:
        return None
    return valor.strip() or None


# ---------------------------------------------------------------------------------------
# Cultivos
# ---------------------------------------------------------------------------------------


def create_crop(
    name: str,
    scientific_name: str | None = None,
    kc: float | None = None,
    description: str | None = None,
) -> Cultivo:
    """Da de alta un cultivo en el catálogo y lo devuelve.

    - ``name``: entre 1 y 100 caracteres (``ValueError``). Se guarda sin espacios de más.
    - Ya hay un cultivo con el mismo nombre normalizado (``crop_key``): ``AlreadyExistsError``.
    - ``kc``: opcional; si viene, mayor que 0 y como mucho ``KC_MAXIMO`` (``ValueError``).
    """
    name = " ".join(name.split())
    if not 1 <= len(name) <= 100:
        raise ValueError("El nombre del cultivo debe tener entre 1 y 100 caracteres")
    kc = _numero(kc, "Kc")
    if kc is not None and not 0 < kc <= KC_MAXIMO:
        raise ValueError(f"El Kc debe estar entre 0 y {KC_MAXIMO}: {kc!r}")
    key = crop_key(name)

    with conexion.open_session() as session:
        # Se comprueba antes de insertar para dar un mensaje claro; la restricción UNIQUE de ``key`` es
        # la que garantiza que no haya duplicados aunque dos altas lleguen a la vez.
        otro = session.exec(select(Crop).where(Crop.key == key)).first()
        if otro is not None:
            raise AlreadyExistsError(f"Ya existe el cultivo «{otro.name}»")
        row = Crop(
            name=name, key=key, scientific_name=_texto_opcional(scientific_name),
            kc=kc, description=_texto_opcional(description),
        )
        session.add(row)
        session.commit()
        return _cultivo(row)


def get_crop(crop_id: int) -> Cultivo | None:
    """El cultivo con ese ``id``, o ``None``."""
    with conexion.open_session() as session:
        row = session.get(Crop, crop_id)
        return _cultivo(row) if row is not None else None


def find_crop(name: str | None) -> Cultivo | None:
    """El cultivo que se llama así, escrito de cualquier forma («Maíz», «maiz »...), o ``None``."""
    if not name or not name.strip():
        return None
    with conexion.open_session() as session:
        row = session.exec(select(Crop).where(Crop.key == crop_key(name))).first()
        return _cultivo(row) if row is not None else None


def list_crops() -> list[Cultivo]:
    """Todo el catálogo, por orden alfabético (del nombre normalizado, para que «Ñ» y tildes no
    descoloquen nada)."""
    with conexion.open_session() as session:
        rows = session.exec(select(Crop).order_by(Crop.key)).all()
        return [_cultivo(r) for r in rows]


# ---------------------------------------------------------------------------------------
# Rangos óptimos
# ---------------------------------------------------------------------------------------


def set_crop_range(
    crop_id: int, sensor_type: str, min_value: float | None, max_value: float | None
) -> tuple[float | None, float | None]:
    """Fija el rango óptimo del cultivo para ese tipo de sensor. Si ya tenía uno, lo SUSTITUYE.

    Sustituir en vez de dar error porque solo puede haber un rango por cultivo y tipo: «fijar» es la
    operación natural al corregir un dato del catálogo. Devuelve el rango guardado.

    - Cultivo inexistente: ``NotFoundError``.
    - ``sensor_type`` vacío, los dos lados en ``None``, un lado no finito o mínimo mayor que el máximo:
      ``ValueError``. (La base de datos vigila lo mismo con sus restricciones, por si el código fallara).
    - El tipo no se compara con una lista cerrada, igual que ``sensors.type``: así el pH no necesitará
      tocar nada aquí.
    """
    sensor_type = sensor_type.strip()
    if not sensor_type:
        raise ValueError("Falta el tipo de sensor")
    min_value = _numero(min_value, "Mínimo")
    max_value = _numero(max_value, "Máximo")
    if min_value is None and max_value is None:
        raise ValueError("Un rango necesita al menos un lado (mínimo o máximo)")
    if min_value is not None and max_value is not None and min_value > max_value:
        raise ValueError(f"El mínimo ({min_value}) no puede ser mayor que el máximo ({max_value})")

    with conexion.open_session() as session:
        if session.get(Crop, crop_id) is None:
            raise NotFoundError(f"No existe el cultivo {crop_id}")
        row = session.exec(
            select(CropRange).where(CropRange.crop_id == crop_id, CropRange.sensor_type == sensor_type)
        ).first()
        if row is None:
            row = CropRange(crop_id=crop_id, sensor_type=sensor_type)
            session.add(row)
        row.min_value, row.max_value = min_value, max_value
        session.commit()
        return row.min_value, row.max_value


def crop_ranges(crop_id: int) -> dict[str, tuple[float | None, float | None]]:
    """Todos los rangos de un cultivo: ``{tipo: (mínimo, máximo)}``. Vacío si no tiene o no existe."""
    with conexion.open_session() as session:
        rows = session.exec(select(CropRange).where(CropRange.crop_id == crop_id)).all()
        return {r.sensor_type: (r.min_value, r.max_value) for r in rows}


def crop_range(crop_name: str | None, sensor_type: str) -> tuple[float | None, float | None] | None:
    """El rango óptimo del cultivo LLAMADO así para ese tipo de sensor, o ``None``.

    Es la que usa el motor de alertas: ``crop_name`` es lo que devuelve ``umbrales.cultivo_del_sensor``
    (texto libre de la zona o de la finca, o ``None``) y el resultado va tal cual como ``rango_cultivo``
    de ``umbrales.umbral_efectivo``. Devuelve ``None`` si no hay cultivo, si el catálogo no lo conoce o si
    no tiene rango para ese tipo: en los tres casos manda el umbral del sensor, como hasta ahora.

    Una sola consulta (cultivo y rango juntos), porque se llama en cada lectura que se evalúa.
    """
    if not crop_name or not crop_name.strip():
        return None
    with conexion.open_session() as session:
        row = session.exec(
            select(CropRange)
            .join(Crop, Crop.id == CropRange.crop_id)
            .where(Crop.key == crop_key(crop_name), CropRange.sensor_type == sensor_type)
        ).first()
        return (row.min_value, row.max_value) if row is not None else None


# ---------------------------------------------------------------------------------------
# Plantaciones
# ---------------------------------------------------------------------------------------


def _crop_name(session: Session, crop_id: int) -> str:
    return session.get(Crop, crop_id).name


def create_planting(crop_id: int, parcel_id: int, planted_at: date, zone_id: int | None = None) -> Plantacion:
    """Apunta que en la finca (o en una zona suya) se ha plantado ese cultivo en esa fecha.

    - Cultivo, finca o zona inexistentes, o zona de OTRA finca: ``NotFoundError``. (La clave foránea solo
      comprueba que la zona exista, no de qué finca es: por eso se mira aquí).
    - ``planted_at`` debe ser ``date`` sin hora (``ValueError``). Puede ser futura: se planifica.
    - Ya hay una plantación ACTIVA del mismo cultivo en el mismo sitio (misma finca y misma zona, o las
      dos de finca entera): ``AlreadyExistsError``. Cultivos distintos en el mismo sitio sí se admiten
      (cultivos asociados o intercalados).
    """
    planted_at = _fecha(planted_at, "La fecha de plantación")
    with conexion.open_session() as session:
        crop = session.get(Crop, crop_id)
        if crop is None:
            raise NotFoundError(f"No existe el cultivo {crop_id}")
        if session.get(Parcel, parcel_id) is None:
            raise NotFoundError(f"No existe la finca {parcel_id}")
        if zone_id is not None:
            zona = session.get(Zone, zone_id)
            if zona is None or zona.parcel_id != parcel_id:
                raise NotFoundError(f"La zona {zone_id} no es de la finca {parcel_id}")
        # ``zone_id IS NULL`` no se puede escribir como ``== None`` en todos los casos: ``is_`` cubre
        # los dos (zona concreta o finca entera).
        repetida = session.exec(
            select(Planting.id).where(
                Planting.crop_id == crop_id,
                Planting.parcel_id == parcel_id,
                Planting.zone_id.is_(None) if zone_id is None else Planting.zone_id == zone_id,
                Planting.ended_at.is_(None),
            )
        ).first()
        if repetida is not None:
            raise AlreadyExistsError(f"«{crop.name}» ya está plantado ahí")
        row = Planting(crop_id=crop_id, parcel_id=parcel_id, zone_id=zone_id, planted_at=planted_at)
        session.add(row)
        session.commit()
        return _plantacion(row, crop.name)


def end_planting(planting_id: int, ended_at: date) -> Plantacion | None:
    """Da por terminada una plantación (arrancada o cosechada) en esa fecha. ``None`` si no existe.

    - ``ended_at`` debe ser ``date`` sin hora y no anterior a la plantación (``ValueError``).
    - Ya estaba terminada: ``ValueError`` (no se cambia una fecha de fin en silencio).
    """
    ended_at = _fecha(ended_at, "La fecha de fin")
    with conexion.open_session() as session:
        row = session.get(Planting, planting_id)
        if row is None:
            return None
        if row.ended_at is not None:
            raise ValueError(f"La plantación {planting_id} ya terminó el {row.ended_at.isoformat()}")
        if ended_at < row.planted_at:
            raise ValueError("La fecha de fin no puede ser anterior a la de plantación")
        row.ended_at = ended_at
        session.commit()
        return _plantacion(row, _crop_name(session, row.crop_id))


def active_plantings(parcel_id: int) -> list[Plantacion]:
    """Lo que hay plantado AHORA en la finca (sin fecha de fin): primero lo de finca entera y luego por
    zona; dentro de cada sitio, por fecha de plantación."""
    with conexion.open_session() as session:
        rows = session.exec(
            select(Planting, Crop.name)
            .join(Crop, Crop.id == Planting.crop_id)
            .where(Planting.parcel_id == parcel_id, Planting.ended_at.is_(None))
            # ``zone_id IS NOT NULL`` vale 0 para finca entera y 1 para zona: así van primero.
            .order_by(Planting.zone_id.is_not(None), Planting.zone_id, Planting.planted_at, Planting.id)
        ).all()
        return [_plantacion(p, nombre) for p, nombre in rows]
