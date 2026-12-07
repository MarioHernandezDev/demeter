"""Pruebas de los modelos de la base de datos (#18): lo que impone la propia base de datos, sin pasar por el
repositorio ni por la API.

Las demás pruebas usan el repositorio, que ya valida casi todo antes de escribir; así que si una restricción
de la base de datos desaparece por error de un modelo, nadie se enteraría. Aquí se escribe SIN intermediarios
y se comprueba que la base de datos protesta. Cada prueba crea su propia base de datos en memoria (con las claves
foráneas activas, como en producción).

Lo que ya cubren otras pruebas no se repite: las restricciones de los grupos (``test_grupos.py``), los rangos
y plantaciones del catálogo (``test_cultivos.py``) y la solicitud de rol (``test_repository.py``).
"""

import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel

from demeter.db import conexion
from demeter.models import (
    Alert, Crop, CropRange, Group, GroupInvitation, GroupMember, Irrigation, Parcel, Planting, Sensor, SensorData, Tank, Task,
    TerrainElement, Transaction, User, Zone,
)
from demeter.models.base import ahora_utc
from demeter.models.sensores import UNIDAD_POR_TIPO

RAIZ = Path(__file__).resolve().parents[1]
AHORA = datetime(2026, 12, 5, 12, 0, 0, tzinfo=timezone.utc)  # una hora cualquiera; los modelos exigen zona (UTC)


@pytest.fixture
def motor():
    engine = conexion.make_engine("sqlite://")  # en memoria y con claves foráneas activas
    SQLModel.metadata.create_all(engine)
    return engine


def guardar(motor, *filas) -> None:
    """Escribe las filas en una sola transacción."""
    with Session(motor) as session:
        session.add_all(filas)
        session.commit()


def debe_fallar(motor, *filas) -> None:
    """La base de datos tiene que rechazar esas filas (``IntegrityError``)."""
    with pytest.raises(IntegrityError):
        guardar(motor, *filas)


def usuario(**extra) -> User:
    datos = dict(username="ana", email="ana@x.es", password_hash="x", role="lector")
    return User(**{**datos, **extra})


def finca(**extra) -> Parcel:
    datos = dict(owner_id=1, name="Finca", location="Motril", crop="Tomate", latitude=36.7, longitude=-3.5)
    return Parcel(**{**datos, **extra})


def sensor(**extra) -> Sensor:
    datos = dict(id="t001", parcel_id=1, type="temperatura", unit="ºC")
    return Sensor(**{**datos, **extra})


@pytest.fixture
def base(motor):
    """Un usuario, una finca, una zona, un sensor y un cultivo (todos con id 1) para colgar cosas de ellos."""
    guardar(motor, usuario())
    guardar(motor, finca())
    guardar(motor, sensor(), Crop(name="Tomate", key="tomate"),
            Zone(parcel_id=1, name="Bancal", type="crop", boundary="{}"))
    return motor


# ---------------------------------------------------------------------------------------
# El esquema es el que dice el documento
# ---------------------------------------------------------------------------------------


def test_las_tablas_son_exactamente_las_que_documenta_modelo_datos_md():
    """Si alguien añade o quita una tabla sin actualizar la sección 1 del documento, esta prueba lo dice."""
    texto = (RAIZ / "docs" / "modelo-datos.md").read_text(encoding="utf-8")
    seccion = texto.split("## 1. Visión general")[1].split("## 2.")[0]
    documentadas = set(re.findall(r"^\| `(\w+)` \|", seccion, flags=re.M))
    assert documentadas == set(SQLModel.metadata.tables)


