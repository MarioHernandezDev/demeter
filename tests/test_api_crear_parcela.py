"""``POST /api/parcels`` («Añadir parcela») y el nombre único al reactivar una parcela."""

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.api.geo import rectangle

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def body(**extra):
    base = {"name": "Bancal Nuevo", "location": "Motril", "crop": "aguacate"}
    return {**base, **extra}


def con_contorno(**extra):
    return body(boundary=rectangle(36.7585, -3.53, 120, 80).model_dump(), **extra)


def test_crear_con_contorno_calcula_centro_y_superficie():
    r = client.post("/api/parcels", json=con_contorno(), headers=auth("tecnico"))
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["name"] == "Bancal Nuevo" and p["is_active"] is True
    assert p["area_m2"] == pytest.approx(9600, rel=1e-3)
    assert p["latitude"] == pytest.approx(36.7585, abs=1e-5)
    assert p["longitude"] == pytest.approx(-3.53, abs=1e-5)
    assert p["boundary"]["coordinates"][0][0] == p["boundary"]["coordinates"][0][-1]
    # aparece en la lista y se puede pedir
    assert any(x["id"] == p["id"] for x in client.get("/api/parcels", headers=auth("lector")).json())
    assert client.get(f"/api/parcels/{p['id']}", headers=auth("lector")).json()["boundary"] is not None


def test_crear_solo_con_el_centro():
    r = client.post("/api/parcels", json=body(latitude=36.7, longitude=-3.5), headers=auth())
    assert r.status_code == 201
    assert r.json()["boundary"] is None and r.json()["area_m2"] is None


def test_un_lector_no_puede_crear():
    assert client.post("/api/parcels", json=con_contorno(), headers=auth("lector")).status_code == 403


def test_sin_sesion_da_401():
    assert client.post("/api/parcels", json=con_contorno()).status_code == 401


def test_sin_contorno_ni_centro_da_422():
    assert client.post("/api/parcels", json=body(), headers=auth()).status_code == 422


def test_contorno_sin_superficie_da_422():
    linea = {"type": "Polygon", "coordinates": [[[-3.5, 36.7], [-3.49, 36.7], [-3.48, 36.7], [-3.5, 36.7]]]}
    assert client.post("/api/parcels", json=body(boundary=linea), headers=auth()).status_code == 422


def test_contorno_con_pocos_vertices_da_422():
    malo = {"type": "Polygon", "coordinates": [[[-3.5, 36.7], [-3.49, 36.7], [-3.5, 36.7]]]}
    assert client.post("/api/parcels", json=body(boundary=malo), headers=auth()).status_code == 422


def test_nombre_repetido_del_mismo_propietario_da_409_sin_mirar_mayusculas():
    assert client.post("/api/parcels", json=con_contorno(), headers=auth()).status_code == 201
    r = client.post("/api/parcels", json=con_contorno(name="  bancal nuevo "), headers=auth())
    assert r.status_code == 409 and "Bancal Nuevo" in r.json()["detail"]


def test_el_mismo_nombre_vale_para_otro_propietario():
    assert client.post("/api/parcels", json=con_contorno(), headers=auth("admin")).status_code == 201
    assert client.post("/api/parcels", json=con_contorno(), headers=auth("tecnico")).status_code == 201


def test_una_parcela_de_baja_libera_el_nombre_y_al_reactivarla_da_409():
    a = client.post("/api/parcels", json=con_contorno(), headers=auth()).json()
    assert client.patch(f"/api/parcels/{a['id']}", json={"is_active": False}, headers=auth()).status_code == 200
    assert client.post("/api/parcels", json=con_contorno(), headers=auth()).status_code == 201
    r = client.patch(f"/api/parcels/{a['id']}", json={"is_active": True}, headers=auth())
    assert r.status_code == 409
