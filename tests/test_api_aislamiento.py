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


# ---------------------------------------------------------------- grupos: listar y crear fincas en ellos


def _crear(h, **extra):
    cuerpo = {"name": "Nueva", "location": "Motril", "crop": "aguacate",
              "boundary": rectangle(36.7, -3.5, 60, 40).model_dump(), **extra}
    return client.post("/api/parcels", json=cuerpo, headers=h)


def test_mis_grupos_con_mi_rol(mundo):
    g = client.get("/api/groups", headers=_auth("ana")).json()
    assert g == [{"id": mundo["grupo"], "name": "Cooperativa", "mi_rol": "lector", "puede_crear_fincas": False}]
    assert [x["name"] for x in client.get("/api/groups", headers=_auth("beto")).json()] == ["Cooperativa"]
    assert [x["name"] for x in client.get("/api/groups", headers=_auth("tecnico")).json()] == ["Demo"]


def test_crear_una_finca_en_un_grupo_donde_soy_tecnico_o_admin(mundo):
    r = _crear(_auth("beto"), group_id=mundo["grupo"])
    assert r.status_code == 201 and r.json()["grupo_id"] == mundo["grupo"] and r.json()["mi_rol"] == "admin"
    # y la ve Ana, que es lectora del grupo
    ids = [f["id"] for f in client.get("/api/parcels", headers=_auth("ana")).json()]
    assert r.json()["id"] in ids


def test_un_lector_del_grupo_no_crea_fincas_en_el_y_un_ajeno_no_sabe_que_existe(mundo):
    assert _crear(_auth("ana"), group_id=mundo["grupo"]).status_code == 403
    _cuenta("curioso")
    assert _crear(_auth("curioso"), group_id=mundo["grupo"]).status_code == 404
    assert _crear(_auth("beto"), group_id=99999).status_code == 404


def test_sin_group_id_la_finca_sigue_siendo_personal(mundo):
    r = _crear(_auth("beto"))
    assert r.status_code == 201 and r.json()["grupo_id"] is None


# ---------------------------------------------------------------- editar depende de la finca, no de la cuenta


def _cuenta_lector(nombre):
    return repo.create_user(nombre, f"{nombre}@example.com", "lector", password_hash=_HASH, email_verified=True)


def test_una_cuenta_de_rol_lector_es_admin_de_sus_propias_fincas():
    _cuenta_lector("recien")  # así nacen las cuentas nuevas
    h = _auth("recien")
    r = _crear(h, name="Mi huerto")
    assert r.status_code == 201 and r.json()["mi_rol"] == "admin" and r.json()["puede_editar"] is True
    pid = r.json()["id"]
    s = client.post(f"/api/parcels/{pid}/sensors", headers=h, json={"type": "humedad_suelo", "latitude": 36.7, "longitude": -3.5})
    assert s.status_code == 201
    assert client.post(f"/api/parcels/{pid}/tanks", headers=h, json={"capacity_l": 1000}).status_code == 201
    assert client.post(f"/api/parcels/{pid}/tasks", headers=h, json={"title": "Regar", "due_date": "2026-12-10"}).status_code in (201, 422)
    assert client.patch(f"/api/sensors/{s.json()['id']}", headers=h, json={"threshold_high": 90}).status_code == 200


def test_un_lector_del_grupo_no_escribe_aunque_su_cuenta_sea_tecnica(mundo):
    # Ana es técnica de plataforma, pero lectora del grupo Cooperativa
    h = _auth("ana")
    assert client.post(f"/api/parcels/{mundo['comun']}/tanks", headers=h, json={"capacity_l": 500}).status_code == 403
    assert client.post(f"/api/parcels/{mundo['comun']}/sensors", headers=h,
                       json={"type": "humedad_suelo", "latitude": 36.7, "longitude": -3.6}).status_code == 403
    assert client.post(f"/api/parcels/{mundo['propia']}/tanks", headers=h, json={"capacity_l": 500}).status_code == 201