def test_las_claves_foraneas_son_las_del_diagrama():
    """Quién apunta a quién, y con qué ``ON DELETE``. Es el diagrama entidad-relación del documento."""
    esperadas = {
        "alerts": {("sensor_id", "sensors.id", None)},
        "crop_ranges": {("crop_id", "crops.id", None)},
        "crops": set(),
        "group_invitations": {("accepted_by", "users.id", "SET NULL"), ("created_by", "users.id", "CASCADE"),
                              ("group_id", "groups.id", "RESTRICT")},
        "group_members": {("group_id", "groups.id", "RESTRICT"), ("user_id", "users.id", "RESTRICT")},
        "groups": {("created_by", "users.id", "RESTRICT")},
        "irrigations": {("closed_by", "users.id", None), ("created_by", "users.id", None),
                        ("parcel_id", "parcels.id", None), ("zone_id", "zones.id", None)},
        "parcels": {("group_id", "groups.id", "RESTRICT"), ("owner_id", "users.id", None)},
        "plantings": {("crop_id", "crops.id", None), ("parcel_id", "parcels.id", None),
                      ("zone_id", "zones.id", None)},
        "sensor_data": {("sensor_id", "sensors.id", None)},
        "sensors": {("parcel_id", "parcels.id", None)},
        "tanks": {("level_sensor_id", "sensors.id", None), ("parcel_id", "parcels.id", None)},
        "tasks": {("created_by", "users.id", None), ("parcel_id", "parcels.id", None)},
        "terrain_elements": {("parcel_id", "parcels.id", None)},
        "transactions": {("parcel_id", "parcels.id", None)},
        "users": set(),
        "zones": {("parcel_id", "parcels.id", None)},
    }
    reales = {
        t.name: {(fk.parent.name, fk.target_fullname, fk.ondelete) for fk in t.foreign_keys}
        for t in SQLModel.metadata.tables.values()
    }
    assert reales == esperadas


def test_los_indices_que_necesitan_las_consultas_frecuentes_existen(motor):
    """Los índices que acelera el documento (listar fincas de una persona, lecturas de un sensor...) y los únicos."""
    insp = sa.inspect(motor)

    def indices(tabla):
        return {(i["name"], tuple(i["column_names"]), bool(i["unique"])) for i in insp.get_indexes(tabla)}

    assert ("ix_users_username", ("username",), True) in indices("users")
    assert ("ix_users_email", ("email",), True) in indices("users")
    assert ("ix_users_google_sub", ("google_sub",), True) in indices("users")
    assert ("ix_parcels_owner_id", ("owner_id",), False) in indices("parcels")
    assert ("ix_parcels_group_id", ("group_id",), False) in indices("parcels")
    assert ("ix_sensors_parcel_id", ("parcel_id",), False) in indices("sensors")
    assert ("uq_sensor_data_sensor_recorded", ("sensor_id", "recorded_at"), True) in indices("sensor_data")
    assert ("uq_alerts_activa", ("sensor_id", "type"), True) in indices("alerts")
    assert ("ix_irrigations_parcel_start", ("parcel_id", "start_at"), False) in indices("irrigations")
    assert ("ix_group_members_user_id", ("user_id",), False) in indices("group_members")
    assert ("ix_group_invitations_code", ("code",), True) in indices("group_invitations")
    assert ("ix_group_invitations_group_id", ("group_id",), False) in indices("group_invitations")


def test_la_unidad_de_cada_tipo_de_sensor_es_la_del_documento():
    assert UNIDAD_POR_TIPO == {
        "temperatura": "ºC", "humedad_suelo": "%", "luminosidad": "klx", "humedad_ambiente": "%", "nivel_deposito": "%",
        "ph": "pH",
    }


# ---------------------------------------------------------------------------------------
# Valores por defecto
# ---------------------------------------------------------------------------------------


def test_ahora_utc_lleva_zona_y_es_utc():
    assert ahora_utc().utcoffset() == timedelta(0)


def test_las_fechas_de_alta_por_defecto_son_utc():
    """Decisión 14 del documento: todo se guarda en UTC y se convierte al mostrar."""
    for fila in (usuario(), Group(name="G", created_by=1), GroupMember(group_id=1, user_id=1, role="admin"),
                 GroupInvitation(group_id=1, code="c", role="lector", created_by=1, expires_at=AHORA),
                 Irrigation(parcel_id=1, start_at=AHORA, minutes=5, created_by=1)):
        assert fila.created_at.utcoffset() == timedelta(0)


def test_un_usuario_nuevo_no_esta_verificado_esta_activo_y_no_pide_rol(base):
    with Session(base) as session:
        u = session.get(User, 1)
        assert (u.email_verified, u.is_active, u.requested_role, u.google_sub) == (False, True, None, None)


def test_una_finca_nueva_esta_activa_con_deposito_y_sin_grupo_ni_contorno(base):
    with Session(base) as session:
        p = session.get(Parcel, 1)
        assert (p.is_active, p.water_source, p.group_id, p.boundary, p.area_m2) == (True, "deposito", None, None, None)


