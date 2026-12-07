"""Crear cuenta con correo (con verificación), entrar con Google y cómo encajan con los roles.

Google se simula con una clave RSA propia: el test firma los «ID token» como lo haría Google y la
API los comprueba con la clave pública de prueba (no se llama a internet).
"""

import re
import time
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from demeter.api import security
from demeter.api.app import api
from demeter.db import repositorio as repo
from tests.conftest import al_grupo_demo
from demeter.services import google_auth, limite

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)
CLIENT_ID = "demeter-test.apps.googleusercontent.com"
_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
_OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def login(username, password="demo1234"):
    return client.post("/api/auth/login", json={"username": username, "password": password})


NUEVO = {"username": "Marta", "email": "Marta@Correo.ES", "password": "una-clave-larga"}


def registrar(**cambios):
    return client.post("/api/auth/register", json={**NUEVO, **cambios})


# ---------------------------------------------------------------- Google de mentira


@pytest.fixture
def google(monkeypatch):
    monkeypatch.setenv("DEMETER_GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setattr(google_auth, "_signing_key", lambda token: _KEY.public_key())


def id_token(sub="1001", email="ana.perez@gmail.com", verified=True, key=_KEY, **claims):
    ahora = int(time.time())
    payload = {"iss": "https://accounts.google.com", "aud": CLIENT_ID, "sub": sub, "email": email,
               "email_verified": verified, "iat": ahora, "exp": ahora + 3600, **claims}
    return jwt.encode(payload, key, algorithm="RS256")


def entrar(token):
    return client.post("/api/auth/google", json={"id_token": token})


# ---------------------------------------------------------------- configuración


def test_la_configuracion_dice_que_formas_de_entrar_hay(monkeypatch):
    c = client.get("/api/auth/config").json()
    assert c == {"registration_enabled": True, "google_enabled": False, "google_client_id": None}
    monkeypatch.setenv("DEMETER_GOOGLE_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("DEMETER_REGISTRATION", "0")
    c = client.get("/api/auth/config").json()
    assert c["google_enabled"] is True and c["google_client_id"] == CLIENT_ID
    assert c["registration_enabled"] is False


# ---------------------------------------------------------------- crear cuenta


def test_registrarse_crea_una_cuenta_lector_que_entra_al_momento():
    r = registrar()
    assert r.status_code == 202 and "message" in r.json()
    u = next(x for x in client.get("/api/users", headers=auth()).json() if x["username"] == "marta")
    assert u["role"] == "lector" and u["email"] == "marta@correo.es"
    assert u["is_active"] is True and "password" not in u
    assert login("marta", NUEVO["password"]).status_code == 200
    assert login("marta@correo.es", NUEVO["password"]).status_code == 200
    assert login("marta", "mala-mala").status_code == 401


def test_la_contrasena_se_guarda_cifrada():
    registrar()
    row = repo.get_user_by_username("marta")
    assert row.password_hash != NUEVO["password"] and security.verify_password(NUEVO["password"], row.password_hash)


@pytest.mark.parametrize("cambio", [
    {"username": "ab"}, {"username": "x" * 31}, {"username": "con@arroba"}, {"username": "con espacio"},
    {"username": "ñandú"}, {"email": "sin-arroba"}, {"email": "a@b"}, {"password": "corta"},
    {"password": "x" * 73}, {"username": ""},
])
def test_datos_malos_422_y_no_se_crea_nada(cambio):
    assert registrar(**cambio).status_code == 422
    assert repo.get_user_by_username("marta") is None


def test_nombre_de_usuario_repetido_409_sin_mirar_mayusculas():
    registrar()
    assert registrar(email="otra@correo.es").status_code == 409
    assert registrar(username="MARTA", email="otra@correo.es").status_code == 409
    assert registrar(username="admin", email="otra@correo.es").status_code == 409


def test_un_correo_ya_usado_da_la_misma_respuesta_y_no_crea_nada():
    primera = registrar()
    segunda = registrar(username="otra", email="MARTA@correo.es")
    assert segunda.status_code == 202 and segunda.json() == primera.json()  # no revela que existe
    assert repo.get_user_by_username("otra") is None
    # lo mismo con un correo de una cuenta que creó un admin
    assert registrar(username="otra2", email="ADMIN@demeter.example").status_code == 202
    assert repo.get_user_by_username("otra2") is None


def test_limite_de_cuentas_nuevas():
    for i in range(5):
        assert registrar(username=f"user{i}", email=f"u{i}@correo.es").status_code in (202, 409)
    assert registrar(username="uno_mas", email="uno@correo.es").status_code == 429


def test_registro_cerrado_403(monkeypatch):
    monkeypatch.setenv("DEMETER_REGISTRATION", "0")
    assert registrar().status_code == 403
    monkeypatch.setenv("DEMETER_REGISTRATION", "1")
    assert registrar().status_code == 202


def test_una_cuenta_creada_por_un_admin_entra_directamente():
    body = {"username": "creada", "email": "creada@correo.es", "password": "una-clave-larga", "role": "tecnico"}
    assert client.post("/api/users", json=body, headers=auth()).status_code == 201
    assert login("creada", "una-clave-larga").status_code == 200


# ---------------------------------------------------------------- límite de intentos en el login


def test_diez_fallos_seguidos_bloquean_el_login_aunque_luego_se_acierte():
    for _ in range(10):
        assert login("lector", "mala-mala").status_code == 401
    assert login("lector", "demo1234").status_code == 429
    assert login("tecnico", "demo1234").status_code == 200  # otro usuario no se ve afectado
    assert login("LECTOR", "demo1234").status_code == 429  # mayúsculas no esquivan el límite


def test_acertar_pone_el_contador_a_cero():
    for _ in range(9):
        login("lector", "mala-mala")
    assert login("lector", "demo1234").status_code == 200
    for _ in range(9):
        assert login("lector", "mala-mala").status_code == 401
    assert login("lector", "demo1234").status_code == 200


# ---------------------------------------------------------------- roles


def test_una_cuenta_nueva_solo_lee_y_un_admin_la_sube_de_rol_al_instante():
    registrar()
    token = login("marta", NUEVO["password"]).json()["access_token"]
    h = {"Authorization": f"Bearer {token}"}
    # nace como lectora del grupo Demo: ve las fincas de ejemplo, pero solo para mirar
    assert all(f["mi_rol"] == "lector" for f in client.get("/api/parcels", headers=h).json())
    cambio = {"threshold_high": 40}
    assert client.patch("/api/sensors/t001", json=cambio, headers=h).status_code == 403  # lector: solo lee
    assert client.get("/api/users", headers=h).status_code == 403
    uid = repo.get_user_by_username("marta").id
    client.patch(f"/api/users/{uid}", json={"role": "tecnico"}, headers=auth())
    repo.set_member_role(repo.parcel_group(1).id, uid, "tecnico")  # y en el grupo, técnico
    assert client.post("/api/parcels/1/zones", headers=h, json={"name": "Z", "type": "crop", "boundary": {
        "type": "Polygon", "coordinates": [[[0, 0], [0, 0.001], [0.001, 0.001], [0, 0]]]}}).status_code == 201
    assert client.patch("/api/sensors/t001", json=cambio, headers=h).status_code == 200  # técnico: ya puede con los umbrales


def test_nadie_se_registra_como_admin():
    # el cuerpo no admite rol: aunque se mande, la cuenta es lector
    r = client.post("/api/auth/register", json={**NUEVO, "role": "admin"})
    assert r.status_code == 202 and repo.get_user_by_username("marta").role == "lector"


# ---------------------------------------------------------------- entrar con Google


def test_sin_client_id_google_no_esta_disponible():
    assert entrar("x" * 20).status_code == 503


def test_la_primera_vez_crea_una_cuenta_lector_con_el_correo_verificado(google):
    r = entrar(id_token())
    assert r.status_code == 200
    d = r.json()
    u = d["user"]
    assert u["username"] == "ana.perez" and u["email"] == "ana.perez@gmail.com"
    assert u["role"] == "lector" and u["email_verified"] is True and u["is_active"] is True
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {d['access_token']}"}).status_code == 200
    row = repo.get_user_by_google_sub("1001")
    assert row.password_hash is None and row.id == u["id"]
    assert login("ana.perez", "cualquiera").status_code == 401  # sin contraseña, no entra por el login normal


def test_la_segunda_vez_es_la_misma_cuenta_y_conserva_el_rol(google):
    primero = entrar(id_token()).json()["user"]
    client.patch(f"/api/users/{primero['id']}", json={"role": "tecnico"}, headers=auth())
    segundo = entrar(id_token()).json()["user"]
    assert segundo["id"] == primero["id"] and segundo["role"] == "tecnico"  # entrar no reinicia el rol
    assert sum(1 for u in client.get("/api/users", headers=auth()).json() if u["username"].startswith("ana")) == 1


def test_se_reconoce_por_el_identificador_no_por_el_correo(google):
    primero = entrar(id_token(sub="1001", email="ana.perez@gmail.com")).json()["user"]
    cambiado = entrar(id_token(sub="1001", email="otro.correo@gmail.com")).json()["user"]
    assert cambiado["id"] == primero["id"] and cambiado["email"] == "ana.perez@gmail.com"
    otra_persona = entrar(id_token(sub="2002", email="ana.perez@gmail.com"))  # mismo correo, otra cuenta de Google
    assert otra_persona.status_code == 409  # el correo ya es de la primera cuenta


def test_si_el_correo_ya_tiene_cuenta_con_contrasena_no_se_enlaza_solo(google):
    r = entrar(id_token(sub="3003", email="tecnico@demeter.example"))
    assert r.status_code == 409 and "enlaza" in r.json()["detail"]
    assert repo.get_user_by_google_sub("3003") is None
    assert repo.get_user_by_username("tecnico").google_sub is None  # no entró en la cuenta del técnico


def test_nombres_de_usuario_repetidos_reciben_un_numero(google):
    registrar(username="ana.perez", email="otra@correo.es")
    assert entrar(id_token(email="ana.perez@gmail.com")).json()["user"]["username"] == "ana.perez2"
    assert entrar(id_token(sub="1002", email="ana.perez@hotmail.com")).json()["user"]["username"] == "ana.perez3"


def test_correos_con_caracteres_raros_dan_un_nombre_valido(google):
    nombre = entrar(id_token(sub="9", email="Z+ü@gmail.com")).json()["user"]["username"]
    assert re.fullmatch(r"[a-z0-9_.-]{3,30}", nombre)


def test_con_el_registro_cerrado_google_no_crea_cuentas_nuevas_pero_deja_entrar_a_las_que_hay(google, monkeypatch):
    entrar(id_token())  # ya tiene cuenta
    monkeypatch.setenv("DEMETER_REGISTRATION", "0")
    assert entrar(id_token()).status_code == 200
    r = entrar(id_token(sub="7007", email="nueva@gmail.com"))
    assert r.status_code == 403 and repo.get_user_by_google_sub("7007") is None


def test_google_con_el_correo_sin_verificar_no_vale_para_crear_cuenta(google):
    assert entrar(id_token(verified=False)).status_code == 401
    assert entrar(id_token(email="")).status_code == 401
    assert repo.get_user_by_google_sub("1001") is None
    assert entrar(id_token(verified="true")).status_code == 200  # Google a veces lo manda como texto


@pytest.mark.parametrize("cambio", [
    {"aud": "otra-app.apps.googleusercontent.com"}, {"iss": "https://evil.example.com"},
    {"exp": int(time.time()) - 60}, {"sub": ""},
])
def test_tokens_de_google_invalidos_dan_401(google, cambio):
    assert entrar(id_token(**cambio)).status_code == 401
    assert repo.get_user_by_google_sub("1001") is None


def test_un_token_firmado_con_otra_clave_o_basura_da_401(google):
    assert entrar(id_token(key=_OTHER_KEY)).status_code == 401
    assert entrar("esto-no-es-un-token-de-google").status_code == 401
    assert entrar(jwt.encode({"sub": "1", "aud": CLIENT_ID}, "secreto", algorithm="HS256")).status_code == 401  # alg distinto


def test_si_no_se_pueden_bajar_las_claves_de_google_da_401_no_500(monkeypatch):
    monkeypatch.setenv("DEMETER_GOOGLE_CLIENT_ID", CLIENT_ID)

    def sin_red(token):
        raise OSError("sin internet")

    monkeypatch.setattr(google_auth, "_signing_key", sin_red)
    assert entrar(id_token()).status_code == 401


def test_una_cuenta_de_google_dada_de_baja_no_entra(google):
    uid = entrar(id_token()).json()["user"]["id"]
    client.patch(f"/api/users/{uid}", json={"is_active": False}, headers=auth())
    assert entrar(id_token()).status_code == 401
    client.patch(f"/api/users/{uid}", json={"is_active": True}, headers=auth())
    assert entrar(id_token()).status_code == 200


def test_datos_mal_formados_y_limite_de_intentos(google):
    assert client.post("/api/auth/google", json={}).status_code == 422
    assert client.post("/api/auth/google", json={"id_token": "corto"}).status_code == 422
    for _ in range(30):
        entrar("x" * 20)
    assert entrar(id_token()).status_code == 429


# ---------------------------------------------------------------- enlazar Google a una cuenta con contraseña


def test_enlazar_google_a_la_propia_cuenta_con_el_mismo_correo(google):
    h = auth("tecnico")
    r = client.post("/api/auth/google/link", json={"id_token": id_token(sub="4004", email="tecnico@demeter.example")}, headers=h)
    assert r.status_code == 200 and r.json()["username"] == "tecnico"
    d = entrar(id_token(sub="4004", email="tecnico@demeter.example")).json()
    assert d["user"]["username"] == "tecnico" and d["user"]["role"] == "tecnico"  # mantiene su rol


def test_enlazar_con_otro_correo_o_un_google_ya_enlazado_a_otro_falla(google):
    h = auth("tecnico")
    assert client.post("/api/auth/google/link", json={"id_token": id_token(email="otro@gmail.com")},
                       headers=h).status_code == 422
    assert client.post("/api/auth/google/link", json={"id_token": id_token(verified=False, email="tecnico@demeter.example")},
                       headers=h).status_code == 422
    ana = entrar(id_token(sub="5005", email="ana@gmail.com")).json()["user"]
    assert ana["role"] == "lector"
    # el sub de Ana no se puede enlazar a otro usuario (aunque el correo coincidiera)
    repo.update_user(repo.get_user_by_username("lector").id, {"google_sub": "6006"})
    r = client.post("/api/auth/google/link", json={"id_token": id_token(sub="6006", email="tecnico@demeter.example")}, headers=h)
    assert r.status_code == 409


def test_enlazar_exige_sesion_y_google_configurado(google, monkeypatch):
    assert client.post("/api/auth/google/link", json={"id_token": id_token()}).status_code == 401
    monkeypatch.delenv("DEMETER_GOOGLE_CLIENT_ID")
    assert client.post("/api/auth/google/link", json={"id_token": "x" * 20}, headers=auth()).status_code == 503


# ---------------------------------------------------------------- el limitador


def test_el_limitador_cuenta_por_ventana_y_se_puede_reiniciar(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(limite.time, "monotonic", lambda: t[0])
    for _ in range(3):
        limite.record("k", 60)
    assert limite.too_many("k", 3, 60) and not limite.too_many("otra", 3, 60)
    t[0] += 61  # pasa la ventana
    assert not limite.too_many("k", 3, 60)
    limite.record("k", 60)
    limite.reset("k")
    assert not limite.too_many("k", 1, 60)


def test_la_cuenta_nueva_entra_en_el_grupo_demo_como_lectora_y_ve_las_fincas_de_ejemplo():
    """Quien se registra por primera vez no ve una app vacía: ve las fincas del grupo Demo, solo para mirar."""
    assert registrar().status_code == 202
    token = login("marta", NUEVO["password"]).json()["access_token"]
    fincas = client.get("/api/parcels", headers={"Authorization": f"Bearer {token}"}).json()
    assert fincas, "la cuenta nueva no ve ninguna finca"
    assert all(f["grupo_nombre"] == "Demo" and f["mi_rol"] == "lector" and f["puede_editar"] is False for f in fincas)


def test_unirse_al_grupo_demo_no_hace_nada_si_no_hay_grupo_o_ya_esta_dentro():
    nuevo = repo.create_user(username="sola", email="sola@correo.es", role="lector", password_hash="x", email_verified=True)
    assert repo.join_demo_group(nuevo.id) is True
    assert repo.join_demo_group(nuevo.id) is False  # ya está
    assert repo.join_demo_group(nuevo.id, name="No existe") is False
