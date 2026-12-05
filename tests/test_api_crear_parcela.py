"""«Añadir parcela»: POST /parcels (el centro y los m² los calcula el servidor) y el 409 real al reactivar."""

import pytest
from fastapi.testclient import TestClient

from sqlmodel import Session

from demeter.api.app import api
from demeter.api.geo import offset, polygon_area_m2, polygon_centroid, rectangle
from demeter.api.schemas import Polygon
from demeter.db import conexion
from demeter.models import Parcel

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)


def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def cuerpo(**cambios):
    base = {"name": "Huerta Nueva", "location": "Carchuna", "crop": "aguacate",
            "boundary": rectangle(36.7174, -3.4301, 120, 80).model_dump()}
    base.update(cambios)
    return {k: v for k, v in base.items() if v is not None}


def crear(role="tecnico", **cambios):
    return client.post("/api/parcels", json=cuerpo(**cambios), headers=auth(role))


def baja(pid):
    assert client.patch(f"/api/parcels/{pid}", json={"is_active": False}, headers=auth("admin")).status_code == 200


# ---------------------------------------------------------------- crear con el contorno dibujado


def test_crear_con_contorno_calcula_el_centro_y_los_metros_cuadrados():
    r = crear()
    assert r.status_code == 201
    p = r.json()
    assert (p["name"], p["location"], p["crop"], p["is_active"]) == ("Huerta Nueva", "Carchuna", "aguacate", True)
    assert p["area_m2"] == pytest.approx(9600, rel=0.01)  # 120 × 80 m
    assert (p["latitude"], p["longitude"]) == pytest.approx((36.7174, -3.4301), abs=1e-5)
    assert p["boundary"]["type"] == "Polygon" and p["id"] > 3


def test_el_centro_es_el_centro_de_masas_aunque_haya_muchos_vertices_a_un_lado():
    lat0, lon0 = 36.7, -3.4
    base = rectangle(lat0, lon0, 100, 100).coordinates[0][:-1]
    extra = [offset(lat0, lon0, -50, y) for y in range(-40, 50, 9)]
    ring = [base[0], base[1], base[2], base[3], *reversed(extra)]
    ring.append(ring[0])
    poly = Polygon(coordinates=[ring])
    p = crear(boundary=poly.model_dump()).json()
    assert (p["latitude"], p["longitude"]) == pytest.approx((lat0, lon0), abs=2e-5)
    assert (p["latitude"], p["longitude"]) == polygon_centroid(poly)
    assert p["area_m2"] == polygon_area_m2(poly)


def test_si_se_manda_un_centro_con_contorno_se_ignora():
    p = crear(latitude=10.0, longitude=10.0).json()
    assert (p["latitude"], p["longitude"]) == pytest.approx((36.7174, -3.4301), abs=1e-5)


def test_la_parcela_creada_sale_en_las_listas_y_su_propietario_es_quien_la_crea():
    pid = crear().json()["id"]
    assert pid in [x["id"] for x in client.get("/api/parcels", headers=auth("tecnico")).json()]
    assert client.get(f"/api/parcels/{pid}", headers=auth("tecnico")).json()["boundary"] is not None
    assert client.get(f"/api/parcels/{pid}/sensors", headers=auth("tecnico")).json() == []  # no crea sensores
    assert client.get(f"/api/parcels/{pid}/terrain", headers=auth("tecnico")).json()["tanks"] == []  # ni depósitos
    # es personal: otra cuenta (aunque sea del grupo Demo) no la ve
    assert pid not in [x["id"] for x in client.get("/api/parcels", headers=auth("lector")).json()]
    assert client.get(f"/api/parcels/{pid}", headers=auth("lector")).status_code == 404
    # el técnico que la creó es su dueño
    tecnico = client.get("/api/auth/me", headers=auth("tecnico")).json()["id"]
    with Session(conexion.get_engine()) as s:
        assert s.get(Parcel, pid).owner_id == tecnico


def test_se_puede_dibujar_el_contorno_y_editarlo_despues():
    pid = crear().json()["id"]
    nuevo = rectangle(36.72, -3.43, 50, 50).model_dump()
    r = client.put(f"/api/parcels/{pid}/boundary", json={"boundary": nuevo}, headers=auth("tecnico"))
    assert r.status_code == 200 and r.json()["area_m2"] == pytest.approx(2500, rel=0.02)