def test_un_sensor_nuevo_esta_activo_sin_umbrales_propios_ni_descripcion(base):
    with Session(base) as session:
        s = session.get(Sensor, "t001")
        assert (s.is_active, s.custom_thresholds, s.description) == (True, False, "")
        assert (s.threshold_low, s.threshold_high, s.last_seen_at) == (None, None, None)


def test_custom_thresholds_tiene_valor_por_defecto_tambien_en_la_base_de_datos(base):
    """Un INSERT que no menciona la columna (la migración, un script) no puede dejarla vacía."""
    with base.begin() as con:
        con.execute(sa.text(
            "INSERT INTO sensors (id, parcel_id, type, unit, description, is_active) "
            "VALUES ('t002', 1, 'temperatura', 'ºC', '', 1)"))
        assert con.execute(sa.text("SELECT custom_thresholds FROM sensors WHERE id = 't002'")).scalar_one() == 0


def test_una_alerta_nueva_esta_sin_leer_y_sin_resolver(base):
    guardar(base, Alert(sensor_id="t001", type="HIGH", opened_at=AHORA, message="Calor"))
    with Session(base) as session:
        a = session.get(Alert, 1)
        assert (a.acknowledged, a.resolved_at, a.value, a.threshold) == (False, None, None, None)


def test_una_tarea_nueva_no_esta_hecha_y_un_riego_nuevo_esta_programado(base):
    guardar(base, Task(parcel_id=1, title="Podar", due_on=date(2026, 12, 7), created_by=1),
            Irrigation(parcel_id=1, start_at=AHORA, minutes=30, created_by=1))
    with Session(base) as session:
        assert session.get(Task, 1).done is False
        assert session.get(Irrigation, 1).status == "programado"


# ---------------------------------------------------------------------------------------
# Campos obligatorios: la base de datos rechaza un NULL donde no cabe
# ---------------------------------------------------------------------------------------

_VALIDOS = {
    User: dict(username="beto", email="beto@x.es", password_hash="x", role="lector"),
    Parcel: dict(owner_id=1, name="Otra", location="Motril", crop="Tomate", latitude=36.7, longitude=-3.5),
    Sensor: dict(id="t009", parcel_id=1, type="temperatura", unit="ºC"),
    SensorData: dict(sensor_id="t001", recorded_at=AHORA, value=20.0),
    Alert: dict(sensor_id="t001", type="HIGH", opened_at=AHORA, message="Calor"),
    Zone: dict(parcel_id=1, name="Z", type="crop", boundary="{}"),
    TerrainElement: dict(parcel_id=1, type="tree", geometry="{}"),
    Tank: dict(parcel_id=1, name="Depósito", capacity_l=1000.0),
    Transaction: dict(parcel_id=1, kind="expense", category="semillas", amount=10.0, occurred_on=date(2026, 12, 5)),
    Task: dict(parcel_id=1, title="Podar", due_on=date(2026, 12, 7), created_by=1),
    Irrigation: dict(parcel_id=1, start_at=AHORA, minutes=30.0, created_by=1),
    Crop: dict(name="Maíz", key="maiz"),
    CropRange: dict(crop_id=1, sensor_type="temperatura", min_value=10.0, max_value=30.0),
    Planting: dict(crop_id=1, parcel_id=1, planted_at=date(2026, 12, 1)),
    Group: dict(name="Coop", created_by=1),
    GroupMember: dict(group_id=1, user_id=1, role="admin"),
    GroupInvitation: dict(group_id=1, code="abc", role="lector", created_by=1, expires_at=AHORA),
}
# Cada campo de cada modelo que NO puede estar vacío. Los demás (``crop``, ``zone_id``, ``area_m2``...) son opcionales.
_OBLIGATORIOS = {
    User: ["username", "email", "role"],
    Parcel: ["owner_id", "name", "location", "crop", "latitude", "longitude"],
    Sensor: ["parcel_id", "type", "unit"],
    SensorData: ["sensor_id", "recorded_at", "value"],
    Alert: ["sensor_id", "type", "opened_at", "message"],
    Zone: ["parcel_id", "name", "type", "boundary"],
    TerrainElement: ["parcel_id", "type", "geometry"],
    Tank: ["parcel_id", "name", "capacity_l"],
    Transaction: ["parcel_id", "kind", "category", "amount", "occurred_on"],
    Task: ["parcel_id", "title", "due_on", "created_by"],
    Irrigation: ["parcel_id", "start_at", "minutes", "created_by"],
    Crop: ["name", "key"],
    CropRange: ["crop_id", "sensor_type"],
    Planting: ["crop_id", "parcel_id", "planted_at"],
    Group: ["name", "created_by"],
    GroupMember: ["group_id", "user_id", "role"],
    GroupInvitation: ["group_id", "code", "role", "created_by", "expires_at"],
}


