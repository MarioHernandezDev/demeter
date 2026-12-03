"""El umbral del cultivo, enchufado al motor de alertas y a los sensores (issue #176).

La lógica pura está en ``test_umbrales.py``; aquí se prueba que el motor y la API la usan.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, select

from demeter.api.app import api
from demeter.db import conexion, cultivos
from demeter.db.conexion import make_engine
from demeter.models import Alert, Parcel, Sensor, User, Zone
from demeter.services.alerts import evaluar_lectura, umbral_del_sensor

T0 = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
LAT, LON = 36.70, -3.50


def cuadrado(lat, lon, d=0.001):
    anillo = [[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]
    return '{"type": "Polygon", "coordinates": [%s]}' % str(anillo)


@pytest.fixture
def db(monkeypatch):
    engine = make_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(conexion, "_engine", engine)
    with Session(engine) as session:
        session.add(User(id=1, username="admin", email="a@a", role="admin", password_hash="x"))
        session.flush()
        session.add(Parcel(id=1, owner_id=1, name="Finca", location="Motril", crop="mango", latitude=LAT, longitude=LON))
        session.flush()
        session.add(Sensor(id="h001", parcel_id=1, type="humedad_suelo", unit="%", threshold_low=25,
                           threshold_high=60, latitude=LAT, longitude=LON))
        session.commit()
    # Aguacate: humedad del suelo 40–70. Mango: sin rango para ese tipo.
    aguacate = cultivos.create_crop("Aguacate")
    cultivos.set_crop_range(aguacate.id, "humedad_suelo", 40, 70)
    cultivos.create_crop("Mango")
    with Session(engine) as session:
        yield session


def zona_de_aguacate(session):
    session.add(Zone(parcel_id=1, name="Bancal", type="crop", crop="Aguacate", boundary=cuadrado(LAT, LON), area_m2=100))
    session.commit()


def lectura(session, valor, n=0):
    sensor = session.get(Sensor, "h001")
    cuando = T0 + timedelta(minutes=n)
    sensor.last_seen_at = cuando
    session.add(sensor)
    return evaluar_lectura(session, "h001", cuando, valor)


# ---------------------------------------------------------------- el motor
def test_sin_cultivo_en_el_catalogo_manda_el_umbral_del_sensor(db):
    # la finca es de mango y el catálogo no tiene rango de humedad para el mango
    assert umbral_del_sensor(db, db.get(Sensor, "h001")).origen == "sensor"
    assert lectura(db, 30) == []


def test_el_rango_del_cultivo_de_la_zona_abre_la_alerta(db):
    zona_de_aguacate(db)
    umbral = umbral_del_sensor(db, db.get(Sensor, "h001"))
    assert (umbral.low, umbral.high, umbral.origen) == (40, 70, "cultivo")
    # 30 vale para el sensor (25–60) pero no para el aguacate (40–70)
    abiertas = lectura(db, 30)
    assert len(abiertas) == 1 and abiertas[0].type == "LOW" and abiertas[0].threshold == 40


def test_si_el_sensor_tiene_umbral_propio_manda_sobre_el_cultivo(db):
    zona_de_aguacate(db)
    sensor = db.get(Sensor, "h001")
    sensor.custom_thresholds = True
    db.add(sensor)
    db.commit()
    assert umbral_del_sensor(db, sensor).origen == "sensor"
    assert lectura(db, 30) == []


def test_sensor_fuera_de_la_zona_usa_el_cultivo_de_la_finca(db):
    zona_de_aguacate(db)
    sensor = db.get(Sensor, "h001")
    sensor.latitude, sensor.longitude = LAT + 0.5, LON  # lejos del bancal
    db.add(sensor)
    db.commit()
    # el cultivo de la finca es mango, que no tiene rango: el del sensor
    assert umbral_del_sensor(db, sensor).origen == "sensor"


def test_cultivo_de_la_finca_sin_zonas(db):
    parcela = db.get(Parcel, 1)
    parcela.crop = " AGUACATE "
    db.add(parcela)
    db.commit()
    assert umbral_del_sensor(db, db.get(Sensor, "h001")).low == 40


def test_la_alerta_se_cierra_con_el_umbral_del_cultivo(db):
    zona_de_aguacate(db)
    lectura(db, 30, 0)
    assert lectura(db, 55, 1) == []
    alerta = db.exec(select(Alert)).one()
    assert alerta.resolved_at is not None


def test_contorno_roto_no_rompe_el_motor(db):
    db.add(Zone(parcel_id=1, name="Rota", type="crop", crop="Aguacate", boundary="no es json"))
    db.commit()
    assert umbral_del_sensor(db, db.get(Sensor, "h001")).origen == "sensor"


# ---------------------------------------------------------------- la API marca custom_thresholds
client = TestClient(api)


def auth():
    r = client.post("/api/auth/login", json={"username": "tecnico", "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def propio(sensor_id):
    with conexion.open_session() as session:
        return session.get(Sensor, sensor_id).custom_thresholds


@pytest.mark.usefixtures("api_db")
def test_patch_con_un_valor_distinto_al_de_partida_marca_umbral_propio():
    assert propio("h001") is False  # el seed deja los de partida
    r = client.patch("/api/sensors/h001", headers=auth(), json={"threshold_low": 30})
    assert r.status_code == 200
    assert propio("h001") is True


@pytest.mark.usefixtures("api_db")
def test_patch_con_el_valor_de_partida_lo_desmarca():
    client.patch("/api/sensors/h001", headers=auth(), json={"threshold_low": 30})
    r = client.patch("/api/sensors/h001", headers=auth(), json={"threshold_low": 25, "threshold_high": 60})
    assert r.status_code == 200
    assert propio("h001") is False


@pytest.mark.usefixtures("api_db")
def test_patch_de_otra_cosa_no_toca_la_marca():
    client.patch("/api/sensors/h001", headers=auth(), json={"threshold_low": 30})
    client.patch("/api/sensors/h001", headers=auth(), json={"latitude": 36.7})
    assert propio("h001") is True


@pytest.mark.usefixtures("api_db")
def test_alta_con_umbrales_de_partida_no_es_propia_y_con_otros_si():
    base = {"latitude": 36.74, "longitude": -3.68}
    r = client.post("/api/parcels/1/sensors", headers=auth(), json={"type": "humedad_suelo", **base})
    assert r.status_code == 201 and propio(r.json()["id"]) is False
    r = client.post("/api/parcels/1/sensors", headers=auth(),
                    json={"type": "humedad_suelo", "threshold_low": 10, "threshold_high": 90, **base})
    assert r.status_code == 201 and propio(r.json()["id"]) is True


# ---------------------------------------------------------------- las plantaciones mandan sobre el texto de la zona
def plantar(crop_nombre, zone_id=None, dia=None):
    c = cultivos.find_crop(crop_nombre)
    return cultivos.create_planting(c.id, 1, dia or (datetime.now(timezone.utc).date() - timedelta(days=10)), zone_id)


def test_la_plantacion_de_la_zona_manda_sobre_su_texto(db):
    # la zona dice «Mango» (sin rango) pero lo plantado es aguacate
    db.add(Zone(parcel_id=1, name="Bancal", type="crop", crop="Mango", boundary=cuadrado(LAT, LON), area_m2=100))
    db.commit()
    assert umbral_del_sensor(db, db.get(Sensor, "h001")).origen == "sensor"
    plantar("Aguacate", zone_id=db.exec(select(Zone.id)).one())
    assert umbral_del_sensor(db, db.get(Sensor, "h001")).low == 40


def test_la_plantacion_de_la_finca_entera_vale_para_los_sensores_sin_zona(db):
    plantar("Aguacate")
    u = umbral_del_sensor(db, db.get(Sensor, "h001"))
    assert (u.low, u.high, u.origen) == (40, 70, "cultivo")


def test_una_plantacion_terminada_o_planificada_no_cuenta(db):
    hecha = plantar("Aguacate")
    cultivos.end_planting(hecha.id, hecha.planted_at + timedelta(days=1))
    assert umbral_del_sensor(db, db.get(Sensor, "h001")).origen == "sensor"
    plantar("Aguacate", dia=datetime.now(timezone.utc).date() + timedelta(days=30))
    assert umbral_del_sensor(db, db.get(Sensor, "h001")).origen == "sensor"


# ---------------------------------------------------------------- el dashboard dice lo mismo que el motor
@pytest.mark.usefixtures("api_db")
def test_dashboard_calcula_el_estado_con_el_umbral_del_cultivo():
    c = cultivos.create_crop("Aguacate")
    # humedad de suelo del aguacate: 90–95 → ninguna lectura normal del seed lo cumple
    cultivos.set_crop_range(c.id, "humedad_suelo", 90, 95)
    cultivos.create_planting(c.id, 1, datetime.now(timezone.utc).date())
    r = client.get("/api/dashboard?parcel_id=1", headers=auth())
    assert r.status_code == 200
    tarjeta = next(x for x in r.json()["sensors"] if x["sensor"]["id"] == "h001")
    assert tarjeta["threshold_source"] == "cultivo"
    assert (tarjeta["effective_low"], tarjeta["effective_high"]) == (90, 95)
    assert tarjeta["sensor"]["threshold_low"] == 25  # lo guardado no cambia
    # los de otro tipo, sin rango, siguen con el suyo
    temp = next(x for x in r.json()["sensors"] if x["sensor"]["id"] == "t001")
    assert temp["threshold_source"] == "sensor"
