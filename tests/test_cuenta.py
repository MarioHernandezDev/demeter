"""Cuenta y sesión en la interfaz: lo que hace cada formulario y que cada enlace de correo tiene página."""

import asyncio
import re
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api as app_api
from demeter.state import api as cliente_api
from demeter.state import auth as auth_mod
from demeter.state import cuenta
from demeter.state.cuenta import CuentaState, mensaje_error, problema_password


# ---------------------------------------------------------------- utilidades de prueba

class Falso:
    """Un ``AuthState`` de mentira: solo lo que usa ``CuentaState``."""

    def __init__(self, token="tok", username="ana", role="lector"):
        self.token, self.username, self.role = token, username, role
        self.abierta: tuple | None = None

    @property
    def is_authenticated(self):
        return bool(self.token)

    def _open_session(self, token, username, role):
        self.token, self.username, self.role = token, username, role
        self.abierta = (token, username, role)

    def _next_route(self):
        return self.destino

    destino = "/dashboard"


@pytest.fixture
def estado(monkeypatch):
    """Un ``CuentaState`` sin servidor, con la API sustituida: ``estado.llamadas`` guarda lo que se pidió."""
    s = CuentaState(_reflex_internal_init=True)
    poner = lambda nombre, valor: object.__setattr__(s, nombre, valor)  # el estado no admite atributos sueltos
    poner("llamadas", [])
    poner("respuestas", {})
    poner("falso", Falso())
    monkeypatch.setattr(CuentaState, "_ip", lambda self: "9.9.9.9")

    async def get_state(clase):
        return s.falso

    poner("get_state", get_state)

    async def send(method, path, token, json=None, ip=""):
        s.llamadas.append((method, path, token, json, ip))
        r = s.respuestas.get(path)
        if isinstance(r, Exception):
            raise r
        return r

    async def get(path, token, params=None):
        s.llamadas.append(("GET", path, token, None, ""))
        r = s.respuestas.get(path)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(cliente_api, "send", send)
    monkeypatch.setattr(cliente_api, "get", get)
    return s


def correr(handler, estado, *args):
    """Ejecuta un evento hasta el final y devuelve lo que ha emitido (redirecciones, otros eventos)."""
    async def go():
        salidas = []
        resultado = handler.fn(estado, *args)
        if hasattr(resultado, "__aiter__"):
            async for x in resultado:
                salidas.append(x)
        elif hasattr(resultado, "__await__"):
            salidas.append(await resultado)
        else:
            salidas.append(resultado)
        return [x for x in salidas if x is not None]

    return asyncio.run(go())


def con_enlace(estado, token="tok-del-enlace"):
    object.__setattr__(estado, "_token_del_enlace", lambda: token)


# ---------------------------------------------------------------- reglas

@pytest.mark.parametrize("nueva,repetida,vale", [
    ("12345678", "12345678", True),
    ("1234567", "1234567", False),  # corta
    ("a" * 73, "a" * 73, False),  # bcrypt solo lee 72
    ("a" * 72, "a" * 72, True),
    ("12345678", "87654321", False),  # no coinciden
    ("12345678", None, True),  # sin campo de repetir
])
def test_problema_password(nueva, repetida, vale):
    assert (problema_password(nueva, repetida) == "") is vale


def test_mensaje_error_usa_el_texto_de_la_api_o_uno_generico():
    assert mensaje_error(cliente_api.ApiError(409, "Ese nombre de usuario ya existe")) == "Ese nombre de usuario ya existe"
    assert mensaje_error(cliente_api.ApiError(0)) == cuenta.MSG_SIN_CONEXION
    assert "Revisa" in mensaje_error(cliente_api.ApiError(422, "[{'loc': ...}]"))  # nunca el volcado de pydantic
    assert "servidor" in mensaje_error(cliente_api.ApiError(500, "Traceback…"))
    assert mensaje_error(cliente_api.ApiError(400, "x"), {400: "propio"}) == "propio"


# ---------------------------------------------------------------- registro

def test_registro_valida_antes_de_llamar_a_la_api(estado):
    malos = [
        {"username": "a", "email": "a@x.es", "password": "12345678", "password2": "12345678"},
        {"username": "ana", "email": "no-es-correo", "password": "12345678", "password2": "12345678"},
        {"username": "ana", "email": "a@x.es", "password": "corta", "password2": "corta"},
        {"username": "ana", "email": "a@x.es", "password": "12345678", "password2": "otra-cosa"},
    ]
    for form in malos:
        correr(CuentaState.registrar, estado, form)
        assert estado.error and not estado.hecho
    assert estado.llamadas == []


