"""Repositorio de datos (B6, issue #13): las consultas a la base de datos que usan la API, el
motor de alertas, el simulador y la interfaz.

El contrato (qué funciones hay, qué reciben y qué devuelven) está en
``docs/repositorio-contrato.md``. Reglas que se cumplen en TODAS las funciones:

- Cada función abre su propia sesión y la cierra al terminar: quien la llama no gestiona nada.
  Única excepción: ``save_reading`` admite la sesión de quien la llama, para que la ingesta
  guarde la lectura y evalúe sus alertas en una sola transacción.
- Devuelven los esquemas de la API (``demeter.api.schemas``), nunca las filas de la base de
  datos, así que lo devuelto sigue siendo válido cuando la sesión ya está cerrada.
- Una consulta de algo que no existe devuelve ``None`` (o una lista vacía), no un error.
"""

import json
import math
import secrets
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import and_, delete, func, or_, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlmodel import Session, select

from demeter.api import schemas as s
from demeter.db import conexion
from demeter.models import (
    Alert, GemeloExample, Group, GroupInvitation, GroupMember, Irrigation, Parcel, Planting, Sensor, SensorData, Tank, Task, TerrainElement,
    Transaction, User, Zone,
)
from demeter.models.grupos import ROLES_DE_GRUPO

# ---------------------------------------------------------------------------------------
# Errores
# ---------------------------------------------------------------------------------------


class NotFoundError(Exception):
    """Una escritura apunta a algo que no existe (p. ej. una lectura de un sensor inexistente)."""


class AlreadyExistsError(Exception):
    """Se intenta crear algo único que ya existe (``username``, ``email`` o ``google_sub``)."""


class InUseError(Exception):
    """No se puede borrar porque otra cosa depende de ello (p. ej. un usuario que tiene parcelas)."""


class LastAdminError(InUseError):
    """Un grupo no puede quedarse sin administrador: no se puede degradar ni sacar al último.

    Es un ``InUseError`` a propósito: quien ya traduce ese error a un 409 traduce este igual.
    """


# ---------------------------------------------------------------------------------------
# Fechas
#
# Contrato (regla 3): las fechas son UTC y con zona horaria. De la parte difícil se encarga
# SQLModel: al guardar convierte cualquier fecha con zona a UTC (10:00+02:00 -> 08:00) y al leer
# devuelve la fecha ya en UTC con zona. Pero RECHAZA las fechas sin zona (ValueError), y el
# contrato dice que una fecha sin zona se da por UTC. Esa es la única conversión que falta y
# vive aquí, para aplicarla igual en todas las funciones.
# ---------------------------------------------------------------------------------------