@pytest.fixture
def base_con_grupo(base):
    guardar(base, Group(name="Coop", created_by=1))
    return base


def test_los_datos_validos_de_la_prueba_se_guardan(base_con_grupo):
    """Si esto fallara, las pruebas de «falta un campo» de abajo pasarían por una razón equivocada."""
    for modelo, datos in _VALIDOS.items():
        guardar(base_con_grupo, modelo(**datos))  # una a una: sin relaciones, SQLAlchemy no ordena padres e hijos


# Al faltar ``group_id`` o ``user_id`` (claves primarias) SQLAlchemy avisa antes de que la base de datos proteste:
# es justo lo que se prueba, no un problema.
@pytest.mark.filterwarnings("ignore:Column .* is marked as a member of the primary key")
@pytest.mark.parametrize(
    "modelo, campo",
    [(m, c) for m, campos in _OBLIGATORIOS.items() for c in campos],
    ids=lambda v: v.__name__ if isinstance(v, type) else v,
)
def test_un_campo_obligatorio_vacio_lo_rechaza_la_base_de_datos(base_con_grupo, modelo, campo):
    datos = {k: v for k, v in _VALIDOS[modelo].items() if k != campo}
    debe_fallar(base_con_grupo, modelo(**datos))


# ---------------------------------------------------------------------------------------
# Unicidad
# ---------------------------------------------------------------------------------------


def test_usuario_y_correo_no_se_repiten(base):
    debe_fallar(base, usuario(email="otro@x.es"))  # mismo username
    debe_fallar(base, usuario(username="otra"))  # mismo correo


def test_google_sub_no_se_repite_pero_muchos_usuarios_pueden_no_tenerlo(base):
    guardar(base, usuario(username="g1", email="g1@x.es", google_sub="abc"))
    debe_fallar(base, usuario(username="g2", email="g2@x.es", google_sub="abc"))
    # Sin enlace con Google (NULL), todos los que haga falta: NULL no cuenta como repetido.
    guardar(base, usuario(username="s1", email="s1@x.es"), usuario(username="s2", email="s2@x.es"))


def test_el_codigo_de_un_sensor_no_se_repite(base):
    debe_fallar(base, sensor(type="humedad_suelo", unit="%"))


def test_un_cultivo_no_se_repite_por_su_clave(base):
    debe_fallar(base, Crop(name="Otro nombre", key="tomate"))


def test_un_cultivo_tiene_un_solo_rango_por_tipo_de_sensor(base):
    guardar(base, CropRange(crop_id=1, sensor_type="temperatura", min_value=10, max_value=30))
    debe_fallar(base, CropRange(crop_id=1, sensor_type="temperatura", min_value=5, max_value=35))
    guardar(base, CropRange(crop_id=1, sensor_type="humedad_suelo", min_value=20, max_value=60))  # otro tipo: sí


def test_no_hay_dos_lecturas_del_mismo_sensor_a_la_misma_hora(base):
    guardar(base, SensorData(sensor_id="t001", recorded_at=AHORA, value=20))
    debe_fallar(base, SensorData(sensor_id="t001", recorded_at=AHORA, value=21))
    guardar(base, SensorData(sensor_id="t001", recorded_at=AHORA + timedelta(minutes=1), value=21))  # otra hora: sí
    guardar(base, sensor(id="t002"))
    guardar(base, SensorData(sensor_id="t002", recorded_at=AHORA, value=5))  # otro sensor, misma hora: sí


def test_un_sensor_tiene_como_mucho_una_alerta_activa_de_cada_tipo(base):
    def alerta(tipo="HIGH", resuelta=None):
        return Alert(sensor_id="t001", type=tipo, opened_at=AHORA, resolved_at=resuelta, message="m")

    guardar(base, alerta())
    debe_fallar(base, alerta())  # segunda activa del mismo tipo
    guardar(base, alerta("LOW"))  # activa de otro tipo: sí
    guardar(base, alerta(resuelta=AHORA + timedelta(hours=1)))  # una ya resuelta: sí, el índice solo mira las activas
    guardar(base, alerta(resuelta=AHORA + timedelta(hours=2)))  # y las resueltas pueden ser varias


