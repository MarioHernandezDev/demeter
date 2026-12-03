"""Motor de alertas (D2, issue #37).

Aplica las reglas de ``alert_rules.py`` (D1) contra la base de datos:

- ``evaluar_lectura``: lo llama la ingesta (A5) después de guardar una lectura
  nueva. Abre ``LOW``/``HIGH``, no las duplica, las cierra con histéresis al
  normalizarse y cierra la ``OFFLINE`` del sensor si la tenía.
- ``comprobar_offline``: lo llama una tarea cada 60 s (``iniciar_vigilancia_offline``).
  Abre ``OFFLINE`` en los sensores activos que llevan 10 min o más sin datos.
- ``cerrar_alertas_sensor``: al desactivar un sensor se cierran sus alertas activas.

Ninguna función hace ``commit``: trabajan dentro de la sesión (transacción) de
quien las llama, para que la lectura y sus alertas se guarden juntas o no se
guarde nada (contrato de alertas, sección 8, punto 9). Todas devuelven las
alertas que acaban de abrir, por si alguien quiere avisar de ellas.

Fechas: se reciben con o sin zona horaria (sin zona = UTC) y se guardan en UTC
con zona, como pide el modelo de datos.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import date, datetime, timezone
from typing import Optional

from sqlmodel import Session, col, select

from demeter.api import schemas as s
from demeter.db.cultivos import crop_key
from demeter.models import Alert, Crop, CropRange, Parcel, Planting, Sensor, Zone
from demeter.services.alert_rules import (
    OFFLINE_CHECK_EVERY,
    AlertKind,
    decide,
    is_offline,
    message,
)
from demeter.services.umbrales import ORIGEN_SENSOR, Umbral, cultivo_del_sensor, umbral_efectivo

log = logging.getLogger(__name__)

_UMBRAL = (AlertKind.LOW.value, AlertKind.HIGH.value)


def utc(dt: datetime) -> datetime:
    """Fecha en UTC con zona horaria. Una fecha sin zona (SQLite las devuelve
    así) se entiende como UTC, que es como se guarda todo."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def ahora() -> datetime:
    return utc(datetime.now(timezone.utc))


# ------------------------------------------------------------------ consultas


def alertas_activas(session: Session, sensor_id: str) -> dict[str, Alert]:
    """Alertas activas del sensor, por tipo (como mucho una por tipo)."""
    filas = session.exec(
        select(Alert).where(Alert.sensor_id == sensor_id, col(Alert.resolved_at).is_(None))
    ).all()
    return {a.type: a for a in filas}


def _abrir(session: Session, sensor_id: str, kind: AlertKind, cuando: datetime, texto: str,
           value: Optional[float] = None, threshold: Optional[float] = None) -> Alert:
    alerta = Alert(sensor_id=sensor_id, type=kind.value, opened_at=cuando, message=texto,
                   value=value, threshold=threshold)
    session.add(alerta)
    return alerta


def _cerrar(session: Session, alerta: Alert, cuando: datetime) -> None:
    alerta.resolved_at = cuando
    session.add(alerta)


# ------------------------------------------------------------------ umbral que vale


def _cultivos_plantados(session: Session, parcel_id: int) -> tuple[dict[int, str], Optional[str]]:
    """Lo plantado ahora (sin fecha de fin): el cultivo de cada zona y el de la finca entera.

    Si hay varios cultivos en el mismo sitio (asociados), vale el último plantado.
    """
    filas = session.exec(
        select(Planting, Crop.name).join(Crop, Crop.id == Planting.crop_id)
        .where(Planting.parcel_id == parcel_id, col(Planting.ended_at).is_(None),
               Planting.planted_at <= date.today())
        .order_by(Planting.planted_at, Planting.id)
    ).all()
    por_zona: dict[int, str] = {}
    finca: Optional[str] = None
    for plantacion, nombre in filas:
        if plantacion.zone_id is None:
            finca = nombre
        else:
            por_zona[plantacion.zone_id] = nombre
    return por_zona, finca