def test_registro_correcto_manda_los_datos_y_la_ip(estado):
    estado.respuestas["/api/auth/register"] = {"message": "Si el correo es nuevo, te hemos enviado un enlace."}
    correr(CuentaState.registrar, estado,
           {"username": " Ana.Perez ", "email": "ANA@X.ES", "password": "12345678", "password2": "12345678"})
    assert estado.llamadas == [("POST", "/api/auth/register", "",
                                {"username": "Ana.Perez", "email": "ana@x.es", "password": "12345678"}, "9.9.9.9")]
    assert estado.hecho and estado.error == "" and "enlace" in estado.aviso and not estado.loading


def test_registro_con_nombre_cogido_enseña_el_motivo(estado):
    estado.respuestas["/api/auth/register"] = cliente_api.ApiError(409, "Ese nombre de usuario ya existe")
    correr(CuentaState.registrar, estado,
           {"username": "ana", "email": "a@x.es", "password": "12345678", "password2": "12345678"})
    assert estado.error == "Ese nombre de usuario ya existe" and not estado.hecho and not estado.loading


# ---------------------------------------------------------------- verificar, recuperar, restablecer

def test_verificar_abre_sesion_y_lleva_al_panel(estado):
    con_enlace(estado)
    estado.respuestas["/api/auth/verify-email"] = {
        "access_token": "jwt-nuevo", "token_type": "bearer",
        "user": {"id": 4, "username": "ana", "role": "lector", "is_active": True},
    }
    salidas = correr(CuentaState.verificar_correo, estado)
    assert estado.falso.abierta == ("jwt-nuevo", "ana", "lector")
    assert any(getattr(x, "__class__", None).__name__ == "EventSpec" or "redirect" in repr(x) for x in salidas)
    assert estado.llamadas[0][3] == {"token": "tok-del-enlace"}


def test_verificar_con_invitacion_pendiente_lleva_al_grupo(estado):
    con_enlace(estado)
    estado.falso.destino = "/unirse?codigo=X"
    estado.respuestas["/api/auth/verify-email"] = {
        "access_token": "jwt-nuevo", "token_type": "bearer",
        "user": {"id": 4, "username": "ana", "role": "lector", "is_active": True},
    }
    salidas = correr(CuentaState.verificar_correo, estado)
    assert "/unirse?codigo=X" in repr(salidas) and "invitación" in estado.aviso


def test_verificar_con_enlace_caducado_no_abre_sesion(estado):
    con_enlace(estado)
    estado.respuestas["/api/auth/verify-email"] = cliente_api.ApiError(400, "caducado")
    correr(CuentaState.verificar_correo, estado)
    assert estado.falso.abierta is None and "caducado" in estado.error


def test_verificar_sin_token_no_llama_a_la_api(estado):
    con_enlace(estado, "")
    correr(CuentaState.verificar_correo, estado)
    assert estado.llamadas == [] and estado.error == ""


def test_recuperar_responde_siempre_lo_mismo(estado):
    estado.respuestas["/api/auth/forgot-password"] = {"message": "Si hay una cuenta con ese correo, te hemos enviado un enlace."}
    correr(CuentaState.pedir_recuperacion, estado, {"email": "Nadie@X.es"})
    assert estado.llamadas[0][3] == {"email": "nadie@x.es"} and estado.hecho and "enlace" in estado.aviso
    correr(CuentaState.pedir_recuperacion, estado, {"email": "roto"})
    assert estado.error == cuenta.MSG_CORREO


def test_restablecer_usa_el_token_de_la_direccion(estado):
    con_enlace(estado)
    estado.respuestas["/api/auth/reset-password"] = {"message": "Contraseña cambiada. Ya puedes entrar con la nueva."}
    correr(CuentaState.restablecer, estado, {"password": "12345678", "password2": "distinta-1"})
    assert estado.error == cuenta.MSG_REPETIR and estado.llamadas == []
    correr(CuentaState.restablecer, estado, {"password": "12345678", "password2": "12345678"})
    assert estado.llamadas[0][3] == {"token": "tok-del-enlace", "new_password": "12345678"}
    assert estado.hecho and estado.error == ""


def test_restablecer_con_enlace_ya_usado_o_sin_enlace(estado):
    con_enlace(estado)
    estado.respuestas["/api/auth/reset-password"] = cliente_api.ApiError(400, "ya se usó")
    correr(CuentaState.restablecer, estado, {"password": "12345678", "password2": "12345678"})
    assert "Pide uno nuevo" in estado.error and not estado.hecho
    con_enlace(estado, "")
    correr(CuentaState.restablecer, estado, {"password": "12345678", "password2": "12345678"})
    assert estado.error == cuenta.MSG_ENLACE_ROTO


