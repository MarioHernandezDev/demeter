"""Fase 9b: de dónde sale el agua (depósito o red) y depósitos con su tamaño."""

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.services.riego_simulacion import simulate
from tests.test_irrigation import consejo

pytestmark = pytest.mark.usefixtures("api_db")
client = TestClient(api)


def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---------------------------------------------------------------- origen del agua
def test_por_defecto_deposito_y_se_puede_cambiar_a_red():
    assert client.get("/api/parcels/1", headers=auth("lector")).json()["water_source"] == "deposito"
    r = client.patch("/api/parcels/1/water-source", json={"water_source": "red"}, headers=auth())
    assert r.status_code == 200, r.text
    assert r.json()["water_source"] == "red"
    assert client.get("/api/parcels/1/water", headers=auth("lector")).json()["water_source"] == "red"
    assert client.patch("/api/parcels/1/water-source", json={"water_source": "pozo"}, headers=auth()).status_code == 422
    assert client.patch("/api/parcels/1/water-source", json={"water_source": "red"}, headers=auth("lector")).status_code == 403
    assert client.patch("/api/parcels/9999/water-source", json={"water_source": "red"}, headers=auth()).status_code == 404


# ---------------------------------------------------------------- depósitos
def test_alta_cambio_y_baja_de_un_deposito():
    antes = client.get("/api/parcels/1/water", headers=auth()).json()["total_capacity_l"]
    r = client.post("/api/parcels/1/tanks", headers=auth(),
                    json={"name": "Depósito nuevo", "capacity_l": 12000, "latitude": 36.74, "longitude": -3.68})
    assert r.status_code == 201, r.text
    t = r.json()
    assert t["capacity_l"] == 12000 and t["level_sensor_id"] is None and t["available_l"] is None
    agua = client.get("/api/parcels/1/water", headers=auth()).json()
    assert agua["total_capacity_l"] == antes + 12000

    r = client.patch(f"/api/tanks/{t['id']}", json={"capacity_l": 15000, "name": "Aljibe"}, headers=auth())
    assert r.status_code == 200 and r.json()["capacity_l"] == 15000 and r.json()["name"] == "Aljibe"

    assert client.delete(f"/api/tanks/{t['id']}", headers=auth()).status_code == 204
    assert client.get("/api/parcels/1/water", headers=auth()).json()["total_capacity_l"] == antes
    assert client.patch(f"/api/tanks/{t['id']}", json={"capacity_l": 1}, headers=auth()).status_code == 404


def test_el_deposito_toma_el_nivel_de_su_sensor():
    d = client.post("/api/parcels/1/sensors", headers=auth(),
                    json={"type": "nivel_deposito", "latitude": 36.74, "longitude": -3.68}).json()["id"]
    t = client.post("/api/parcels/1/tanks", headers=auth(), json={"capacity_l": 10000, "level_sensor_id": d}).json()
    from demeter.api import routes
    client.post(f"/api/sensors/{d}/data", json={"value": 40}, headers={"X-API-Key": routes.INGEST_KEY})
    tanque = next(x for x in client.get("/api/parcels/1/water", headers=auth()).json()["tanks"] if x["id"] == t["id"])
    assert tanque["level_pct"] == 40 and tanque["available_l"] == 4000


def test_errores_de_deposito():
    h = auth()
    assert client.post("/api/parcels/1/tanks", headers=h, json={"capacity_l": 0}).status_code == 422
    assert client.post("/api/parcels/1/tanks", headers=h, json={"capacity_l": 100, "level_sensor_id": "t001"}).status_code == 422
    assert client.post("/api/parcels/1/tanks", headers=h, json={"capacity_l": 100, "level_sensor_id": "d002"}).status_code == 422  # de otra parcela
    assert client.post("/api/parcels/1/tanks", headers=auth("lector"), json={"capacity_l": 100}).status_code == 403
    assert client.post("/api/parcels/9999/tanks", headers=h, json={"capacity_l": 100}).status_code == 404
    assert client.delete("/api/tanks/9999", headers=h).status_code == 404


# ---------------------------------------------------------------- riego con agua de red
def test_con_agua_de_red_se_riega_sin_deposito():
    sin = consejo(depositos=[])
    assert sin.action == "wait"
    red = consejo(depositos=[], agua_red=True)
    assert red.action == "irrigate" and red.enough_water and red.total_liters > 0
    assert "Agua de red" in red.summary


def test_simulador_con_agua_de_red_no_se_queda_sin_agua():
    base = dict(minutes=60, area_m2=1000, moisture_before=20, threshold_low=25, threshold_high=60,
                available_l=0, capacity_l=0, flow_l_min=300)
    assert not simulate(**base).enough_water
    s = simulate(**base, agua_red=True)
    assert s.enough_water and any("Agua de red" in w for w in s.warnings)
    assert not any("No hay agua" in w for w in s.warnings)
