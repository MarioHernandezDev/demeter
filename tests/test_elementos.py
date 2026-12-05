"""Elementos del terreno por tipo (editor de la finca, fase 6): árboles, invernaderos y tuberías."""

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.api.geo import offset, rectangle
from tests.conftest import al_grupo_demo

pytestmark = pytest.mark.usefixtures("api_db")
client = TestClient(api)
LAT, LON = 36.7585, -3.53


def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def parcela():
    r = client.post("/api/parcels", headers=auth(),
                    json={"name": "Elementos", "location": "Motril", "crop": "aguacate", "boundary": rectangle(LAT, LON, 100, 80).model_dump()})
    assert r.status_code == 201, r.text
    al_grupo_demo(r.json()["id"])  # que la vean también el técnico y el lector
    return r.json()["id"]


def arbol(dx=0, dy=0, cultivo="aguacate"):
    return {"type": "tree", "subtype": cultivo, "height_m": 4, "geometry": {"type": "Point", "coordinates": offset(LAT, LON, dx, dy)}}


def invernadero():
    return {"type": "greenhouse", "subtype": "multitunel", "height_m": 4.5, "geometry": rectangle(LAT, LON, 30, 20).model_dump()}


def tuberia():
    return {"type": "pipe", "subtype": "principal",
            "geometry": {"type": "LineString", "coordinates": [offset(LAT, LON, -40, 0), offset(LAT, LON, 40, 0)]}}


def poner(pid, elementos, tipos, role="tecnico"):
    return client.put(f"/api/parcels/{pid}/elementos", params={"tipos": tipos}, json={"elementos": elementos}, headers=auth(role))


def test_guardar_y_leer_por_tipo(parcela):
    r = poner(parcela, [arbol(0, 0), arbol(5, 0), invernadero()], "tree,greenhouse")
    assert r.status_code == 200, r.text
    assert sorted(e["type"] for e in r.json()) == ["greenhouse", "tree", "tree"]
    arboles = client.get(f"/api/parcels/{parcela}/elementos", params={"tipos": "tree"}, headers=auth("lector")).json()
    assert len(arboles) == 2 and arboles[0]["subtype"] == "aguacate" and arboles[0]["height_m"] == 4
    todos = client.get(f"/api/parcels/{parcela}/elementos", headers=auth("lector")).json()  # por defecto, los tres tipos
    assert len(todos) == 3


def test_guardar_sustituye_solo_esos_tipos(parcela):
    poner(parcela, [arbol(), invernadero(), tuberia()], "tree,greenhouse,pipe")
    assert poner(parcela, [arbol(1, 1), arbol(2, 2), arbol(3, 3)], "tree").status_code == 200
    tipos = sorted(e["type"] for e in client.get(f"/api/parcels/{parcela}/elementos", headers=auth()).json())
    assert tipos == ["greenhouse", "pipe", "tree", "tree", "tree"]
    assert poner(parcela, [], "tree").status_code == 200  # vaciar una capa
    assert [e["type"] for e in client.get(f"/api/parcels/{parcela}/elementos", params={"tipos": "tree"}, headers=auth()).json()] == []


def test_no_toca_muros_ni_bancales(parcela):
    muro = {"type": "wall", "subtype": "manual", "geometry": {"type": "LineString", "coordinates": [offset(LAT, LON, 0, 0), offset(LAT, LON, 10, 0)]}}
    assert client.post(f"/api/parcels/{parcela}/elements", json=muro, headers=auth()).status_code == 201
    poner(parcela, [arbol()], "tree")
    tipos = [e["type"] for e in client.get(f"/api/parcels/{parcela}/terrain", headers=auth()).json()["elements"]]
    assert "wall" in tipos and "tree" in tipos
    assert poner(parcela, [], "wall").status_code == 422  # los muros van por PUT /terreno


@pytest.mark.parametrize("malo, tipos", [
    ({**arbol(), "geometry": {"type": "LineString", "coordinates": [[LON, LAT], [LON + 1e-4, LAT]]}}, "tree"),  # geometría que no toca
    (invernadero(), "tree"),  # tipo que no se está guardando
    (arbol(500, 0), "tree"),  # fuera de la parcela
    ({**tuberia(), "geometry": {"type": "LineString", "coordinates": [offset(LAT, LON, 0, 0)]}}, "pipe"),  # un solo punto
])
def test_elementos_no_validos_dan_422(parcela, malo, tipos):
    assert poner(parcela, [malo], tipos).status_code == 422


def test_tipos_no_validos(parcela):
    assert poner(parcela, [], "arbol").status_code == 422
    assert client.get(f"/api/parcels/{parcela}/elementos", params={"tipos": ""}, headers=auth()).status_code == 422


def test_permisos(parcela):
    assert poner(parcela, [arbol()], "tree", role="lector").status_code == 403
    assert client.put(f"/api/parcels/{parcela}/elementos", params={"tipos": "tree"}, json={"elementos": []}).status_code == 401
    assert client.get("/api/parcels/9999/elementos", headers=auth()).status_code == 404
    assert client.patch(f"/api/parcels/{parcela}", json={"is_active": False}, headers=auth("admin")).status_code == 200
    assert poner(parcela, [arbol()], "tree", role="admin").status_code == 409


def test_los_caminos_se_guardan_como_linea(parcela):
    camino = {"type": "path", "geometry": {"type": "LineString", "coordinates": [offset(LAT, LON, -30, 5), offset(LAT, LON, 30, 5)]}}
    assert poner(parcela, [camino], "path").status_code == 200
    assert [e["type"] for e in client.get(f"/api/parcels/{parcela}/elementos", headers=auth()).json()] == ["path"]
    assert poner(parcela, [{**camino, "geometry": {"type": "Point", "coordinates": [LON, LAT]}}], "path").status_code == 422