def _zonas_con_cultivo(session: Session, parcel_id: int, plantado: dict[int, str]) -> list[s.Zone]:
    """Las zonas de la finca que tienen cultivo, con su contorno ya leído. Una con el contorno roto se salta.

    El cultivo de una zona es el plantado en ella (``plantings``); si no hay plantación, el texto libre
    que tenga la zona (``zones.crop``), que es lo que había antes de existir el catálogo.
    """
    zonas = []
    for fila in session.exec(select(Zone).where(Zone.parcel_id == parcel_id)).all():
        cultivo = plantado.get(fila.id) or fila.crop
        if not cultivo:
            continue
        try:
            contorno = s.Polygon.model_validate_json(fila.boundary)
        except ValueError:
            continue
        zonas.append(s.Zone(id=fila.id, parcel_id=fila.parcel_id, name=fila.name, type=fila.type,
                            crop=cultivo, boundary=contorno, area_m2=fila.area_m2, kind=fila.kind))
    return zonas


def _contexto_de_la_finca(session: Session, parcel_id: int) -> tuple[list[s.Zone], Optional[str]]:
    """Lo que hace falta para saber el cultivo de cualquier sensor de la finca: sus zonas con cultivo y el
    cultivo de la finca entera. Se calcula una vez por finca, no por sensor."""
    parcela = session.get(Parcel, parcel_id)
    por_zona, de_la_finca = _cultivos_plantados(session, parcel_id)
    return (_zonas_con_cultivo(session, parcel_id, por_zona),
            de_la_finca or (parcela.crop if parcela else None))


def _umbral(session: Session, sensor: Sensor, zonas: list[s.Zone], cultivo_finca: Optional[str]) -> Umbral:
    if sensor.custom_thresholds:
        return Umbral(sensor.threshold_low, sensor.threshold_high, ORIGEN_SENSOR)
    cultivo = cultivo_del_sensor(sensor.latitude, sensor.longitude, zonas, cultivo_finca)
    rango = None
    if cultivo and cultivo.strip():
        fila = session.exec(
            select(CropRange).join(Crop, Crop.id == CropRange.crop_id)
            .where(Crop.key == crop_key(cultivo), CropRange.sensor_type == sensor.type)
        ).first()
        if fila is not None:
            rango = (fila.min_value, fila.max_value)
    return umbral_efectivo(
        custom_thresholds=False, sensor_low=sensor.threshold_low, sensor_high=sensor.threshold_high,
        rango_cultivo=rango,
    )


def umbral_del_sensor(session: Session, sensor: Sensor) -> Umbral:
    """El umbral con el que se compara una lectura de este sensor (issue #176, ``services/umbrales.py``).

    Si el sensor tiene umbral propio no se mira nada más. Si no, el rango del catálogo para el cultivo de
    su zona (o el de la finca si no cae en ninguna) y su tipo. El cultivo es el plantado (``plantings``,
    sin contar las siembras planificadas para más adelante) y, sin plantación, el texto libre de la zona o
    la finca; sin cultivo, sin rango o con un cultivo que el catálogo no conoce, el del sensor, como siempre.
    """
    if sensor.custom_thresholds:
        return _umbral(session, sensor, [], None)
    zonas, cultivo_finca = _contexto_de_la_finca(session, sensor.parcel_id)
    return _umbral(session, sensor, zonas, cultivo_finca)


def umbrales_de_la_finca(session: Session, parcel_id: int) -> dict[str, Umbral]:
    """El umbral vigente de cada sensor de la finca (``{código: Umbral}``), mirando las zonas y las
    plantaciones una sola vez. Lo usa el dashboard, que lo pide en cada refresco."""
    sensores = session.exec(select(Sensor).where(Sensor.parcel_id == parcel_id)).all()
    if all(x.custom_thresholds for x in sensores):
        return {x.id: _umbral(session, x, [], None) for x in sensores}
    zonas, cultivo_finca = _contexto_de_la_finca(session, parcel_id)
    return {x.id: _umbral(session, x, zonas, cultivo_finca) for x in sensores}


# ------------------------------------------------------------------ lecturas


