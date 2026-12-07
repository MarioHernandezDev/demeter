"""Alta de sensores a mano desde la lista (fase 9): código, unidad y umbrales del catálogo."""

import pytest
from fastapi.testclient import TestClient

from demeter.api import routes
from demeter.api.app import api
from demeter.services import sensores_catalogo as cat

pytestmark = pytest.mark.usefixtures("api_db")
client = TestClient(api)
LAT, LON = 36.7406, -3.6853


def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def alta(tipo, role="tecnico", parcela=1, **extra):
    return client.post(f"/api/parcels/{parcela}/sensors", headers=auth(role),
                       json={"type": tipo, "latitude": LAT, "longitude": LON, **extra})


# ---------------------------------------------------------------- catálogo
def test_catalogo_cubre_todos_los_tipos():
    from typing import get_args

    from demeter.api.schemas import SensorType

    assert set(cat.CATALOGO) == set(get_args(SensorType))
    assert len({d["prefijo"] for d in cat.CATALOGO.values()}) == len(cat.CATALOGO)  # prefijos distintos
    assert [x["tipo"] for x in cat.lista()] == list(cat.CATALOGO)


def test_siguiente_codigo():
    assert cat.siguiente_codigo("humedad_suelo", ["h001", "h003", "t009"]) == "h004"
    assert cat.siguiente_codigo("temperatura", []) == "t001"
    assert cat.siguiente_codigo("luminosidad", ["l999"]) == "l1000"
    assert cat.siguiente_codigo("humedad_suelo", ["hx", "h"]) == "h001"  # códigos raros no cuentan


# ---------------------------------------------------------------- API
def test_alta_con_codigo_unidad_y_umbrales_del_catalogo():
    r = alta("humedad_suelo", description="Bancal 7")
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["id"] == "h004" and s["parcel_id"] == 1 and s["unit"] == "%" and s["description"] == "Bancal 7"
    assert (s["threshold_low"], s["threshold_high"]) == (25.0, 60.0)
    assert (s["latitude"], s["longitude"]) == (LAT, LON) and s["is_active"] is True
    assert "h004" in [x["id"] for x in client.get("/api/parcels/1/sensors", headers=auth("lector")).json()]
    assert alta("humedad_suelo").json()["id"] == "h005"
    t = alta("temperatura").json()
    assert t["id"] == "t004" and t["unit"] == "ºC" and t["description"] == "Temperatura"  # sin nombre: el del tipo


def test_umbrales_de_un_solo_lado_en_el_catalogo_y_umbrales_propios():
    luz = alta("luminosidad").json()  # solo máximo
    assert (luz["threshold_low"], luz["threshold_high"]) == (None, 100)
    s = alta("humedad_suelo", threshold_low=30, threshold_high=55).json()
    assert (s["threshold_low"], s["threshold_high"]) == (30, 55)
    assert alta("humedad_suelo", threshold_low=60, threshold_high=20).status_code == 422


def test_el_sensor_nuevo_recibe_lecturas_con_su_codigo():
    codigo = alta("humedad_suelo").json()["id"]
    r = client.post(f"/api/sensors/{codigo}/data", json={"value": 31.5}, headers={"X-API-Key": routes.INGEST_KEY})
    assert r.status_code in (200, 201), r.text


def test_errores_y_permisos():
    assert alta("humedad_suelo", role="lector").status_code == 403
    assert client.post("/api/parcels/1/sensors", json={"type": "humedad_suelo", "latitude": LAT, "longitude": LON}).status_code == 401
    assert alta("radiacion").status_code == 422
    assert alta("humedad_suelo", parcela=9999).status_code == 404
    assert client.post("/api/parcels/1/sensors", headers=auth(), json={"type": "humedad_suelo", "latitude": 95, "longitude": LON}).status_code == 422
    assert client.patch("/api/parcels/1", json={"is_active": False}, headers=auth("admin")).status_code == 200
    assert alta("humedad_suelo", role="admin").status_code == 409


# ---------------------------------------------------------------- ponerle nombre a un sensor (PATCH description)
def _sensor(codigo, h, parcela=1):
    return next(x for x in client.get(f"/api/parcels/{parcela}/sensors", headers=h).json() if x["id"] == codigo)


def test_se_renombra_un_sensor_y_se_quita_el_nombre():
    h = auth("tecnico")
    r = client.patch("/api/sensors/t001", headers=h, json={"description": "  Bancal 1 norte "})
    assert r.status_code == 200 and r.json()["description"] == "Bancal 1 norte"
    assert _sensor("t001", h)["description"] == "Bancal 1 norte"
    for vacio in ("", None):
        r = client.patch("/api/sensors/t001", headers=h, json={"description": vacio})
        assert r.status_code == 200 and r.json()["description"] == ""


def test_renombrar_no_toca_lo_demas_y_respeta_el_limite():
    h = auth("tecnico")
    antes = _sensor("t001", h)
    despues = client.patch("/api/sensors/t001", headers=h, json={"description": "Norte"}).json()
    assert {**antes, "description": "Norte"} == despues
    assert client.patch("/api/sensors/t001", headers=h, json={"description": "x" * 101}).status_code == 422


def test_un_lector_no_renombra_y_el_sensor_ajeno_da_404():
    assert client.patch("/api/sensors/t001", headers=auth("lector"), json={"description": "x"}).status_code in (403, 404)
    assert client.patch("/api/sensors/zzz", headers=auth("tecnico"), json={"description": "x"}).status_code == 404


# ---------------------------------------------------------------- pH (#178)
def test_el_ph_se_da_de_alta_con_su_codigo_su_unidad_y_su_margen():
    """El tipo nuevo sale del catálogo: prefijo ``p``, unidad «pH» (no «%») y margen de 5,5 a 7,5."""
    assert cat.CATALOGO["ph"]["prefijo"] == "p" and cat.CATALOGO["ph"]["unidad"] == "pH"
    r = alta("ph", description="Bancal 2")
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["id"] == "p001" and s["type"] == "ph" and s["unit"] == "pH"
    assert (s["threshold_low"], s["threshold_high"]) == (5.5, 7.5)
    assert alta("ph").json()["id"] == "p002"