def test_confirmar_cambio_de_correo(estado):
    con_enlace(estado)
    estado.respuestas["/api/auth/confirm-email-change"] = {"id": 4}
    correr(CuentaState.confirmar_cambio_correo, estado)
    assert estado.hecho and "Correo cambiado" in estado.aviso
    estado.respuestas["/api/auth/confirm-email-change"] = cliente_api.ApiError(409, "x")
    correr(CuentaState.confirmar_cambio_correo, estado)
    assert estado.error == "Ese correo ya lo usa otra cuenta."


# ---------------------------------------------------------------- mi cuenta

def test_cargar_cuenta_pide_sesion(estado):
    object.__setattr__(estado, "falso", Falso(token=""))
    salidas = correr(CuentaState.abrir_cuenta, estado)
    assert estado.llamadas == [] and "/login?next=/cuenta" in repr(salidas)


def test_cargar_cuenta_rellena_los_datos(estado):
    estado.respuestas["/api/auth/me"] = {"username": "ana", "email": "a@x.es", "role": "lector", "email_verified": True}
    correr(CuentaState.abrir_cuenta, estado)
    assert (estado.perfil_usuario, estado.perfil_correo, estado.perfil_rol) == ("ana", "a@x.es", "lector")
    assert estado.perfil_verificado


def test_guardar_perfil_solo_manda_lo_que_cambia(estado):
    estado.perfil_usuario, estado.perfil_correo = "ana", "a@x.es"
    correr(CuentaState.guardar_perfil, estado, {"username": "ana", "email": "a@x.es"})
    assert estado.llamadas == [] and "No hay cambios" in estado.aviso
    estado.respuestas["/api/users/me"] = {"user": {"username": "ana2", "email": "a@x.es", "role": "lector",
                                                   "email_verified": True}, "email_change_pending": False, "message": ""}
    correr(CuentaState.guardar_perfil, estado, {"username": "Ana2", "email": "a@x.es"})
    assert estado.llamadas[0][3] == {"username": "Ana2"}
    assert estado.falso.username == "ana2" and estado.aviso == "Cambios guardados."


def test_cambiar_correo_avisa_de_que_falta_confirmarlo(estado):
    estado.perfil_usuario, estado.perfil_correo = "ana", "a@x.es"
    msg = "Si el correo es nuevo, te hemos enviado un enlace para confirmarlo."
    estado.respuestas["/api/users/me"] = {"user": {"username": "ana", "email": "a@x.es", "role": "lector"},
                                          "email_change_pending": True, "message": msg}
    correr(CuentaState.guardar_perfil, estado, {"username": "ana", "email": "nuevo@x.es"})
    assert estado.llamadas[0][3] == {"email": "nuevo@x.es"}
    assert estado.correo_pendiente and estado.perfil_correo == "a@x.es" and estado.aviso == msg


def test_cambiar_password_guarda_el_token_nuevo(estado):
    estado.respuestas["/api/users/me/password"] = {"access_token": "jwt-2", "token_type": "bearer"}
    correr(CuentaState.cambiar_password, estado, {"actual": "vieja-1234", "password": "nueva-1234", "password2": "nueva-1234"})
    assert estado.llamadas[0][3] == {"current_password": "vieja-1234", "new_password": "nueva-1234"}
    assert estado.falso.abierta == ("jwt-2", "ana", "lector") and "otras sesiones" in estado.aviso


def test_cambiar_password_con_la_actual_mal(estado):
    estado.respuestas["/api/users/me/password"] = cliente_api.ApiError(403, "x")
    correr(CuentaState.cambiar_password, estado, {"actual": "mal", "password": "nueva-1234", "password2": "nueva-1234"})
    assert estado.error == "La contraseña actual no es correcta." and estado.falso.abierta is None
    correr(CuentaState.cambiar_password, estado, {"actual": "", "password": "nueva-1234", "password2": "nueva-1234"})
    assert "actual" in estado.error


def test_una_sesion_caducada_cierra_sesion_en_vez_de_enseñar_un_error(estado):
    estado.respuestas["/api/users/me/password"] = cliente_api.ApiError(401, "caducó")
    salidas = correr(CuentaState.cambiar_password, estado, {"actual": "a", "password": "nueva-1234", "password2": "nueva-1234"})
    assert estado.error == "" and "sesion_caducada" in repr(salidas)


