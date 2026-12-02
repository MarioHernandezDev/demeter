"""Gestión de usuarios para administradores: lo que hace cada botón de /usuarios y quién la ve."""

import asyncio

import pytest

from demeter.state import api as cliente_api
from demeter.state import auth as auth_mod
from demeter.state.usuarios import UsuariosState as S


class Falso:
    """Un ``AuthState`` de mentira."""

    def __init__(self, token="tok", username="admin", role="admin"):
        self.token, self.username, self.role = token, username, role

    @property
    def is_authenticated(self):
        return bool(self.token)

    @property
    def is_admin(self):
        return self.role == "admin"


LISTA = [
    {"id": 1, "username": "admin", "email": "admin@x.es", "role": "admin", "is_active": True, "email_verified": True},
    {"id": 2, "username": "ana", "email": "ana@x.es", "role": "lector", "is_active": True, "email_verified": False,
     "requested_role": "tecnico"},
    {"id": 3, "username": "luis", "email": "luis@x.es", "role": "tecnico", "is_active": False, "email_verified": True},
]


@pytest.fixture
def estado(monkeypatch):
    s = S(_reflex_internal_init=True)
    poner = lambda nombre, valor: object.__setattr__(s, nombre, valor)  # el estado no admite atributos sueltos
    poner("llamadas", [])
    poner("respuestas", {})
    poner("falso", Falso())

    async def get_state(clase):
        return s.falso

    poner("get_state", get_state)

    async def send(method, path, token, json=None, **kw):
        s.llamadas.append((method, path, token, json))
        r = s.respuestas.get((method, path))
        if isinstance(r, Exception):
            raise r
        return r

    async def get(path, token, params=None):
        s.llamadas.append(("GET", path, token, params))
        r = s.respuestas.get(("GET", path), LISTA)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(cliente_api, "send", send)
    monkeypatch.setattr(cliente_api, "get", get)
    return s


def correr(handler, estado, *args):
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


def escrituras(estado):
    return [c for c in estado.llamadas if c[0] != "GET"]


# ---------------------------------------------------------------- quién la ve

def test_un_admin_carga_la_lista_con_su_propia_fila_marcada(estado):
    correr(S.cargar, estado)
    assert [u["username"] for u in estado.usuarios] == ["admin", "ana", "luis"]
    assert estado.usuarios[0]["yo"] == "1" and estado.usuarios[1]["yo"] == "0"
    assert estado.usuarios[2]["activo"] == "0" and estado.usuarios[1]["verificado"] == "0"
    assert estado.llamadas[0] == ("GET", "/api/users", "tok", {"limit": 500})


def test_sin_sesion_va_al_login_y_sin_ser_admin_al_panel(estado):
    object.__setattr__(estado, "falso", Falso(token=""))
    salidas = correr(S.cargar, estado)
    assert "/login?next=/usuarios" in repr(salidas) and estado.llamadas == []
    object.__setattr__(estado, "falso", Falso(username="ana", role="lector"))
    salidas = correr(S.cargar, estado)
    assert auth_mod.HOME_AFTER_LOGIN in repr(salidas) and estado.llamadas == []


def test_una_sesion_caducada_cierra_sesion(estado):
    estado.respuestas[("GET", "/api/users")] = cliente_api.ApiError(401, "caducó")
    salidas = correr(S.cargar, estado)
    assert "sesion_caducada" in repr(salidas) and estado.error == ""


def test_un_403_de_la_api_se_explica(estado):
    estado.respuestas[("GET", "/api/users")] = cliente_api.ApiError(403, "forbidden")
    correr(S.cargar, estado)
    assert "administrador" in estado.error and estado.usuarios == []


# ---------------------------------------------------------------- filtros

def test_los_filtros_se_combinan_y_el_resumen_cuenta(estado):
    correr(S.cargar, estado)
    assert estado.resumen == "3 usuarios" and not estado.hay_filtro
    estado.q = "ANA"
    assert [u["username"] for u in estado.visibles] == ["ana"] and estado.resumen == "1 de 3 usuarios"
    estado.q = ""
    estado.filtro_estado = "bajas"
    assert [u["username"] for u in estado.visibles] == ["luis"]
    estado.filtro_estado, estado.filtro_rol = "activos", "tecnico"
    assert estado.visibles == [] and estado.hay_filtro
    correr(S.limpiar_filtros, estado)
    assert len(estado.visibles) == 3 and not estado.hay_filtro


def test_buscar_tambien_por_correo(estado):
    correr(S.cargar, estado)
    estado.q = "luis@x"
    assert [u["username"] for u in estado.visibles] == ["luis"]


# ---------------------------------------------------------------- acciones

def test_cambiar_rol_llama_a_la_api_y_recarga(estado):
    correr(S.cargar, estado)
    estado.llamadas.clear()
    correr(S.cambiar_rol, estado, "2", "tecnico")
    assert estado.llamadas[0] == ("PATCH", "/api/users/2", "tok", {"role": "tecnico"})
    assert estado.llamadas[1][0] == "GET"  # recarga la lista
    assert estado.aviso == "Rol cambiado a técnico." and estado.error == "" and not estado.ocupado


