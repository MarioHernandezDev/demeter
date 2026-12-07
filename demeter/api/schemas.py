"""Contrato de la API de Demeter: todos los esquemas de entrada y salida (A1, issue #20).

Es el «idioma común» entre la API y la interfaz. Para lo que ya existía, los nombres y
la forma JSON son los de ``demeter/state/types.py`` (el contrato de la interfaz, C1):
si ese fichero ya tiene un campo, aquí se llama igual. Los campos nuevos son opcionales
o van en modelos nuevos, de modo que la interfaz actual (cuyos ``from_api`` ignoran las
claves que no conocen) sigue funcionando sin tocar nada.

Reglas generales:
- Fechas y horas: ISO 8601 en UTC, con ``Z`` al final (``2026-11-16T10:02:00Z``).
- Coordenadas: latitud/longitud (WGS84). En GeoJSON el orden es ``[longitud, latitud]``.
- Superficies en m², volúmenes en litros, importes en euros.
- Los ids de sensor son texto (``"t001"``, formato del reto); el resto de ids son enteros.
"""

from datetime import date, datetime, timezone
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_serializer, model_serializer, model_validator

# --------------------------------------------------------------------------------------
# Listas cerradas
# --------------------------------------------------------------------------------------

Role = Literal["admin", "tecnico", "lector"]
# Los cuatro primeros son los del reto y de la interfaz. ``nivel_deposito`` es nuevo:
# el nivel de un depósito se trata como un sensor más (decisión del modelo de datos).
# ``ph`` (#178) es la acidez del suelo, de 0 a 14, sin unidad física: su unidad es «pH».
SensorType = Literal[
    "temperatura", "humedad_suelo", "luminosidad", "humedad_ambiente", "nivel_deposito", "ph"
]
AlertType = Literal["LOW", "HIGH", "OFFLINE"]
SensorStatus = Literal["ok", "LOW", "HIGH", "offline", "sin_datos"]
ZoneType = Literal["crop", "no_crop"]
ZoneKind = Literal["cultivo", "arboles", "invernadero"]  # qué hay en una zona de cultivo (fase 9c)
WaterSource = Literal["deposito", "red"]  # depósito o balsa propios, o agua de red (pública o regantes)
SoilType = Literal["arenoso", "franco", "arcilloso"]  # tipo de suelo de la finca (issue #128)
# ``wall``: muro de bancal (LineString, ``height_m`` = su altura). Lo guarda el gemelo digital junto con
# los ``terrace`` (Polygon, ``height_m`` = cota de la plataforma sobre el bancal más bajo).
# ``greenhouse``: invernadero (Polygon, ``height_m`` = altura a la cumbrera, ``subtype`` = su tipo) y
# ``pipe``: tubería de riego (LineString, ``subtype`` = principal | lateral). Editor de la finca, fase 6.
ElementType = Literal["tree", "terrace", "path", "wall", "greenhouse", "pipe"]
TransactionKind = Literal["income", "expense"]


# --------------------------------------------------------------------------------------
# Geometría (GeoJSON)
# --------------------------------------------------------------------------------------


class Polygon(BaseModel):
    """Polígono GeoJSON. ``coordinates[0]`` es el anillo exterior: ``[[lon, lat], ...]``."""

    type: Literal["Polygon"] = "Polygon"
    coordinates: list[list[list[float]]] = Field(min_length=1)


class Geometry(BaseModel):
    """Forma de un elemento del terreno: punto (árbol), línea (camino) o polígono (bancal)."""

    type: Literal["Point", "LineString", "Polygon"]
    coordinates: Any


# --------------------------------------------------------------------------------------
# Autenticación y usuarios (A3, issue #21)
# --------------------------------------------------------------------------------------


class LoginRequest(BaseModel):
    """Cuerpo de ``POST /api/auth/login``."""

    username: str = Field(min_length=1)
    password: str = Field(min_length=1)


class User(BaseModel):
    """Usuario con sesión iniciada (sin contraseña)."""

    id: int
    username: str
    role: Role = "tecnico"
    is_active: bool = True
    email: Optional[str] = None
    email_verified: bool = False
    # «Quiero ser técnico»: lo pide quien se registra; no cambia su rol (sigue siendo lector) hasta que un admin
    # lo apruebe (cambiando el rol, que cierra la solicitud) o la descarte. ``None`` = sin solicitud.
    requested_role: Optional[Literal["tecnico"]] = None


class LoginResponse(BaseModel):
    """Respuesta de ``POST /api/auth/login``."""

    access_token: str
    token_type: str = "bearer"
    user: Optional[User] = None


class AuthConfig(BaseModel):
    """Qué formas de entrar ofrece este servidor. ``GET /api/auth/config`` (público): la interfaz lo
    lee para enseñar u ocultar «Crear cuenta» y «Entrar con Google»."""

    registration_enabled: bool
    google_enabled: bool
    google_client_id: Optional[str] = None  # el de la app en Google Cloud (no es secreto)


