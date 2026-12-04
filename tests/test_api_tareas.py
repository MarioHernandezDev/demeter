"""Tareas propias del panel: apuntarlas para un día, tacharlas y borrarlas (``/api/parcels/{id}/tasks``)."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api

client = TestClient(api)
pytestmark = pytest.mark.usefixtures("datos_ejemplo")


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_apuntar_tachar_y_borrar():
    h = auth("tecnico")
    hoy = date.today()
    manana = hoy + timedelta(days=1)
    r = client.post("/api/parcels/1/tasks", json={"title": " Podar el bancal 3 ", "due_on": str(manana)}, headers=h)
    assert r.status_code == 201
    t = r.json()
    assert t["title"] == "Podar el bancal 3" and t["due_on"] == str(manana) and t["done"] is False

    lista = client.get("/api/parcels/1/tasks", params={"desde": str(hoy)}, headers=h).json()
    assert [x["id"] for x in lista] == [t["id"]]

    assert client.patch(f"/api/tasks/{t['id']}", json={"done": True}, headers=h).json()["done"] is True
    assert client.delete(f"/api/tasks/{t['id']}", headers=h).status_code == 204
    assert client.get("/api/parcels/1/tasks", headers=h).json() == []


def test_hechas_de_dias_pasados_no_salen_y_las_atrasadas_si():
    h = auth()
    hoy = date.today()
    ayer = str(hoy - timedelta(days=1))
    hecha = client.post("/api/parcels/1/tasks", json={"title": "Hecha", "due_on": ayer}, headers=h).json()
    client.patch(f"/api/tasks/{hecha['id']}", json={"done": True}, headers=h)
    atrasada = client.post("/api/parcels/1/tasks", json={"title": "Atrasada", "due_on": ayer}, headers=h).json()
    ids = [x["id"] for x in client.get("/api/parcels/1/tasks", params={"desde": str(hoy)}, headers=h).json()]
    assert ids == [atrasada["id"]]


def test_permisos_y_validacion():
    hoy = str(date.today())
    assert client.post("/api/parcels/1/tasks", json={"title": "x", "due_on": hoy}, headers=auth("lector")).status_code == 403
    assert client.post("/api/parcels/1/tasks", json={"title": "  ", "due_on": hoy}, headers=auth()).status_code == 422
    assert client.post("/api/parcels/999/tasks", json={"title": "x", "due_on": hoy}, headers=auth()).status_code == 404
    assert client.patch("/api/tasks/9999", json={"done": True}, headers=auth()).status_code == 404