# ---------------------------------------------------------------- crear sin contorno (con el centro)


def test_sin_contorno_hace_falta_el_centro_y_no_hay_superficie():
    r = crear(boundary=None, latitude=36.72, longitude=-3.43)
    assert r.status_code == 201
    p = r.json()
    assert (p["latitude"], p["longitude"]) == (36.72, -3.43) and p["boundary"] is None and p["area_m2"] is None
    assert crear(boundary=None, name="Otra").status_code == 422  # ni contorno ni centro
    assert crear(boundary=None, name="Otra", latitude=36.72).status_code == 422  # centro a medias


# ---------------------------------------------------------------- nombres


def test_el_nombre_no_se_repite_entre_las_activas_del_mismo_propietario():
    assert crear().status_code == 201
    for repetido in ("Huerta Nueva", "huerta nueva", "HUERTA NUEVA", " Huerta Nueva "):
        r = crear(name=repetido)
        assert r.status_code == 409, repetido
    assert crear(name="Huerta Nueva 2").status_code == 201


def test_otro_propietario_si_puede_usar_el_mismo_nombre():
    assert crear("tecnico").status_code == 201
    assert crear("admin").status_code == 201  # otro dueño, mismo nombre


def test_una_parcela_dada_de_baja_libera_su_nombre_y_reactivarla_da_409_si_ya_se_uso():
    a = crear().json()["id"]
    baja(a)
    b = crear()  # el nombre quedó libre
    assert b.status_code == 201
    r = client.patch(f"/api/parcels/{a}", json={"is_active": True}, headers=auth("admin"))  # ya lo usa b
    assert r.status_code == 409 and "llamada" in r.json()["detail"]
    assert client.get(f"/api/parcels/{a}", headers=auth("admin")).json()["is_active"] is False  # no cambió nada
    baja(b.json()["id"])
    assert client.patch(f"/api/parcels/{a}", json={"is_active": True}, headers=auth("admin")).status_code == 200


# ---------------------------------------------------------------- validación


@pytest.mark.parametrize("cambio", [
    {"name": ""}, {"name": "   "}, {"name": "x" * 101}, {"location": ""}, {"crop": ""}, {"crop": "   "},
    {"latitude": 95.0, "boundary": None}, {"longitude": -200.0, "boundary": None},
])
def test_datos_mal_formados_422(cambio):
    con_centro = {"latitude": 36.7, "longitude": -3.4, **cambio}
    assert client.post("/api/parcels", json=cuerpo(**con_centro), headers=auth()).status_code == 422


def test_contornos_imposibles_422():
    en_linea = {"type": "Polygon", "coordinates": [[[-3.43, 36.71], [-3.42, 36.72], [-3.41, 36.73], [-3.43, 36.71]]]}
    assert crear(boundary=en_linea).status_code == 422  # sin superficie
    pocos = {"type": "Polygon", "coordinates": [[[0, 0], [1, 1], [0, 0]]]}
    assert crear(boundary=pocos).status_code == 422
    fuera = {"type": "Polygon", "coordinates": [[[0, 95], [0, 96], [1, 96], [0, 95]]]}
    assert crear(boundary=fuera).status_code == 422
    assert client.get("/api/parcels", headers=auth("lector")).json().__len__() == 3  # no se creó nada


def test_los_espacios_de_los_textos_se_recortan():
    p = crear(name="  Mi finca  ", location="  Motril ", crop=" mango ").json()
    assert (p["name"], p["location"], p["crop"]) == ("Mi finca", "Motril", "mango")


# ---------------------------------------------------------------- permisos


def test_hace_falta_sesion_y_un_lector_solo_crea_fincas_personales():
    # cualquier cuenta con sesión crea fincas suyas (personales y de las que es admin); en un grupo hace falta ser
    # admin o técnico en él (ver test_api_aislamiento)
    assert client.post("/api/parcels", json=cuerpo()).status_code == 401
    r = crear("lector", name="De la lectora")
    assert r.status_code == 201 and r.json()["mi_rol"] == "admin" and r.json()["grupo_id"] is None
    gid = client.get("/api/groups", headers=auth("lector")).json()[0]["id"]
    assert client.post("/api/parcels", json={**cuerpo(name="En Demo"), "group_id": gid}, headers=auth("lector")).status_code == 403
    assert crear("admin").status_code == 201 and crear("tecnico", name="Otra").status_code == 201
