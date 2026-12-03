"""API de plantar un cultivo en la finca o en una zona (issue #175)."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from demeter.api.app import api
from demeter.db import conexion, cultivos
from demeter.models import Zone

pytestmark = pytest.mark.usefixtures("api_db")
client = TestClient(api)
CUADRADO = '{"type": "Polygon", "coordinates": [[[-3.5, 36.7], [-3.49, 36.7], [-3.49, 36.71], [-3.5, 36.71], [-3.5, 36.7]]]}'
HOY = date.today().isoformat()


def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def zona(parcel_id=1):
    with Session(conexion.get_engine()) as session:
        z = Zone(parcel_id=parcel_id, name="Bancal", type="crop", boundary=CUADRADO)
        session.add(z)
        session.commit()
        return z.id


def plantar(crop_id, parcela=1, role="tecnico", **extra):
    return client.post(f"/api/parcels/{parcela}/plantings", headers=auth(role),
                       json={"crop_id": crop_id, "planted_at": HOY, **extra})


def test_catalogo_ordenado_y_visible_para_todos():
    cultivos.create_crop("Tomate")
    cultivos.create_crop("Aguacate", scientific_name="Persea americana")
    r = client.get("/api/crops", headers=auth("lector"))
    assert r.status_code == 200
    assert [c["name"] for c in r.json()] == ["Aguacate", "Tomate"]
    assert r.json()[0]["scientific_name"] == "Persea americana"
    assert client.get("/api/crops").status_code == 401


def test_ficha_de_un_cultivo_con_sus_rangos():
    c = cultivos.create_crop("Aguacate", scientific_name="Persea americana", kc=0.75)
    cultivos.set_crop_range(c.id, "temperatura", 5, 35)
    cultivos.set_crop_range(c.id, "humedad_suelo", 28, None)
    r = client.get(f"/api/crops/{c.id}", headers=auth("lector"))
    assert r.status_code == 200
    f = r.json()
    assert (f["name"], f["kc"], f["scientific_name"]) == ("Aguacate", 0.75, "Persea americana")
    assert f["ranges"] == [
        {"sensor_type": "humedad_suelo", "min_value": 28, "max_value": None},
        {"sensor_type": "temperatura", "min_value": 5, "max_value": 35},
    ]
    assert client.get("/api/crops/999", headers=auth()).status_code == 404
    assert client.get(f"/api/crops/{c.id}").status_code == 401


def test_plantar_en_la_finca_entera_y_listarlo():
    c = cultivos.create_crop("Aguacate")
    r = plantar(c.id)
    assert r.status_code == 201
    p = r.json()
    assert (p["crop_name"], p["parcel_id"], p["zone_id"], p["planted_at"], p["ended_at"]) == \
        ("Aguacate", 1, None, HOY, None)
    lista = client.get("/api/parcels/1/plantings", headers=auth("lector")).json()
    assert [x["id"] for x in lista] == [p["id"]]


def test_plantar_en_una_zona_y_en_la_finca_a_la_vez():
    c = cultivos.create_crop("Tomate")
    z = zona()
    assert plantar(c.id, zone_id=z).status_code == 201
    assert plantar(c.id).status_code == 201  # finca entera: es otro sitio
    lista = client.get("/api/parcels/1/plantings", headers=auth()).json()
    assert [x["zone_id"] for x in lista] == [None, z]  # primero la finca entera
    assert [x["zone_name"] for x in lista] == [None, "Bancal"]
    assert all(x["crop_name"] == "Tomate" for x in lista)


def test_el_lector_no_puede_plantar():
    c = cultivos.create_crop("Tomate")
    assert plantar(c.id, role="lector").status_code == 403


def test_repetir_el_mismo_cultivo_en_el_mismo_sitio_da_409():
    c = cultivos.create_crop("Tomate")
    assert plantar(c.id).status_code == 201
    assert plantar(c.id).status_code == 409


@pytest.mark.parametrize("extra", [{"crop_id": 999}, {"zone_id": 999}])
def test_cultivo_o_zona_inexistentes_dan_404(extra):
    c = cultivos.create_crop("Tomate")
    cuerpo = {"crop_id": c.id, "planted_at": HOY, **extra}
    r = client.post("/api/parcels/1/plantings", headers=auth(), json=cuerpo)
    assert r.status_code == 404


def test_zona_de_otra_finca_da_404():
    c = cultivos.create_crop("Tomate")
    assert plantar(c.id, zone_id=zona(parcel_id=2)).status_code == 404


def test_fecha_mal_escrita_da_422_y_finca_inexistente_404():
    c = cultivos.create_crop("Tomate")
    r = client.post("/api/parcels/1/plantings", headers=auth(), json={"crop_id": c.id, "planted_at": "ayer"})
    assert r.status_code == 422
    assert plantar(c.id, parcela=99).status_code == 404


def test_terminar_una_plantacion_la_quita_de_las_activas():
    c = cultivos.create_crop("Tomate")
    pid = plantar(c.id).json()["id"]
    r = client.post(f"/api/plantings/{pid}/end", headers=auth(), json={"ended_at": HOY})
    assert r.status_code == 200 and r.json()["ended_at"] == HOY
    assert client.get("/api/parcels/1/plantings", headers=auth()).json() == []
    assert plantar(c.id).status_code == 201  # ya se puede replantar


def test_terminar_dos_veces_409_fecha_anterior_422_inexistente_404_y_lector_403():
    c = cultivos.create_crop("Tomate")
    pid = plantar(c.id).json()["id"]
    ayer = (date.today() - timedelta(days=1)).isoformat()
    assert client.post(f"/api/plantings/{pid}/end", headers=auth(), json={"ended_at": ayer}).status_code == 422
    assert client.post(f"/api/plantings/{pid}/end", headers=auth("lector"), json={"ended_at": HOY}).status_code == 403
    assert client.post(f"/api/plantings/{pid}/end", headers=auth(), json={"ended_at": HOY}).status_code == 200
    assert client.post(f"/api/plantings/{pid}/end", headers=auth(), json={"ended_at": HOY}).status_code == 409
    assert client.post("/api/plantings/999/end", headers=auth(), json={"ended_at": HOY}).status_code == 404
