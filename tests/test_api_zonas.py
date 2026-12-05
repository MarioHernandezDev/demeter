"""Fase 9c: zonas de cultivo dibujadas (cultivo, árboles, invernadero) y la API de recomendación."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.gemelo import servicio

pytestmark = pytest.mark.usefixtures("api_db")
client = TestClient(api)


def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def centro(pid=1):
    p = client.get(f"/api/parcels/{pid}", headers=auth()).json()
    return p["longitude"], p["latitude"]


def cuadro(lon, lat, d=0.0002):
    return {"type": "Polygon", "coordinates": [[[lon, lat], [lon + d, lat], [lon + d, lat + d], [lon, lat + d], [lon, lat]]]}


def test_guardar_cambiar_y_quitar_zonas():
    lon, lat = centro()
    h = auth()
    antes = client.get("/api/parcels/1/zonas", headers=h).json()
    r = client.put("/api/parcels/1/zonas", headers=h, json={"zonas": [
        *[{"id": z["id"], "name": z["name"], "kind": z["kind"] or "arboles", "crop": z["crop"], "boundary": z["boundary"]} for z in antes],
        {"name": "Invernadero 1", "kind": "invernadero", "boundary": cuadro(lon, lat)},
    ]})
    assert r.status_code == 200, r.text
    nuevas = r.json()
    inv = next(z for z in nuevas if z["name"] == "Invernadero 1")
    assert inv["kind"] == "invernadero" and inv["area_m2"] > 300 and len(nuevas) == len(antes) + 1
    # cambiar el nombre y quitar el invernadero
    r = client.put("/api/parcels/1/zonas", headers=h, json={"zonas": [
        {"id": inv["id"], "name": "Túnel", "kind": "invernadero", "boundary": cuadro(lon, lat)}]
        + [{"id": z["id"], "name": z["name"], "kind": z["kind"] or "arboles", "boundary": z["boundary"]} for z in antes]})
    assert next(z for z in r.json() if z["id"] == inv["id"])["name"] == "Túnel"
    keep = [{"id": z["id"], "name": z["name"], "kind": z["kind"] or "arboles", "boundary": z["boundary"]} for z in antes]
    assert len(client.put("/api/parcels/1/zonas", headers=h, json={"zonas": keep}).json()) == len(antes)


def test_una_zona_con_riegos_no_se_quita():
    from demeter.db import conexion
    from demeter.models import Irrigation

    lon, lat = centro()
    h = auth()
    z = client.put("/api/parcels/1/zonas", headers=h, json={"zonas": [
        {"name": "Regada", "kind": "cultivo", "boundary": cuadro(lon, lat)}]}).json()[0]
    with conexion.open_session() as s:
        s.add(Irrigation(parcel_id=1, zone_id=z["id"], start_at=datetime.now(timezone.utc) + timedelta(hours=1),
                         minutes=10, status="programado", created_by=1))
        s.commit()
    r = client.put("/api/parcels/1/zonas", headers=h, json={"zonas": []})
    assert r.status_code == 409 and "Regada" in r.json()["detail"]
    assert len(client.get("/api/parcels/1/zonas", headers=h).json()) == 1  # no se ha tocado nada


def test_errores_de_zonas():
    from demeter.api import schemas as s
    from demeter.db import repositorio as repo

    lon, lat = centro()
    repo.set_boundary(1, s.Polygon.model_validate(cuadro(lon - 0.001, lat - 0.001, 0.002)), 40000)
    h = auth()
    assert client.put("/api/parcels/1/zonas", headers=h, json={"zonas": [
        {"name": "Lejos", "kind": "cultivo", "boundary": cuadro(lon + 1, lat)}]}).status_code == 422
    assert client.put("/api/parcels/1/zonas", headers=h, json={"zonas": [
        {"name": "X", "kind": "huerto", "boundary": cuadro(lon, lat)}]}).status_code == 422
    assert client.put("/api/parcels/1/zonas", headers=h, json={"zonas": [
        {"id": 99999, "name": "X", "kind": "cultivo", "boundary": cuadro(lon, lat)}]}).status_code == 404
    assert client.put("/api/parcels/1/zonas", headers=auth("lector"), json={"zonas": []}).status_code == 403


def test_recomendar_sin_ign_calcula_sin_relieve(monkeypatch):
    def caido(*a, **k):
        raise servicio.ServicioIGN("sin red")

    monkeypatch.setattr(servicio, "_ign", caido)
    monkeypatch.setattr("demeter.gemelo.mdt_fino.hojas", lambda: [])
    lon, lat = -3.5150, 36.7300
    body = {
        "boundary": cuadro(lon, lat, 0.001), "cultivo": "aguacate",
        "zonas": [{"nombre": "Aguacates", "tipo": "arboles", "boundary": cuadro(lon, lat, 0.0008)},
                  {"nombre": "Invernadero", "tipo": "invernadero", "boundary": cuadro(lon + 0.0008, lat + 0.0008, 0.0002)}],
        "sensores": [{"tipo": "temperatura", "codigo": "t001", "lon": lon + 0.0009, "lat": lat + 0.0009}],
        "depositos": [{"nombre": "Balsa", "lon": lon, "lat": lat}],
    }
    r = client.post("/api/gemelo/sensores-recomendados", headers=auth(), json=body)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["relieve"] is None and any("sin el relieve" in a for a in j["avisos"])
    tipos = [x["tipo"] for x in j["recomendaciones"]]
    assert tipos.count("humedad_suelo") >= 2 and "nivel_deposito" in tipos and "luminosidad" in tipos
    inv_t = next(x for x in j["recomendaciones"] if x["tipo"] == "temperatura" and x["zona"] == "Invernadero")
    assert inv_t["ya_hay"] == "t001"  # el que hay dentro del invernadero ya lo cubre
    for x in j["recomendaciones"]:
        assert abs(x["coordinates"][0] - lon) < 0.002 and abs(x["coordinates"][1] - lat) < 0.002
    assert client.post("/api/gemelo/sensores-recomendados", headers=auth("lector"), json=body).status_code == 200  # solo calcula: vale con sesión


def test_recomendar_sin_zonas_usa_la_parcela(monkeypatch):
    monkeypatch.setattr(servicio, "_ign", lambda *a, **k: (_ for _ in ()).throw(servicio.ServicioIGN("x")))
    monkeypatch.setattr("demeter.gemelo.mdt_fino.hojas", lambda: [])
    j = client.post("/api/gemelo/sensores-recomendados", headers=auth(),
                    json={"boundary": cuadro(-3.515, 36.73, 0.0005), "cultivo": "mango"}).json()
    assert any("parcela entera" in a for a in j["avisos"])
    assert {x["zona"] for x in j["recomendaciones"]} == {"Toda la parcela"}


def test_la_zona_de_toda_la_parcela_sigue_al_borde_nuevo():
    lon, lat = centro()
    h = auth()
    borde = cuadro(lon - 0.001, lat - 0.001, 0.002)
    assert client.put("/api/parcels/1/boundary", headers=h, json={"boundary": borde}).status_code == 200
    r = client.put("/api/parcels/1/zonas", headers=h, json={"zonas": [
        {"name": "Toda", "kind": "arboles", "boundary": borde},
        {"name": "Trozo", "kind": "cultivo", "boundary": cuadro(lon, lat)}]})
    assert r.status_code == 200, r.text
    nuevo = cuadro(lon - 0.0012, lat - 0.0012, 0.0024)
    assert client.put("/api/parcels/1/boundary", headers=h, json={"boundary": nuevo}).status_code == 200
    zonas = {z["name"]: z for z in client.get("/api/parcels/1/zonas", headers=h).json()}
    assert zonas["Toda"]["boundary"]["coordinates"] == nuevo["coordinates"]
    assert zonas["Trozo"]["boundary"]["coordinates"] == cuadro(lon, lat)["coordinates"]  # la otra no se mueve
