"""Gestión de usuarios: «mi cuenta» (perfil, contraseña, eliminar), recuperar la contraseña, el listado y
los cambios de un admin, y borrar usuarios.

Semillas: ``admin`` (dueño de las 3 fincas), ``tecnico`` y ``lector``, con contraseña ``demo1234``.
"""

import re
import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlmodel import Session
from starlette.websockets import WebSocketDisconnect

from demeter.api import security
from demeter.api.app import api
from demeter.db import conexion
from demeter.db import repositorio as repo
from demeter.models import Group, GroupMember, Parcel
from demeter.services import google_auth

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)
CLIENT_ID = "demeter-test.apps.googleusercontent.com"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def login(username, password="demo1234"):
    return client.post("/api/auth/login", json={"username": username, "password": password})


def token(username="admin", password="demo1234"):
    return login(username, password).json()["access_token"]


def bearer(tok):
    return {"Authorization": f"Bearer {tok}"}


def auth(username="admin"):
    return bearer(token(username))


def crear(username, role="lector", password="una-clave-larga", email=None):
    body = {"username": username, "email": email or f"{username}@correo.es", "password": password, "role": role}
    r = client.post("/api/users", json=body, headers=auth())
    assert r.status_code == 201, r.text
    return r.json()


def usuario(username):
    return next(u for u in client.get("/api/users", headers=auth()).json() if u["username"] == username)


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setenv("DEMETER_GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(google_auth, "_signing_key", lambda t: _KEY.public_key())


def id_token(sub="1001", email="ana.perez@gmail.com"):
    ahora = int(time.time())
    return jwt.encode({"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": sub, "email": email,
                       "email_verified": True, "iat": ahora, "exp": ahora + 3600}, _KEY, algorithm="RS256")


def soltar_parcelas(usuario_id):
    """Quita las fincas al usuario (pasan al técnico) para poder borrarlo.

    También le quita lo que tiene en el grupo Demo del seed: el técnico pasa a ser su administrador y a figurar
    como quien lo creó. Sin eso el admin del seed no se podría borrar nunca: es el único administrador del grupo
    (un grupo no se queda sin administrador) y quien lo creó.
    """
    nuevo_dueno = repo.get_user_by_username("tecnico").id
    with Session(conexion.get_engine()) as s:
        s.execute(update(Parcel).where(Parcel.owner_id == usuario_id).values(owner_id=nuevo_dueno))
        s.execute(update(Group).where(Group.created_by == usuario_id).values(created_by=nuevo_dueno))
        s.execute(update(GroupMember).where(GroupMember.user_id == nuevo_dueno).values(role="admin"))
        s.commit()


# ---------------------------------------------------------------- listar usuarios


def test_listar_con_filtros_y_total():
    crear("ana", "tecnico", email="ana@ejemplo.org")
    crear("beto", "lector")
    h = auth()
    todos = client.get("/api/users", headers=h)
    assert len(todos.json()) == 5 and todos.headers["X-Total-Count"] == "5"
    r = client.get("/api/users?q=ANA", headers=h)  # nombre o correo, sin mirar mayúsculas
    assert [u["username"] for u in r.json()] == ["ana"] and r.headers["X-Total-Count"] == "1"
    assert [u["username"] for u in client.get("/api/users?q=ejemplo.org", headers=h).json()] == ["ana"]
    assert {u["username"] for u in client.get("/api/users?role=lector", headers=h).json()} == {"lector", "beto"}
    uid = usuario("beto")["id"]
    client.patch(f"/api/users/{uid}", json={"is_active": False}, headers=h)
    assert [u["username"] for u in client.get("/api/users?is_active=false", headers=h).json()] == ["beto"]
    page = client.get("/api/users?limit=2&offset=3", headers=h)
    assert len(page.json()) == 2 and page.headers["X-Total-Count"] == "5"
    for malo in ("?limit=0", "?offset=-1", "?role=dios"):
        assert client.get(f"/api/users{malo}", headers=h).status_code == 422


def test_solo_un_admin_lista_usuarios():
    for quien in ("tecnico", "lector"):
        assert client.get("/api/users", headers=auth(quien)).status_code == 403
    assert client.get("/api/users").status_code == 401


# ---------------------------------------------------------------- el admin cambia datos


def test_el_admin_cambia_nombre_y_correo_y_el_correo_queda_verificado():
    uid = crear("ana")["id"]
    r = client.patch(f"/api/users/{uid}", json={"username": "ana.nueva", "email": "ANA.Nueva@Correo.ES"}, headers=auth())
    assert r.status_code == 200
    u = r.json()
    assert u["username"] == "ana.nueva" and u["email"] == "ana.nueva@correo.es" and u["email_verified"] is True
    assert login("ana.nueva", "una-clave-larga").status_code == 200 and login("ana", "una-clave-larga").status_code == 401
    assert login("ana.nueva@correo.es", "una-clave-larga").status_code == 200


def test_cambiar_varias_cosas_a_la_vez_y_lo_que_no_cambia_no_hace_nada():
    uid = crear("ana")["id"]
    r = client.patch(f"/api/users/{uid}", json={"role": "tecnico", "username": "ana2"}, headers=auth())
    assert (r.json()["role"], r.json()["username"]) == ("tecnico", "ana2")
    assert client.patch(f"/api/users/{uid}", json={"username": "ana2", "email": "ana@correo.es"},
                        headers=auth()).status_code == 200  # mismos valores: sin error


def test_nombre_o_correo_ya_usados_dan_409_y_no_cambian_nada():
    crear("ana")
    uid = crear("beto")["id"]
    for cambio in ({"username": "ana"}, {"username": "admin"}, {"email": "ana@correo.es"}, {"email": "ADMIN@demeter.example"}):
        assert client.patch(f"/api/users/{uid}", json=cambio, headers=auth()).status_code == 409, cambio
    assert usuario("beto")["email"] == "beto@correo.es"


@pytest.mark.parametrize("cambio", [{"username": ""}, {"username": "con@arroba"}, {"username": "con espacio"},
                                    {"email": "sin-arroba"}, {"email": "a@b"}, {"username": None}, {"email": None}])
def test_datos_malos_del_admin_422(cambio):
    uid = crear("ana")["id"]
    assert client.patch(f"/api/users/{uid}", json=cambio, headers=auth()).status_code == 422


def test_el_admin_sigue_sin_poder_quitarse_el_rol_ni_el_ultimo_admin():
    me = usuario("admin")["id"]
    assert client.patch(f"/api/users/{me}", json={"role": "lector"}, headers=auth()).status_code == 409
    assert client.patch(f"/api/users/{me}", json={"username": "jefe"}, headers=auth()).status_code == 200  # renombrarse sí


def test_permisos_de_los_cambios():
    uid = usuario("lector")["id"]
    for quien in ("tecnico", "lector"):
        assert client.patch(f"/api/users/{uid}", json={"username": "x1x"}, headers=auth(quien)).status_code == 403
    assert client.patch("/api/users/9999", json={"username": "x1x"}, headers=auth()).status_code == 404


# ---------------------------------------------------------------- el admin elimina usuarios


def test_eliminar_un_usuario_lo_borra_y_su_sesion_deja_de_valer():
    crear("ana")
    tok = token("ana", "una-clave-larga")
    assert client.get("/api/auth/me", headers=bearer(tok)).status_code == 200
    uid = usuario("ana")["id"]
    assert client.delete(f"/api/users/{uid}", headers=auth()).status_code == 204
    assert client.get("/api/auth/me", headers=bearer(tok)).status_code == 401  # al instante
    assert all(u["username"] != "ana" for u in client.get("/api/users", headers=auth()).json())
    assert login("ana", "una-clave-larga").status_code == 401
    crear("ana")  # el nombre y el correo quedan libres


def test_eliminar_casos_que_no_se_pueden():
    h = auth()
    assert client.delete("/api/users/9999", headers=h).status_code == 404
    me = usuario("admin")["id"]
    r = client.delete(f"/api/users/{me}", headers=h)
    assert r.status_code == 409 and "DELETE /users/me" in r.json()["detail"]
    for quien in ("tecnico", "lector"):
        assert client.delete(f"/api/users/{usuario('lector')['id']}", headers=auth(quien)).status_code == 403
    assert client.delete(f"/api/users/{usuario('lector')['id']}").status_code == 401


def test_no_se_borra_a_quien_tiene_parcelas_hasta_que_las_pierde():
    otro = crear("jefe2", "admin")
    admin_id = usuario("admin")["id"]
    tok = token("jefe2", "una-clave-larga")
    r = client.delete(f"/api/users/{admin_id}", headers=bearer(tok))
    assert r.status_code == 409 and "3 parcela" in r.json()["detail"] and usuario("admin")
    soltar_parcelas(admin_id)
    assert client.delete(f"/api/users/{admin_id}", headers=bearer(tok)).status_code == 204
    assert otro["id"] != admin_id


# ---------------------------------------------------------------- mi cuenta: perfil


def test_cambiar_mi_nombre_de_usuario_se_aplica_al_momento_y_en_minusculas():
    crear("ana")
    h = bearer(token("ana", "una-clave-larga"))
    r = client.patch("/api/users/me", json={"username": "Ana.Nueva"}, headers=h)
    assert r.status_code == 200 and r.json()["user"]["username"] == "ana.nueva"
    assert login("ana.nueva", "una-clave-larga").status_code == 200
    assert client.get("/api/auth/me", headers=h).json()["username"] == "ana.nueva"  # la misma sesión sigue valiendo


def test_mi_nombre_ya_usado_o_mal_formado():
    crear("ana")
    h = bearer(token("ana", "una-clave-larga"))
    assert client.patch("/api/users/me", json={"username": "admin"}, headers=h).status_code == 409
    for malo in ("ab", "x" * 31, "con@arroba", "con espacio", "ñandú"):
        assert client.patch("/api/users/me", json={"username": malo}, headers=h).status_code == 422, malo
    assert client.patch("/api/users/me", json={"username": "ana"}, headers=h).status_code == 200  # el mismo: nada


def test_mi_rol_no_se_cambia_por_aqui():
    crear("ana")
    h = bearer(token("ana", "una-clave-larga"))
    r = client.patch("/api/users/me", json={"role": "admin", "is_active": False}, headers=h)
    assert r.status_code == 200 and r.json()["user"]["role"] == "lector" and r.json()["user"]["is_active"] is True
    assert usuario("ana")["role"] == "lector"


def test_cambiar_mi_correo_se_aplica_al_momento_y_en_minusculas():
    crear("ana")
    h = bearer(token("ana", "una-clave-larga"))
    r = client.patch("/api/users/me", json={"email": "Ana.Nueva@Correo.ES"}, headers=h)
    assert r.status_code == 200 and r.json()["user"]["email"] == "ana.nueva@correo.es"
    assert login("ana.nueva@correo.es", "una-clave-larga").status_code == 200
    assert login("ana@correo.es", "una-clave-larga").status_code == 401


def test_un_correo_que_ya_tiene_cuenta_da_409_y_el_mismo_o_uno_malo_no_cambia_nada():
    crear("ana")
    h = bearer(token("ana", "una-clave-larga"))
    assert client.patch("/api/users/me", json={"email": "admin@demeter.example"}, headers=h).status_code == 409
    assert client.patch("/api/users/me", json={"email": "ana@correo.es"}, headers=h).json()["user"]["email"] == "ana@correo.es"
    assert client.patch("/api/users/me", json={"email": "sin-arroba"}, headers=h).status_code == 422
    assert client.patch("/api/users/me", json={}, headers=h).json()["user"]["username"] == "ana"
    assert client.patch("/api/users/me", json={"username": "xyz"}).status_code == 401
    assert usuario("ana")["email"] == "ana@correo.es"


# ---------------------------------------------------------------- mi cuenta: contraseña


def cambiar_clave(tok, actual="una-clave-larga", nueva="otra-clave-nueva"):
    return client.post("/api/users/me/password", json={"current_password": actual, "new_password": nueva}, headers=bearer(tok))


def test_cambiar_la_contrasena_cierra_las_demas_sesiones_y_da_un_token_nuevo():
    crear("ana")
    movil, portatil = token("ana", "una-clave-larga"), token("ana", "una-clave-larga")
    r = cambiar_clave(portatil)
    assert r.status_code == 200
    nuevo = r.json()["access_token"]
    assert client.get("/api/auth/me", headers=bearer(nuevo)).status_code == 200  # esta sigue
    assert client.get("/api/auth/me", headers=bearer(portatil)).status_code == 401  # incluida la anterior de este aparato
    assert client.get("/api/auth/me", headers=bearer(movil)).status_code == 401  # y las de otros
    assert login("ana", "una-clave-larga").status_code == 401 and login("ana", "otra-clave-nueva").status_code == 200


def test_las_sesiones_cerradas_tampoco_abren_el_websocket():
    crear("ana")
    viejo = token("ana", "una-clave-larga")
    cambiar_clave(viejo)
    with pytest.raises(WebSocketDisconnect) as e:
        with client.websocket_connect(f"/api/ws/dashboard?parcel_id=1&token={viejo}"):
            pass
    assert e.value.code == 1008
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(f"/api/ws/parcels/1?token={viejo}"):
            pass


def test_un_token_sin_huella_de_contrasena_sigue_valiendo():
    uid = usuario("lector")["id"]
    assert client.get("/api/auth/me", headers=bearer(security.create_access_token(uid))).status_code == 200
    assert client.get("/api/auth/me", headers=bearer(security.create_access_token(uid, pv="huella-falsa"))).status_code == 401


def test_cambiar_la_contrasena_errores():
    crear("ana")
    tok = token("ana", "una-clave-larga")
    assert cambiar_clave(tok, actual="mala-mala").status_code == 403
    assert cambiar_clave(tok, nueva="una-clave-larga").status_code == 422  # igual a la actual
    assert cambiar_clave(tok, nueva="corta").status_code == 422
    assert cambiar_clave(tok, nueva="x" * 73).status_code == 422
    assert client.post("/api/users/me/password", json={"new_password": "otra-clave-nueva"}, headers=bearer(tok)).status_code == 422
    assert client.post("/api/users/me/password", json={"current_password": "a", "new_password": "otra-clave-nueva"}).status_code == 401
    assert login("ana", "una-clave-larga").status_code == 200  # nada cambió


def test_probar_contrasenas_actuales_tiene_limite(monkeypatch):
    crear("ana")
    tok = token("ana", "una-clave-larga")
    for _ in range(5):
        assert cambiar_clave(tok, actual="mala-mala").status_code == 403
    assert cambiar_clave(tok, actual="una-clave-larga").status_code == 429  # bloqueado aunque acierte


def test_una_cuenta_solo_de_google_no_tiene_contrasena_que_cambiar(google):
    tok = client.post("/api/auth/google", json={"id_token": id_token()}).json()["access_token"]
    assert cambiar_clave(tok, actual="lo-que-sea").status_code == 409


# ---------------------------------------------------------------- mi cuenta: eliminarla


def borrar_yo(tok, **body):
    return client.request("DELETE", "/api/users/me", json=body, headers=bearer(tok))


def test_eliminar_mi_cuenta_con_la_contrasena():
    crear("ana")
    tok = token("ana", "una-clave-larga")
    assert borrar_yo(tok).status_code == 403  # sin confirmar
    assert borrar_yo(tok, password="mala-mala").status_code == 403
    assert borrar_yo(tok, confirm="ana").status_code == 403  # tiene contraseña: no vale el nombre
    assert borrar_yo(tok, password="una-clave-larga").status_code == 204
    assert client.get("/api/auth/me", headers=bearer(tok)).status_code == 401
    assert login("ana", "una-clave-larga").status_code == 401 and all(u["username"] != "ana" for u in client.get("/api/users", headers=auth()).json())


def test_eliminar_con_google_se_confirma_escribiendo_el_nombre(google):
    d = client.post("/api/auth/google", json={"id_token": id_token()}).json()
    assert borrar_yo(d["access_token"], confirm="otro").status_code == 403
    assert borrar_yo(d["access_token"], password="x").status_code == 403
    assert borrar_yo(d["access_token"], confirm="ANA.PEREZ").status_code == 204
    assert repo.get_user_by_google_sub("1001") is None


def test_el_ultimo_admin_y_quien_tiene_parcelas_no_se_pueden_eliminar():
    tok = token("admin")
    r = borrar_yo(tok, password="demo1234")
    assert r.status_code == 409 and "Debe quedar" in r.json()["detail"]  # único admin
    crear("jefe2", "admin")
    r = borrar_yo(tok, password="demo1234")
    assert r.status_code == 409 and "parcela" in r.json()["detail"]
    soltar_parcelas(usuario("admin")["id"])
    assert borrar_yo(tok, password="demo1234").status_code == 204  # ya hay otro admin y no tiene parcelas


def test_el_unico_admin_sin_parcelas_tampoco_puede():
    soltar_parcelas(usuario("admin")["id"])
    assert borrar_yo(token("admin"), password="demo1234").status_code == 409


def test_intentar_borrar_con_contrasenas_malas_tiene_limite():
    crear("ana")
    tok = token("ana", "una-clave-larga")
    for _ in range(5):
        assert borrar_yo(tok, password="mala-mala").status_code == 403
    assert borrar_yo(tok, password="una-clave-larga").status_code == 429


# ---------------------------------------------------------------- Google: quitar el enlace


def test_quitar_google_solo_si_se_puede_entrar_de_otra_forma(google):
    tok = token("tecnico")
    client.post("/api/auth/google/link", json={"id_token": id_token(sub="4004", email="tecnico@demeter.example")}, headers=bearer(tok))
    assert repo.get_user_by_username("tecnico").google_sub == "4004"
    r = client.delete("/api/auth/google/link", headers=bearer(tok))
    assert r.status_code == 200 and repo.get_user_by_username("tecnico").google_sub is None
    assert client.delete("/api/auth/google/link", headers=bearer(tok)).status_code == 409  # ya no estaba enlazada
    solo_google = client.post("/api/auth/google", json={"id_token": id_token()}).json()["access_token"]
    r = client.delete("/api/auth/google/link", headers=bearer(solo_google))
    assert r.status_code == 409 and "contraseña" in r.json()["detail"]
    assert client.delete("/api/auth/google/link").status_code == 401


def test_el_rol_se_conserva_al_renombrar():
    uid = crear("ana", "tecnico")["id"]
    client.patch("/api/users/me", json={"username": "ana.t"}, headers=bearer(token("ana", "una-clave-larga")))
    u = usuario("ana.t")
    assert (u["id"], u["role"]) == (uid, "tecnico")
