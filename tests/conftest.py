"""Fixtures compartidas por las pruebas de la API."""

import bcrypt
import pytest
from sqlalchemy import insert, update
from sqlmodel import Session, SQLModel, select

from demeter.api import sample_data as d
from demeter.api import schemas as s
from demeter.db import conexion, repositorio as repo, seed
from demeter.models import Sensor, SensorData
from demeter.services import correo, limite, weather


# bcrypt es lento a propósito: en las pruebas se usa el mínimo de rondas (4) y el hash de
# «demo1234» se calcula una sola vez para los 3 usuarios. Es un hash bcrypt de verdad.
_DEMO_HASH = bcrypt.hashpw(b"demo1234", bcrypt.gensalt(rounds=4)).decode("ascii")


@pytest.fixture
def api_db(monkeypatch):
    """Base de datos en memoria, nueva en cada prueba y con los datos del seed (#14).

    Las pruebas de la API que tocan parcelas y sensores usan esto en vez del fichero
    ``data/demeter.db``: así no dependen de él ni se estropean entre sí.
    """
    engine = conexion.make_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(conexion, "_engine", engine)
    # El seed calcularía el hash 3 veces por prueba: se le da el ya calculado.
    monkeypatch.setattr(seed, "hash_password", lambda _password: _DEMO_HASH)
    with Session(engine) as session:
        seed.seed(session)
        session.commit()
    return engine


@pytest.fixture(autouse=True)
def sin_internet(monkeypatch, tmp_path):
    """Ninguna prueba llama a Open-Meteo de verdad: el clima falla salvo que la prueba lo ponga.

    Tampoco toca el clima guardado en ``data/``: cada prueba usa su propio fichero temporal.
    """
    monkeypatch.setattr(weather, "CACHE_FILE", tmp_path / "clima_cache.json")

    def sin_red(latitude, longitude):
        raise OSError("sin internet (prueba)")

    monkeypatch.setattr(weather, "_fetch_json", sin_red)
    weather.clear_cache()
    yield
    weather.clear_cache()


@pytest.fixture(autouse=True)
def gemelo_sin_red(monkeypatch, tmp_path):
    """Ninguna prueba descarga del IGN: la ortofoto y el MDT fallan como sin internet (502 en la
    API) salvo que la prueba ponga su terreno (``tests/gemelo_sintetico.py``). Las carpetas del
    motor del gemelo (caché, MDT02, modelo) son temporales."""
    from urllib.error import URLError

    from demeter.gemelo import deteccion, mdt_fino, modelo

    def sin_red(*_args, **_kwargs):
        raise URLError("sin internet (prueba)")

    monkeypatch.setenv("DEMETER_GEMELO_DIR", str(tmp_path / "gemelo"))
    monkeypatch.setattr(deteccion, "_ortho_red", sin_red)
    monkeypatch.setattr(deteccion, "_mdt_red", sin_red)
    monkeypatch.setattr(deteccion, "_PARAMS_FILE", tmp_path / "gemelo" / "params.json")
    monkeypatch.setattr(modelo, "MODELO_PATH", tmp_path / "gemelo" / "modelo_rf.joblib")
    monkeypatch.setattr(mdt_fino, "CARPETA", tmp_path / "gemelo" / "mdt02")


@pytest.fixture
def datos_ejemplo(api_db):
    """``api_db`` más los datos de ejemplo de ``sample_data`` metidos en la base de datos: contorno,
    zonas y elementos de las fincas 1 y 2, los movimientos de la 1 y 24 h de lecturas (una por
    minuto) de todos los sensores. Para las pruebas que necesitan una finca «con vida»."""
    for pid, parcel in d.PARCELS.items():
        repo.set_boundary(pid, parcel.boundary, parcel.area_m2)
    for zone in d.ZONES:
        repo.create_zone(zone.parcel_id, s.ZoneCreate(
            name=zone.name, type=zone.type, crop=zone.crop, boundary=zone.boundary), zone.area_m2)
    for element in d.ELEMENTS:
        repo.create_element(element.parcel_id, s.ElementCreate(
            type=element.type, subtype=element.subtype, geometry=element.geometry,
            height_m=element.height_m))
    for tx in d.transactions(1):
        repo.create_transaction(1, s.TransactionCreate(
            kind=tx.kind, category=tx.category, amount=tx.amount, occurred_on=tx.occurred_on,
            description=tx.description))
    with conexion.open_session() as session:
        for sensor in d.SENSORS:
            series = d.readings(sensor)
            session.execute(insert(SensorData), [
                {"sensor_id": sensor.id, "recorded_at": r.timestamp, "value": r.value} for r in series])
            session.execute(update(Sensor).where(Sensor.id == sensor.id).values(
                last_seen_at=series[-1].timestamp))
        session.commit()
    return api_db


@pytest.fixture(autouse=True)
def cuentas_limpias(monkeypatch):
    """Sin límites de intentos ni correos de otras pruebas, y sin SMTP ni Google configurados."""
    limite.clear()
    correo.OUTBOX.clear()
    for nombre in ("DEMETER_SMTP_HOST", "DEMETER_GOOGLE_CLIENT_ID", "DEMETER_REGISTRATION", "DEMETER_PUBLIC_URL"):
        monkeypatch.delenv(nombre, raising=False)
    # Por defecto la app NO exige verificar el correo (demo en local, sin SMTP). Las pruebas del flujo de verificación
    # lo activan aquí; las que lo quieren apagado ya ponen "0", y ``test_por_defecto_no_se_exige_verificar_el_correo``
    # comprueba el valor por defecto de verdad.
    monkeypatch.setenv("DEMETER_REQUIRE_VERIFIED_EMAIL", "1")
    yield
    limite.clear()


def al_grupo_demo(parcel_id=None, username=None, rol="tecnico"):
    """Para pruebas que dependen de los grupos: mete una finca en el grupo Demo del seed y/o a una cuenta en él.

    Las fincas que crea la API son personales (solo las ve su dueño) y las cuentas nuevas no están en ningún
    grupo: con esto la finca la ven los tres usuarios del seed, o la cuenta entra en Demo con ese rol.
    """
    from demeter.models import Group, Parcel

    with Session(conexion.get_engine()) as session:
        grupo = session.exec(select(Group).where(Group.name == seed.GRUPO_DEMO)).one()
        if parcel_id is not None:
            session.exec(update(Parcel).where(Parcel.id == parcel_id).values(group_id=grupo.id))
        session.commit()
        grupo_id = grupo.id
    if username is not None:
        repo.add_member(grupo_id, repo.get_user_by_username(username).id, rol)