def test_se_puede_abrir_otra_alerta_cuando_la_anterior_se_resuelve(base):
    guardar(base, Alert(sensor_id="t001", type="HIGH", opened_at=AHORA, message="m"))
    with Session(base) as session:
        session.get(Alert, 1).resolved_at = AHORA + timedelta(hours=1)
        session.commit()
    guardar(base, Alert(sensor_id="t001", type="HIGH", opened_at=AHORA + timedelta(hours=2), message="m"))


# ---------------------------------------------------------------------------------------
# Restricciones CHECK
# ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("extra", [
    dict(password_hash="x", google_sub=None),
    dict(password_hash=None, google_sub="abc"),
    dict(password_hash="x", google_sub="abc"),
])
def test_un_usuario_con_alguna_credencial_se_guarda(motor, extra):
    guardar(motor, usuario(**extra))


def test_un_usuario_sin_contrasena_ni_google_no_puede_entrar_nunca_y_la_base_de_datos_lo_rechaza(motor):
    """``ck_users_tiene_credencial``: una cuenta sin ninguna forma de entrar solo estorba."""
    debe_fallar(motor, usuario(password_hash=None, google_sub=None))


@pytest.mark.parametrize("extra", [
    dict(status="programado"),
    dict(status="hecho", closed_at=AHORA, closed_by=1),
    dict(status="cancelado", closed_at=AHORA, closed_by=1),
])
def test_un_riego_con_estado_y_cierre_coherentes_se_guarda(base, extra):
    guardar(base, Irrigation(parcel_id=1, start_at=AHORA, minutes=30, created_by=1, **extra))


@pytest.mark.parametrize("extra", [
    dict(status="regado"),  # estado que no existe
    dict(status="programado", closed_at=AHORA),  # programado pero con cierre
    dict(status="programado", closed_by=1),
    dict(status="hecho"),  # hecho sin saber cuándo ni quién
    dict(status="hecho", closed_at=AHORA),
    dict(status="cancelado", closed_by=1),
])
def test_un_riego_con_estado_o_cierre_incoherentes_lo_rechaza_la_base_de_datos(base, extra):
    debe_fallar(base, Irrigation(parcel_id=1, start_at=AHORA, minutes=30, created_by=1, **extra))


@pytest.mark.parametrize("minutos", [0, -5])
def test_un_riego_de_cero_minutos_o_negativo_lo_rechaza_la_base_de_datos(base, minutos):
    debe_fallar(base, Irrigation(parcel_id=1, start_at=AHORA, minutes=minutos, created_by=1))


def test_el_tope_de_minutos_del_riego_no_esta_en_la_base_de_datos(base):
    """Es de la API (720): así cambiarlo no obliga a una migración. Esta prueba fija que sigue siendo así."""
    guardar(base, Irrigation(parcel_id=1, start_at=AHORA, minutes=100_000, created_by=1))


def test_una_invitacion_nueva_no_esta_aceptada_ni_anulada_ni_atada_a_un_correo(base_con_grupo):
    guardar(base_con_grupo, GroupInvitation(**_VALIDOS[GroupInvitation]))
    with Session(base_con_grupo) as session:
        i = session.get(GroupInvitation, 1)
        assert (i.email, i.accepted_by, i.accepted_at, i.revoked_at) == (None, None, None, None)
        assert i.created_at.utcoffset() == timedelta(0)


def test_dos_invitaciones_no_comparten_codigo(base_con_grupo):
    guardar(base_con_grupo, GroupInvitation(**_VALIDOS[GroupInvitation]))
    debe_fallar(base_con_grupo, GroupInvitation(**_VALIDOS[GroupInvitation]))


@pytest.mark.parametrize("rol", ["jefe", "ADMIN", ""])
def test_una_invitacion_con_un_rol_que_no_existe_la_rechaza_la_base_de_datos(base_con_grupo, rol):
    debe_fallar(base_con_grupo, GroupInvitation(**{**_VALIDOS[GroupInvitation], "role": rol}))