def test_los_sensores_de_baja_solo_los_ve_quien_puede_editar(mundo):
    h_beto, h_ana = _auth("beto"), _auth("ana")  # Beto admin del grupo, Ana lectora
    s = client.post(f"/api/parcels/{mundo['comun']}/sensors", headers=h_beto,
                    json={"type": "humedad_suelo", "latitude": 36.7, "longitude": -3.6}).json()["id"]
    assert client.patch(f"/api/sensors/{s}", headers=h_beto, json={"is_active": False}).status_code == 200
    assert s in [x["id"] for x in client.get(f"/api/parcels/{mundo['comun']}/sensors", headers=h_beto).json()]
    assert s not in [x["id"] for x in client.get(f"/api/parcels/{mundo['comun']}/sensors", headers=h_ana).json()]
    assert client.get(f"/api/sensors/{s}/data", headers=h_ana).status_code == 404


# ---------------------------------------------------------------- gestión de grupos


def test_crear_un_grupo_te_hace_su_admin():
    _cuenta_lector("carla")
    h = _auth("carla")
    r = client.post("/api/groups", json={"name": "Mi cooperativa"}, headers=h)
    assert r.status_code == 201
    j = r.json()
    assert j["mi_rol"] == "admin" and j["puede_crear_fincas"] is True
    assert [(m["username"], m["role"]) for m in j["members"]] == [("carla", "admin")]
    assert [g["name"] for g in client.get("/api/groups", headers=h).json()] == ["Mi cooperativa"]
    assert client.post("/api/groups", json={"name": "  "}, headers=h).status_code == 422


def test_solo_los_miembros_ven_el_grupo_y_solo_el_admin_ve_los_correos(mundo):
    g = mundo["grupo"]
    assert client.get(f"/api/groups/{g}", headers=_auth("tecnico")).status_code == 404  # no es miembro
    admin_ve = client.get(f"/api/groups/{g}", headers=_auth("beto")).json()
    assert {m["username"]: m["email"] for m in admin_ve["members"]} == {"beto": "beto@example.com", "ana": "ana@example.com"}
    lector_ve = client.get(f"/api/groups/{g}", headers=_auth("ana")).json()
    assert lector_ve["mi_rol"] == "lector" and all(m["email"] is None for m in lector_ve["members"])


def test_el_admin_cambia_roles_y_el_ultimo_admin_no_se_puede_bajar(mundo):
    g, ana = mundo["grupo"], repo.get_user_by_username("ana").id
    url = lambda uid: f"/api/groups/{g}/members/{uid}"
    assert client.patch(url(ana), json={"role": "tecnico"}, headers=_auth("ana")).status_code == 403  # lectora: no cambia roles
    r = client.patch(url(ana), json={"role": "tecnico"}, headers=_auth("beto"))
    assert r.status_code == 200 and {m["username"]: m["role"] for m in r.json()["members"]}["ana"] == "tecnico"
    assert client.patch(url(repo.get_user_by_username("beto").id), json={"role": "lector"}, headers=_auth("beto")).status_code == 409
    assert client.patch(url(99999), json={"role": "lector"}, headers=_auth("beto")).status_code == 404
    assert client.patch(url(ana), json={"role": "dueño"}, headers=_auth("beto")).status_code == 422


def test_sacar_a_alguien_o_salirse(mundo):
    g, ana, beto = mundo["grupo"], repo.get_user_by_username("ana").id, repo.get_user_by_username("beto").id
    assert client.delete(f"/api/groups/{g}/members/{beto}", headers=_auth("ana")).status_code == 403  # lectora no echa a nadie
    assert client.delete(f"/api/groups/{g}/members/{beto}", headers=_auth("beto")).status_code == 409  # último admin
    assert client.delete(f"/api/groups/{g}/members/{ana}", headers=_auth("ana")).status_code == 204  # se sale ella
    assert client.get(f"/api/parcels/{mundo['comun']}", headers=_auth("ana")).status_code == 404  # ya no ve sus fincas
    assert client.delete(f"/api/groups/{g}/members/{ana}", headers=_auth("beto")).status_code == 404


# ---------------------------------------------------------------- pasar una finca personal a un grupo


