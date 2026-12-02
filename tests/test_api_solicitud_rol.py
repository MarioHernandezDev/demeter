"""«Quiero ser técnico»: la solicitud de rol del registro, cómo la ve el admin y cómo se cierra.

El repositorio (``requested_role``, de David) ya garantiza las reglas de la base de datos; aquí se prueba lo de la API:
el registro la acepta (solo ``tecnico``), sale en ``User``, el admin la filtra, la descarta con ``null`` y la aprueba
cambiando el rol.
"""

import re

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.db import repositorio as repo
from demeter.services import correo

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)
NUEVO = {"username": "Marta", "email": "marta@correo.es", "password": "una-clave-larga"}


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def registrar(**cambios):
    return client.post("/api/auth/register", json={**NUEVO, **cambios})


def uid(nombre="marta"):
    return repo.get_user_by_username(nombre).id


def pendientes():
    r = client.get("/api/users", params={"requested_role": "tecnico"}, headers=auth())
    return r.json()


# ---------------------------------------------------------------- registro

def test_registrarse_pidiendo_ser_tecnico_no_da_el_rol():
    assert registrar(requested_role="tecnico").status_code == 202
    fila = repo.get_user_by_username("marta")
    assert fila.role == "lector" and fila.requested_role == "tecnico"


def test_sin_pedirlo_no_hay_solicitud():
    registrar()
    assert repo.get_user_by_username("marta").requested_role is None


@pytest.mark.parametrize("valor", ["admin", "lector", "dios", ""])
def test_solo_se_puede_pedir_tecnico(valor):
    assert registrar(requested_role=valor).status_code == 422
    assert repo.get_user_by_username("marta") is None


def test_un_role_en_el_registro_se_ignora_y_la_solicitud_sigue_su_camino():
    registrar(role="admin", requested_role="tecnico")
    fila = repo.get_user_by_username("marta")
    assert fila.role == "lector" and fila.requested_role == "tecnico"


def test_el_registro_con_un_correo_ya_usado_responde_igual_y_no_crea_ni_solicita_nada():
    a = registrar()
    b = client.post("/api/auth/register", json={**NUEVO, "username": "otra", "requested_role": "tecnico"})
    assert a.status_code == b.status_code == 202 and a.json() == b.json()
    assert repo.get_user_by_username("otra") is None


# ---------------------------------------------------------------- cómo se ve

def test_la_solicitud_sale_en_la_lista_de_usuarios_y_en_mi_cuenta():
    registrar(requested_role="tecnico")
    registrar(username="sinpedir", email="sinpedir@correo.es")
    todos = {u["username"]: u for u in client.get("/api/users", headers=auth()).json()}
    assert todos["marta"]["requested_role"] == "tecnico" and todos["sinpedir"]["requested_role"] is None
    assert todos["admin"]["requested_role"] is None
    # la propia persona lo ve en /auth/me (entra con el enlace del correo)
    token = re.search(r"/verificar\?token=(\S+)", correo.OUTBOX[0].body).group(1)
    jwt_ = client.post("/api/auth/verify-email", json={"token": token}).json()["access_token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {jwt_}"}).json()
    assert me["username"] == "marta" and me["requested_role"] == "tecnico" and me["role"] == "lector"


def test_el_filtro_devuelve_solo_las_solicitudes_pendientes():
    registrar(requested_role="tecnico")
    registrar(username="otra", email="otra@correo.es")
    r = client.get("/api/users", params={"requested_role": "tecnico"}, headers=auth())
    assert [u["username"] for u in r.json()] == ["marta"] and r.headers["X-Total-Count"] == "1"
    assert client.get("/api/users", params={"requested_role": "admin"}, headers=auth()).status_code == 422


# ---------------------------------------------------------------- cerrarla

def test_descartar_con_null_cierra_la_solicitud_y_no_cambia_el_rol():
    registrar(requested_role="tecnico")
    r = client.patch(f"/api/users/{uid()}", json={"requested_role": None}, headers=auth())
    assert r.status_code == 200 and r.json()["requested_role"] is None and r.json()["role"] == "lector"
    assert pendientes() == []


def test_aprobar_es_cambiar_el_rol_y_la_solicitud_se_cierra_sola():
    registrar(requested_role="tecnico")
    r = client.patch(f"/api/users/{uid()}", json={"role": "tecnico"}, headers=auth())
    assert r.status_code == 200 and r.json()["role"] == "tecnico" and r.json()["requested_role"] is None
    assert pendientes() == []


def test_subirlo_a_admin_tambien_la_cierra():
    registrar(requested_role="tecnico")
    client.patch(f"/api/users/{uid()}", json={"role": "admin"}, headers=auth())
    assert repo.get_user_by_username("marta").requested_role is None


def test_dar_de_baja_la_cierra_y_reactivar_no_la_devuelve():
    registrar(requested_role="tecnico")
    client.patch(f"/api/users/{uid()}", json={"is_active": False}, headers=auth())
    assert repo.get_user_by_username("marta").requested_role is None
    client.patch(f"/api/users/{uid()}", json={"is_active": True}, headers=auth())
    assert repo.get_user_by_username("marta").requested_role is None


def test_dejarlo_como_lector_no_la_cierra():
    registrar(requested_role="tecnico")
    client.patch(f"/api/users/{uid()}", json={"role": "lector"}, headers=auth())
    assert [u["username"] for u in pendientes()] == ["marta"]


def test_descartar_a_quien_no_pidio_nada_no_da_error():
    registrar()
    r = client.patch(f"/api/users/{uid()}", json={"requested_role": None}, headers=auth())
    assert r.status_code == 200 and r.json()["requested_role"] is None


# ---------------------------------------------------------------- lo que no se puede

def test_el_admin_no_puede_crear_solicitudes_por_el_patch():
    registrar()
    r = client.patch(f"/api/users/{uid()}", json={"requested_role": "tecnico"}, headers=auth())
    assert r.status_code == 422 and repo.get_user_by_username("marta").requested_role is None


def test_los_demas_campos_siguen_sin_admitir_null():
    registrar()
    for cuerpo in ({"role": None}, {"is_active": None}, {"email": None}):
        assert client.patch(f"/api/users/{uid()}", json=cuerpo, headers=auth()).status_code == 422, cuerpo


def test_solo_un_admin_descarta_o_ve_solicitudes():
    registrar(requested_role="tecnico")
    for rol in ("tecnico", "lector"):
        assert client.patch(f"/api/users/{uid()}", json={"requested_role": None}, headers=auth(rol)).status_code == 403
        assert client.get("/api/users", params={"requested_role": "tecnico"}, headers=auth(rol)).status_code == 403
    assert [u["username"] for u in pendientes()] == ["marta"]


def test_un_usuario_creado_por_un_admin_no_trae_solicitud():
    r = client.post("/api/users", json={"username": "nuevo", "email": "nuevo@x.es", "password": "clave-1234",
                                        "role": "tecnico"}, headers=auth())
    assert r.status_code == 201 and r.json()["requested_role"] is None
