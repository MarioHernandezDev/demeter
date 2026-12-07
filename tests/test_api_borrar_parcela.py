"""``DELETE /api/parcels/{id}``: eliminar una parcela para siempre, con todo lo suyo, y su vista previa."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, func, select

from demeter.api.app import api
from demeter.api.geo import rectangle
from demeter.db import conexion
from demeter.models import Alert, Irrigation, Parcel, Sensor, SensorData, TerrainElement, Transaction, Zone

pytestmark = pytest.mark.usefixtures("datos_ejemplo")  # parcela 1 con sensores, 24 h de lecturas, zonas y movimientos
client = TestClient(api)


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def nombre(pid, role="admin"):
    return client.get(f"/api/parcels/{pid}", headers=auth(role)).json()["name"]


def borrar(pid, confirm, role="admin"):
    return client.request("DELETE", f"/api/parcels/{pid}", json={"confirm": confirm}, headers=auth(role))


def cuenta(model, *where):
    with Session(conexion.get_engine()) as s:
        return s.exec(select(func.count()).select_from(model).where(*where)).one()


def test_vista_previa_dice_lo_que_se_va_a_perder():
    r = client.get("/api/parcels/1/delete-preview", headers=auth())
    assert r.status_code == 200
    p = r.json()
    assert p["parcel_id"] == 1 and p["name"] == nombre(1)
    assert p["sensors"] > 0 and p["readings"] > 0 and p["zones"] > 0


def test_el_admin_la_borra_con_todo_lo_suyo():
    sensores = [s["id"] for s in client.get("/api/parcels/1/sensors", headers=auth()).json()]
    assert sensores and cuenta(SensorData, SensorData.sensor_id.in_(sensores)) > 0
    r = borrar(1, nombre(1))
    assert r.status_code == 204, r.text
    assert client.get("/api/parcels/1", headers=auth()).status_code == 404
    assert all(x["id"] != 1 for x in client.get("/api/parcels?include_inactive=true", headers=auth()).json())
    for model in (Sensor, Zone, TerrainElement, Transaction, Irrigation):
        assert cuenta(model, model.parcel_id == 1) == 0, model.__name__
    assert cuenta(SensorData, SensorData.sensor_id.in_(sensores)) == 0
    assert cuenta(Alert, Alert.sensor_id.in_(sensores)) == 0
    assert cuenta(Parcel, Parcel.id == 2) == 1  # las demás siguen ahí


def test_con_riegos_programados_tambien_se_borra():
    from datetime import datetime, timedelta, timezone

    inicio = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    r = client.post("/api/parcels/1/irrigations", json={"start_at": inicio, "minutes": 20}, headers=auth("tecnico"))
    assert r.status_code == 201, r.text
    assert borrar(1, nombre(1)).status_code == 204
    assert cuenta(Irrigation, Irrigation.parcel_id == 1) == 0


def test_hay_que_escribir_el_nombre():
    n = nombre(1)
    assert borrar(1, "otra cosa").status_code == 422
    assert client.get("/api/parcels/1", headers=auth()).status_code == 200  # no se ha borrado nada
    assert borrar(1, f"  {n.upper()} ").status_code == 204  # sin mirar mayúsculas ni espacios


def test_sin_confirmacion_422():
    assert client.request("DELETE", "/api/parcels/1", json={}, headers=auth()).status_code == 422
    assert client.request("DELETE", "/api/parcels/1", headers=auth()).status_code == 422


def test_permisos():
    n = nombre(1)
    assert borrar(1, n, role="lector").status_code == 403
    assert client.get("/api/parcels/1/delete-preview", headers=auth("lector")).status_code == 403
    # el técnico no puede borrar una parcela que no es suya (las del seed son del admin)…
    assert borrar(1, n, role="tecnico").status_code == 403
    assert client.get("/api/parcels/1/delete-preview", headers=auth("tecnico")).status_code == 403
    # …pero sí las que ha creado él
    mia = client.post("/api/parcels", headers=auth("tecnico"), json={
        "name": "La mía", "location": "Motril", "crop": "mango", "boundary": rectangle(36.75, -3.53, 50, 40).model_dump()}).json()
    assert client.get(f"/api/parcels/{mia['id']}/delete-preview", headers=auth("tecnico")).status_code == 200
    assert borrar(mia["id"], "La mía", role="tecnico").status_code == 204
    assert client.request("DELETE", "/api/parcels/1", json={"confirm": n}).status_code == 401


def test_parcela_inexistente_404():
    assert borrar(9999, "x").status_code == 404


def test_una_parcela_de_baja_tambien_la_puede_borrar_el_admin():
    n = nombre(1)
    assert client.patch("/api/parcels/1", json={"is_active": False}, headers=auth()).status_code == 200
    assert borrar(1, n).status_code == 204


def test_una_parcela_sin_contorno_tambien_se_borra():
    mia = client.post("/api/parcels", headers=auth("tecnico"), json={
        "name": "Temporal", "location": "Motril", "crop": "mango", "latitude": 36.75, "longitude": -3.53}).json()
    assert borrar(mia["id"], "Temporal", role="tecnico").status_code == 204
    assert cuenta(Parcel, Parcel.id == mia["id"]) == 0


def test_avisa_por_websocket(monkeypatch):
    from demeter.services import eventos
    avisos = []
    monkeypatch.setattr(eventos, "publish", lambda pid, ev: avisos.append((pid, ev)))
    assert borrar(1, nombre(1)).status_code == 204
    assert avisos == [(1, {"type": "deleted", "parcel_id": 1})]