def _mover(h, pid, gid):
    return client.put(f"/api/parcels/{pid}/group", json={"group_id": gid}, headers=h)


def test_el_dueno_pasa_su_finca_personal_a_un_grupo_y_los_miembros_la_ven(mundo):
    # Beto (admin de «Cooperativa») tiene una finca personal; Ana es lectora del grupo y no la ve
    assert client.get(f"/api/parcels/{mundo['ajena']}", headers=_auth("ana")).status_code == 404
    r = _mover(_auth("beto"), mundo["ajena"], mundo["grupo"])
    assert r.status_code == 200 and r.json()["grupo_id"] == mundo["grupo"] and r.json()["mi_rol"] == "admin"
    f = client.get(f"/api/parcels/{mundo['ajena']}", headers=_auth("ana")).json()
    assert f["mi_rol"] == "lector" and f["puede_editar"] is False and f["grupo_nombre"] == "Cooperativa"


def test_solo_el_dueno_y_siendo_admin_o_tecnico_del_grupo(mundo):
    # Ana es lectora del grupo: no puede aunque la finca sea suya
    assert _mover(_auth("ana"), mundo["propia"], mundo["grupo"]).status_code == 403
    # una finca ajena (personal de Beto) no la ve nadie más: 404
    assert _mover(_auth("ana"), mundo["ajena"], mundo["grupo"]).status_code == 404
    # el admin de la plataforma la ve pero no es su dueño
    assert _mover(_auth("admin"), mundo["ajena"], mundo["grupo"]).status_code == 403
    # un grupo que no es suyo o no existe
    _cuenta("curioso")
    f = client.post("/api/parcels", json={"name": "De curioso", "location": "Motril", "crop": "mango",
                                          "boundary": rectangle(36.7, -3.5, 50, 50).model_dump()}, headers=_auth("curioso")).json()
    assert _mover(_auth("curioso"), f["id"], mundo["grupo"]).status_code == 404
    assert _mover(_auth("curioso"), f["id"], 99999).status_code == 404


def test_es_de_un_solo_sentido_y_respeta_el_nombre_unico_del_grupo(mundo):
    h = _auth("beto")
    assert _mover(h, mundo["comun"], mundo["grupo"]).status_code == 409  # ya es del grupo
    repo.create_parcel(repo.get_user_by_username("beto").id, "Finca común", "Motril", "mango", 36.7, -3.5)  # mismo nombre que la del grupo
    otra = [f for f in client.get("/api/parcels", headers=h).json() if f["grupo_id"] is None and f["name"] == "Finca común"][0]
    r = _mover(h, otra["id"], mundo["grupo"])
    assert r.status_code == 409 and "Finca común" in r.json()["detail"]
    assert client.get(f"/api/parcels/{otra['id']}", headers=h).json()["grupo_id"] is None  # no se movió


def test_es_propietario_marca_las_fincas_creadas_por_quien_consulta(mundo):
    """El front decide con ``es_propietario`` quién ve «Mover a un grupo»: el dueño, no un miembro ni el admin de plataforma."""
    ana = {f["id"]: f for f in client.get("/api/parcels", headers=_auth("ana")).json()}
    assert ana[mundo["propia"]]["es_propietario"] is True and ana[mundo["comun"]]["es_propietario"] is False
    assert client.get(f"/api/parcels/{mundo['propia']}", headers=_auth("ana")).json()["es_propietario"] is True
    assert client.get(f"/api/parcels/{mundo['comun']}", headers=_auth("ana")).json()["es_propietario"] is False
    beto = {f["id"]: f for f in client.get("/api/parcels", headers=_auth("beto")).json()}
    assert beto[mundo["comun"]]["es_propietario"] is True and beto[mundo["ajena"]]["es_propietario"] is True
    admin = {f["id"]: f for f in client.get("/api/parcels", headers=_auth("admin")).json()} if repo.get_user_by_username("admin") else {}
    assert all(admin[mundo[k]]["es_propietario"] is False for k in ("propia", "ajena", "comun")) if admin else True