def test_eliminar_cuenta_pide_la_contraseña_y_cierra_sesion(estado):
    correr(CuentaState.eliminar_cuenta, estado, {"password": ""})
    assert estado.llamadas == [] and estado.error
    salidas = correr(CuentaState.eliminar_cuenta, estado, {"password": "clave-1234"})
    assert estado.llamadas[0][:3] == ("DELETE", "/api/users/me", "tok") and "logout" in repr(salidas)
    estado.respuestas["/api/users/me"] = cliente_api.ApiError(409, "Debe quedar al menos un admin activo")
    correr(CuentaState.eliminar_cuenta, estado, {"password": "clave-1234"})
    assert estado.error == "Debe quedar al menos un admin activo"


# ---------------------------------------------------------------- páginas y enlaces

def _rutas():
    import demeter.demeter  # noqa: F401  (registra las páginas igual que «reflex run»)
    from reflex_base.registry import RegistrationContext

    return {kw.get("route"): kw for _, kw in RegistrationContext.ensure_context().decorated_pages}


def test_cada_enlace_de_los_correos_tiene_pagina():
    """Los correos apuntan a /verificar, /restablecer y /confirmar-correo: si falta la página, el enlace da 404."""
    from pathlib import Path

    codigo = (Path(__file__).resolve().parent.parent / "demeter" / "api" / "routes.py").read_text(encoding="utf-8")
    destinos = set(re.findall(r'\{base\}(/[a-z-]+)\?token=', codigo))
    assert destinos >= {"/verificar", "/restablecer", "/confirmar-correo"}
    rutas = _rutas()
    for destino in destinos:
        assert destino in rutas, f"{destino} no tiene página"
        assert destino in auth_mod.PUBLIC_ROUTES, f"{destino} exige sesión: no se podría abrir desde el correo"


def test_las_pantallas_de_cuenta_estan_dadas_de_alta():
    rutas = _rutas()
    for ruta in ("/registro", "/recuperar", "/restablecer", "/verificar", "/confirmar-correo", "/cuenta"):
        assert ruta in rutas, ruta
    assert "/cuenta" not in auth_mod.PUBLIC_ROUTES  # «mi cuenta» sí pide sesión


def test_los_formularios_mandan_los_campos_que_lee_el_estado():
    from demeter.pages import cuenta as paginas

    esperados = {
        paginas.registro: ("username", "email", "password", "password2"),
        paginas.recuperar: ("email",),
        paginas.restablecer: ("password", "password2"),
        paginas.verificar: ("email",),
        paginas.cuenta: ("username", "email", "actual", "password", "password2"),
    }
    for pagina, campos in esperados.items():
        html = str(pagina())
        for campo in campos:
            assert f'name:"{campo}"' in html, f"{pagina.__name__}: falta el campo {campo}"
        # el error se anuncia a los lectores de pantalla (Demetreo comenta el de las pantallas de acceso)
        assert ("cu-msg" if pagina is paginas.cuenta else "pl4-err") in html and "alert" in html


def test_el_login_enlaza_con_registro_y_recuperar_y_la_barra_con_mi_cuenta():
    from demeter.components.layout import layout
    from demeter.pages import login as pagina_login

    html = str(pagina_login.login())
    assert 'to:"/recuperar"' in html and 'to:"/registro"' in html
    assert "Reenviar el correo de verificaci" in html and 'to:"/verificar"' in html
    assert 'to:"/cuenta"' in str(layout(barra="app"))


def test_las_pantallas_de_acceso_comparten_la_escena_del_login():
    """Registro, recuperar… usan la misma caja, fondo y Demetreo que entrar: un solo sitio que mantener."""
    from demeter.pages import cuenta as paginas

    for pagina in (paginas.registro, paginas.recuperar, paginas.restablecer, paginas.verificar, paginas.confirmar_correo):
        html = str(pagina())
        assert "av-wrap" in html and "pl4__box" in html and "demetreo-1.webp" in html, pagina.__name__


def test_demetreo_no_exige_campos_de_usuario_ni_contraseña():
    """Las pantallas sin esos campos (recuperar, verificar…) no deben romper el script de Demetreo."""
    from pathlib import Path

    js = (Path(__file__).resolve().parent.parent / "assets" / "login" / "demetreo.js").read_text(encoding="utf-8")
    assert "if (!el) return;" in js and "if (pass) typeWatch.observe" in js


# ---------------------------------------------------------------- IP real para los límites

