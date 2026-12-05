"""Cada cuenta ve solo sus fincas y las de sus grupos; con acceso de lector no se edita (404 si no hay acceso)."""

import bcrypt
import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.api.geo import rectangle
from demeter.db import repositorio as repo

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)
_HASH = bcrypt.hashpw(b"demo1234", bcrypt.gensalt(rounds=4)).decode("ascii")


def _cuenta(nombre):
    return repo.create_user(nombre, f"{nombre}@example.com", "tecnico", password_hash=_HASH, email_verified=True)


def _auth(nombre):
    r = client.post("/api/auth/login", json={"username": nombre, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def mundo():
    ana, beto = _cuenta("ana"), _cuenta("beto")
    grupo = repo.create_group("Cooperativa", beto.id)
    repo.add_member(grupo.id, ana.id, "lector")
    propia = repo.create_parcel(ana.id, "Finca de Ana", "Motril", "aguacate", 36.7, -3.5)
    ajena = repo.create_parcel(beto.id, "Finca de Beto", "Almuñécar", "mango", 36.7, -3.7)
    comun = repo.create_parcel(beto.id, "Finca común", "Salobreña", "chirimoya", 36.7, -3.6, group_id=grupo.id)
    return {"propia": propia.id, "ajena": ajena.id, "comun": comun.id, "grupo": grupo.id}


def test_la_lista_solo_trae_lo_suyo_y_lo_de_sus_grupos(mundo):
    fincas = {f["id"]: f for f in client.get("/api/parcels", headers=_auth("ana")).json()}
    assert set(fincas) == {mundo["propia"], mundo["comun"]}
    assert fincas[mundo["propia"]]["mi_rol"] == "admin" and fincas[mundo["propia"]]["grupo_id"] is None
    assert fincas[mundo["comun"]]["mi_rol"] == "lector" and fincas[mundo["comun"]]["puede_editar"] is False
    assert fincas[mundo["comun"]]["grupo_nombre"] == "Cooperativa"


def test_una_finca_ajena_da_404_en_todo(mundo):
    h = _auth("ana")
    assert client.get(f"/api/parcels/{mundo['ajena']}", headers=h).status_code == 404
    assert client.get("/api/dashboard", params={"parcel_id": mundo["ajena"]}, headers=h).status_code == 404
    assert client.get("/api/alerts", params={"parcel_id": mundo["ajena"]}, headers=h).status_code == 404
    assert client.get(f"/api/parcels/{mundo['ajena']}/export.csv", headers=h).status_code == 404


def test_el_dashboard_sin_finca_usa_la_primera_visible(mundo):
    r = client.get("/api/dashboard", headers=_auth("ana"))
    assert r.status_code == 200 and r.json()["parcel"]["id"] == mundo["propia"]


def test_una_cuenta_sin_fincas_no_ve_ni_la_del_seed():
    _cuenta("nuevo")
    h = _auth("nuevo")
    assert client.get("/api/parcels", headers=h).json() == []
    assert client.get("/api/dashboard", headers=h).status_code == 404
    assert client.get("/api/parcels/1", headers=h).status_code == 404
    assert client.get("/api/alerts", headers=h).json() == []


def test_las_alertas_sin_finca_se_limitan_a_las_visibles(mundo):
    ana = client.get("/api/alerts", params={"limit": 200}, headers=_auth("tecnico"))  # tecnico del seed: grupo Demo
    todas = client.get("/api/alerts", params={"limit": 200}, headers=_auth("admin")).json()
    assert ana.status_code == 200 and len(ana.json()) == len(todas)  # el técnico del seed ve todo Demo
    assert client.get("/api/alerts", params={"limit": 200}, headers=_auth("ana")).json() == []


def test_un_lector_del_grupo_ve_pero_no_edita(mundo):
    h = _auth("ana")
    assert client.get(f"/api/parcels/{mundo['comun']}", headers=h).status_code == 200
    contorno = rectangle(36.7, -3.6, 50, 50).model_dump()
    assert client.put(f"/api/parcels/{mundo['comun']}/boundary", json={"boundary": contorno}, headers=h).status_code == 403
    assert client.post("/api/alerts/ack-all", params={"parcel_id": mundo["comun"]}, headers=h).status_code == 403
    # en su finca personal sí
    assert client.post("/api/alerts/ack-all", params={"parcel_id": mundo["propia"]}, headers=h).status_code == 200


def test_el_admin_de_la_plataforma_lo_ve_todo(mundo):
    ids = {f["id"] for f in client.get("/api/parcels", headers=_auth("admin")).json()}
    assert {mundo["propia"], mundo["ajena"], mundo["comun"]} <= ids
