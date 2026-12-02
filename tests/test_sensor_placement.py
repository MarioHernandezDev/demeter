"""Colocación óptima de sensores (idea #57): el algoritmo y ``GET /api/parcels/{id}/sensor-placement``."""

import pytest
from fastapi.testclient import TestClient

from demeter.api import schemas as s
from demeter.api.app import api
from demeter.api.geo import offset, rectangle
from demeter.services.irrigation import point_in_polygon
from demeter.services.sensor_placement import RANGE_M, plan

LAT, LON = 36.7174, -3.4301
client = TestClient(api)


def zona(id, w, h, dx=0, dy=0, tipo="crop"):
    return s.Zone(id=id, parcel_id=1, name=f"Z{id}", type=tipo, crop="aguacate",
                  boundary=rectangle(LAT, LON, w, h, dx, dy), area_m2=w * h)


def sensor(id, dx, dy, tipo="humedad_suelo", activo=True):
    lon, lat = offset(LAT, LON, dx, dy)
    return s.Sensor(id=id, parcel_id=1, type=tipo, unit="%", latitude=lat, longitude=lon, is_active=activo)


# ------------------------------------------------------------------ algoritmo


def test_llega_al_objetivo_de_cobertura():
    p = plan([zona(1, 100, 60)], [])
    assert p.coverage_before_pct == 0
    assert p.coverage_after_pct >= 95
    assert p.proposals


def test_los_sensores_propuestos_caen_dentro_del_cultivo():
    z = zona(1, 100, 60)
    p = plan([z], [])
    assert all(point_in_polygon(x.lon, x.lat, z.boundary) for x in p.proposals)


def test_menos_alcance_pide_mas_sensores():
    zonas = [zona(1, 120, 80)]
    pocos = plan(zonas, [], radius_m=40)
    muchos = plan(zonas, [], radius_m=10)
    assert len(muchos.proposals) > len(pocos.proposals)


def test_cuenta_los_sensores_que_ya_hay():
    zonas = [zona(1, 60, 40)]
    sin = plan(zonas, [], "temperatura")
    con = plan(zonas, [sensor("t1", 0, 0, "temperatura")], "temperatura")
    assert con.existing == 1 and con.coverage_before_pct > 0
    assert len(con.proposals) <= len(sin.proposals)


def test_un_sensor_que_ya_cubre_todo_no_pide_mas():
    p = plan([zona(1, 40, 30)], [sensor("t1", 0, 0, "temperatura")], "temperatura")
    assert p.coverage_before_pct == 100 and p.proposals == []


def test_ignora_sensores_de_otro_tipo_desactivados_o_sin_posicion():
    sin_pos = s.Sensor(id="h9", parcel_id=1, type="humedad_suelo", unit="%")
    otros = [sensor("t1", 0, 0, "temperatura"), sensor("h2", 0, 0, activo=False), sin_pos]
    assert plan([zona(1, 40, 30)], otros).existing == 0


def test_humedad_del_suelo_pone_al_menos_uno_en_cada_zona():
    zonas = [zona(1, 200, 60, dy=60), zona(2, 8, 8, dy=-40)]  # una zona grande y otra diminuta
    p = plan(zonas, [], target_pct=10)  # aunque el objetivo se cumpla con la grande
    assert {x.zone_id for x in p.proposals} == {1, 2}


def test_temperatura_no_obliga_a_uno_por_zona():
    zonas = [zona(1, 30, 30, dx=-20), zona(2, 30, 30, dx=20)]
    p = plan(zonas, [], "temperatura")
    assert len(p.proposals) == 1  # un solo sensor de 60 m cubre las dos


def test_solo_cuenta_zonas_de_cultivo():
    p = plan([zona(1, 50, 50, tipo="no_crop")], [])
    assert (p.coverage_after_pct, p.proposals) == (0.0, [])


def test_respeta_el_maximo_de_sensores():
    p = plan([zona(1, 300, 300)], [], radius_m=5, max_new=3)
    assert len(p.proposals) == 3 and p.coverage_after_pct < 95


def test_cada_propuesta_dice_cuanto_anade_y_cuadra_con_el_total():
    p = plan([zona(1, 100, 60)], [])
    assert sum(x.covers_pct for x in p.proposals) == pytest.approx(p.coverage_after_pct - p.coverage_before_pct, abs=1)
    gains = [x.covers_pct for x in p.proposals]
    assert gains == sorted(gains, reverse=True)  # el voraz pone primero los que más cubren


def test_alcance_no_valido():
    with pytest.raises(ValueError):
        plan([zona(1, 10, 10)], [], radius_m=0)


def test_alcances_por_tipo():
    assert RANGE_M["humedad_suelo"] < RANGE_M["temperatura"]


# ------------------------------------------------------------------ API


def auth(role="lector"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.mark.usefixtures("datos_ejemplo")
def test_api_propone_sensores_de_suelo():
    r = client.get("/api/parcels/1/sensor-placement", headers=auth())
    assert r.status_code == 200
    d = r.json()
    assert d["sensor_type"] == "humedad_suelo" and d["radius_m"] == RANGE_M["humedad_suelo"]
    assert d["coverage_after_pct"] >= d["coverage_before_pct"]
    assert d["proposals"] and {"latitude", "longitude", "zone_id", "covers_pct"} <= d["proposals"][0].keys()


@pytest.mark.usefixtures("datos_ejemplo")
def test_api_parametros():
    r = client.get("/api/parcels/1/sensor-placement", params={"type": "temperatura", "radius_m": 30, "target_pct": 50},
                   headers=auth())
    d = r.json()
    assert (d["sensor_type"], d["radius_m"], d["target_pct"]) == ("temperatura", 30, 50)


@pytest.mark.usefixtures("api_db")
def test_api_errores():
    assert client.get("/api/parcels/1/sensor-placement").status_code == 401
    assert client.get("/api/parcels/999/sensor-placement", headers=auth()).status_code == 404
    assert client.get("/api/parcels/1/sensor-placement?type=radar", headers=auth()).status_code == 422
    assert client.get("/api/parcels/1/sensor-placement?radius_m=0", headers=auth()).status_code == 422


@pytest.mark.usefixtures("api_db")
def test_api_sin_zonas_no_propone_nada():
    d = client.get("/api/parcels/1/sensor-placement", headers=auth()).json()
    assert d["proposals"] == [] and d["coverage_after_pct"] == 0