def test_un_rol_inventado_no_llega_a_la_api(estado):
    correr(S.cambiar_rol, estado, "2", "superadmin")
    assert estado.llamadas == []


def test_el_error_de_la_api_se_enseña_y_la_lista_se_refresca(estado):
    estado.respuestas[("PATCH", "/api/users/1")] = cliente_api.ApiError(409, "Debe quedar al menos un admin activo")
    correr(S.cambiar_rol, estado, "1", "lector")
    assert estado.error == "Debe quedar al menos un admin activo" and estado.aviso == ""
    assert estado.llamadas[-1][0] == "GET" and not estado.ocupado


def test_baja_y_reactivar_mandan_is_active(estado):
    correr(S.alternar_baja, estado, "2", True)
    assert escrituras(estado) == [("PATCH", "/api/users/2", "tok", {"is_active": False})]
    assert "de baja" in estado.aviso
    estado.llamadas.clear()
    correr(S.alternar_baja, estado, "3", False)
    assert escrituras(estado) == [("PATCH", "/api/users/3", "tok", {"is_active": True})]
    assert estado.aviso == "Usuario reactivado."


def test_eliminar_y_enviar_enlace(estado):
    correr(S.eliminar, estado, "2")
    assert escrituras(estado) == [("DELETE", "/api/users/2", "tok", None)] and estado.aviso == "Usuario eliminado."
    estado.llamadas.clear()
    correr(S.enviar_enlace, estado, "2")
    assert escrituras(estado) == [("POST", "/api/users/2/password-reset", "tok", None)]
    assert "Enlace enviado" in estado.aviso


def test_eliminar_a_quien_tiene_parcelas_explica_el_motivo(estado):
    estado.respuestas[("DELETE", "/api/users/1")] = cliente_api.ApiError(409, "tiene parcelas. No se puede eliminar")
    correr(S.eliminar, estado, "1")
    assert "parcelas" in estado.error and estado.aviso == ""


def test_una_accion_con_sesion_caducada_cierra_sesion(estado):
    estado.respuestas[("PATCH", "/api/users/2")] = cliente_api.ApiError(401, "caducó")
    salidas = correr(S.cambiar_rol, estado, "2", "tecnico")
    assert "sesion_caducada" in repr(salidas) and estado.error == "" and not estado.ocupado


# ---------------------------------------------------------------- confirmación en la fila

def test_la_confirmacion_se_abre_se_cierra_y_se_limpia(estado):
    correr(S.pedir, estado, "del:2")
    assert estado.confirmar == "del:2"
    correr(S.pedir, estado, "del:2")  # el mismo botón otra vez la cierra
    assert estado.confirmar == ""
    correr(S.pedir, estado, "baja:2")
    correr(S.pedir, estado, "del:3")  # otra fila: la anterior se cierra
    assert estado.confirmar == "del:3"
    correr(S.cancelar, estado)
    assert estado.confirmar == ""
    correr(S.pedir, estado, "del:2")
    correr(S.eliminar, estado, "2")  # ejecutar cierra la confirmación
    assert estado.confirmar == ""


# ---------------------------------------------------------------- crear

def _form(**kw):
    return {"username": "nuevo", "email": "Nuevo@X.es", "password": "clave-1234", "role": "tecnico", **kw}


def test_crear_valida_antes_de_llamar_a_la_api(estado):
    for malo in (_form(username="a"), _form(email="roto"), _form(password="corta"), _form(role="dios")):
        correr(S.crear, estado, malo)
        assert estado.error
    assert escrituras(estado) == []


def test_crear_manda_los_datos_y_cierra_el_formulario(estado):
    estado.creando = True
    correr(S.crear, estado, _form())
    assert escrituras(estado) == [("POST", "/api/users", "tok",
                                   {"username": "nuevo", "email": "nuevo@x.es", "password": "clave-1234", "role": "tecnico"})]
    assert not estado.creando and "creado como técnico" in estado.aviso and estado.error == ""


def test_crear_con_nombre_repetido_deja_el_formulario_abierto(estado):
    estado.creando = True
    estado.respuestas[("POST", "/api/users")] = cliente_api.ApiError(409, "Ese nombre de usuario ya existe")
    correr(S.crear, estado, _form())
    assert estado.creando and estado.error == "Ese nombre de usuario ya existe" and not estado.ocupado


# ---------------------------------------------------------------- la pantalla

def test_la_pantalla_esta_dada_de_alta_y_solo_admin_ve_el_enlace():
    import demeter.demeter  # noqa: F401  (registra las páginas igual que «reflex run»)
    from reflex_base.registry import RegistrationContext

    from demeter.components.layout import layout

    rutas = {kw.get("route"): kw for _, kw in RegistrationContext.ensure_context().decorated_pages}
    assert "/usuarios" in rutas and "/usuarios" not in auth_mod.PUBLIC_ROUTES
    html = str(layout(barra="app"))
    assert 'to:"/usuarios"' in html and "is_admin" in html  # el enlace va dentro de un «si es admin»