class RegisterRequest(BaseModel):
    """Cuerpo de ``POST /api/auth/register``. La cuenta nueva es ``lector``: un admin la sube de rol."""

    username: str = Field(pattern=r"^[A-Za-z0-9_.-]{3,30}$")  # se guarda en minúsculas
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=72)  # bcrypt solo lee 72 bytes
    # Opcional: avisa al admin de que quiere ser técnico. No concede nada: la cuenta es lector igualmente.
    requested_role: Optional[Literal["tecnico"]] = None


class RegisterResult(BaseModel):
    """Respuesta de ``POST /api/auth/register``. **Siempre la misma**, exista o no ya el correo, para no
    revelar qué correos tienen cuenta."""

    message: str


class GoogleLoginRequest(BaseModel):
    """Cuerpo de ``POST /api/auth/google``: el «ID token» que da el botón de Google."""

    id_token: str = Field(min_length=10, max_length=4000)


class UserCreate(BaseModel):
    """Cuerpo de ``POST /api/users`` (solo admin)."""

    username: str = Field(min_length=1, pattern=r"^[^@\s]+$")  # sin «@»: un texto con «@» es un correo
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    password: str = Field(min_length=8, max_length=72)  # bcrypt solo lee 72 bytes
    role: Role = "tecnico"


class UserUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/users/{id}`` (solo admin). Solo cambia lo enviado. Dar de baja no borra
    al usuario (para eso, ``DELETE``). Un correo cambiado por un admin queda verificado."""

    role: Optional[Role] = None
    is_active: Optional[bool] = None
    username: Optional[str] = Field(default=None, min_length=1, max_length=60, pattern=r"^[^@\s]+$")
    email: Optional[str] = Field(default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)
    # Solo se admite ``null`` (descartar la solicitud de rol sin cambiar el rol). Para aprobarla basta cambiar ``role``:
    # la solicitud se cierra sola. Mandar ``"tecnico"`` aquí es 422: las solicitudes las crea quien se registra.
    requested_role: Optional[Literal["tecnico"]] = None


class ProfileUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/users/me``: cambiar el propio nombre de usuario o correo."""

    username: Optional[str] = Field(default=None, pattern=r"^[A-Za-z0-9_.-]{3,30}$")
    email: Optional[str] = Field(default=None, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)


class ProfileResult(BaseModel):
    """Respuesta de ``PATCH /api/users/me``: el nombre y el correo se cambian al momento."""

    user: User


class PasswordChange(BaseModel):
    """Cuerpo de ``POST /api/users/me/password``."""

    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=8, max_length=72)  # bcrypt solo lee 72 bytes


class DeleteAccount(BaseModel):
    """Cuerpo de ``DELETE /api/users/me``: con contraseña si la cuenta tiene; si solo entra con Google,
    escribir el propio nombre de usuario para confirmar."""

    password: Optional[str] = Field(default=None, max_length=200)
    confirm: Optional[str] = Field(default=None, max_length=100)


class MessageResult(BaseModel):
    message: str


# --------------------------------------------------------------------------------------
# Parcelas, sensores y lecturas
# --------------------------------------------------------------------------------------


class Parcel(BaseModel):
    """Parcela o finca. ``GET /api/parcels``."""

    id: int
    name: str
    location: str = ""
    crop: Optional[str] = None
    latitude: Optional[float] = None
    longitude: Optional[float] = None
    area_m2: Optional[float] = None
    is_active: bool = True  # False = dada de baja (solo la ve un admin)
    water_source: WaterSource = "deposito"  # de dónde sale el agua de riego
    soil_type: SoilType = "franco"  # cambia cuándo y cuánto se riega (issue #128)
    # Qué puede hacer quien pregunta sobre esta finca (por finca, no por cuenta: con grupos, una misma persona puede
    # ser admin en una y lector en otra). Por defecto lo mínimo; la API lo rellena según la cuenta que consulta.
    mi_rol: Literal["admin", "tecnico", "lector"] = "lector"
    puede_editar: bool = False  # admin y técnico; el lector solo ve
    grupo_id: Optional[int] = None  # grupo al que pertenece la finca (None = personal)
    grupo_nombre: Optional[str] = None
    es_propietario: bool = False  # la finca es de quien consulta (la creó); solo él puede pasarla a un grupo


class Group(BaseModel):
    """Un grupo de ``GET /api/groups`` con el rol de quien pregunta en él."""

    id: int
    name: str
    mi_rol: Literal["admin", "tecnico", "lector"]
    puede_crear_fincas: bool  # admin y técnico del grupo pueden crearle fincas


class GroupCreate(BaseModel):
    """Cuerpo de ``POST /api/groups``: quien lo crea queda como admin del grupo."""

    name: str = Field(min_length=1, max_length=100)


class GroupMemberOut(BaseModel):
    """Una persona del grupo con su rol en él. El correo solo lo ve un admin del grupo."""

    user_id: int
    username: str
    role: Literal["admin", "tecnico", "lector"]
    email: Optional[str] = None