def _as_utc(value: datetime) -> datetime:
    """Una fecha sin zona se toma como UTC; una con zona se deja como está."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value


# ---------------------------------------------------------------------------------------
# Conversión de fila de la base de datos a esquema de la API
#
# Son cosas parecidas pero no iguales: la tabla ``parcels`` guarda el contorno como TEXTO
# (SQLite no tiene tipo JSON) y la API lo quiere como ``Polygon``; la tabla ``sensors`` tiene
# ``last_seen_at``, que la API no enseña. Convertir en un único sitio evita repetirlo en cada
# función y que dos funciones devuelvan el mismo objeto con formas distintas.
# ---------------------------------------------------------------------------------------


def _sensor(row: Sensor) -> s.Sensor:
    return s.Sensor(
        id=row.id,
        parcel_id=row.parcel_id,
        type=row.type,
        unit=row.unit,
        description=row.description,
        threshold_low=row.threshold_low,
        threshold_high=row.threshold_high,
        latitude=row.latitude,
        longitude=row.longitude,
        is_active=row.is_active,
    )


def _reading(row: SensorData, sensor: Sensor) -> s.Reading:
    # ``type`` y ``unit`` no están en la tabla de lecturas: salen del sensor (así no se repiten
    # en cada una de las ~600.000 filas).
    return s.Reading(
        sensor_id=row.sensor_id,
        timestamp=row.recorded_at,
        value=row.value,
        type=sensor.type,
        unit=sensor.unit,
        battery=row.battery,
    )


def _alert(row: Alert) -> s.Alert:
    # La tabla lo llama ``opened_at`` y la API ``timestamp``: se traduce aquí, en un solo sitio.
    return s.Alert(
        id=row.id,
        sensor_id=row.sensor_id,
        timestamp=row.opened_at,
        type=row.type,
        message=row.message,
        acknowledged=row.acknowledged,
        resolved_at=row.resolved_at,
        value=row.value,
        threshold=row.threshold,
    )


def _parcel(row: Parcel) -> s.Parcel:
    return s.Parcel(
        id=row.id,
        name=row.name,
        location=row.location,
        crop=row.crop,
        latitude=row.latitude,
        longitude=row.longitude,
        area_m2=row.area_m2,
        is_active=row.is_active,
        water_source=row.water_source or "deposito",
        soil_type=row.soil_type or "franco",
    )


def _parcel_detail(row: Parcel) -> s.ParcelDetail:
    # El contorno se guarda como texto GeoJSON; aquí se convierte en ``Polygon``.
    boundary = s.Polygon.model_validate_json(row.boundary) if row.boundary else None
    return s.ParcelDetail(**_parcel(row).model_dump(), boundary=boundary)


# ---------------------------------------------------------------------------------------
# Sensores
# ---------------------------------------------------------------------------------------


def get_sensor(sensor_id: str) -> s.Sensor | None:
    """Un sensor por su código (``"t001"``). Devuelve también los desactivados."""
    with conexion.open_session() as session:
        row = session.get(Sensor, sensor_id)
        return _sensor(row) if row else None


# Los únicos campos de un sensor que se pueden cambiar con ``update_sensor``. Lo demás (código,
# parcela, tipo, unidad, ``last_seen_at``) no se edita: cambiar el tipo de un sensor dejaría sus
# lecturas con una unidad equivocada, y ``last_seen_at`` solo lo mueve ``save_reading``.
# ``custom_thresholds`` no lo manda el usuario: lo pone la API al guardar umbrales (``services/umbrales.py``).
_SENSOR_EDITABLE = {"description", "threshold_low", "threshold_high", "latitude", "longitude", "is_active", "custom_thresholds"}


def create_sensor(parcel_id: int, body: s.SensorCreate, unit: str, prefix_code,
                  custom_thresholds: bool = False) -> s.Sensor:
    """Da de alta un sensor en la parcela con el primer código libre (``prefix_code(existentes)``).

    El código es la clave primaria y lo eligen a la vez la API y la base de datos: se calcula y se
    inserta en la misma transacción. Parcela inexistente: ``NotFoundError``."""
    with conexion.open_session() as session:
        _require_parcel(session, parcel_id)
        codigo = prefix_code(list(session.exec(select(Sensor.id)).all()))
        row = Sensor(
            id=codigo, parcel_id=parcel_id, type=body.type, unit=unit, description=body.description.strip(),
            threshold_low=body.threshold_low, threshold_high=body.threshold_high,
            latitude=body.latitude, longitude=body.longitude, is_active=True,
            custom_thresholds=custom_thresholds,
        )
        session.add(row)
        session.commit()
        return _sensor(row)


def update_sensor(sensor_id: str, changes: dict) -> s.Sensor | None:
    """Cambia SOLO los campos que vienen en ``changes``; el resto no se toca.

    La API le pasa ``body.model_dump(exclude_unset=True)``: un campo ausente significa "no lo
    cambies" y un campo con ``None`` significa "déjalo vacío" (p. ej. quitar un umbral). Por eso
    es un diccionario y no argumentos con valor por defecto: así se distingue lo uno de lo otro.

    - Una clave que no sea editable lanza ``ValueError`` y no se cambia NADA, ni siquiera los
      campos válidos que vinieran con ella.
    - ``is_active`` no admite ``None`` (es sí o no): lanza ``ValueError``.
    - ``description`` (el nombre del sensor) no admite ``None``: vacío es ``""``.
    - Devuelve el sensor ya actualizado, o ``None`` si no existe.
    """
    unknown = set(changes) - _SENSOR_EDITABLE
    if unknown:
        raise ValueError(f"Campos no editables en un sensor: {sorted(unknown)}")
    if "is_active" in changes and changes["is_active"] is None:
        raise ValueError("is_active no puede ser None")
    if "description" in changes and changes["description"] is None:
        raise ValueError("description no puede ser None (para vaciarlo, una cadena vacía)")
    with conexion.open_session() as session:
        row = session.get(Sensor, sensor_id)
        if row is None:
            return None
        for field, value in changes.items():
            setattr(row, field, value)
        session.commit()
        return _sensor(row)


def parcel_sensors(parcel_id: int) -> list[s.Sensor]:
    """Todos los sensores de la parcela, incluidos los desactivados (``is_active=False``).

    Si la parcela no existe o no tiene sensores, devuelve una lista vacía.
    """
    with conexion.open_session() as session:
        rows = session.exec(
            select(Sensor).where(Sensor.parcel_id == parcel_id).order_by(Sensor.id)
        ).all()
        return [_sensor(row) for row in rows]


# ---------------------------------------------------------------------------------------
# Parcelas
# ---------------------------------------------------------------------------------------


def list_parcels(include_inactive: bool = False) -> list[s.Parcel]:
    """Las parcelas, por orden de ``id``.

    Por defecto solo las activas. Con ``include_inactive=True`` también las dadas de baja, para
    que un administrador pueda verlas y reactivarlas.
    """
    with conexion.open_session() as session:
        query = select(Parcel).order_by(Parcel.id)
        if not include_inactive:
            query = query.where(Parcel.is_active)
        return [_parcel(row) for row in session.exec(query).all()]


def get_parcel(parcel_id: int) -> s.ParcelDetail | None:
    """Una parcela con su contorno. Devuelve también las dadas de baja.

    No filtra por ``is_active``: pedir una parcela concreta por su id es una petición explícita
    (el administrador que va a reactivarla, por ejemplo). Quien quiera ocultar las dadas de
    baja usa ``list_parcels``.
    """
    with conexion.open_session() as session:
        row = session.get(Parcel, parcel_id)
        return _parcel_detail(row) if row else None


# ---------------------------------------------------------------------------------------
# Lecturas
# ---------------------------------------------------------------------------------------


def save_reading(
    sensor_id: str, timestamp: datetime, value: float, session: Session | None = None,
    battery: float | None = None,
) -> s.IngestResult:
    """Guarda una lectura. Una repetida (mismo sensor y misma hora) NO es un error.

    - Sensor inexistente: ``NotFoundError``.
    - Lectura repetida: no se guarda otra y devuelve ``stored=False, duplicate=True``. Los
      sensores reintentan cuando no reciben respuesta, así que repetir es normal.
    - ``sensors.last_seen_at`` solo AVANZA: una lectura atrasada se guarda, pero no lo mueve
      hacia atrás (si no, un reenvío de datos viejos haría parecer caído un sensor que funciona).
    - Un valor no finito (``NaN``, ``inf``, ``-inf``) lanza ``ValueError`` y no se guarda nada.
    - ``battery`` (opcional): % de batería del sensor en esa lectura. ``None`` = el sensor no la mandó.
      Fuera de 0 a 100 o no finita lanza ``ValueError`` y no se guarda nada (#178).

    ``session`` (opcional): sin ella, la función abre su sesión y confirma (``commit``) al
    terminar. Con ella, trabaja DENTRO de la transacción de quien llama y NO confirma: así la
    ingesta puede guardar la lectura, llamar al motor de alertas (``evaluar_lectura``) y hacer un
    único ``commit``, de modo que la lectura y sus alertas se guardan juntas o no se guarda nada
    (contrato de alertas, sección 8, punto 9). Si algo falla, deshacer es cosa de quien llama.
    """
    # Integridad de los datos, no regla de negocio: SQLite convierte NaN en nulo (y la columna no
    # admite nulos) e ``inf`` se guardaría pero luego rompe el JSON y las gráficas. La API también
    # lo valida, pero el simulador y el histórico escriben aquí directamente, sin pasar por ella.
    if not math.isfinite(value):
        raise ValueError(f"Valor no válido para una lectura: {value!r}")
    # La batería es un porcentaje: un 150 % o un NaN es un error del aparato, no una medida rara.
    if battery is not None and not (math.isfinite(battery) and 0 <= battery <= 100):
        raise ValueError(f"Batería no válida para una lectura (0 a 100 %): {battery!r}")
    when = _as_utc(timestamp)

    if session is not None:
        stored = _insert_reading(session, sensor_id, when, value, battery)
    else:
        with conexion.open_session() as own:
            stored = _insert_reading(own, sensor_id, when, value, battery)
            # Un único commit: la lectura y su ``last_seen_at`` se guardan juntas o nada.
            own.commit()

    return s.IngestResult(
        sensor_id=sensor_id, timestamp=when.astimezone(timezone.utc), stored=stored,
        duplicate=not stored
    )


def _insert_reading(session: Session, sensor_id: str, when: datetime, value: float,
                    battery: float | None = None) -> bool:
    """El trabajo de ``save_reading`` dentro de una sesión, sin confirmar. ``True`` si la guardó."""
    if session.get(Sensor, sensor_id) is None:
        raise NotFoundError(f"El sensor {sensor_id!r} no existe")

    # "Inserta, y si ya existe esa pareja (sensor, hora), no hagas nada". Es UNA sola
    # instrucción que decide la base de datos, así que no hay hueco entre "comprobar si
    # existe" y "insertar" por el que se cuele otra petición a la vez. El índice único
    # ``uq_sensor_data_sensor_recorded`` es lo que detecta la repetida. Además, como no lanza
    # error, no estropea la transacción de quien llama.
    inserted = session.exec(
        sqlite_insert(SensorData)
        .values(sensor_id=sensor_id, recorded_at=when, value=value, battery=battery)
        .on_conflict_do_nothing(index_elements=["sensor_id", "recorded_at"])
    ).rowcount  # 1 = se insertó, 0 = ya existía
    if inserted != 1:
        return False

    # "Pon last_seen_at = esta hora, pero solo si estaba vacío o era anterior". También lo decide
    # la base de datos en una instrucción. ``synchronize_session="fetch"`` actualiza además el
    # sensor si ya está cargado en esta sesión (p. ej. la API lo leyó para validarlo): sin ello,
    # el motor de alertas, que lo lee en la misma sesión, vería el ``last_seen_at`` viejo.
    session.exec(
        update(Sensor)
        .where(Sensor.id == sensor_id)
        .where(or_(Sensor.last_seen_at.is_(None), Sensor.last_seen_at < when))
        .values(last_seen_at=when)
        .execution_options(synchronize_session="fetch")
    )
    return True


def save_readings_bulk(
    lecturas: Iterable[tuple[str, datetime, float]], chunk_size: int = 20_000
) -> int:
    """Carga MASIVA de lecturas ``(sensor_id, hora, valor)``. Devuelve cuántas se guardaron.

    Es para el histórico de la demo (``python -m simulator.historico``): unas 600.000 lecturas en
    unos segundos. ``save_reading`` guarda de una en una, y para 30 días de 14 sensores eso, o las
    600 llamadas a ``POST /data/batch``, sería muchísimo más lento.

    - **Sin alertas**: es historia, no lo que pasa ahora. No pasa por el motor de alertas.
    - **Todo o nada**: una sola transacción. Si falla algo, no se guarda NADA de lo anterior.
    - Sensor inexistente: ``NotFoundError``. Valor no finito (``NaN``, ``inf``): ``ValueError``.
    - Las repetidas (mismo sensor y misma hora) se ignoran y no cuentan en el resultado, igual que
      en ``save_reading``. Por eso se puede repetir la carga sin duplicar nada.
    - ``sensors.last_seen_at`` solo AVANZA, como en ``save_reading``. Importa: sin esto, un sensor
      con 30 días de lecturas aparecería «sin señal», porque la última vez que se vio seguiría
      vacía.
    - ``lecturas`` puede ser un generador: se consume por trozos de ``chunk_size`` y no se carga
      entera en memoria.
    """
    if chunk_size < 1:
        raise ValueError("chunk_size tiene que ser al menos 1")
    guardadas = 0
    ultima: dict[str, datetime] = {}  # sensor -> su lectura más reciente de esta carga
    trozo: list[dict] = []

    with conexion.open_session() as session:
        conocidos = set(session.exec(select(Sensor.id)).all())

        def volcar() -> int:
            if not trozo:
                return 0
            # Una sola instrucción repetida para todo el trozo. ``on_conflict_do_nothing`` salta
            # las repetidas (índice único ``uq_sensor_data_sensor_recorded``) sin lanzar error.
            # Se ejecuta por ``session.connection()`` y no por ``session.exec``: con una lista de
            # filas, ``exec`` toma el camino de inserción masiva del ORM, cuyo resultado no dice
            # cuántas filas entraron de verdad; esta vía sí (``rowcount``) y es igual de rápida.
            insertadas = session.connection().execute(
                sqlite_insert(SensorData).on_conflict_do_nothing(
                    index_elements=["sensor_id", "recorded_at"]
                ),
                trozo,
            ).rowcount
            trozo.clear()
            return insertadas

        for sensor_id, hora, valor in lecturas:
            if sensor_id not in conocidos:
                raise NotFoundError(f"El sensor {sensor_id!r} no existe")
            if not math.isfinite(valor):
                raise ValueError(f"Valor no válido para una lectura: {valor!r}")
            cuando = _as_utc(hora)
            trozo.append({"sensor_id": sensor_id, "recorded_at": cuando, "value": valor})
            if sensor_id not in ultima or cuando > ultima[sensor_id]:
                ultima[sensor_id] = cuando
            if len(trozo) >= chunk_size:
                guardadas += volcar()
        guardadas += volcar()

        # «Visto por última vez»: solo hacia delante, y una instrucción por sensor (no por lectura).
        for sensor_id, cuando in ultima.items():
            session.exec(
                update(Sensor)
                .where(Sensor.id == sensor_id)
                .where(or_(Sensor.last_seen_at.is_(None), Sensor.last_seen_at < cuando))
                .values(last_seen_at=cuando)
            )
        session.commit()
    return guardadas


def readings(
    sensor_id: str, since: datetime | None = None, limit: int = 100
) -> list[s.Reading]:
    """Las últimas ``limit`` lecturas de un sensor, de la más antigua a la más reciente.

    - ``since``: solo las POSTERIORES a esa fecha (exclusivo). Así quien pregunta cada pocos
      segundos pasa la fecha de la última que ya tiene y no recibe repetidas.
    - Se quedan las ``limit`` MÁS RECIENTES (no las más antiguas), pero se devuelven ordenadas
      de antigua a reciente, que es lo que necesita una gráfica.
    - Sensor inexistente, sin lecturas o ``limit <= 0``: lista vacía.
    """
    if limit <= 0:
        return []  # en SQLite un LIMIT negativo significa "sin límite": se evita
    with conexion.open_session() as session:
        sensor = session.get(Sensor, sensor_id)
        if sensor is None:
            return []
        query = select(SensorData).where(SensorData.sensor_id == sensor_id)
        if since is not None:
            query = query.where(SensorData.recorded_at > _as_utc(since))
        # Se piden de más reciente a más antigua para que LIMIT corte por el lado correcto...
        rows = session.exec(query.order_by(SensorData.recorded_at.desc()).limit(limit)).all()
        # ...y se dan la vuelta para devolverlas en orden cronológico.
        return [_reading(row, sensor) for row in reversed(rows)]


def last_reading(sensor_id: str) -> s.Reading | None:
    """La lectura más reciente de un sensor, o ``None`` si no existe o nunca ha enviado datos."""
    found = readings(sensor_id, limit=1)
    return found[0] if found else None


def last_readings(parcel_id: int) -> dict[str, s.Reading]:
    """La última lectura de cada sensor de la parcela, en UNA sola consulta (para el dashboard).

    Devuelve ``{código_del_sensor: lectura}``. Los sensores sin datos no aparecen en el
    diccionario, y una parcela inexistente da un diccionario vacío. Incluye los sensores
    desactivados que tengan lecturas.
    """
    with conexion.open_session() as session:
        # Paso 1: para cada sensor de la parcela, la fecha de su lectura más reciente.
        newest = (
            select(SensorData.sensor_id, func.max(SensorData.recorded_at).label("recorded_at"))
            .join(Sensor, Sensor.id == SensorData.sensor_id)
            .where(Sensor.parcel_id == parcel_id)
            .group_by(SensorData.sensor_id)
            .subquery()
        )
        # Paso 2: la fila completa de esas lecturas. Como (sensor, fecha) es único, cada pareja
        # da exactamente una fila.
        rows = session.exec(
            select(SensorData, Sensor)
            .join(
                newest,
                and_(
                    SensorData.sensor_id == newest.c.sensor_id,
                    SensorData.recorded_at == newest.c.recorded_at,
                ),
            )
            .join(Sensor, Sensor.id == SensorData.sensor_id)
        ).all()
        return {data.sensor_id: _reading(data, sensor) for data, sensor in rows}


# ---------------------------------------------------------------------------------------
# Parcelas: escrituras
# ---------------------------------------------------------------------------------------


def _name_key(name: str) -> str:
    """Forma de un nombre para compararlo: sin espacios de más y sin distinguir mayúsculas.

    Se usa ``casefold`` (no ``lower``) para que también funcione con acentos y la «ñ»: la función
    ``lower()`` de SQLite solo entiende ASCII, por eso la comparación se hace aquí en Python.
    """
    return " ".join(name.split()).casefold()


def _check_parcel_name_free(
    session: Session, owner_id: int, name: str, exclude_id: int | None, group_id: int | None = None
) -> None:
    """Lanza ``AlreadyExistsError`` si ya hay una parcela ACTIVA con ese nombre en el mismo ÁMBITO.

    El ámbito es el sitio donde la gente ve las fincas juntas, así que ahí no puede haber dos con el
    mismo nombre (se confundirían en la lista):

    - Finca de un grupo (``group_id``): vale para todo el grupo, sea quien sea su propietario.
    - Finca personal (``group_id`` vacío): vale para las personales de ese propietario.

    Dos grupos distintos, o un grupo y un espacio personal, SÍ pueden repetir nombre: nadie los ve
    a la vez. Un ámbito tiene pocas fincas, así que se traen sus nombres y se comparan en Python
    (ver ``_name_key``). ``exclude_id`` deja fuera a la propia parcela al reactivarla.
    """
    query = select(Parcel.id, Parcel.name).where(Parcel.is_active)
    if group_id is None:
        query = query.where(Parcel.owner_id == owner_id, Parcel.group_id.is_(None))
    else:
        query = query.where(Parcel.group_id == group_id)
    key = _name_key(name)
    for parcel_id, other in session.exec(query):
        if parcel_id != exclude_id and _name_key(other) == key:
            donde = "en este grupo" if group_id is not None else "en tu espacio"
            raise AlreadyExistsError(f"Ya hay una parcela activa llamada «{other}» {donde}")


def create_parcel(
    owner_id: int,
    name: str,
    location: str,
    crop: str,
    latitude: float,
    longitude: float,
    boundary: s.Polygon | None = None,
    area_m2: float | None = None,
    group_id: int | None = None,
) -> s.ParcelDetail:
    """Crea una parcela ACTIVA de ``owner_id`` y la devuelve con su contorno.

    Sin ``group_id`` es una finca PERSONAL (solo la ve su propietario). Con ``group_id`` es del grupo:
    la ven sus miembros, cada uno con su rol. El repositorio solo comprueba que el grupo EXISTE
    (``NotFoundError``); quién puede crear fincas en él lo decide la API con ``group_role``.

    El repositorio guarda, no calcula: el centro (``latitude``/``longitude``) y la superficie
    (``area_m2``) los calcula la API a partir del contorno dibujado y llegan ya hechos.

    - ``owner_id`` inexistente: ``NotFoundError``.
    - ``name``: entre 1 y 100 caracteres, ``location`` y ``crop`` no vacíos (``ValueError``).
    - Coordenadas finitas y dentro de rango (``ValueError``).
    - ``boundary`` y ``area_m2`` van juntos: los dos o ninguno (``ValueError``). ``area_m2`` no
      puede ser negativa.
    - Nombre repetido: ``AlreadyExistsError`` si en el mismo ámbito (el grupo, o las personales de ese
      propietario) ya hay una parcela ACTIVA con el mismo nombre (sin distinguir mayúsculas ni
      espacios de más). Una parcela dada de baja libera su nombre. Al reactivar una parcela se vuelve a comprobar (ver ``set_parcel_active``).
    - No crea sensores ni depósitos: eso es aparte.
    """
    name = name.strip()
    location = location.strip()
    crop = crop.strip()
    if not 1 <= len(name) <= 100:
        raise ValueError("El nombre debe tener entre 1 y 100 caracteres")
    if not location or not crop:
        raise ValueError("El municipio y el cultivo no pueden estar vacíos")
    if not (math.isfinite(latitude) and -90 <= latitude <= 90):
        raise ValueError(f"Latitud no válida: {latitude!r}")
    if not (math.isfinite(longitude) and -180 <= longitude <= 180):
        raise ValueError(f"Longitud no válida: {longitude!r}")
    if (boundary is None) != (area_m2 is None):
        raise ValueError("El contorno y la superficie van juntos: los dos o ninguno")
    if area_m2 is not None and not (math.isfinite(area_m2) and area_m2 >= 0):
        raise ValueError(f"Superficie no válida: {area_m2!r}")

    with conexion.open_session() as session:
        if session.get(User, owner_id) is None:
            raise NotFoundError(f"No existe el usuario {owner_id}")
        if group_id is not None and session.get(Group, group_id) is None:
            raise NotFoundError(f"No existe el grupo {group_id}")
        _check_parcel_name_free(session, owner_id, name, exclude_id=None, group_id=group_id)
        row = Parcel(
            owner_id=owner_id, group_id=group_id, name=name, location=location, crop=crop,
            latitude=latitude, longitude=longitude,
            boundary=boundary.model_dump_json() if boundary is not None else None,
            area_m2=area_m2, is_active=True,
        )
        session.add(row)
        session.commit()
        return _parcel_detail(row)


def _mismo_anillo(a: list, b: list, tol: float = 1e-7) -> bool:
    """Dos anillos [[lon, lat]...] iguales punto a punto (~1 cm de margen por los decimales)."""
    return len(a) == len(b) and all(abs(p[0] - q[0]) <= tol and abs(p[1] - q[1]) <= tol for p, q in zip(a, b))


def set_boundary(parcel_id: int, boundary: s.Polygon, area_m2: float) -> s.ParcelDetail | None:
    """Guarda el contorno dibujado de la parcela y su superficie.

    La superficie la calcula la API (``geo.polygon_area_m2``): el repositorio no la calcula ni la
    comprueba, solo la guarda junto al contorno. Sustituye el contorno anterior, si lo había.
    Devuelve la parcela ya actualizada, o ``None`` si no existe.
    """
    with conexion.open_session() as session:
        row = session.get(Parcel, parcel_id)
        if row is None:
            return None
        # Las zonas de cultivo que eran la parcela entera («Toda la parcela») siguen al borde nuevo.
        viejo = json.loads(row.boundary)["coordinates"][0] if row.boundary else None
        if viejo:
            for z in session.exec(select(Zone).where(Zone.parcel_id == parcel_id, Zone.type == "crop")).all():
                if z.boundary and _mismo_anillo(json.loads(z.boundary)["coordinates"][0], viejo):
                    z.boundary, z.area_m2 = boundary.model_dump_json(), area_m2
        # SQLite no tiene tipo JSON: el contorno se guarda como texto GeoJSON y ``_parcel_detail``
        # lo convierte de nuevo en ``Polygon`` al leerlo.
        row.boundary = boundary.model_dump_json()
        row.area_m2 = area_m2
        session.commit()
        # Tras el commit la fila se vuelve a leer sola; la conversión se hace con la sesión abierta.
        return _parcel_detail(row)


def parcel_owner(parcel_id: int) -> int | None:
    """El ``id`` del propietario de la parcela, o ``None`` si no existe."""
    with conexion.open_session() as session:
        row = session.get(Parcel, parcel_id)
        return row.owner_id if row else None


def set_parcel_group(parcel_id: int, group_id: int) -> s.ParcelDetail | None:
    """Pasa una finca PERSONAL a un grupo (para que la vean sus miembros). ``None`` si la parcela no existe.

    - Solo va en un sentido: una finca que ya es de un grupo no cambia de grupo ni vuelve a ser personal (sacarla
      quitaría el acceso a los demás sin avisar): ``ValueError``.
    - Grupo inexistente: ``NotFoundError``.
    - Si la parcela está activa, su nombre no puede coincidir con el de otra activa del grupo
      (``AlreadyExistsError``, ver ``_check_parcel_name_free``). Una parcela de baja no ocupa nombre.

    Quién puede hacerlo (el dueño, siendo admin o técnico en el grupo) lo decide la API. El propietario no cambia.
    """
    with conexion.open_session() as session:
        row = session.get(Parcel, parcel_id)
        if row is None:
            return None
        if session.get(Group, group_id) is None:
            raise NotFoundError(f"No existe el grupo {group_id}")
        if row.group_id is not None:
            raise ValueError("La parcela ya es de un grupo")
        if row.is_active:
            _check_parcel_name_free(session, row.owner_id, row.name, exclude_id=parcel_id, group_id=group_id)
        row.group_id = group_id
        session.add(row)
        session.commit()
        session.refresh(row)
        return _parcel_detail(row)


def parcel_footprint(parcel_id: int) -> dict[str, int]:
    """Lo que se perdería al borrar la parcela: sensores, lecturas, alertas, riegos y elementos."""
    with conexion.open_session() as session:
        cuenta = lambda model, *where: session.exec(select(func.count()).select_from(model).where(*where)).one()  # noqa: E731
        sensores = session.exec(select(Sensor.id).where(Sensor.parcel_id == parcel_id)).all()
        return {
            "sensors": len(sensores),
            "readings": cuenta(SensorData, SensorData.sensor_id.in_(sensores)) if sensores else 0,
            "alerts": cuenta(Alert, Alert.sensor_id.in_(sensores)) if sensores else 0,
            "irrigations": cuenta(Irrigation, Irrigation.parcel_id == parcel_id),
            "elements": cuenta(TerrainElement, TerrainElement.parcel_id == parcel_id),
            "zones": cuenta(Zone, Zone.parcel_id == parcel_id),
            "tanks": cuenta(Tank, Tank.parcel_id == parcel_id),
            "transactions": cuenta(Transaction, Transaction.parcel_id == parcel_id),
        }


def delete_parcel(parcel_id: int) -> bool:
    """Borra una parcela **de verdad**, con todo lo suyo. **No se puede deshacer.**

    Para algo reversible está la baja (``set_parcel_active``, decisión 24). Esto borra, en una sola
    transacción y en el orden que piden las claves foráneas: alertas y lecturas de sus sensores, sus
    riegos, depósitos, sensores, zonas, elementos del terreno (gemelo digital incluido), movimientos
    económicos y, por último, la parcela. O se borra todo o nada. ``True`` si la borró, ``False`` si
    no existía.
    """
    with conexion.open_session() as session:
        row = session.get(Parcel, parcel_id)
        if row is None:
            return False
        sensores = session.exec(select(Sensor.id).where(Sensor.parcel_id == parcel_id)).all()
        if sensores:
            session.exec(delete(Alert).where(Alert.sensor_id.in_(sensores)))
            session.exec(delete(SensorData).where(SensorData.sensor_id.in_(sensores)))
        session.exec(delete(Irrigation).where(Irrigation.parcel_id == parcel_id))  # antes que las zonas
        session.exec(delete(Tank).where(Tank.parcel_id == parcel_id))  # antes que los sensores de nivel
        session.exec(delete(Sensor).where(Sensor.parcel_id == parcel_id))
        session.exec(delete(Zone).where(Zone.parcel_id == parcel_id))
        session.exec(delete(TerrainElement).where(TerrainElement.parcel_id == parcel_id))
        session.exec(delete(Transaction).where(Transaction.parcel_id == parcel_id))
        session.exec(delete(Task).where(Task.parcel_id == parcel_id))
        session.exec(delete(Planting).where(Planting.parcel_id == parcel_id))
        session.exec(delete(GemeloExample).where(GemeloExample.parcel_id == parcel_id))
        session.delete(row)
        session.commit()
        return True


def set_parcel_active(parcel_id: int, active: bool) -> s.Parcel | None:
    """Da de baja (``False``) o reactiva (``True``) una parcela Y TODOS sus sensores.

    Es una sola transacción: o cambia la parcela y todos sus sensores, o no cambia nada (si falla
    a mitad no puede quedar una parcela de baja con sensores activos que siguen generando alertas).
    Darla de baja no borra nada: las lecturas y alertas se conservan.

    Ojo: reactivar la parcela reactiva TODOS sus sensores, también los que alguien hubiera
    desactivado por separado antes de darla de baja. Así lo fija el contrato. Devuelve ``None``
    si la parcela no existe. Reactivar una parcela cuyo nombre ya usa otra parcela activa del
    mismo ámbito (su grupo, o las personales de su propietario) lanza ``AlreadyExistsError`` y no
    cambia nada.
    """
    with conexion.open_session() as session:
        row = session.get(Parcel, parcel_id)
        if row is None:
            return None
        if active and not row.is_active:
            # Al estar de baja su nombre pudo quedar libre y otra parcela activa usarlo después.
            _check_parcel_name_free(session, row.owner_id, row.name, exclude_id=row.id, group_id=row.group_id)
        row.is_active = active
        # Un único UPDATE para todos los sensores de la parcela (no uno por sensor).
        session.exec(update(Sensor).where(Sensor.parcel_id == parcel_id).values(is_active=active))
        session.commit()  # parcela y sensores se confirman juntos, o ninguno
        return _parcel(row)


# ---------------------------------------------------------------------------------------
# Alertas (entrega 2)
#
# Abrir, cerrar y buscar la alerta activa NO está aquí: lo hace el motor de alertas de Mario L.
# (``demeter/services/alerts.py``) dentro de la transacción de la ingesta. Aquí está lo que
# necesitan la pantalla de alertas y el estado de conexión de los sensores.
# ---------------------------------------------------------------------------------------


def list_alerts(
    parcel_id: int | None = None,
    unread_only: bool = False,
    alert_type: str | None = None,
    sensor_id: str | None = None,
    active: bool | None = None,
    limit: int = 20,
    offset: int = 0,
    opened_since: datetime | None = None,
    parcel_ids: list[int] | None = None,
) -> tuple[list[s.Alert], int]:
    """Alertas, las más recientes primero, por páginas. Devuelve ``(página, total)``.

    Filtros (todos opcionales y combinables):
    - ``parcel_id``: solo las de los sensores de esa parcela.
    - ``parcel_ids``: solo las de los sensores de esas parcelas (lista vacía = ninguna).
    - ``unread_only``: solo las no leídas (``acknowledged=False``).
    - ``alert_type``: ``"LOW"``, ``"HIGH"`` u ``"OFFLINE"``.
    - ``sensor_id``: solo las de ese sensor.
    - ``active``: ``True`` solo activas (sin ``resolved_at``), ``False`` solo resueltas,
      ``None`` todas.

    - ``opened_since``: solo las abiertas en esa fecha o después (p. ej. «últimos 7 días»).

    ``total`` es cuántas cumplen los filtros SIN contar la paginación: es lo que la API manda en
    la cabecera ``X-Total-Count`` para que la interfaz sepa cuántas páginas hay.
    Con ``limit <= 0`` la página va vacía, pero ``total`` sigue siendo el real. Un ``offset``
    negativo lanza ``ValueError``.
    """
    if offset < 0:
        raise ValueError("offset no puede ser negativo")

    # Los filtros se escriben UNA vez y sirven para las dos consultas (página y total), así no
    # pueden quedar distintos.
    conditions = []
    if parcel_id is not None:
        conditions.append(
            Alert.sensor_id.in_(select(Sensor.id).where(Sensor.parcel_id == parcel_id))
        )
    if parcel_ids is not None:
        conditions.append(Alert.sensor_id.in_(select(Sensor.id).where(Sensor.parcel_id.in_(parcel_ids))))
    if unread_only:
        conditions.append(Alert.acknowledged.is_(False))
    if alert_type is not None:
        conditions.append(Alert.type == alert_type)
    if sensor_id is not None:
        conditions.append(Alert.sensor_id == sensor_id)
    if opened_since is not None:
        conditions.append(Alert.opened_at >= _as_utc(opened_since))
    if active is True:
        conditions.append(Alert.resolved_at.is_(None))
    elif active is False:
        conditions.append(Alert.resolved_at.is_not(None))

    with conexion.open_session() as session:
        total = session.exec(select(func.count()).select_from(Alert).where(*conditions)).one()
        if limit <= 0:
            return [], total  # en SQLite un LIMIT negativo significa "sin límite": se evita
        rows = session.exec(
            select(Alert)
            .where(*conditions)
            # A igual hora de apertura, el id desempata: así el orden es siempre el mismo y la
            # paginación no repite ni salta alertas.
            .order_by(Alert.opened_at.desc(), Alert.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
        return [_alert(row) for row in rows], total


def set_acknowledged(alert_id: int, acknowledged: bool) -> s.Alert | None:
    """Marca una alerta como leída (``True``) o no leída (``False``). ``None`` si no existe.

    Solo cambia ``acknowledged``: leerla no la resuelve. Resolver lo decide el motor.
    """
    with conexion.open_session() as session:
        row = session.get(Alert, alert_id)
        if row is None:
            return None
        row.acknowledged = acknowledged
        session.commit()
        return _alert(row)


def acknowledge_all(parcel_id: int) -> int:
    """Marca como leídas todas las alertas sin leer de la parcela. Devuelve cuántas ha marcado.

    Es lo que usa ``POST /api/alerts/ack-all?parcel_id=``. Las que ya estaban leídas no cuentan,
    así que repetir la llamada devuelve 0. Una parcela inexistente o sin alertas también da 0.
    """
    with conexion.open_session() as session:
        changed = session.exec(
            update(Alert)
            .where(Alert.acknowledged.is_(False))
            .where(Alert.sensor_id.in_(select(Sensor.id).where(Sensor.parcel_id == parcel_id)))
            .values(acknowledged=True)
        ).rowcount
        session.commit()
        return changed


def sensors_last_seen() -> list[tuple[str, datetime | None]]:
    """``(código, last_seen_at)`` de los sensores ACTIVOS de parcelas ACTIVAS, por código.

    Solo lectura. Sirve para mostrar el estado de conexión (conectado / esperando datos / sin
    señal). ``None`` significa que el sensor nunca ha enviado datos: está "esperando", no caído.
    Las fechas van en UTC con zona.
    """
    with conexion.open_session() as session:
        rows = session.exec(
            select(Sensor.id, Sensor.last_seen_at)
            .join(Parcel, Parcel.id == Sensor.parcel_id)
            .where(Sensor.is_active, Parcel.is_active)
            .order_by(Sensor.id)
        ).all()
        return [(code, seen) for code, seen in rows]


# ---------------------------------------------------------------------------------------
# Usuarios (entrega 3)
#
# Las funciones de BÚSQUEDA devuelven el modelo ``User`` de la base de datos, no el esquema
# ``s.User``: el login necesita ``password_hash`` y el esquema no lo lleva (contrato, regla 2).
# Se devuelven ya desligados de la sesión, con todos sus campos cargados, así que se pueden leer
# sin problema; pero modificarlos NO cambia la base de datos: para eso está ``update_user``.
#
# El repositorio comprueba la integridad de los datos (correo en minúsculas, sin duplicados,
# alguna forma de entrar). Quién puede crear o cambiar usuarios lo decide la API.
# ---------------------------------------------------------------------------------------

_ROLES = {"admin", "tecnico", "lector"}
_USER_EDITABLE = {"role", "is_active", "email_verified", "password_hash", "google_sub", "requested_role"}
_USER_NOT_NULL = {"role", "is_active", "email_verified"}  # no admiten ``None``

# Único rol que se puede PEDIR al registrarse. Pedir ser admin no tiene sentido: aunque lo decida
# un administrador, la solicitud no puede ser una vía para llegar ahí (``ck_users_solicitud_rol``
# repite esta regla en la base de datos).
_REQUESTABLE_ROLE = "tecnico"


def _user(row: User) -> s.User:
    # ``email``, ``email_verified`` y ``requested_role`` se pasan aunque ``s.User`` aún no los
    # tenga: Pydantic ignora los campos que el esquema no declara, y en cuanto Alex los añada
    # saldrán sin tocar nada aquí.
    return s.User(
        id=row.id,
        username=row.username,
        role=row.role,
        is_active=row.is_active,
        email=row.email,
        email_verified=row.email_verified,
        requested_role=row.requested_role,
    )


def _normalize_email(email: str) -> str:
    # "Ana@Correo.ES " y "ana@correo.es" son el mismo buzón: se guarda y se busca siempre igual.
    return email.strip().lower()


def _find_user(**where) -> User | None:
    """Busca un usuario por un campo y lo devuelve desligado de la sesión (ver arriba).

    Al cerrarse la sesión sin ``commit``, la fila queda desligada pero con todos sus campos ya
    leídos, así que se puede usar fuera. (Un ``commit`` sí los caducaría y fallaría al leerlos.)
    """
    with conexion.open_session() as session:
        query = select(User)
        for field, value in where.items():
            query = query.where(getattr(User, field) == value)
        return session.exec(query).first()


def get_user(user_id: int) -> User | None:
    """Un usuario por su id (la API lo usa en cada petición para leer el rol y si está activo)."""
    return _find_user(id=user_id)


def get_user_by_username(username: str) -> User | None:
    """Para el login con contraseña. Un usuario que solo entra con Google trae
    ``password_hash=None``: la API debe tratarlo como contraseña incorrecta."""
    return _find_user(username=username)


def get_user_by_email(email: str) -> User | None:
    """Para el registro y la recuperación de contraseña. Busca el correo en minúsculas."""
    return _find_user(email=_normalize_email(email))


def get_user_by_google_sub(google_sub: str) -> User | None:
    """Para el login con Google. Es la ÚNICA forma de enlazar una cuenta de Google: nunca por
    correo, porque quien controle un correo igual en Google podría entrar en otra cuenta."""
    return _find_user(google_sub=google_sub)


def list_users() -> list[s.User]:
    """Todos los usuarios por orden de id, también los desactivados. Sin contraseña."""
    with conexion.open_session() as session:
        return [_user(row) for row in session.exec(select(User).order_by(User.id)).all()]


def _check_unique(session: Session, user_id: int | None, **values) -> None:
    """Lanza ``AlreadyExistsError`` si otro usuario ya tiene alguno de esos valores.

    Se comprueba antes de guardar para poder decir QUÉ campo está repetido (la base de datos solo
    diría "UNIQUE constraint failed"). ``user_id`` excluye al propio usuario al editarlo.
    """
    for field, value in values.items():
        if value is None:
            continue  # varios usuarios pueden no tener google_sub
        query = select(User.id).where(getattr(User, field) == value)
        if user_id is not None:
            query = query.where(User.id != user_id)
        if session.exec(query).first() is not None:
            raise AlreadyExistsError(f"Ya existe un usuario con ese {field}")


def create_user(
    username: str,
    email: str,
    role: str,
    password_hash: str | None = None,
    google_sub: str | None = None,
    email_verified: bool = False,
    requested_role: str | None = None,
) -> s.User:
    """Crea un usuario y lo devuelve sin contraseña.

    - Necesita ``password_hash`` o ``google_sub`` (o los dos): si no, nadie podría entrar con él
      (``ValueError``; la base de datos también lo impide).
    - ``requested_role`` es la solicitud «quiero ser técnico» del registro: solo vale ``None`` o
      ``tecnico``, y solo para un ``lector`` (``ValueError``). Es un aviso para el admin: no
      cambia el ``role`` del usuario.
    - El ``username`` no puede llevar ``@``: así un texto con ``@`` en el login es siempre un
      correo y nunca se confunde con un nombre de usuario (``ValueError``).
    - ``role`` debe ser ``admin``, ``tecnico`` o ``lector`` (``ValueError``).
    - El correo se guarda en minúsculas.
    - ``username``, ``email`` o ``google_sub`` repetidos: ``AlreadyExistsError``.
    - ``password_hash`` llega ya calculado: cifrar la contraseña es cosa de la API
      (``security.hash_password``), el repositorio nunca ve la contraseña en claro.
    """
    username = username.strip()
    email = _normalize_email(email)
    if not username or "@" in username:
        raise ValueError("El nombre de usuario no puede estar vacío ni llevar @")
    if not email:
        raise ValueError("El correo no puede estar vacío")
    if role not in _ROLES:
        raise ValueError(f"Rol no válido: {role!r}")
    if password_hash is None and google_sub is None:
        raise ValueError("Hace falta password_hash o google_sub para poder entrar")
    if requested_role is not None:
        if requested_role != _REQUESTABLE_ROLE:
            raise ValueError(f"Solo se puede pedir el rol {_REQUESTABLE_ROLE!r}, no {requested_role!r}")
        if role != "lector":
            raise ValueError("Solo un lector puede tener una solicitud de rol pendiente")

    with conexion.open_session() as session:
        _check_unique(session, None, username=username, email=email, google_sub=google_sub)
        row = User(
            username=username, email=email, role=role, password_hash=password_hash,
            google_sub=google_sub, email_verified=email_verified, requested_role=requested_role,
        )
        session.add(row)
        try:
            session.commit()
        except IntegrityError as error:
            # Dos registros simultáneos con el mismo dato: los dos pasan la comprobación de arriba
            # y el índice único de la base de datos frena al segundo. Se traduce al error propio.
            raise AlreadyExistsError("Ya existe un usuario con esos datos") from error
        return _user(row)


def update_user(user_id: int, changes: dict) -> s.User | None:
    """Cambia SOLO los campos que vienen en ``changes``, como ``update_sensor``.

    Editables: ``role``, ``is_active`` (cuenta habilitada), ``email_verified`` (correo
    confirmado), ``password_hash``, ``google_sub`` y ``requested_role``. ``is_active`` y
    ``email_verified`` son cosas distintas: una cuenta puede estar confirmada y deshabilitada.

    - Otra clave: ``ValueError``, sin cambiar nada. ``username`` y ``email`` no se editan aquí.
    - ``None`` en ``role``, ``is_active`` o ``email_verified``: ``ValueError``.
    - ``None`` en ``password_hash`` o ``google_sub`` lo deja vacío (p. ej. desenlazar Google),
      pero no se pueden quedar los DOS vacíos: ``ValueError``.
    - ``requested_role`` solo admite ``None`` (descartar la solicitud). Pedir un rol se hace al
      registrarse (``create_user``): cualquier otro valor es ``ValueError``.
    - La solicitud de rol pendiente se cierra SOLA (``requested_role`` pasa a ``None``) cuando el
      cambio sube el ``role`` a ``tecnico`` o ``admin`` o da de baja al usuario (``is_active`` a
      ``False``). Dejarlo como ``lector`` NO la cierra: sigue pendiente hasta que se descarte.
    - ``google_sub`` de otro usuario: ``AlreadyExistsError``. Usuario inexistente: ``None``.
    """
    unknown = set(changes) - _USER_EDITABLE
    if unknown:
        raise ValueError(f"Campos no editables en un usuario: {sorted(unknown)}")
    for field in _USER_NOT_NULL & set(changes):
        if changes[field] is None:
            raise ValueError(f"{field} no puede ser None")
    if "role" in changes and changes["role"] not in _ROLES:
        raise ValueError(f"Rol no válido: {changes['role']!r}")
    if changes.get("requested_role") is not None:
        raise ValueError("requested_role solo se puede quitar (None); se pide al registrarse")

    with conexion.open_session() as session:
        row = session.get(User, user_id)
        if row is None:
            return None
        # Cómo quedarían las credenciales tras el cambio, antes de tocar nada.
        password_hash = changes.get("password_hash", row.password_hash)
        google_sub = changes.get("google_sub", row.google_sub)
        if password_hash is None and google_sub is None:
            raise ValueError("El usuario se quedaría sin forma de entrar")
        if "google_sub" in changes:
            _check_unique(session, user_id, google_sub=google_sub)
        # Cierre automático de la solicitud. Se decide aquí, y no en la API, para que ninguna
        # pantalla pueda olvidarlo; además la base de datos (``ck_users_solicitud_rol``) fallaría
        # si un usuario que ya no es lector conservara la solicitud. Se copia ``changes`` para no
        # modificar el diccionario de quien llama.
        if changes.get("role", row.role) != "lector" or not changes.get("is_active", row.is_active):
            changes = {**changes, "requested_role": None}
        for field, value in changes.items():
            setattr(row, field, value)
        try:
            session.commit()
        except IntegrityError as error:
            raise AlreadyExistsError("Ya existe un usuario con ese google_sub") from error
        return _user(row)


# ---------------------------------------------------------------------------------------
# Terreno y depósitos (entrega 3)
#
# Zonas y elementos guardan su forma como texto GeoJSON (SQLite no tiene tipo JSON), igual que el
# contorno de la parcela: se convierte a texto al guardar y a objeto al leer, solo aquí.
# ---------------------------------------------------------------------------------------


def _zone(row: Zone) -> s.Zone:
    return s.Zone(
        id=row.id,
        parcel_id=row.parcel_id,
        name=row.name,
        type=row.type,
        crop=row.crop,
        boundary=s.Polygon.model_validate_json(row.boundary),
        area_m2=row.area_m2,
        kind=row.kind,
    )


def _element(row: TerrainElement) -> s.TerrainElement:
    return s.TerrainElement(
        id=row.id,
        parcel_id=row.parcel_id,
        type=row.type,
        subtype=row.subtype,
        geometry=s.Geometry.model_validate_json(row.geometry),
        height_m=row.height_m,
    )


def _tanks(session: Session, parcel_id: int) -> list[s.Tank]:
    """Los depósitos de la parcela con su nivel, dentro de una sesión ya abierta."""
    rows = session.exec(select(Tank).where(Tank.parcel_id == parcel_id).order_by(Tank.id)).all()

    # El nivel de cada depósito es el ÚLTIMO valor de su sensor de nivel. Se piden todos los
    # sensores de golpe (dos consultas en total, no una por depósito), como en ``last_readings``.
    sensor_ids = {row.level_sensor_id for row in rows if row.level_sensor_id}
    level: dict[str, float] = {}
    if sensor_ids:
        newest = (
            select(SensorData.sensor_id, func.max(SensorData.recorded_at).label("recorded_at"))
            .where(SensorData.sensor_id.in_(sensor_ids))
            .group_by(SensorData.sensor_id)
            .subquery()
        )
        level = dict(session.exec(
            select(SensorData.sensor_id, SensorData.value).join(
                newest,
                and_(
                    SensorData.sensor_id == newest.c.sensor_id,
                    SensorData.recorded_at == newest.c.recorded_at,
                ),
            )
        ).all())

    tanks = []
    for row in rows:
        pct = level.get(row.level_sensor_id)  # None si no tiene sensor o aún no hay lecturas
        tanks.append(s.Tank(
            id=row.id,
            parcel_id=row.parcel_id,
            name=row.name,
            capacity_l=row.capacity_l,
            level_sensor_id=row.level_sensor_id,
            level_pct=pct,
            # Litros disponibles = capacidad × porcentaje. Se redondea a 1 decimal, como hacía
            # ``sample_data``, para que el riego de Mario H. reciba lo mismo que hasta ahora.
            available_l=round(row.capacity_l * pct / 100, 1) if pct is not None else None,
            latitude=row.latitude,
            longitude=row.longitude,
        ))
    return tanks


def set_water_source(parcel_id: int, source: str) -> None:
    """Cambia de dónde sale el agua de la parcela (``deposito`` o ``red``). ``NotFoundError`` si no existe."""
    if source not in ("deposito", "red"):
        raise ValueError(f"Origen del agua desconocido: {source}")
    with conexion.open_session() as session:
        row = session.get(Parcel, parcel_id)
        if row is None:
            raise NotFoundError(f"La parcela {parcel_id} no existe")
        row.water_source = source
        session.commit()


def set_soil_type(parcel_id: int, soil: str) -> None:
    """Cambia el tipo de suelo de la parcela (issue #128). ``NotFoundError`` si no existe."""
    if soil not in ("arenoso", "franco", "arcilloso"):
        raise ValueError(f"Tipo de suelo desconocido: {soil}")
    with conexion.open_session() as session:
        row = session.get(Parcel, parcel_id)
        if row is None:
            raise NotFoundError(f"La parcela {parcel_id} no existe")
        row.soil_type = soil
        session.commit()


def _check_level_sensor(session: Session, parcel_id: int, sensor_id: str | None) -> None:
    # El sensor de un depósito tiene que ser de nivel y de la misma parcela.
    if sensor_id is None:
        return
    sensor = session.get(Sensor, sensor_id)
    if sensor is None or sensor.parcel_id != parcel_id or sensor.type != "nivel_deposito":
        raise ValueError(f"{sensor_id} no es un sensor de nivel de depósito de esta parcela")


def _tank(session: Session, tank_id: int) -> s.Tank:
    row = session.get(Tank, tank_id)
    return next(t for t in _tanks(session, row.parcel_id) if t.id == tank_id)


def create_tank(parcel_id: int, body: s.TankCreate) -> s.Tank:
    """Da de alta un depósito con su capacidad. Parcela inexistente: ``NotFoundError``; sensor que
    no es de nivel o de otra parcela: ``ValueError``."""
    with conexion.open_session() as session:
        _require_parcel(session, parcel_id)
        _check_level_sensor(session, parcel_id, body.level_sensor_id)
        row = Tank(parcel_id=parcel_id, name=body.name.strip() or "Depósito", capacity_l=body.capacity_l,
                   latitude=body.latitude, longitude=body.longitude, level_sensor_id=body.level_sensor_id)
        session.add(row)
        session.commit()
        return _tank(session, row.id)


def tank_parcel(tank_id: int) -> int | None:
    """La parcela del depósito, o ``None`` si no existe."""
    with conexion.open_session() as session:
        row = session.get(Tank, tank_id)
        return row.parcel_id if row else None


def update_tank(tank_id: int, changes: dict) -> s.Tank | None:
    """Cambia SOLO los campos que vienen en ``changes`` (como ``update_sensor``). ``None`` si no existe."""
    unknown = set(changes) - {"name", "capacity_l", "latitude", "longitude", "level_sensor_id"}
    if unknown:
        raise ValueError(f"Campos no editables en un depósito: {sorted(unknown)}")
    for campo in ("name", "capacity_l"):
        if campo in changes and changes[campo] is None:
            raise ValueError(f"{campo} no puede quedar vacío")
    with conexion.open_session() as session:
        row = session.get(Tank, tank_id)
        if row is None:
            return None
        if "level_sensor_id" in changes:
            _check_level_sensor(session, row.parcel_id, changes["level_sensor_id"])
        for field, value in changes.items():
            setattr(row, field, value.strip() if field == "name" else value)
        session.commit()
        return _tank(session, tank_id)


def delete_tank(tank_id: int) -> bool:
    """Quita un depósito (no tiene historial propio: el nivel es del sensor, que se queda)."""
    with conexion.open_session() as session:
        row = session.get(Tank, tank_id)
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True


def tanks(parcel_id: int) -> list[s.Tank]:
    """Depósitos de la parcela por orden de id, con el nivel sacado de la última lectura de su
    sensor. Sin sensor o sin lecturas, ``level_pct`` y ``available_l`` van a ``None`` (no se sabe,
    que no es lo mismo que vacío). Parcela inexistente o sin depósitos: lista vacía.

    El porcentaje se devuelve tal como lo midió el sensor, sin recortarlo a 0-100: decidir qué
    hacer con una lectura imposible es cosa de quien la usa, no del repositorio."""
    with conexion.open_session() as session:
        return _tanks(session, parcel_id)


def get_terrain(parcel_id: int) -> s.Terrain | None:
    """Todo lo que necesita el editor 3D en una llamada: la parcela con su contorno, sus zonas,
    elementos, sensores (también los desactivados, como ``parcel_sensors``; ocultarlos según el
    rol es cosa de la API) y depósitos. ``None`` si la parcela no existe."""
    with conexion.open_session() as session:
        parcel = session.get(Parcel, parcel_id)
        if parcel is None:
            return None
        zones = session.exec(select(Zone).where(Zone.parcel_id == parcel_id).order_by(Zone.id)).all()
        elements = session.exec(
            select(TerrainElement)
            .where(TerrainElement.parcel_id == parcel_id)
            .order_by(TerrainElement.id)
        ).all()
        sensors = session.exec(
            select(Sensor).where(Sensor.parcel_id == parcel_id).order_by(Sensor.id)
        ).all()
        return s.Terrain(
            parcel=_parcel_detail(parcel),
            zones=[_zone(row) for row in zones],
            elements=[_element(row) for row in elements],
            sensors=[_sensor(row) for row in sensors],
            tanks=_tanks(session, parcel_id),
        )


def _require_parcel(session: Session, parcel_id: int) -> None:
    # Escribir en una parcela que no existe es un error (contrato, regla 5). Se comprueba aquí para
    # dar un ``NotFoundError`` claro en vez del error genérico de clave foránea de la base de datos.
    if session.get(Parcel, parcel_id) is None:
        raise NotFoundError(f"La parcela {parcel_id} no existe")


def create_zone(parcel_id: int, body: s.ZoneCreate, area_m2: float | None) -> s.Zone:
    """Crea una zona en la parcela. La superficie la calcula la API (``geo.polygon_area_m2``) y
    aquí solo se guarda. Parcela inexistente: ``NotFoundError``."""
    with conexion.open_session() as session:
        _require_parcel(session, parcel_id)
        row = Zone(
            parcel_id=parcel_id,
            name=body.name,
            type=body.type,
            crop=body.crop,
            boundary=body.boundary.model_dump_json(),
            area_m2=area_m2,
            kind=body.kind,
        )
        session.add(row)
        session.commit()
        return _zone(row)


class ZoneInUseError(Exception):
    """Se intenta quitar una zona que tiene riegos apuntándola."""


def crop_zones(parcel_id: int) -> list[s.Zone]:
    """Las zonas de cultivo de la parcela (las de no cultivo no se editan desde el editor)."""
    with conexion.open_session() as session:
        rows = session.exec(select(Zone).where(Zone.parcel_id == parcel_id, Zone.type == "crop").order_by(Zone.id)).all()
        return [_zone(r) for r in rows]


def replace_crop_zones(parcel_id: int, zonas: list[tuple[s.ZonaEditor, float]]) -> list[s.Zone]:
    """Deja las zonas de cultivo de la parcela como dice el editor, en una transacción.

    ``zonas``: (zona, m²). Con ``id`` de esta parcela se actualiza; sin él, se crea. Las que ya no están se
    borran, salvo si un riego apunta a ellas: ``ZoneInUseError`` y no se cambia nada. Un ``id`` que no es de
    una zona de cultivo de esta parcela: ``NotFoundError``."""
    with conexion.open_session() as session:
        _require_parcel(session, parcel_id)
        actuales = {r.id: r for r in session.exec(
            select(Zone).where(Zone.parcel_id == parcel_id, Zone.type == "crop")).all()}
        vistas = set()
        for z, sup in zonas:
            if z.id is not None:
                row = actuales.get(z.id)
                if row is None:
                    raise NotFoundError(f"La zona {z.id} no es de esta parcela")
                vistas.add(z.id)
            else:
                row = Zone(parcel_id=parcel_id, type="crop", name="", boundary="")
                session.add(row)
            row.name, row.kind, row.crop = z.name.strip(), z.kind, (z.crop or None)
            row.boundary, row.area_m2 = z.boundary.model_dump_json(), sup
        quitar = [r for i, r in actuales.items() if i not in vistas]
        if quitar:
            usadas = set(session.exec(select(Irrigation.zone_id).where(
                Irrigation.zone_id.in_([r.id for r in quitar]))).all())
            if usadas:
                nombres = ", ".join(sorted(r.name for r in quitar if r.id in usadas))
                session.rollback()
                raise ZoneInUseError(f"No se puede quitar {nombres}: tiene riegos apuntados")
            # Las plantaciones de una zona que desaparece desaparecen con ella (catálogo de cultivos,
            # #173): sin la zona no dicen nada útil y, como las claves foráneas están activadas, borrar
            # la zona antes daría un error de la base de datos y el editor no podría guardar. Al contrario
            # que los riegos, no se protegen: son lo que hay plantado en el dibujo, y el dibujo manda.
            # Va ANTES de ``session.delete``: esta orden vacía primero lo pendiente en la base de datos
            # (autoflush), y si el borrado de las zonas ya estuviera pendiente fallaría por lo mismo.
            session.execute(delete(Planting).where(Planting.zone_id.in_([r.id for r in quitar])))
            for r in quitar:
                session.delete(r)
        session.commit()
        rows = session.exec(select(Zone).where(Zone.parcel_id == parcel_id, Zone.type == "crop").order_by(Zone.id)).all()
        return [_zone(r) for r in rows]


def create_element(parcel_id: int, body: s.ElementCreate) -> s.TerrainElement:
    """Crea un árbol, bancal o camino en la parcela. Parcela inexistente: ``NotFoundError``."""
    with conexion.open_session() as session:
        _require_parcel(session, parcel_id)
        row = TerrainElement(
            parcel_id=parcel_id,
            type=body.type,
            subtype=body.subtype,
            geometry=body.geometry.model_dump_json(),
            height_m=body.height_m,
        )
        session.add(row)
        session.commit()
        return _element(row)


def add_gemelo_example(**campos) -> int:
    """Guarda el índice de un ejemplo del gemelo (``GemeloExample``) y devuelve su id."""
    with conexion.open_session() as session:
        row = GemeloExample(**campos)
        session.add(row)
        session.commit()
        return row.id


def replace_elements(parcel_id: int, types: tuple[str, ...], elements: list[s.ElementCreate]) -> list[s.TerrainElement]:
    """Sustituye TODOS los elementos de esos ``types`` de la parcela por ``elements``, en una transacción.

    Lo usa el gemelo digital para guardar de una vez sus muros (``wall``) y bancales
    (``terrace``): o queda el gemelo nuevo entero o el anterior, nunca una mezcla. Los demás tipos
    (árboles, caminos) no se tocan. Parcela inexistente: ``NotFoundError``.
    """
    with conexion.open_session() as session:
        _require_parcel(session, parcel_id)
        viejos = session.exec(
            select(TerrainElement).where(TerrainElement.parcel_id == parcel_id, TerrainElement.type.in_(types))
        ).all()
        for row in viejos:
            session.delete(row)
        filas = [
            TerrainElement(parcel_id=parcel_id, type=e.type, subtype=e.subtype,
                           geometry=e.geometry.model_dump_json(), height_m=e.height_m)
            for e in elements
        ]
        session.add_all(filas)
        session.commit()
        return [_element(row) for row in filas]


def elements_of(parcel_id: int, types: tuple[str, ...]) -> list[s.TerrainElement]:
    """Los elementos de esos ``types`` de la parcela, por orden de ``id``."""
    with conexion.open_session() as session:
        filas = session.exec(
            select(TerrainElement)
            .where(TerrainElement.parcel_id == parcel_id, TerrainElement.type.in_(types))
            .order_by(TerrainElement.id)
        ).all()
        return [_element(row) for row in filas]


def alert_parcel(alert_id: int) -> int | None:
    """La parcela de la alerta (la de su sensor), o ``None`` si no existe."""
    with conexion.open_session() as session:
        return session.exec(
            select(Sensor.parcel_id).join(Alert, Alert.sensor_id == Sensor.id).where(Alert.id == alert_id)
        ).first()


def element_parcel(element_id: int) -> int | None:
    """La parcela del elemento del terreno, o ``None`` si no existe."""
    with conexion.open_session() as session:
        row = session.get(TerrainElement, element_id)
        return row.parcel_id if row else None


def delete_element(element_id: int) -> bool:
    """Borra un elemento del terreno. ``True`` si lo borró, ``False`` si no existía.

    Es lo ÚNICO que el repositorio borra de verdad (contrato, regla 7): un árbol mal colocado no
    tiene historial que conservar, a diferencia de una parcela o un sensor.
    """
    with conexion.open_session() as session:
        row = session.get(TerrainElement, element_id)
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True


# ---------------------------------------------------------------------------------------
# Costes (entrega 3)
#
# El importe se guarda SIEMPRE en positivo y el signo lo da ``kind`` (``income`` o ``expense``),
# como en el esquema de la API. Así no hay dos formas de escribir un gasto (-50 o 50 con
# ``expense``) que luego se sumen mal.
# ---------------------------------------------------------------------------------------


def _transaction(row: Transaction) -> s.Transaction:
    return s.Transaction(
        id=row.id,
        parcel_id=row.parcel_id,
        kind=row.kind,
        category=row.category,
        amount=row.amount,
        occurred_on=row.occurred_on,
        description=row.description,
    )


def transactions(parcel_id: int) -> list[s.Transaction]:
    """Movimientos de la parcela, los más recientes primero (por fecha; a igual fecha, el último
    apuntado primero). Parcela inexistente o sin movimientos: lista vacía."""
    with conexion.open_session() as session:
        rows = session.exec(
            select(Transaction)
            .where(Transaction.parcel_id == parcel_id)
            .order_by(Transaction.occurred_on.desc(), Transaction.id.desc())
        ).all()
        return [_transaction(row) for row in rows]


def create_transaction(parcel_id: int, body: s.TransactionCreate) -> s.Transaction:
    """Apunta un ingreso o un gasto. Parcela inexistente: ``NotFoundError``.

    Que el importe sea positivo y la categoría no esté vacía ya lo comprueba el esquema
    ``TransactionCreate`` antes de llegar aquí.
    """
    with conexion.open_session() as session:
        _require_parcel(session, parcel_id)
        row = Transaction(
            parcel_id=parcel_id,
            kind=body.kind,
            category=body.category,
            amount=body.amount,
            occurred_on=body.occurred_on,
            description=body.description,
        )
        session.add(row)
        session.commit()
        return _transaction(row)


def _task(row: Task) -> s.Task:
    return s.Task(id=row.id, parcel_id=row.parcel_id, title=row.title, due_on=row.due_on, done=row.done)


def tasks(parcel_id: int, desde: date | None = None) -> list[s.Task]:
    """Tareas propias de la parcela por día. Con ``desde``: las pendientes (aunque sean de antes, se
    han quedado atrasadas) y las de ese día en adelante; las hechas de días pasados no."""
    with conexion.open_session() as session:
        q = select(Task).where(Task.parcel_id == parcel_id)
        if desde is not None:
            q = q.where(or_(Task.done == False, Task.due_on >= desde))  # noqa: E712
        rows = session.exec(q.order_by(Task.due_on, Task.id)).all()
        return [_task(row) for row in rows]


def create_task(parcel_id: int, body: s.TaskCreate, user_id: int) -> s.Task:
    """Apunta una tarea para ``due_on``. Parcela inexistente: ``NotFoundError``."""
    with conexion.open_session() as session:
        _require_parcel(session, parcel_id)
        row = Task(parcel_id=parcel_id, title=body.title.strip(), due_on=body.due_on, created_by=user_id)
        session.add(row)
        session.commit()
        return _task(row)


def task(task_id: int) -> s.Task | None:
    with conexion.open_session() as session:
        row = session.get(Task, task_id)
        return _task(row) if row else None


def update_task(task_id: int, done: bool) -> s.Task | None:
    with conexion.open_session() as session:
        row = session.get(Task, task_id)
        if row is None:
            return None
        row.done = done
        session.add(row)
        session.commit()
        return _task(row)


def delete_task(task_id: int) -> bool:
    with conexion.open_session() as session:
        row = session.get(Task, task_id)
        if row is None:
            return False
        session.delete(row)
        session.commit()
        return True


def balance(parcel_id: int) -> s.Balance:
    """Ingresos, gastos y saldo de la parcela, y el saldo de cada categoría.

    - ``by_category``: ingresos en positivo y gastos en negativo; si una categoría tiene de los
      dos, se compensan (p. ej. ``agua``: una devolución de 20 y un recibo de 100 dan -80).
    - Todo redondeado a 2 decimales (céntimos) AL FINAL: redondear cada sumando por separado
      acumularía errores.
    - Parcela inexistente o sin movimientos: todo a 0. Comprobar que la parcela existe es cosa
      de la API, como en el resto de consultas.
    """
    with conexion.open_session() as session:
        # Las sumas las hace la base de datos (una fila por tipo y categoría), en lugar de traer
        # todos los movimientos a Python para sumarlos.
        rows = session.exec(
            select(Transaction.kind, Transaction.category, func.sum(Transaction.amount))
            .where(Transaction.parcel_id == parcel_id)
            .group_by(Transaction.kind, Transaction.category)
        ).all()

    income = expense = 0.0
    by_category: dict[str, float] = {}
    for kind, category, total in rows:
        signed = total if kind == "income" else -total
        by_category[category] = by_category.get(category, 0.0) + signed
        if kind == "income":
            income += total
        else:
            expense += total
    return s.Balance(
        parcel_id=parcel_id,
        income=round(income, 2),
        expense=round(expense, 2),
        balance=round(income - expense, 2),
        by_category={category: round(value, 2) for category, value in sorted(by_category.items())},
    )


# ---------------------------------------------------------------------------------------
# Riegos programados
#
# Nada riega de verdad: un riego programado es un recordatorio con estado (``programado`` →
# ``hecho`` | ``cancelado``). Las reglas (que no se pisen, que la hora no haya pasado, que un riego
# cerrado no se reabra, ``is_due``) las aplica la API (``demeter/api/routes.py``); aquí solo se
# guarda y se consulta. ``DbIrrigationStore`` (al final) tiene los 4 métodos de ``IrrigationStore``
# (``demeter/services/riegos.py``) para que la API cambie la versión en memoria por esta.
# ---------------------------------------------------------------------------------------

_IRRIGATION_STATUSES = ("programado", "hecho", "cancelado")


def _irrigation(row: Irrigation) -> s.IrrigationPlan:
    # ``is_due`` no se guarda (depende de la hora actual): lo calcula la API al devolverlo.
    return s.IrrigationPlan(
        id=row.id,
        parcel_id=row.parcel_id,
        zone_id=row.zone_id,
        start_at=row.start_at,
        minutes=row.minutes,
        status=row.status,
        created_by=row.created_by,
        created_at=row.created_at,
        closed_at=row.closed_at,
        closed_by=row.closed_by,
    )


def _require_user(session: Session, user_id: int) -> None:
    # Igual que ``_require_parcel``: un ``NotFoundError`` claro en vez del error genérico de la
    # clave foránea de la base de datos.
    if session.get(User, user_id) is None:
        raise NotFoundError(f"El usuario {user_id} no existe")


def create_irrigation(
    parcel_id: int, zone_id: int | None, start_at: datetime, minutes: float, created_by: int
) -> s.IrrigationPlan:
    """Guarda un riego ``programado`` con ``created_at`` = ahora (UTC) y lo devuelve.

    - Parcela, usuario (``created_by``) o zona inexistentes: ``NotFoundError``. Una zona de OTRA
      parcela también cuenta como inexistente: la clave foránea sola no impediría guardarla.
    - ``minutes`` debe ser un número finito mayor que 0 (``ValueError``). El tope de 720 y que la
      hora no haya pasado ni esté a más de 30 días son reglas de la API.
    - ``start_at`` sin zona horaria se toma como UTC.
    - NO comprueba que se pise con otro riego: eso lo hace la API (``riegos.overlapping``).
    """
    if not (math.isfinite(minutes) and minutes > 0):
        raise ValueError(f"Los minutos deben ser mayores que 0: {minutes!r}")
    with conexion.open_session() as session:
        _require_parcel(session, parcel_id)
        _require_user(session, created_by)
        if zone_id is not None:
            zone = session.get(Zone, zone_id)
            if zone is None or zone.parcel_id != parcel_id:
                raise NotFoundError(f"La zona {zone_id} no existe en la parcela {parcel_id}")
        row = Irrigation(
            parcel_id=parcel_id, zone_id=zone_id, start_at=_as_utc(start_at),
            minutes=minutes, status="programado", created_by=created_by,
        )
        session.add(row)
        session.commit()
        return _irrigation(row)


def get_irrigation(plan_id: int) -> s.IrrigationPlan | None:
    """Un riego por su id, o ``None`` si no existe."""
    with conexion.open_session() as session:
        row = session.get(Irrigation, plan_id)
        return _irrigation(row) if row is not None else None


def list_irrigations(
    parcel_id: int, status: str | None = None, limit: int = 50, offset: int = 0
) -> tuple[list[s.IrrigationPlan], int]:
    """Los riegos de la parcela por hora de inicio (el más próximo primero). Devuelve ``(página, total)``.

    - ``status``: solo los de ese estado (``None`` = todos). Un estado desconocido lanza
      ``ValueError``.
    - ``total`` es cuántos cumplen el filtro SIN contar la paginación (la cabecera
      ``X-Total-Count`` de la API). Con ``limit <= 0`` la página va vacía pero ``total`` es el real;
      un ``offset`` negativo lanza ``ValueError``.
    - A igual hora de inicio, el id desempata, así la paginación no repite ni salta riegos.
    - Parcela inexistente o sin riegos: ``([], 0)``.
    """
    if status is not None and status not in _IRRIGATION_STATUSES:
        raise ValueError(f"Estado de riego no válido: {status!r}")
    if offset < 0:
        raise ValueError("offset no puede ser negativo")
    conditions = [Irrigation.parcel_id == parcel_id]
    if status is not None:
        conditions.append(Irrigation.status == status)
    with conexion.open_session() as session:
        total = session.exec(select(func.count()).select_from(Irrigation).where(*conditions)).one()
        if limit <= 0:
            return [], total  # en SQLite un LIMIT negativo significa "sin límite": se evita
        rows = session.exec(
            select(Irrigation)
            .where(*conditions)
            .order_by(Irrigation.start_at, Irrigation.id)
            .offset(offset)
            .limit(limit)
        ).all()
        return [_irrigation(row) for row in rows], total


def close_irrigation(
    plan_id: int, status: str, closed_at: datetime, closed_by: int
) -> s.IrrigationPlan | None:
    """Pasa un riego a ``hecho`` o ``cancelado`` guardando cuándo y quién. ``None`` si no existe.

    - ``status`` solo puede ser ``hecho`` o ``cancelado`` (``ValueError``); ``programado`` no es
      un cierre.
    - ``closed_by`` inexistente: ``NotFoundError``. ``closed_at`` sin zona se toma como UTC.
    - NO comprueba el estado anterior: cerrar uno ya cerrado lo sobrescribe. Que un riego cerrado
      no se reabra ni se cierre dos veces lo vigila la API antes de llamar aquí.
    """
    if status not in ("hecho", "cancelado"):
        raise ValueError(f"Un riego solo se cierra como hecho o cancelado: {status!r}")
    with conexion.open_session() as session:
        row = session.get(Irrigation, plan_id)
        if row is None:
            return None
        _require_user(session, closed_by)
        row.status = status
        row.closed_at = _as_utc(closed_at)
        row.closed_by = closed_by
        session.commit()
        return _irrigation(row)


class DbIrrigationStore:
    """Los 4 métodos de ``IrrigationStore`` (``demeter/services/riegos.py``) sobre la base de datos.

    Es solo un envoltorio de las funciones de arriba: así la API cambia de la versión en memoria a
    esta con una línea (``get_irrigation_store``) sin que el repositorio deje de ser funciones.
    """

    def create(self, parcel_id, zone_id, start_at, minutes, created_by):
        return create_irrigation(parcel_id, zone_id, start_at, minutes, created_by)

    def get(self, plan_id):
        return get_irrigation(plan_id)

    def list(self, parcel_id, status=None, limit=50, offset=0):
        return list_irrigations(parcel_id, status, limit, offset)

    def close(self, plan_id, status, closed_at, closed_by):
        return close_irrigation(plan_id, status, closed_at, closed_by)
# Usuarios: cambiar el nombre o el correo y borrar (gestión de usuarios)
#
# ``update_user`` no edita ``username`` ni ``email`` a propósito (son la identidad de la cuenta). Estas
# funciones lo hacen aparte, con las mismas reglas que ``create_user``: el correo en minúsculas, el
# nombre sin ``@`` y los dos únicos. Quién puede pedirlo (el propio usuario o un admin) y qué pasa con
# la verificación del correo lo decide la API.
# ---------------------------------------------------------------------------------------


def set_username(user_id: int, username: str) -> s.User | None:
    """Cambia el nombre de usuario. ``None`` si no existe; ``ValueError`` si está vacío o lleva ``@``;
    ``AlreadyExistsError`` si otro usuario ya lo usa."""
    username = username.strip()
    if not username or "@" in username:
        raise ValueError("El nombre de usuario no puede estar vacío ni llevar @")
    with conexion.open_session() as session:
        row = session.get(User, user_id)
        if row is None:
            return None
        _check_unique(session, user_id, username=username)
        row.username = username
        try:
            session.commit()
        except IntegrityError as error:
            raise AlreadyExistsError("Ya existe un usuario con ese username") from error
        return _user(row)


def set_email(user_id: int, email: str, email_verified: bool) -> s.User | None:
    """Cambia el correo (se guarda en minúsculas) y dice si queda verificado. ``None`` si no existe;
    ``ValueError`` si está vacío; ``AlreadyExistsError`` si otro usuario ya lo usa."""
    email = _normalize_email(email)
    if not email:
        raise ValueError("El correo no puede estar vacío")
    with conexion.open_session() as session:
        row = session.get(User, user_id)
        if row is None:
            return None
        _check_unique(session, user_id, email=email)
        row.email = email
        row.email_verified = email_verified
        try:
            session.commit()
        except IntegrityError as error:
            raise AlreadyExistsError("Ya existe un usuario con ese email") from error
        return _user(row)


def count_parcels_owned(user_id: int) -> int:
    """Cuántas parcelas (también las dadas de baja) pertenecen al usuario."""
    with conexion.open_session() as session:
        return session.exec(select(func.count()).select_from(Parcel).where(Parcel.owner_id == user_id)).one()


def delete_user(user_id: int) -> bool:
    """Borra un usuario **de verdad** (no se puede deshacer; para algo reversible, ``is_active``).

    ``True`` si lo borró, ``False`` si no existía. ``InUseError`` si es propietario de alguna parcela:
    primero hay que pasarla a otro dueño o borrarla, para no dejarla sin propietario. Si está en grupos,
    se le saca de ellos al borrarlo (una persona que ya no existe no puede ser miembro), salvo que sea el
    último administrador de alguno (``LastAdminError``: hay que nombrar a otro antes). También ``InUseError``
    si ha creado algún grupo (el grupo guarda quién lo creó) o si ha
    programado o cerrado algún riego (``irrigations.created_by`` / ``closed_by``): esos riegos
    apuntan a él y la base de datos no deja borrarlo. En ese caso lo que corresponde es darlo de
    baja (``is_active``), como en el resto del proyecto (decisión 24).
    """
    with conexion.open_session() as session:
        row = session.get(User, user_id)
        if row is None:
            return False
        owned = session.exec(select(func.count()).select_from(Parcel).where(Parcel.owner_id == user_id)).one()
        if owned:
            raise InUseError(f"El usuario es propietario de {owned} parcela(s)")
        # Primero se comprueba todo y después se borra: si algo falla, no se ha tocado nada.
        membresias = session.exec(select(GroupMember).where(GroupMember.user_id == user_id)).all()
        for m in membresias:
            if m.role == "admin" and _count_group_admins(session, m.group_id) <= 1:
                raise LastAdminError("Es el último administrador de un grupo: nombra a otro antes")
        creados = session.exec(select(func.count()).select_from(Group).where(Group.created_by == user_id)).one()
        if creados:
            raise InUseError(f"El usuario ha creado {creados} grupo(s)")
        # Los riegos guardan quién los programó y quién los cerró. Con las claves foráneas activas,
        # borrar a ese usuario fallaría con un error genérico de la base de datos; se avisa antes.
        irrigations = session.exec(
            select(func.count()).select_from(Irrigation)
            .where(or_(Irrigation.created_by == user_id, Irrigation.closed_by == user_id))
        ).one()
        if irrigations:
            raise InUseError(f"El usuario ha programado o cerrado {irrigations} riego(s)")
        for m in membresias:
            session.delete(m)
        session.delete(row)
        session.commit()
        return True


# ---------------------------------------------------------------------------------------
# Grupos y permisos (decisiones 39 a 43 de docs/modelo-datos.md)
#
# Quién puede hacer qué en una finca se CALCULA, no se guarda en ningún sitio:
#
# - Administrador de la plataforma (``users.role == 'admin'``): ``admin`` en todas las fincas.
# - Finca PERSONAL (sin grupo): su propietario es ``admin`` de ella; nadie más la ve.
# - Finca de un GRUPO: el rol que cada persona tiene en ese grupo; quien no está, no la ve.
# - Una cuenta dada de baja (``is_active`` falso) no tiene acceso a nada.
#
# TODAS las preguntas de permisos pasan por ``parcel_role`` o ``visible_parcels``, para que la regla viva
# en un solo sitio y no haya dos pantallas que la apliquen distinto. Quien no tiene acceso a una finca y
# quien pregunta por una finca que no existe reciben lo mismo (``None``): así la API puede contestar 404 en
# los dos casos y no revela qué fincas hay. El repositorio solo CALCULA; decidir qué hace cada rol (editar,
# solo mirar...) lo decide la API.
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class GroupRef:
    """Un grupo, lo mínimo para enseñarlo: su ``id`` y su nombre."""

    id: int
    name: str


@dataclass(frozen=True)
class ParcelAccess:
    """Qué papel tiene una persona en una finca y a qué grupo pertenece (``None`` = finca personal)."""

    parcel_id: int
    role: str
    group: GroupRef | None
    es_propietario: bool = False  # la finca es suya (la creó); en un grupo, el rol no lo dice


@dataclass(frozen=True)
class Membership:
    """Una persona dentro de un grupo, con su rol en él."""

    user_id: int
    username: str
    role: str


@dataclass(frozen=True)
class UserGroup:
    """Un grupo visto desde una persona: el grupo y el rol que ella tiene en él."""

    group: GroupRef
    role: str


def _active_user(session: Session, user_id: int) -> User | None:
    row = session.get(User, user_id)
    return row if row is not None and row.is_active else None


def _role_in_parcel(user: User, owner_id: int, group_id: int | None, member_role: str | None) -> str | None:
    """La regla de permisos, en una sola función (ver la cabecera de la sección)."""
    if user.role == "admin":
        return "admin"
    if group_id is None:
        return "admin" if owner_id == user.id else None
    return member_role


def _check_group_role(role: str) -> None:
    if role not in ROLES_DE_GRUPO:
        raise ValueError(f"Rol de grupo no válido: {role!r} (valen {', '.join(ROLES_DE_GRUPO)})")


def parcel_role(user_id: int, parcel_id: int) -> str | None:
    """El rol de la persona en la finca: ``'admin'``, ``'tecnico'``, ``'lector'`` o ``None`` (sin acceso).

    ``None`` vale igual para «la finca no existe», «no es tuya» y «tu cuenta está de baja»: la API contesta
    404 en los tres casos. Con la finca dada de baja devuelve el rol igualmente (``get_parcel`` también la
    devuelve): decidir si se enseña es cosa de quien llama.
    """
    with conexion.open_session() as session:
        user = _active_user(session, user_id)
        parcel = session.get(Parcel, parcel_id)
        if user is None or parcel is None:
            return None
        member = None
        if parcel.group_id is not None:
            member = session.get(GroupMember, (parcel.group_id, user_id))  # clave: (group_id, user_id)
        return _role_in_parcel(user, parcel.owner_id, parcel.group_id, member.role if member else None)


def parcel_group(parcel_id: int) -> GroupRef | None:
    """El grupo de la finca, o ``None`` si es personal o no existe."""
    with conexion.open_session() as session:
        row = session.exec(
            select(Group).join(Parcel, Parcel.group_id == Group.id).where(Parcel.id == parcel_id)
        ).first()
        return GroupRef(row.id, row.name) if row else None


def visible_parcels(user_id: int, include_inactive: bool = False) -> list[ParcelAccess]:
    """Las fincas que la persona puede ver, por orden de ``id``, con su rol y su grupo en una sola consulta.

    Es lo que necesita la lista de fincas: ``mi_rol`` y el grupo de cada una sin preguntar finca a finca.
    Por defecto solo las activas; con ``include_inactive=True`` también las dadas de baja (de entre las que
    puede ver: dar de baja no abre el acceso a las de otros). Si la cuenta no existe o está de baja, lista vacía.
    """
    with conexion.open_session() as session:
        user = _active_user(session, user_id)
        if user is None:
            return []
        query = (
            select(Parcel, Group, GroupMember.role)
            .select_from(Parcel)
            .outerjoin(Group, Group.id == Parcel.group_id)
            .outerjoin(GroupMember, and_(GroupMember.group_id == Parcel.group_id, GroupMember.user_id == user_id))
            .order_by(Parcel.id)
        )
        if not include_inactive:
            query = query.where(Parcel.is_active)
        if user.role != "admin":
            # Las personales mías, o las de un grupo en el que estoy (hay fila de miembro).
            query = query.where(or_(
                and_(Parcel.group_id.is_(None), Parcel.owner_id == user_id),
                GroupMember.user_id.is_not(None),
            ))
        return [
            ParcelAccess(
                parcel_id=parcel.id,
                role=_role_in_parcel(user, parcel.owner_id, parcel.group_id, member_role),
                group=GroupRef(group.id, group.name) if group is not None else None,
                es_propietario=parcel.owner_id == user_id,
            )
            for parcel, group, member_role in session.exec(query)
        ]


def visible_parcel_ids(user_id: int, include_inactive: bool = False) -> list[int]:
    """Los ``id`` de las fincas que la persona puede ver (ver ``visible_parcels``)."""
    return [a.parcel_id for a in visible_parcels(user_id, include_inactive)]


def group_role(user_id: int, group_id: int) -> str | None:
    """El rol de la persona EN EL GRUPO, o ``None`` si no está (o el grupo no existe, o la cuenta está de baja).

    Solo mira la pertenencia: no tiene en cuenta que sea administrador de la plataforma. Es lo que usa la API
    para decidir quién puede crear fincas en un grupo o gestionar sus miembros.
    """
    with conexion.open_session() as session:
        if _active_user(session, user_id) is None:
            return None
        member = session.get(GroupMember, (group_id, user_id))
        return member.role if member else None


def create_group(name: str, created_by: int) -> GroupRef:
    """Crea un grupo y a su creador como ``admin`` del grupo, en una sola transacción.

    Así no existe nunca un grupo sin administrador. ``name`` entre 1 y 100 caracteres (``ValueError``);
    creador inexistente: ``NotFoundError``. No hay nombre único: dos grupos pueden llamarse igual.
    """
    name = name.strip()
    if not 1 <= len(name) <= 100:
        raise ValueError("El nombre del grupo debe tener entre 1 y 100 caracteres")
    with conexion.open_session() as session:
        if session.get(User, created_by) is None:
            raise NotFoundError(f"No existe el usuario {created_by}")
        group = Group(name=name, created_by=created_by)
        session.add(group)
        session.flush()  # para que tenga ``id`` antes de crear la membresía
        session.add(GroupMember(group_id=group.id, user_id=created_by, role="admin"))
        session.commit()
        return GroupRef(group.id, group.name)


def get_group(group_id: int) -> GroupRef | None:
    """Un grupo, o ``None`` si no existe."""
    with conexion.open_session() as session:
        row = session.get(Group, group_id)
        return GroupRef(row.id, row.name) if row else None


def user_groups(user_id: int) -> list[UserGroup]:
    """Los grupos en los que está la persona, por orden de ``id``, con su rol en cada uno."""
    with conexion.open_session() as session:
        rows = session.exec(
            select(Group, GroupMember.role)
            .join(GroupMember, GroupMember.group_id == Group.id)
            .where(GroupMember.user_id == user_id)
            .order_by(Group.id)
        ).all()
        return [UserGroup(GroupRef(g.id, g.name), role) for g, role in rows]


def group_members(group_id: int) -> list[Membership]:
    """Quién está en el grupo y con qué rol, por orden de ``id`` de usuario. Grupo inexistente: lista vacía."""
    with conexion.open_session() as session:
        rows = session.exec(
            select(GroupMember.user_id, User.username, GroupMember.role)
            .join(User, User.id == GroupMember.user_id)
            .where(GroupMember.group_id == group_id)
            .order_by(GroupMember.user_id)
        ).all()
        return [Membership(uid, username, role) for uid, username, role in rows]


def _count_group_admins(session: Session, group_id: int) -> int:
    return session.exec(
        select(func.count()).select_from(GroupMember)
        .where(GroupMember.group_id == group_id, GroupMember.role == "admin")
    ).one()


def add_member(group_id: int, user_id: int, role: str) -> Membership:
    """Mete a una persona en el grupo con ese rol.

    ``ValueError`` si el rol no es ``admin``, ``tecnico`` o ``lector``; ``NotFoundError`` si el grupo o la
    persona no existen; ``AlreadyExistsError`` si ya está (para cambiarle el rol, ``set_member_role``).
    """
    _check_group_role(role)
    with conexion.open_session() as session:
        if session.get(Group, group_id) is None:
            raise NotFoundError(f"No existe el grupo {group_id}")
        user = session.get(User, user_id)
        if user is None:
            raise NotFoundError(f"No existe el usuario {user_id}")
        if session.get(GroupMember, (group_id, user_id)) is not None:
            raise AlreadyExistsError(f"{user.username} ya está en el grupo")
        session.add(GroupMember(group_id=group_id, user_id=user_id, role=role))
        session.commit()
        return Membership(user_id, user.username, role)


def set_member_role(group_id: int, user_id: int, role: str) -> Membership | None:
    """Cambia el rol de una persona DENTRO del grupo. ``None`` si no está en él.

    ``ValueError`` si el rol no vale. ``LastAdminError`` si es el último ``admin`` y se le baja de rol: antes
    hay que nombrar a otro. Dejarle el mismo rol no es un cambio y no da error.
    """
    _check_group_role(role)
    with conexion.open_session() as session:
        member = session.get(GroupMember, (group_id, user_id))
        if member is None:
            return None
        if member.role == "admin" and role != "admin" and _count_group_admins(session, group_id) <= 1:
            raise LastAdminError("El grupo debe conservar al menos un administrador")
        member.role = role
        session.commit()
        username = session.get(User, user_id).username
        return Membership(user_id, username, member.role)


@dataclass(frozen=True)
class Invitation:
    """Una invitación vigente a un grupo (lo que ve un admin del grupo)."""

    id: int
    group_id: int
    code: str
    role: str
    email: str | None
    created_at: datetime
    expires_at: datetime


INVITATION_DAYS = 7


def _invitation(row: GroupInvitation) -> Invitation:
    return Invitation(row.id, row.group_id, row.code, row.role, row.email, _as_utc(row.created_at), _as_utc(row.expires_at))


def _usable(row: GroupInvitation | None, now: datetime) -> bool:
    """Vigente: existe, no se ha usado, no se ha anulado y no ha caducado."""
    # Se mira ``accepted_at`` y no ``accepted_by``: este se queda vacío (SET NULL) si se borra la cuenta de quien
    # la aceptó, y una invitación ya gastada no puede volver a valer.
    return (row is not None and row.accepted_at is None and row.revoked_at is None
            and _as_utc(row.expires_at) > now)


def create_invitation(group_id: int, created_by: int, role: str, email: str | None = None,
                      days: int = INVITATION_DAYS) -> Invitation:
    """Crea una invitación de un solo uso al grupo con ese rol y un código imposible de adivinar.

    ``email`` (opcional) la ata a esa cuenta: solo quien tenga ese correo podrá aceptarla. ``ValueError`` si el
    rol no vale; ``NotFoundError`` si el grupo no existe. Quién puede invitar (admin del grupo) lo decide la API.
    """
    _check_group_role(role)
    email = email.strip().lower() if email and email.strip() else None
    with conexion.open_session() as session:
        if session.get(Group, group_id) is None:
            raise NotFoundError(f"No existe el grupo {group_id}")
        now = datetime.now(timezone.utc)
        row = GroupInvitation(group_id=group_id, code=secrets.token_urlsafe(16), role=role, email=email,
                              created_by=created_by, created_at=now, expires_at=now + timedelta(days=days))
        session.add(row)
        session.commit()
        session.refresh(row)
        return _invitation(row)


def group_invitations(group_id: int) -> list[Invitation]:
    """Las invitaciones vigentes del grupo (sin usar, sin anular y sin caducar), las más nuevas primero."""
    now = datetime.now(timezone.utc)
    with conexion.open_session() as session:
        rows = session.exec(select(GroupInvitation).where(GroupInvitation.group_id == group_id)
                            .order_by(GroupInvitation.id.desc())).all()
        return [_invitation(r) for r in rows if _usable(r, now)]


def revoke_invitation(group_id: int, invitation_id: int) -> bool:
    """Anula una invitación vigente del grupo. ``False`` si no existe, es de otro grupo o ya no estaba vigente."""
    now = datetime.now(timezone.utc)
    with conexion.open_session() as session:
        row = session.get(GroupInvitation, invitation_id)
        if row is None or row.group_id != group_id or not _usable(row, now):
            return False
        row.revoked_at = now
        session.add(row)
        session.commit()
        return True


def accept_invitation(code: str, user_id: int) -> tuple[GroupRef, str]:
    """La persona entra en el grupo de la invitación con su rol. Devuelve ``(grupo, rol)``.

    Todo en una transacción: el código se gasta y la persona entra a la vez (dos intentos a la vez no la usan dos
    veces). ``NotFoundError`` si el código no existe, caducó, se anuló, ya se usó, o está atado a otro correo (un
    mismo mensaje para todo: no se le dice a nadie por qué). ``AlreadyExistsError`` si ya está en el grupo (la
    invitación no se gasta). La verificación del correo de quien acepta la comprueba la API.
    """
    now = datetime.now(timezone.utc)
    with conexion.open_session() as session:
        user = _active_user(session, user_id)
        row = session.exec(select(GroupInvitation).where(GroupInvitation.code == code)).first()
        if user is None or not _usable(row, now) or (row.email and row.email != (user.email or "").lower()):
            raise NotFoundError("Invitación no válida")
        if session.get(GroupMember, (row.group_id, user_id)) is not None:
            raise AlreadyExistsError("Ya estás en ese grupo")
        row.accepted_by, row.accepted_at = user_id, now
        session.add(row)
        session.add(GroupMember(group_id=row.group_id, user_id=user_id, role=row.role))
        group = session.get(Group, row.group_id)
        session.commit()
        return GroupRef(group.id, group.name), row.role


@dataclass(frozen=True)
class PendingInvitation:
    """Una invitación vigente dirigida a mi correo: lo que ve quien la recibe en la app (sin SMTP)."""

    id: int
    group_id: int
    group_name: str
    code: str
    role: str
    invited_by: str
    expires_at: datetime


def pending_invitations_for(user_id: int) -> list[PendingInvitation]:
    """Las invitaciones vigentes atadas al correo de esta cuenta, las más nuevas primero.

    Es la «bandeja de entrada» de la app: como Demeter no envía correos, una invitación hecha con el correo (o el
    usuario) de alguien le llega aquí. Las invitaciones sin correo (solo enlace) no aparecen: no van a nadie.
    """
    now = datetime.now(timezone.utc)
    with conexion.open_session() as session:
        user = _active_user(session, user_id)
        if user is None or not user.email:
            return []
        rows = session.exec(select(GroupInvitation).where(GroupInvitation.email == user.email.lower())
                            .order_by(GroupInvitation.id.desc())).all()
        out = []
        for r in rows:
            if not _usable(r, now) or session.get(GroupMember, (r.group_id, user_id)) is not None:
                continue
            group, by = session.get(Group, r.group_id), session.get(User, r.created_by)
            out.append(PendingInvitation(r.id, r.group_id, group.name if group else "", r.code, r.role,
                                         by.username if by else "", _as_utc(r.expires_at)))
        return out


def decline_invitation(invitation_id: int, user_id: int) -> bool:
    """«Rechazar»: anula una invitación vigente dirigida a mi correo. ``False`` si no existe o no es mía."""
    now = datetime.now(timezone.utc)
    with conexion.open_session() as session:
        user = _active_user(session, user_id)
        row = session.get(GroupInvitation, invitation_id)
        if (user is None or not user.email or not _usable(row, now)
                or row.email != user.email.lower()):
            return False
        row.revoked_at = now
        session.add(row)
        session.commit()
        return True


def remove_member(group_id: int, user_id: int) -> bool:
    """Saca a una persona del grupo. ``False`` si no estaba. ``LastAdminError`` si es el último ``admin``.

    No toca las fincas: siguen siendo del grupo (y la persona deja de verlas), también las que ella creó.
    """
    with conexion.open_session() as session:
        member = session.get(GroupMember, (group_id, user_id))
        if member is None:
            return False
        if member.role == "admin" and _count_group_admins(session, group_id) <= 1:
            raise LastAdminError("El grupo debe conservar al menos un administrador")
        session.delete(member)
        session.commit()
        return True
