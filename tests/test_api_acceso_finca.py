"""Qué puede hacer cada cuenta sobre una finca: ``mi_rol``, ``puede_editar`` y el grupo (por finca, no por cuenta).

Sale del grupo de la finca o de su dueño (ver ``demeter/services/acceso.py``).
"""

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.api.geo import rectangle
from demeter.services import acceso

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)


def auth(role):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.mark.parametrize("cuenta, rol, edita", [("admin", "admin", True), ("tecnico", "tecnico", True), ("lector", "lector", False)])
def test_cada_finca_de_la_lista_dice_el_rol_de_quien_pregunta(cuenta, rol, edita):
    fincas = client.get("/api/parcels", headers=auth(cuenta)).json()
    assert fincas and all(f["mi_rol"] == rol and f["puede_editar"] is edita for f in fincas)
    assert all(f["grupo_id"] is not None and f["grupo_nombre"] == "Demo" for f in fincas)  # las fincas del seed son del grupo Demo


@pytest.mark.parametrize("cuenta, rol, edita", [("admin", "admin", True), ("tecnico", "tecnico", True), ("lector", "lector", False)])
def test_el_detalle_de_una_finca_tambien_lo_dice(cuenta, rol, edita):
    finca = client.get("/api/parcels/1", headers=auth(cuenta)).json()
    assert finca["mi_rol"] == rol and finca["puede_editar"] is edita


def test_el_dashboard_lleva_el_acceso_de_la_finca():
    datos = client.get("/api/dashboard", params={"parcel_id": 1}, headers=auth("lector")).json()
    assert datos["parcel"]["mi_rol"] == "lector" and datos["parcel"]["puede_editar"] is False


def test_crear_una_finca_devuelve_el_acceso_de_quien_la_crea():
    r = client.post("/api/parcels", json={"name": "Mi finca", "location": "Motril", "crop": "aguacate", "boundary": rectangle(36.7174, -3.4301, 120, 80).model_dump()}, headers=auth("tecnico"))
    assert r.status_code == 201
    # una finca personal: su dueño la controla entera, sea cual sea su rol en la plataforma
    assert r.json()["mi_rol"] == "admin" and r.json()["puede_editar"] is True
    assert r.json()["grupo_id"] is None and r.json()["grupo_nombre"] is None


def test_sin_acceso_recibe_lo_minimo():
    a = acceso.acceso_a_finca(999999, 1)  # cuenta que no existe
    assert a.mi_rol == "lector" and a.puede_editar is False