class GroupDetail(Group):
    """``GET /api/groups/{id}``: el grupo, mi rol y quién está dentro."""

    members: list[GroupMemberOut]


class ParcelGroupUpdate(BaseModel):
    """Cuerpo de ``PUT /api/parcels/{id}/group``: a qué grupo pasa una finca personal."""

    group_id: int = Field(ge=1)


class GroupMemberUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/groups/{id}/members/{user_id}``."""

    role: Literal["admin", "tecnico", "lector"]


class InvitationCreate(BaseModel):
    """Cuerpo de ``POST /api/groups/{id}/invitations``."""

    role: Literal["admin", "tecnico", "lector"] = "tecnico"
    email: Optional[str] = Field(default=None, max_length=254, description="Si se da, solo esa cuenta puede aceptarla")
    username: Optional[str] = Field(default=None, max_length=100,
                                    description="Alternativa al correo: el usuario de una cuenta que ya existe")


class Invitation(BaseModel):
    """Una invitación vigente: el ``code`` (de un solo uso) y el enlace para aceptarla."""

    id: int
    code: str
    url: str
    role: Literal["admin", "tecnico", "lector"]
    email: Optional[str] = None
    created_at: datetime
    expires_at: datetime


class PendingInvitation(BaseModel):
    """Una invitación que he recibido (llega a la app, no por correo)."""

    id: int
    group_id: int
    group_name: str
    code: str
    role: Literal["admin", "tecnico", "lector"]
    invited_by: str
    expires_at: datetime


class InvitationAccept(BaseModel):
    code: str = Field(min_length=1, max_length=100)


class ParcelCreate(BaseModel):
    """Cuerpo de ``POST /api/parcels`` (pantalla «Añadir parcela»: se dibuja el borde y listo).

    Con ``boundary`` el centro (latitud y longitud) y los m² los calcula el servidor. Sin
    contorno hay que dar el centro. El propietario es quien la crea. El nombre no puede repetirse
    entre las parcelas activas del mismo propietario (409). Con ``group_id`` la finca es del grupo (hay que ser
    admin o técnico en él); sin él es personal.
    """

    name: str = Field(min_length=1, max_length=100)
    location: str = Field(min_length=1, max_length=100)  # municipio o paraje
    crop: str = Field(min_length=1, max_length=60)
    boundary: Optional[Polygon] = None
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    group_id: Optional[int] = Field(default=None, ge=1, description="Grupo al que pertenece la finca (sin él, es personal)")

    @model_validator(mode="after")
    def _centre_or_boundary(self):
        self.name, self.location, self.crop = (x.strip() for x in (self.name, self.location, self.crop))
        if not (self.name and self.location and self.crop):
            raise ValueError("name, location y crop no pueden estar vacíos")
        if self.boundary is None and (self.latitude is None or self.longitude is None):
            raise ValueError("hace falta el contorno (boundary) o el centro (latitude y longitude)")
        return self


class ParcelDelete(BaseModel):
    """Cuerpo de ``DELETE /api/parcels/{id}``: el nombre de la parcela, escrito para confirmar que se quiere
    borrar para siempre (sin mirar mayúsculas ni espacios de los extremos)."""

    confirm: str = Field(min_length=1, max_length=100)


class ParcelFootprint(BaseModel):
    """Lo que se perdería al borrar una parcela (``GET /api/parcels/{id}/delete-preview``)."""

    parcel_id: int
    name: str
    sensors: int = 0
    readings: int = 0
    alerts: int = 0
    irrigations: int = 0
    elements: int = 0
    zones: int = 0
    tanks: int = 0
    transactions: int = 0


class ParcelUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/parcels/{id}`` (solo admin). Dar de baja no borra nada.

    Al desactivar una parcela se desactivan también todos sus sensores, y al reactivarla se
    reactivan todos (decisión cerrada con David).
    """

    is_active: bool


class WaterSourceUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/parcels/{id}/water-source``."""

    water_source: WaterSource


class SoilTypeUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/parcels/{id}/soil-type``."""

    soil_type: SoilType


class ParcelDetail(Parcel):
    """Parcela con su contorno. ``GET /api/parcels/{id}``."""

    boundary: Optional[Polygon] = None


class Sensor(BaseModel):
    """Sensor de una parcela. ``GET /api/parcels/{id}/sensors``.

    Los umbrales pueden ser ``null`` si ese lado no tiene umbral.
    """

    id: str  # p. ej. "t001"
    parcel_id: int
    type: SensorType
    unit: str  # "ºC", "%", "klx"
    description: str = ""
    threshold_low: Optional[float] = None
    threshold_high: Optional[float] = None
    latitude: Optional[float] = None  # dónde está instalado (necesario para dibujarlo en el 3D)
    longitude: Optional[float] = None
    is_active: bool = True