def test_al_borrar_a_quien_acepto_una_invitacion_se_conserva_con_la_fecha_y_sin_el_nombre(base_con_grupo):
    """``accepted_by`` es ``SET NULL``: por eso «gastada» se decide con ``accepted_at`` (decisión 46 de modelo-datos.md)."""
    guardar(base_con_grupo, User(username="otro", email="otro@x.es", password_hash="x", role="lector"))
    guardar(base_con_grupo, GroupInvitation(**_VALIDOS[GroupInvitation], accepted_by=2, accepted_at=AHORA))
    with base_con_grupo.begin() as con:
        con.execute(sa.text("DELETE FROM users WHERE id = 2"))
    with Session(base_con_grupo) as session:
        i = session.get(GroupInvitation, 1)
        assert i.accepted_by is None and i.accepted_at is not None


def test_al_borrar_a_quien_creo_una_invitacion_se_borra_con_ella(base_con_grupo):
    guardar(base_con_grupo, User(username="otro", email="otro@x.es", password_hash="x", role="lector"))
    guardar(base_con_grupo, GroupInvitation(**{**_VALIDOS[GroupInvitation], "created_by": 2}))
    with base_con_grupo.begin() as con:
        con.execute(sa.text("DELETE FROM users WHERE id = 2"))
        assert con.execute(sa.text("SELECT count(*) FROM group_invitations")).scalar() == 0


def test_no_se_borra_un_grupo_que_tiene_invitaciones(base_con_grupo):
    guardar(base_con_grupo, GroupInvitation(**_VALIDOS[GroupInvitation]))
    with pytest.raises(IntegrityError), base_con_grupo.begin() as con:
        con.execute(sa.text("DELETE FROM groups WHERE id = 1"))


# ---------------------------------------------------------------------------------------
# Claves foráneas: no se apunta a algo que no existe, ni se borra lo que otro necesita
# ---------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "modelo, malo",
    [
        (Parcel, dict(owner_id=999)),
        (Parcel, dict(group_id=999)),
        (GroupInvitation, dict(group_id=999)),
        (GroupInvitation, dict(created_by=999)),
        (GroupInvitation, dict(accepted_by=999)),
        (Sensor, dict(parcel_id=999)),
        (SensorData, dict(sensor_id="nada")),
        (Alert, dict(sensor_id="nada")),
        (Zone, dict(parcel_id=999)),
        (TerrainElement, dict(parcel_id=999)),
        (Tank, dict(parcel_id=999)),
        (Tank, dict(level_sensor_id="nada")),
        (Transaction, dict(parcel_id=999)),
        (Task, dict(parcel_id=999)),
        (Task, dict(created_by=999)),
        (Irrigation, dict(parcel_id=999)),
        (Irrigation, dict(zone_id=999)),
        (Irrigation, dict(created_by=999)),
        (Irrigation, dict(status="hecho", closed_at=AHORA, closed_by=999)),
        (CropRange, dict(crop_id=999)),
        (Planting, dict(crop_id=999)),
        (Planting, dict(parcel_id=999)),
        (Planting, dict(zone_id=999)),
    ],
    ids=lambda v: v.__name__ if isinstance(v, type) else "-".join(v),
)
def test_apuntar_a_algo_que_no_existe_lo_rechaza_la_base_de_datos(base, modelo, malo):
    debe_fallar(base, modelo(**{**_VALIDOS[modelo], **malo}))


def test_un_deposito_puede_no_tener_sensor_de_nivel_pero_si_lo_tiene_debe_existir(base):
    guardar(base, Tank(parcel_id=1, name="Sin sensor", capacity_l=500))
    guardar(base, Tank(parcel_id=1, name="Con sensor", capacity_l=500, level_sensor_id="t001"))


@pytest.mark.parametrize("tabla, clave", [
    ("users", 1),  # tiene una finca
    ("parcels", 1),  # tiene un sensor, un riego y una plantación
    ("sensors", "t001"),  # tiene una lectura
    ("zones", 1),  # tiene un riego
    ("crops", 1),  # tiene una plantación
], ids=["usuario_con_finca", "finca_con_sensor", "sensor_con_lectura", "zona_con_riego", "cultivo_con_plantacion"])
def test_no_se_borra_lo_que_otra_cosa_necesita(base, tabla, clave):
    guardar(base, SensorData(sensor_id="t001", recorded_at=AHORA, value=1),
            Irrigation(parcel_id=1, zone_id=1, start_at=AHORA, minutes=5, created_by=1),
            Planting(crop_id=1, parcel_id=1, planted_at=date(2026, 12, 1)))
    with pytest.raises(IntegrityError), base.begin() as con:
        con.execute(sa.text(f"DELETE FROM {tabla} WHERE id = :k"), {"k": clave})
