"""``GET /api/ingest/sensors``: a qué fincas y sensores puede mandar lecturas una app emisora (la del móvil).

Se pide con la clave de ingesta Y con la sesión de una cuenta, y solo devuelve las fincas que esa cuenta puede editar
y lo que hace falta para emitir.
"""

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)
KEY = {"X-API-Key": "demo-ingest-key"}


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def catalogo(rol="admin"):
    r = client.get("/api/ingest/sensors", headers={**KEY, **auth(rol)})
    assert r.status_code == 200
    return {p["id"]: p for p in r.json()["parcels"]}


# ---------------------------------------------------------------- quién puede pedirlo


def test_sin_clave_o_con_clave_mala_da_401():
    assert client.get("/api/ingest/sensors", headers=auth()).status_code == 401
    assert client.get("/api/ingest/sensors", headers={"X-API-Key": "otra", **auth()}).status_code == 401


@pytest.mark.parametrize("rol", ["admin", "tecnico", "lector"])
def test_un_token_de_usuario_solo_no_vale(rol):
    assert client.get("/api/ingest/sensors", headers=auth(rol)).status_code == 401


def test_la_clave_sola_ya_no_vale_hace_falta_iniciar_sesion():
    assert client.get("/api/ingest/sensors", headers=KEY).status_code == 401
    assert client.get("/api/ingest/sensors", headers={**KEY, "Authorization": "Bearer falso"}).status_code == 401


def test_cada_cuenta_solo_ve_las_fincas_que_puede_editar():
    import bcrypt

    from demeter.db import repositorio as repo

    h = bcrypt.hashpw(b"demo1234", bcrypt.gensalt(rounds=4)).decode("ascii")
    ana = repo.create_user("ana", "ana@example.com", "tecnico", password_hash=h, email_verified=True)
    beto = repo.create_user("beto", "beto@example.com", "tecnico", password_hash=h, email_verified=True)
    propia = repo.create_parcel(ana.id, "Finca de Ana", "Motril", "aguacate", 36.7, -3.5)
    grupo = repo.create_group("Cooperativa", beto.id)
    repo.add_member(grupo.id, ana.id, "lector")
    repo.create_parcel(beto.id, "Finca común", "Salobreña", "mango", 36.7, -3.6, group_id=grupo.id)

    def ve(nombre):
        r = client.get("/api/ingest/sensors", headers={**KEY, **auth(nombre)})
        assert r.status_code == 200
        return {p["name"] for p in r.json()["parcels"]}

    assert ve("ana") == {"Finca de Ana"}  # la del grupo, donde es lector, no: un lector no emite
    assert ve("beto") == {"Finca común"}
    repo.set_member_role(grupo.id, ana.id, "tecnico")
    assert ve("ana") == {"Finca de Ana", "Finca común"}  # ya puede editar la del grupo
    assert "Finca La Costa" in ve("admin")  # el admin de plataforma ve todas


# ---------------------------------------------------------------- qué devuelve


def test_devuelve_las_fincas_del_seed_con_los_sensores_de_cada_una():
    fincas = catalogo()
    assert [p["name"] for p in fincas.values()] == ["Finca La Costa", "Huerta del Río", "Vega de Motril"]
    costa = fincas[1]
    assert sorted(s["id"] for s in costa["sensors"]) == ["a001", "d001", "h001", "l001", "t001"]
    # cada finca solo trae los suyos: la Vega no tiene luminosidad
    assert sorted(s["id"] for s in fincas[3]["sensors"]) == ["a003", "d003", "h003", "t003"]
    suelo = next(s for s in costa["sensors"] if s["id"] == "h001")
    assert suelo["type"] == "humedad_suelo" and suelo["unit"] == "%"
    assert suelo["threshold_low"] == 25 and suelo["threshold_high"] == 60
    luz = next(s for s in costa["sensors"] if s["id"] == "l001")
    assert luz["threshold_low"] is None  # un lado sin umbral sale como null


def test_solo_trae_lo_que_hace_falta_para_emitir():
    finca = catalogo()[1]
    assert set(finca) == {"id", "name", "location", "crop", "sensors"}  # sin coordenadas ni superficie
    assert set(finca["sensors"][0]) == {"id", "type", "unit", "description", "threshold_low", "threshold_high"}


# ---------------------------------------------------------------- lo que cambia en la finca se nota


def test_un_sensor_dado_de_alta_desde_el_editor_aparece_con_su_codigo():
    r = client.post("/api/parcels/2/sensors", headers=auth("tecnico"),
                    json={"type": "humedad_suelo", "latitude": 36.74, "longitude": -3.68, "description": "Bancal nuevo"})
    assert r.status_code == 201
    codigo = r.json()["id"]
    ids = [s["id"] for s in catalogo()[2]["sensors"]]
    assert codigo in ids and ids.count(codigo) == 1


def test_un_sensor_dado_de_baja_no_sale():
    assert client.patch("/api/sensors/t001", headers=auth("admin"), json={"is_active": False}).status_code == 200
    assert "t001" not in [s["id"] for s in catalogo()[1]["sensors"]]


def test_una_finca_dada_de_baja_no_sale():
    assert client.patch("/api/parcels/3", headers=auth("admin"), json={"is_active": False}).status_code == 200
    assert 3 not in catalogo() and {1, 2} <= set(catalogo())


def test_con_el_catalogo_se_puede_emitir_a_cualquier_sensor_que_trae():
    # lo que hace la app del móvil: preguntar a qué mandar y mandar solo a eso
    for finca in catalogo().values():
        for sensor in finca["sensors"]:
            r = client.post(f"/api/sensors/{sensor['id']}/data", headers=KEY, json={"value": 20})
            assert r.status_code in (200, 422), (sensor["id"], r.status_code)  # 422: 20 fuera del rango de ese tipo