def evaluar_lectura(session: Session, sensor_id: str, recorded_at: datetime,
                    value: float) -> list[Alert]:
    """Evalúa una lectura recién guardada. Devuelve las alertas que abre.

    No evalúa (devuelve ``[]``) si el sensor no existe, está desactivado o la
    lectura es más antigua que la última conocida del sensor (backfill): el
    histórico no genera alertas.
    """
    sensor = session.get(Sensor, sensor_id)
    if sensor is None or not sensor.is_active:
        return []
    cuando = utc(recorded_at)
    if sensor.last_seen_at is not None and cuando < utc(sensor.last_seen_at):
        return []

    activas = alertas_activas(session, sensor_id)

    # Cualquier lectura cierra la OFFLINE.
    offline = activas.pop(AlertKind.OFFLINE.value, None)
    if offline is not None:
        _cerrar(session, offline, cuando)

    umbral_vigente = umbral_del_sensor(session, sensor)
    low, high = umbral_vigente.low, umbral_vigente.high

    # Normalmente hay como mucho una de umbral; si por un fallo hubiera dos,
    # la que ya no se cumple se cierra igualmente.
    abiertas: list[Alert] = []
    if len(activas) > 1:
        for tipo in list(activas):
            if decide(AlertKind(tipo), value, low, high).close is not None:
                _cerrar(session, activas.pop(tipo), cuando)

    actual = next(iter(activas.values()), None)
    d = decide(AlertKind(actual.type) if actual else None, value, low, high)
    if d.close is not None and actual is not None:
        _cerrar(session, actual, cuando)
    # decide() nunca pide abrir el tipo que sigue activo: no hay duplicados.
    if d.open is not None:
        umbral = low if d.open is AlertKind.LOW else high
        abiertas.append(_abrir(session, sensor_id, d.open, cuando,
                               message(d.open, value, sensor.unit, umbral),
                               value=value, threshold=umbral))
    session.flush()
    return abiertas


# ------------------------------------------------------------------ offline


def comprobar_offline(session: Session, now: Optional[datetime] = None) -> list[Alert]:
    """Abre ``OFFLINE`` en los sensores activos (de parcelas activas) sin datos
    desde hace 10 min o más. Los que nunca han enviado datos no cuentan."""
    now = utc(now) if now is not None else ahora()
    sensores = session.exec(
        select(Sensor)
        .join(Parcel, col(Parcel.id) == col(Sensor.parcel_id))
        .where(col(Sensor.is_active).is_(True), col(Parcel.is_active).is_(True),
               col(Sensor.last_seen_at).is_not(None))
    ).all()
    ya_offline = set(session.exec(
        select(Alert.sensor_id).where(Alert.type == AlertKind.OFFLINE.value,
                                      col(Alert.resolved_at).is_(None))
    ).all())

    abiertas = [
        _abrir(session, s.id, AlertKind.OFFLINE, now, message(AlertKind.OFFLINE))
        for s in sensores
        if s.id not in ya_offline and is_offline(utc(s.last_seen_at), now)
    ]
    session.flush()
    return abiertas


def cerrar_alertas_sensor(session: Session, sensor_id: str,
                          now: Optional[datetime] = None) -> int:
    """Cierra todas las alertas activas de un sensor (p. ej. al desactivarlo).
    Devuelve cuántas ha cerrado."""
    now = utc(now) if now is not None else ahora()
    activas = alertas_activas(session, sensor_id)
    for alerta in activas.values():
        _cerrar(session, alerta, now)
    session.flush()
    return len(activas)


# ------------------------------------------------------------------ tarea periódica


def _comprobar_y_guardar() -> list:
    """Abre las OFFLINE que toquen y devuelve una copia de ellas (``AlertaNueva``): tras el ``commit`` las
    filas caducan y ya no se pueden leer fuera de la sesión."""
    from demeter.db.conexion import open_session
    from demeter.services.avisos_correo import AlertaNueva

    with open_session() as session:
        copias = [AlertaNueva.de(a) for a in comprobar_offline(session)]
        session.commit()
        return copias


async def vigilar_offline(cada: float = OFFLINE_CHECK_EVERY.total_seconds()) -> None:
    """Bucle infinito: busca sensores offline cada ``cada`` segundos.

    Un fallo (BD sin migrar, bloqueada...) se registra y el bucle sigue.
    """
    while True:
        try:
            abiertas = await asyncio.to_thread(_comprobar_y_guardar)
            if abiertas:
                log.info("OFFLINE: %s", ", ".join(a.sensor_id for a in abiertas))
                from demeter.services.avisos_correo import avisar

                await asyncio.to_thread(avisar, abiertas)
        except Exception:  # noqa: BLE001 - la vigilancia no debe morir
            log.exception("Fallo al comprobar sensores offline")
        await asyncio.sleep(cada)