@pytest.mark.usefixtures("api_db")
def test_la_ip_reenviada_solo_vale_si_viene_de_la_propia_maquina():
    """La interfaz llama desde localhost: sin esto, un visitante agotaría el límite de registros de todos."""
    cuerpo = lambda n: {"username": f"nuevo{n}", "email": f"n{n}@correo.es", "password": "clave-segura-1"}
    desde_fuera = TestClient(app_api)  # host «testclient»: no es la propia máquina
    for n in range(5):
        h = {"X-Forwarded-For": f"1.1.1.{n}"}  # intenta cambiar de IP en cada petición
        assert desde_fuera.post("/api/auth/register", json=cuerpo(n), headers=h).status_code == 202
    assert desde_fuera.post("/api/auth/register", json=cuerpo(99), headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 429

    from demeter.services import limite

    limite.clear()
    interfaz = TestClient(app_api, client=("127.0.0.1", 50000))  # como el backend de Reflex
    for n in range(7):  # cada visitante (IP distinta) tiene su propio margen
        h = {"X-Forwarded-For": f"3.3.3.{n}"}
        assert interfaz.post("/api/auth/register", json=cuerpo(100 + n), headers=h).status_code == 202
    for n in range(5):  # y el mismo visitante sí se queda sin margen
        interfaz.post("/api/auth/register", json=cuerpo(200 + n), headers={"X-Forwarded-For": "4.4.4.4"})
    assert interfaz.post("/api/auth/register", json=cuerpo(300), headers={"X-Forwarded-For": "4.4.4.4"}).status_code == 429


def test_mi_cuenta_no_deja_que_el_navegador_rellene_los_datos():
    """Chrome rellenaba «Usuario» con el nombre guardado del login y «Correo» con el del perfil del navegador."""
    from demeter.pages import cuenta as paginas, usuarios

    html = str(paginas.cuenta())
    assert html.count("data-lpignore") >= 5 and 'autoComplete:"off"' in html and 'autoComplete:"username"' not in html
    assert "data-lpignore" in str(usuarios.usuarios())  # también el formulario de «Nuevo usuario»


def test_abrir_cuenta_vacia_los_datos_de_la_cuenta_anterior(estado):
    """Tras cerrar sesión y entrar con otra cuenta, no debe verse ni un instante lo de la primera."""
    estado.perfil_usuario, estado.perfil_correo, estado.perfil_rol = "tecnico", "t@x.es", "tecnico"
    estado.perfil_verificado = estado.correo_pendiente = True
    estado.respuestas["/api/auth/me"] = cliente_api.ApiError(500, "caído")  # la nueva carga falla
    correr(CuentaState.abrir_cuenta, estado)
    assert (estado.perfil_usuario, estado.perfil_correo, estado.perfil_rol) == ("", "", "")
    assert not estado.perfil_verificado and not estado.correo_pendiente


def test_registro_con_la_casilla_de_tecnico_manda_la_solicitud_y_sin_ella_no(estado):
    estado.respuestas["/api/auth/register"] = {"message": "ok"}
    base = {"username": "ana", "email": "a@x.es", "password": "12345678", "password2": "12345678"}
    correr(CuentaState.registrar, estado, {**base, "requested_role": "tecnico"})
    assert estado.llamadas[-1][3] == {"username": "ana", "email": "a@x.es", "password": "12345678",
                                      "requested_role": "tecnico"}
    correr(CuentaState.registrar, estado, base)  # casilla sin marcar: el formulario no manda el campo
    assert "requested_role" not in estado.llamadas[-1][3]


def test_mi_cuenta_avisa_de_la_solicitud_pendiente_solo_a_un_lector(estado):
    estado.respuestas["/api/auth/me"] = {"username": "ana", "email": "a@x.es", "role": "lector",
                                         "email_verified": True, "requested_role": "tecnico"}
    correr(CuentaState.abrir_cuenta, estado)
    assert estado.perfil_solicitud
    estado.respuestas["/api/auth/me"] = {"username": "ana", "email": "a@x.es", "role": "tecnico",
                                         "email_verified": True, "requested_role": None}
    correr(CuentaState.abrir_cuenta, estado)
    assert not estado.perfil_solicitud  # aprobada: ya no hay nada pendiente


def test_el_registro_ya_no_pide_ser_tecnico():
    # El rol de cuenta ya no da permisos (van por finca), así que pedir «técnico» al registrarse confundía (#222).
    from demeter.pages import cuenta as paginas

    html = str(paginas.registro())
    assert 'name:"requested_role"' not in html and "Quiero ser técnico" not in html