class SensorCreate(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/sensors``: dar de alta un sensor a mano desde la lista.

    El código (``h004``…), la unidad y, si no se dan, los umbrales salen del catálogo
    (``demeter/services/sensores_catalogo.py``)."""

    type: SensorType
    description: str = Field(default="", max_length=100)  # dónde está o cómo se llama («Bancal 3»)
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    threshold_low: Optional[float] = Field(default=None, allow_inf_nan=False)
    threshold_high: Optional[float] = Field(default=None, allow_inf_nan=False)


class SensorUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/sensors/{id}``. Solo se cambian los campos enviados.

    Cambiar umbrales y colocar el sensor en el mapa (latitud/longitud): admin o tecnico (el lector, 403).
    Un campo ausente no se toca; un campo con ``null`` lo deja vacío (así se quita un umbral).
    ``is_active`` no admite ``null``. ``description`` es el nombre del sensor («Bancal 1 norte», hasta 100
    caracteres): ``null`` o vacío lo deja sin nombre.
    """

    description: Optional[str] = Field(default=None, max_length=100)
    threshold_low: Optional[float] = Field(default=None, allow_inf_nan=False)
    threshold_high: Optional[float] = Field(default=None, allow_inf_nan=False)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    is_active: Optional[bool] = None


def iso_segundos(fecha: datetime) -> str:
    """``2025-10-10T12:34:56Z``: UTC, al segundo y con ``Z``, como el ejemplo del reto."""
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Reading(BaseModel):
    """Una lectura. Formato de ``GET /api/sensors/{sensor_id}/data`` dado por el reto::

        {"sensor_id": "t001", "timestamp": "2025-10-10T12:34:56Z", "type": "temperatura",
         "value": 23.7, "unit": "ºC"}

    El orden de los campos y el ``timestamp`` al segundo en UTC son los del ejemplo.
    """

    sensor_id: str
    timestamp: datetime
    type: str = ""
    value: float
    unit: str = ""
    # % de batería del sensor (0 a 100) si la mandó con la lectura (#178). Si no, no sale en el JSON:
    # quien consume el formato del reto sigue viendo exactamente los cinco campos de siempre.
    battery: Optional[float] = None

    @field_serializer("timestamp")
    def _timestamp(self, fecha: datetime) -> str:
        return iso_segundos(fecha)

    @model_serializer(mode="wrap")
    def _sin_bateria_vacia(self, normal):
        datos = normal(self)
        if datos.get("battery") is None:
            datos.pop("battery", None)
        return datos


HistoryRange = Literal["24h", "7d", "30d"]


class HistoryPoint(BaseModel):
    """Un tramo del histórico: de ``time`` a ``time + bucket_minutes``."""

    time: datetime
    min: float
    avg: float
    max: float
    count: int  # lecturas que cayeron en el tramo


class HistorySummary(BaseModel):
    """Mínimo, media y máximo de todo el rango, con cuántas lecturas hay."""

    min: float
    avg: float
    max: float
    count: int


class SensorHistory(BaseModel):
    """Histórico agregado de un sensor. ``GET /api/sensors/{id}/history?range=24h|7d|30d``.

    ``points`` va de antiguo a reciente y **sin los tramos vacíos**: un hueco entre dos puntos es
    un hueco en los datos y la gráfica debe dibujarlo como tal. ``summary`` es ``null`` si no hay
    lecturas. Los umbrales van incluidos para dibujar las líneas de límite.
    """

    sensor_id: str
    type: str = ""
    unit: str = ""
    range: HistoryRange
    since: datetime
    until: datetime
    bucket_minutes: int
    threshold_low: Optional[float] = None
    threshold_high: Optional[float] = None
    points: list[HistoryPoint] = Field(default_factory=list)
    summary: Optional[HistorySummary] = None


class ReadingIn(BaseModel):
    """Cuerpo de ``POST /api/sensors/{sensor_id}/data`` (ingesta, cabecera ``X-API-Key``).

    ``timestamp`` es opcional: una placa sin reloj no lo envía y el servidor pone la hora de
    llegada. Una fecha sin zona horaria se toma como UTC.
    """

    model_config = ConfigDict(allow_inf_nan=False)

    timestamp: Optional[datetime] = None
    value: float
    # % de batería del sensor, opcional (#178): quien no la manda, no se entera. Fuera de 0-100, 422.
    battery: Optional[float] = Field(default=None, ge=0, le=100)


class ReadingPoint(BaseModel):
    """Una lectura del histórico: aquí la hora es obligatoria."""

    model_config = ConfigDict(allow_inf_nan=False)

    timestamp: datetime
    value: float


class ReadingBatchIn(BaseModel):
    """Cuerpo de ``POST /api/sensors/{sensor_id}/data/batch`` (carga de histórico)."""

    readings: list[ReadingPoint] = Field(min_length=1, max_length=1000)


class BatchResult(BaseModel):
    """Respuesta de la carga de histórico: ``received = stored + duplicates``."""

    sensor_id: str
    received: int
    stored: int
    duplicates: int


class IngestSensor(BaseModel):
    """Un sensor al que se puede mandar lecturas. Solo lo que necesita quien emite."""

    id: str  # el código al que se manda: «h004»
    type: SensorType
    unit: str
    description: str = ""
    threshold_low: Optional[float] = None
    threshold_high: Optional[float] = None


class IngestParcel(BaseModel):
    """Una finca activa con sus sensores activos."""

    id: int
    name: str
    location: str = ""
    crop: Optional[str] = None
    sensors: list[IngestSensor] = Field(default_factory=list)


class IngestCatalog(BaseModel):
    """Respuesta de ``GET /api/ingest/sensors``: a qué se puede mandar lecturas."""

    parcels: list[IngestParcel] = Field(default_factory=list)


class IngestResult(BaseModel):
    """Respuesta de la ingesta. ``duplicate`` es verdadero si esa lectura ya existía (se ignora)."""

    sensor_id: str
    timestamp: datetime
    stored: bool
    duplicate: bool = False

    @field_serializer("timestamp")
    def _timestamp(self, fecha: datetime) -> str:
        return iso_segundos(fecha)


# --------------------------------------------------------------------------------------
# Alertas y dashboard
# --------------------------------------------------------------------------------------


class Alert(BaseModel):
    """Alerta abierta por el motor de alertas (reglas en ``docs/alertas-contrato.md``).

    Dos ejes independientes: activa/resuelta (``resolved_at``, lo decide el sistema) y
    sin leer/leída (``acknowledged``, lo decide la persona).
    """

    id: int
    sensor_id: str
    timestamp: datetime  # cuándo se abrió
    type: AlertType
    message: str
    acknowledged: bool = False
    resolved_at: Optional[datetime] = None  # nulo = sigue activa
    value: Optional[float] = None  # lectura que la abrió (nulo en OFFLINE)
    threshold: Optional[float] = None  # umbral vigente en ese momento (nulo en OFFLINE)


class AckAllResult(BaseModel):
    """Respuesta de ``POST /api/alerts/ack-all``: cuántas alertas se marcaron como leídas."""

    updated: int


class AlertUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/alerts/{id}``: marcar una alerta como vista (o no)."""

    acknowledged: bool


class SensorSnapshot(BaseModel):
    """Un sensor con su última lectura: cada tarjeta del dashboard."""

    sensor: Sensor
    last: Optional[Reading] = None
    status: SensorStatus = "sin_datos"
    recent: list[float] = Field(default_factory=list)  # últimos 20 valores, de antiguo a reciente
    # El umbral con el que se calculó ``status``: el del sensor si es propio, y si no el rango del cultivo
    # plantado donde está (#176). ``sensor.threshold_*`` sigue siendo lo guardado en el sensor.
    effective_low: Optional[float] = None
    effective_high: Optional[float] = None
    threshold_source: Literal["sensor", "cultivo"] = "sensor"


WeatherCondition = Literal["sun", "partly", "cloud", "fog", "drizzle", "rain", "snow", "storm"]


class WeatherNow(BaseModel):
    """Tiempo actual en la parcela."""

    temperature_c: float
    humidity_pct: float
    wind_kmh: float
    rain_mm: float
    description: str = ""
    condition: Optional[WeatherCondition] = None  # para elegir el icono; nulo si no se conoce


class WeatherHour(BaseModel):
    """Previsión para una hora concreta."""

    time: datetime
    temperature_c: float
    rain_probability_pct: float
    rain_mm: float


_Day = date  # ``date: date`` dentro de la clase taparía el tipo con el nombre del campo


class WeatherDay(BaseModel):
    """Previsión de un día entero (día **local** de la parcela, no UTC)."""

    date: _Day
    temperature_max_c: float
    temperature_min_c: float
    rain_probability_pct: float  # la máxima del día
    rain_mm: float  # lo que se espera que caiga en el día
    description: str = ""
    condition: Optional[WeatherCondition] = None


class Weather(BaseModel):
    """Clima real de la parcela y previsión. ``GET /api/parcels/{id}/weather``.

    ``forecast`` es hora a hora (24 h) y ``daily`` día a día (7 días, empezando hoy): la primera
    sirve para el riego y las gráficas; la segunda, para la tarjeta «7 días» del panel.
    """

    parcel_id: int
    updated_at: datetime  # cuándo se descargó de Open-Meteo
    current: WeatherNow
    forecast: list[WeatherHour] = Field(default_factory=list)
    daily: list[WeatherDay] = Field(default_factory=list)
    source: str = "Open-Meteo"
    # true: no se pudo actualizar y son los últimos datos que hubo (hasta 48 h). Se enseña con
    # ``updated_at`` («actualizado hace…») y solo con las horas y días que aún no han pasado.
    stale: bool = False


class Tank(BaseModel):
    """Depósito de agua. El nivel sale del último valor de su sensor ``nivel_deposito``."""

    id: int
    parcel_id: int
    name: str
    capacity_l: float
    level_sensor_id: Optional[str] = None
    level_pct: Optional[float] = None
    available_l: Optional[float] = None  # capacity_l * level_pct / 100
    latitude: Optional[float] = None
    longitude: Optional[float] = None


class WaterShare(BaseModel):
    """Parte del agua disponible que se propone para una zona."""

    zone_id: int
    zone_name: str
    liters: float
    share_pct: float
    reason: str = ""


class TankCreate(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/tanks``: un depósito o balsa con su tamaño."""

    name: str = Field(default="Depósito", min_length=1, max_length=60)
    capacity_l: float = Field(gt=0, le=100_000_000, allow_inf_nan=False)  # hasta 100 000 m³ (una balsa grande)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    level_sensor_id: Optional[str] = None  # su sensor «Nivel de depósito» (``d004``), de la misma parcela


class TankUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/tanks/{id}``. Solo se cambian los campos enviados; ``level_sensor_id``
    a ``null`` lo deja sin sensor."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=60)
    capacity_l: Optional[float] = Field(default=None, gt=0, le=100_000_000, allow_inf_nan=False)
    latitude: Optional[float] = Field(default=None, ge=-90, le=90)
    longitude: Optional[float] = Field(default=None, ge=-180, le=180)
    level_sensor_id: Optional[str] = None


class WaterSummary(BaseModel):
    """Agua disponible de una parcela. ``GET /api/parcels/{id}/water``."""

    parcel_id: int
    total_capacity_l: float
    available_l: float
    level_pct: float
    tanks: list[Tank] = Field(default_factory=list)
    distribution: list[WaterShare] = Field(default_factory=list)  # propuesta de reparto
    water_source: WaterSource = "deposito"  # con ``red`` no hay límite de agua guardada


class DashboardSummary(BaseModel):
    """Respuesta de ``GET /api/dashboard``: último valor por sensor y alertas abiertas.

    ``weather`` y ``water`` son nuevos y opcionales: la interfaz actual los ignora.
    """

    parcel: Parcel
    sensors: list[SensorSnapshot] = Field(default_factory=list)
    alerts: list[Alert] = Field(default_factory=list)
    unread_alerts: int = 0
    updated_at: datetime
    weather: Optional[Weather] = None
    water: Optional[WaterSummary] = None


# --------------------------------------------------------------------------------------
# Terreno 3D
# --------------------------------------------------------------------------------------


class Zone(BaseModel):
    """Parte de una parcela: de cultivo o de no cultivo."""

    id: int
    parcel_id: int
    name: str
    type: ZoneType
    crop: Optional[str] = None
    boundary: Polygon
    area_m2: Optional[float] = None  # lo calcula el servidor a partir del contorno
    kind: Optional[ZoneKind] = None  # cultivo | arboles | invernadero (vacío en las de antes)


class CropSummary(BaseModel):
    """Un cultivo del catálogo, lo justo para elegirlo al plantar. ``GET /api/crops``."""

    id: int
    name: str
    scientific_name: Optional[str] = None


class CropRangeOut(BaseModel):
    """Margen de aviso de un cultivo para un tipo de sensor. Un lado en ``null`` es un lado sin límite."""

    sensor_type: SensorType
    min_value: Optional[float] = None
    max_value: Optional[float] = None


class CropDetail(CropSummary):
    """La ficha de un cultivo con sus rangos. ``GET /api/crops/{id}``. Los rangos son orientativos."""

    kc: Optional[float] = None
    description: Optional[str] = None
    ranges: list[CropRangeOut] = Field(default_factory=list)


class Planting(BaseModel):
    """Qué hay plantado: un cultivo en una finca entera (``zone_id`` vacío) o en una zona, desde una fecha.

    Sin ``ended_at`` sigue plantado. Es lo que usa el motor de alertas para saber qué rango del catálogo
    vale para un sensor (issue #176).
    """

    id: int
    crop_id: int
    crop_name: str
    parcel_id: int
    zone_id: Optional[int] = None
    zone_name: Optional[str] = None  # el nombre de la zona; vacío si es la finca entera
    planted_at: date
    ended_at: Optional[date] = None


class PlantingCreate(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/plantings``. La fecha puede ser futura (siembra planificada)."""

    crop_id: int
    zone_id: Optional[int] = None
    planted_at: date


class PlantingEnd(BaseModel):
    """Cuerpo de ``POST /api/plantings/{id}/end``: cuándo se arrancó o se cosechó."""

    ended_at: date


class ZoneCreate(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/zones``."""

    name: str = Field(min_length=1)
    type: ZoneType
    crop: Optional[str] = None
    boundary: Polygon
    kind: Optional[ZoneKind] = None


class ZonaEditor(BaseModel):
    """Una zona de cultivo dibujada en el editor (``PUT /api/parcels/{id}/zonas``). Con ``id`` se cambia
    esa zona; sin él se crea."""

    id: Optional[int] = None
    name: str = Field(min_length=1, max_length=60)
    kind: ZoneKind
    crop: Optional[str] = Field(default=None, max_length=40)
    boundary: Polygon


class TerrainElement(BaseModel):
    """Objeto del editor 3D: árbol, bancal o camino. Los sensores NO van aquí (ver ``Terrain.sensors``)."""

    id: int
    parcel_id: int
    type: ElementType
    subtype: Optional[str] = None  # aguacate, mango, chirimoya…
    geometry: Geometry
    height_m: Optional[float] = None


class ElementCreate(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/elements``."""

    type: ElementType
    subtype: Optional[str] = None
    geometry: Geometry
    height_m: Optional[float] = Field(default=None, ge=0)


class BoundaryUpdate(BaseModel):
    """Cuerpo de ``PUT /api/parcels/{id}/boundary``: el contorno dibujado en el mapa."""

    boundary: Polygon


class SensorPlacementPoint(BaseModel):
    """Sitio propuesto para un sensor nuevo."""

    latitude: float
    longitude: float
    zone_id: Optional[int] = None  # zona de cultivo donde cae
    covers_pct: float  # cuánto % de la superficie de cultivo añade este sensor


class SensorPlacement(BaseModel):
    """Dónde poner sensores. ``GET /api/parcels/{id}/sensor-placement`` (idea #57).

    ``coverage_*_pct``: porcentaje de la superficie de cultivo a menos de ``radius_m`` de algún
    sensor de ``sensor_type``, con los que ya hay (antes) y añadiendo los propuestos (después).
    """

    parcel_id: int
    sensor_type: SensorType
    radius_m: float
    target_pct: float
    existing: int
    coverage_before_pct: float
    coverage_after_pct: float
    proposals: list[SensorPlacementPoint] = Field(default_factory=list)


class Terrain(BaseModel):
    """Todo lo que necesita el editor 3D en una sola llamada. ``GET /api/parcels/{id}/terrain``."""

    parcel: ParcelDetail
    zones: list[Zone] = Field(default_factory=list)
    elements: list[TerrainElement] = Field(default_factory=list)
    sensors: list[Sensor] = Field(default_factory=list)
    tanks: list[Tank] = Field(default_factory=list)


# --------------------------------------------------------------------------------------
# Costes e ingresos
# --------------------------------------------------------------------------------------


class Transaction(BaseModel):
    """Movimiento económico de una parcela. El importe es siempre positivo; el signo lo da ``kind``."""

    id: int
    parcel_id: int
    kind: TransactionKind
    category: str  # agua, abono, venta…
    amount: float = Field(gt=0)  # euros
    occurred_on: date
    description: Optional[str] = None


class TransactionCreate(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/transactions``."""

    kind: TransactionKind
    category: str = Field(min_length=1)
    amount: float = Field(gt=0)
    occurred_on: date
    description: Optional[str] = None


class Task(BaseModel):
    """Tarea propia de una parcela, para un día (``GET /api/parcels/{id}/tasks``)."""

    id: int
    parcel_id: int
    title: str
    due_on: date
    done: bool = False


class TaskCreate(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/tasks``."""

    title: str = Field(min_length=1, max_length=200)
    due_on: date


class TaskUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/tasks/{id}``: tacharla o destacharla."""

    done: bool


class Balance(BaseModel):
    """Resumen económico. ``GET /api/parcels/{id}/balance``."""

    parcel_id: int
    income: float
    expense: float
    balance: float  # income - expense
    by_category: dict[str, float] = Field(default_factory=dict)  # gastos (negativo) e ingresos (positivo)


# --------------------------------------------------------------------------------------
# Insights: predicción a 24 h y consejo de riego (E3, issue #3)
# --------------------------------------------------------------------------------------

Trend = Literal["rising", "falling", "stable"]
IrrigationAction = Literal["irrigate", "wait", "skip"]


class PredictionPoint(BaseModel):
    """Un punto de la predicción: valor esperado y su banda de confianza."""

    time: datetime  # hora en punto, UTC
    value: float
    lower: float  # límite inferior de la banda (``lower <= value``)
    upper: float  # límite superior de la banda (``value <= upper``)


class ThresholdCrossing(BaseModel):
    """Primer momento en que se espera salir de umbral. Solo si hoy el sensor está dentro."""

    type: AlertType  # LOW o HIGH, igual que las alertas
    at: datetime
    value: float  # valor previsto en ese instante


class SensorPrediction(BaseModel):
    """Predicción a 24 h de un sensor. ``GET /api/sensors/{id}/prediction``.

    Siempre 24 puntos, uno por hora, desde la próxima hora en punto. Si no hay datos
    suficientes para predecir, la API responde 404 (no inventa una predicción).
    """

    sensor_id: str
    type: SensorType
    unit: str
    generated_at: datetime
    horizon_hours: int = 24
    step_minutes: int = 60
    model: str  # modelo usado, p. ej. "regresion-lineal-v1" (informativo)
    trend: Trend
    crossing: Optional[ThresholdCrossing] = None  # null si no se espera salir de umbral
    points: list[PredictionPoint] = Field(default_factory=list)


class IrrigationZone(BaseModel):
    """Qué regar en una zona de cultivo y cuándo."""

    zone_id: int
    zone_name: str
    liters: float
    start_at: datetime
    duration_min: int
    reason: str = ""
    liters_per_tree: Optional[float] = None  # litros / árboles dibujados en la zona; nulo sin árboles


class IrrigationFactors(BaseModel):
    """Datos en los que se basa el consejo, para mostrarlos junto a él. ``null`` = sin dato."""

    soil_moisture_pct: Optional[float] = None  # media de los sensores humedad_suelo
    rain_probability_pct: Optional[float] = None  # máxima en las próximas 24 h
    rain_mm_24h: Optional[float] = None  # lluvia total prevista en 24 h
    tank_level_pct: Optional[float] = None
    soil_type: Optional[str] = None  # arenoso, franco o arcilloso (issue #128)


class IrrigationSimulationIn(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/irrigation/simulate``: «¿qué pasa si riego X minutos?»."""

    model_config = ConfigDict(allow_inf_nan=False)

    minutes: float = Field(gt=0, le=720)
    zone_id: Optional[int] = None  # sin zona, se usan todas las de cultivo de la parcela
    flow_l_min: Optional[float] = Field(default=None, gt=0, le=5000)  # por defecto, el de la bomba


class IrrigationSimulation(BaseModel):
    """Resultado de la simulación. **Es una estimación**: ``assumptions`` dice con qué cuentas."""

    parcel_id: int
    zone_id: Optional[int] = None
    zone_name: str
    area_m2: float
    minutes: float
    liters: float  # minutos × caudal
    mm: float  # litros por m² (1 L/m² = 1 mm)
    liters_per_tree: Optional[float] = None  # litros / árboles dibujados en las zonas; nulo sin árboles
    moisture_before_pct: Optional[float] = None  # humedad del suelo ahora; nulo si no hay lectura
    moisture_after_pct: Optional[float] = None  # estimada tras regar
    moisture_gain_pct: float  # puntos de humedad que subiría
    target_pct: Optional[float] = None  # la humedad «cómoda» (umbral bajo + 60 % del rango)
    suggested_minutes: Optional[int] = None  # minutos para llegar a esa humedad cómoda
    available_l: float  # agua en los depósitos ahora
    tank_after_l: float  # agua que quedaría
    tank_after_pct: Optional[float] = None
    enough_water: bool
    warnings: list[str] = Field(default_factory=list)
    estimate: bool = True
    assumptions: dict[str, float] = Field(default_factory=dict)


IrrigationStatus = Literal["programado", "hecho", "cancelado"]


class IrrigationPlanCreate(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/irrigations``: programar un riego."""

    model_config = ConfigDict(allow_inf_nan=False)

    start_at: datetime  # sin zona horaria se toma como UTC
    minutes: float = Field(gt=0, le=720)
    zone_id: Optional[int] = None  # sin zona, se riega toda la parcela


class IrrigationPlanUpdate(BaseModel):
    """Cuerpo de ``PATCH /api/irrigations/{id}``: cerrar un riego programado."""

    status: Literal["hecho", "cancelado"]


class IrrigationPlan(BaseModel):
    """Un riego programado. Nada riega de verdad: ``hecho`` lo marca una persona («ya he regado»)."""

    id: int
    parcel_id: int
    zone_id: Optional[int] = None
    start_at: datetime
    minutes: float
    status: IrrigationStatus = "programado"
    created_by: int  # id del usuario que lo programó
    created_at: datetime
    closed_at: Optional[datetime] = None  # cuándo se marcó hecho o cancelado
    closed_by: Optional[int] = None
    is_due: bool = False  # programado y ya es la hora (o pasó): toca regar y confirmar


class IrrigationAdvice(BaseModel):
    """Consejo de riego de una parcela. ``GET /api/parcels/{id}/irrigation``.

    ``action``: ``irrigate`` (regar ya, con reparto en ``zones``), ``wait`` (aún no hace falta,
    se vuelve a mirar) o ``skip`` (no regar: se espera lluvia). Con ``wait``/``skip``,
    ``zones`` va vacío y ``total_liters`` es 0.
    """

    parcel_id: int
    generated_at: datetime
    action: IrrigationAction
    summary: str  # frase lista para mostrar al agricultor
    total_liters: float
    available_l: float
    enough_water: bool  # ``available_l >= total_liters``
    factors: IrrigationFactors
    zones: list[IrrigationZone] = Field(default_factory=list)


class Health(BaseModel):
    """Respuesta de ``GET /api/health``."""

    status: Literal["ok"] = "ok"
    version: str