def test_la_pantalla_tiene_los_controles_que_usa_el_estado():
    from demeter.pages import usuarios as pagina

    html = str(pagina.usuarios())
    for pieza in ("cambiar_rol", "alternar_baja", "eliminar", "enviar_enlace", "alternar_creando", "set_q",
                  "limpiar_filtros"):
        assert pieza in html, pieza
    # el formulario de «Nuevo usuario» manda los campos que lee ``crear`` (``name``: no se pueden renombrar)
    for campo in ("username", "email", "password", "role"):
        assert f'name:"{campo}"' in html, campo
    assert "alertdialog" in html  # la confirmación se anuncia a lectores de pantalla


def test_en_movil_la_pestana_de_usuarios_y_cuenta_es_ajustes():
    from demeter.components.layout import PESTANA_DE, layout

    assert PESTANA_DE["/usuarios"] == "/ajustes" and PESTANA_DE["/cuenta"] == "/ajustes"
    # con «/usuarios» activa, la pestaña marcada es Ajustes y en la barra de escritorio, el enlace «Usuarios»
    html = str(layout(barra="app", activa="/usuarios"))
    assert html.count('"aria-current":"page"') == 2


def test_la_barra_de_la_app_se_lee_aunque_falte_la_clase_niebla():
    """Sin `is-fog` el menú salía en blanco sobre gris claro. La tinta de la barra ya no depende de esa clase."""
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "assets" / "proto" / "tema.css").read_text(encoding="utf-8")
    assert "body.app.has-tabs .bar { color: var(--ink); }" in css
    assert "body.app.has-tabs .bar__nav a { color: var(--ink);" in css
    # y en oscuro, el enlace de la página actual lleva texto oscuro sobre su fondo claro
    assert 'html.dark body.app.has-tabs .bar__nav a[aria-current="page"] { background: var(--ink); color: #12181a;' in css


# ---------------------------------------------------------------- solicitud de rol («Quiero ser técnico»)

def test_la_lista_marca_a_quien_pide_ser_tecnico_y_las_cuenta(estado):
    correr(S.cargar, estado)
    assert [u["solicita"] for u in estado.usuarios] == ["0", "1", "0"]
    assert estado.pendientes == 1


def test_el_contador_filtra_a_quien_pide_y_se_quita_con_los_filtros(estado):
    correr(S.cargar, estado)
    correr(S.alternar_solicitudes, estado)
    assert [u["username"] for u in estado.visibles] == ["ana"] and estado.hay_filtro
    correr(S.alternar_solicitudes, estado)
    assert len(estado.visibles) == 3
    correr(S.alternar_solicitudes, estado)
    correr(S.limpiar_filtros, estado)
    assert not estado.solo_solicitudes and len(estado.visibles) == 3


def test_aprobar_sube_a_tecnico_con_su_mensaje(estado):
    correr(S.cargar, estado)
    estado.llamadas.clear()
    correr(S.aprobar_solicitud, estado, "2")
    assert escrituras(estado) == [("PATCH", "/api/users/2", "tok", {"role": "tecnico"})]
    assert estado.aviso == "Solicitud aprobada: ahora es técnico." and estado.error == ""


def test_descartar_manda_null_y_no_toca_el_rol(estado):
    correr(S.cargar, estado)
    estado.llamadas.clear()
    correr(S.descartar_solicitud, estado, "2")
    assert escrituras(estado) == [("PATCH", "/api/users/2", "tok", {"requested_role": None})]
    assert estado.aviso == "Solicitud descartada: sigue siendo lector."


def test_si_la_api_rechaza_descartar_se_enseña_el_motivo(estado):
    estado.respuestas[("PATCH", "/api/users/2")] = cliente_api.ApiError(404, "Usuario no encontrado")
    correr(S.descartar_solicitud, estado, "2")
    assert estado.error == "Usuario no encontrado" and estado.aviso == ""


def test_la_pantalla_enseña_aprobar_descartar_y_el_contador():
    from demeter.pages import usuarios as pagina

    html = str(pagina.usuarios())
    # (el texto sale con la «é» escapada en el JS generado: se busca el principio)
    for pieza in ("aprobar_solicitud", "descartar_solicitud", "alternar_solicitudes", "Pide ser t",
                  "Aprobar como t"):
        assert pieza in html, pieza


def test_al_atender_la_ultima_solicitud_el_filtro_se_quita_solo(estado):
    correr(S.cargar, estado)
    correr(S.alternar_solicitudes, estado)
    assert estado.solo_solicitudes
    sin_solicitud = [{**u, "requested_role": None} for u in LISTA]
    estado.respuestas[("GET", "/api/users")] = sin_solicitud  # lo que devolverá la API tras aprobar
    correr(S.aprobar_solicitud, estado, "2")
    assert not estado.solo_solicitudes and len(estado.visibles) == 3 and estado.pendientes == 0
