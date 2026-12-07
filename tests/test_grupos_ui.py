"""Pruebas de la interfaz de /grupos: crear grupo, la lista y la página. Sin red: la API se sustituye por una falsa."""

import asyncio

import pytest

from demeter.pages import grupos as pagina
from demeter.state import api as cliente_api
from demeter.state.grupos import MSG_NOMBRE, GruposState as S


class Falso:
    token, username, role, is_authenticated = "tok", "ana", "tecnico", True


@pytest.fixture
def estado(monkeypatch):
    s = S(_reflex_internal_init=True)
    poner = lambda n, x: object.__setattr__(s, n, x)  # noqa: E731  (el estado no admite atributos sueltos)
    poner("llamadas", [])
    poner("respuesta", {"id": 7, "name": "Riegos"})
    poner("lista", [{"id": 7, "name": "Riegos", "mi_rol": "admin", "puede_crear_fincas": True}])

    async def get_state(_clase):
        return Falso()

    async def send(method, path, token, json=None, **kw):
        s.llamadas.append((method, path, token, json))
        if isinstance(s.respuesta, Exception):
            raise s.respuesta
        return s.respuesta

    async def get(path, token, params=None, **kw):
        if path == "/api/parcels":
            return s.parcelas
        return s.vigentes if path.endswith("/invitations") else s.lista

    poner("vigentes", [])
    poner("parcelas", [])
    poner("get_state", get_state)
    monkeypatch.setattr(cliente_api, "send", send)
    monkeypatch.setattr(cliente_api, "get", get)
    return s


def correr(handler, estado, *args):
    async def go():
        salidas = []
        r = handler.fn(estado, *args)
        if hasattr(r, "__aiter__"):
            async for x in r:
                salidas.append(x)
        elif hasattr(r, "__await__"):
            salidas.append(await r)
        else:
            salidas.append(r)
        return [x for x in salidas if x is not None]

    return asyncio.run(go())


def test_cargar_pone_mis_grupos_con_la_etiqueta_del_rol(estado):
    correr(S.cargar, estado)
    assert estado.grupos == [{"id": "7", "nombre": "Riegos", "rol": "Admin"}] and not estado.cargando


def test_crear_manda_el_nombre_recarga_y_abre_el_nuevo(estado):
    salidas = correr(S.crear, estado, {"nombre": "  Riegos  "})
    assert estado.llamadas == [("POST", "/api/groups", "tok", {"name": "Riegos"})]
    assert estado.grupos and "/grupos?grupo=7" in repr(salidas)


@pytest.mark.parametrize("nombre", ["", "   ", "x" * 101])
def test_un_nombre_no_valido_no_llama_a_la_api(estado, nombre):
    correr(S.crear, estado, {"nombre": nombre})
    assert estado.llamadas == [] and estado.error == MSG_NOMBRE


def test_un_422_de_la_api_dice_lo_del_nombre(estado):
    object.__setattr__(estado, "respuesta", cliente_api.ApiError(422, "mal"))
    correr(S.crear, estado, {"nombre": "Riegos"})
    assert estado.error == MSG_NOMBRE and not estado.ocupado


def test_la_pagina_tiene_lo_esencial():
    html = str(pagina.grupos()).encode("ascii", "backslashreplace").decode("unicode_escape")
    for texto in ("Mis grupos", "Crear grupo", "Aún no estás en ningún grupo"):
        assert texto in html


DETALLE = {"id": 7, "name": "Riegos", "mi_rol": "admin", "puede_crear_fincas": True,
           "members": [{"user_id": 1, "username": "ana", "role": "admin", "email": "a@x.es"},
                       {"user_id": 2, "username": "beto", "role": "lector"}]}


def test_el_detalle_enseña_los_miembros_y_el_correo_solo_si_viene(estado):
    object.__setattr__(estado, "lista", DETALLE)  # el falso devuelve lo mismo a cualquier GET
    estado.grupo_id = 7
    correr(S.abrir, estado, "7")
    assert estado.grupo == {"nombre": "Riegos", "rol": "Admin", "es_admin": "1", "puede_fincas": "1"}
    assert estado.miembros == [
        {"user_id": "1", "username": "ana", "role": "admin", "rol": "Admin", "email": "a@x.es"},
        {"user_id": "2", "username": "beto", "role": "lector", "rol": "Lector", "email": ""}]


def test_un_404_dice_que_ya_no_estas_en_el_grupo(estado, monkeypatch):
    async def get(path, token, params=None, **kw):
        raise cliente_api.ApiError(404, "no")

    monkeypatch.setattr(cliente_api, "get", get)
    correr(S.abrir, estado, "9")
    assert estado.error_grupo == "Ese grupo no existe o ya no estás en él." and estado.miembros == []


def _abierto(estado, rol="admin"):
    estado.grupo_id = 7
    estado.grupo = {"nombre": "Riegos", "rol": "Admin", "es_admin": "1" if rol == "admin" else "0",
                    "puede_fincas": "0" if rol == "lector" else "1"}


def test_invitar_manda_rol_y_correo_y_enseña_enlace_y_codigo(estado):
    _abierto(estado)
    object.__setattr__(estado, "respuesta", {"id": 1, "code": "ABC123", "url": "http://x/unirse?codigo=ABC123"})
    correr(S.invitar, estado, {"role": "lector", "email": " a@x.es "})
    assert estado.llamadas == [("POST", "/api/groups/7/invitations", "tok", {"role": "lector", "email": "a@x.es"})]
    assert estado.invitacion == {"url": "http://x/unirse?codigo=ABC123", "code": "ABC123", "para": "a@x.es"}
    correr(S.marcar_copiado, estado)
    assert estado.copiado


def test_invitar_sin_correo_no_manda_email_y_el_rol_por_defecto_es_tecnico(estado):
    _abierto(estado)
    object.__setattr__(estado, "respuesta", {"code": "C", "url": "u"})
    correr(S.invitar, estado, {"email": ""})
    assert estado.llamadas[0][3] == {"role": "tecnico"}


@pytest.mark.parametrize("status,texto", [(422, "Ese correo no es válido."), (403, "Solo un admin del grupo puede invitar.")])
def test_los_errores_al_invitar_se_explican(estado, status, texto):
    _abierto(estado)
    object.__setattr__(estado, "respuesta", cliente_api.ApiError(status, "x"))
    correr(S.invitar, estado, {"role": "tecnico", "email": "sin-arroba"})
    assert estado.error_invitacion == texto and estado.invitacion == {} and not estado.ocupado


def test_quien_no_es_admin_no_invita_ni_a_mano(estado):
    _abierto(estado, rol="lector")
    correr(S.invitar, estado, {"role": "tecnico"})
    assert estado.llamadas == []


# ---------------------------------------------------------------- /unirse
from types import SimpleNamespace  # noqa: E402

from demeter.state.auth import HOME_AFTER_LOGIN, AuthState  # noqa: E402
from demeter.state.grupos import UnirseState as U  # noqa: E402


def _con_url(monkeypatch, clase, path, consulta):
    """El estado sin servidor no tiene ``router``: se le pone una dirección falsa."""
    url = SimpleNamespace(path=path, query_parameters=consulta)
    monkeypatch.setattr(clase, "router", property(lambda self: SimpleNamespace(url=url)))


def _unirse(estado, monkeypatch, consulta):
    u = U(_reflex_internal_init=True)
    object.__setattr__(u, "get_state", estado.get_state)
    _con_url(monkeypatch, U, "/unirse", consulta)
    return u


def test_unirse_acepta_y_lleva_al_grupo(estado, monkeypatch):
    object.__setattr__(estado, "respuesta", {"id": 7, "name": "Riegos"})
    u = _unirse(estado, monkeypatch, {"codigo": " ABC "})
    salidas = correr(U.aceptar, u)
    assert estado.llamadas == [("POST", "/api/invitations/accept", "tok", {"code": "ABC"})]
    assert "/grupos?grupo=7" in repr(salidas)


@pytest.mark.parametrize("status,texto,enlace", [
    (404, "El código no vale o ha caducado. Pide una invitación nueva.", "/grupos"),
    (409, "Ya estás en este grupo.", "/grupos"),
])
def test_unirse_explica_cada_error(estado, monkeypatch, status, texto, enlace):
    object.__setattr__(estado, "respuesta", cliente_api.ApiError(status, "x"))
    u = _unirse(estado, monkeypatch, {"codigo": "ABC"})
    correr(U.aceptar, u)
    assert (u.mensaje, u.enlace) == (texto, enlace)


def test_unirse_sin_codigo_no_llama_a_la_api(estado, monkeypatch):
    u = _unirse(estado, monkeypatch, {})
    correr(U.aceptar, u)
    assert estado.llamadas == [] and u.mensaje == "Este enlace no tiene código de invitación."


def test_sin_sesion_el_login_conserva_el_codigo(monkeypatch):
    a = AuthState(_reflex_internal_init=True)
    _con_url(monkeypatch, AuthState, "/unirse", {"codigo": "X"})
    assert "/login?next=/unirse%3Fcodigo%3DX" in repr(AuthState.require_login.fn(a))


def _con_auth(u, **atributos):
    """Un ``AuthState`` falso único (el de ``estado`` crea uno nuevo en cada llamada)."""
    auth = Falso()
    auth.invitacion = ""
    for k, v in atributos.items():
        setattr(auth, k, v)

    async def get_state(_clase):
        return auth

    object.__setattr__(u, "get_state", get_state)
    return auth


def test_unirse_sin_sesion_guarda_el_codigo_para_despues(estado, monkeypatch):
    u = _unirse(estado, monkeypatch, {"codigo": "ABC"})
    auth = _con_auth(u, is_authenticated=False)
    correr(U.aceptar, u)
    assert auth.invitacion == "ABC" and estado.llamadas == []


def test_unirse_con_exito_limpia_la_invitacion_pendiente(estado, monkeypatch):
    u = _unirse(estado, monkeypatch, {"codigo": "ABC"})
    auth = _con_auth(u, invitacion="ABC")
    correr(U.aceptar, u)
    assert auth.invitacion == ""


@pytest.mark.parametrize("status,queda", [(404, ""), (409, "")])
def test_unirse_con_error_se_olvida_la_invitacion(estado, monkeypatch, status, queda):
    object.__setattr__(estado, "respuesta", cliente_api.ApiError(status, "x"))
    u = _unirse(estado, monkeypatch, {"codigo": "ABC"})
    auth = _con_auth(u, invitacion="ABC")
    correr(U.aceptar, u)
    assert auth.invitacion == queda


def test_tras_entrar_va_a_la_invitacion_pendiente_salvo_que_haya_next(monkeypatch):
    a = AuthState(_reflex_internal_init=True)
    object.__setattr__(a, "invitacion", "X Y")
    _con_url(monkeypatch, AuthState, "/login", {})
    assert a._next_route() == "/unirse?codigo=X%20Y"
    _con_url(monkeypatch, AuthState, "/login", {"next": "/grupos"})
    assert a._next_route() == "/grupos"
    object.__setattr__(a, "invitacion", "")
    _con_url(monkeypatch, AuthState, "/login", {})
    assert a._next_route() == HOME_AFTER_LOGIN


# ---------------------------------------------------------------- cambiar el rol de un miembro
def test_un_admin_cambia_el_rol_y_se_pone_el_detalle_que_devuelve_la_api(estado):
    _abierto(estado)
    object.__setattr__(estado, "respuesta", {**DETALLE, "members": [{"user_id": 2, "username": "beto", "role": "tecnico"}]})
    correr(S.cambiar_rol, estado, "2", "tecnico")
    assert estado.llamadas == [("PATCH", "/api/groups/7/members/2", "tok", {"role": "tecnico"})]
    assert estado.miembros[0]["role"] == "tecnico" and not estado.ocupado


@pytest.mark.parametrize("status,texto", [
    (409, "Tiene que quedar al menos un admin en el grupo."), (403, "Solo un admin del grupo puede cambiar roles.")])
def test_los_errores_al_cambiar_un_rol_se_explican_y_se_recarga(estado, status, texto):
    _abierto(estado)
    object.__setattr__(estado, "respuesta", cliente_api.ApiError(status, "x"))
    object.__setattr__(estado, "lista", DETALLE)
    correr(S.cambiar_rol, estado, "1", "lector")
    assert estado.error_miembros == texto and estado.miembros[0]["role"] == "admin" and not estado.ocupado


def test_quien_no_es_admin_no_cambia_roles_ni_a_mano(estado):
    _abierto(estado, rol="lector")
    correr(S.cambiar_rol, estado, "2", "admin")
    assert estado.llamadas == []


# ---------------------------------------------------------------- sacar a un miembro / salirse
def _con_miembros(estado, rol="admin"):
    _abierto(estado, rol)
    estado.miembros = [{"user_id": "1", "username": "ana", "role": "admin", "rol": "Admin", "email": ""},
                       {"user_id": "2", "username": "beto", "role": "lector", "rol": "Lector", "email": ""}]
    object.__setattr__(estado, "respuesta", None)  # 204


def test_pedir_abre_y_cancelar_cierra_la_confirmacion(estado):
    correr(S.pedir, estado, "sacar:2")
    assert estado.confirmar == "sacar:2"
    correr(S.cancelar, estado)
    assert estado.confirmar == ""


def test_un_admin_saca_a_otro_y_se_recarga_el_detalle(estado):
    _con_miembros(estado)
    object.__setattr__(estado, "lista", DETALLE)
    correr(S.sacar, estado, "2")
    assert estado.llamadas == [("DELETE", "/api/groups/7/members/2", "tok", None)]
    assert estado.grupo_id == 7 and not estado.ocupado


def test_quien_se_sale_recarga_la_lista_y_cierra_el_detalle(estado):
    _con_miembros(estado, rol="lector")
    estado.grupos = [{"id": "7", "nombre": "Riegos", "rol": "Lector"}]
    object.__setattr__(estado, "lista", [])
    salidas = correr(S.sacar, estado, "1")  # el usuario del falso es «ana» (id 1): se sale él mismo
    assert estado.llamadas == [("DELETE", "/api/groups/7/members/1", "tok", None)]
    assert estado.grupos == [] and "cerrar" in repr(salidas)


@pytest.mark.parametrize("quien,fin", [("1", "salir."), ("2", "sacarlo.")])
def test_el_ultimo_admin_no_puede_irse_ni_ser_sacado(estado, quien, fin):
    _con_miembros(estado)
    object.__setattr__(estado, "respuesta", cliente_api.ApiError(409, "x"))
    correr(S.sacar, estado, quien)
    assert estado.error_miembros == "Eres el último admin: nombra a otro admin antes de " + fin and not estado.ocupado


def test_quien_no_es_admin_no_saca_a_otros_ni_a_mano(estado):
    _con_miembros(estado, rol="lector")
    correr(S.sacar, estado, "2")
    assert estado.llamadas == []


# ---------------------------------------------------------------- invitaciones vigentes
VIGENTE = {"id": 4, "code": "C", "url": "u", "role": "lector", "email": None, "expires_at": "2026-12-12T10:00:00"}


def test_un_admin_ve_las_invitaciones_vigentes_al_abrir_el_grupo(estado):
    object.__setattr__(estado, "lista", DETALLE)
    object.__setattr__(estado, "vigentes", [VIGENTE, {**VIGENTE, "id": 5, "role": "tecnico", "email": "a@x.es"}])
    correr(S.abrir, estado, "7")
    assert estado.invitaciones == [{"id": "4", "rol": "Lector", "email": "", "caduca": "12/12"},
                                   {"id": "5", "rol": "Técnico", "email": "a@x.es", "caduca": "12/12"}]


def test_crear_una_invitacion_recarga_la_lista(estado):
    _abierto(estado)
    object.__setattr__(estado, "respuesta", {"code": "C", "url": "u"})
    object.__setattr__(estado, "vigentes", [VIGENTE])
    correr(S.invitar, estado, {"role": "lector"})
    assert [i["id"] for i in estado.invitaciones] == ["4"]


def test_anular_borra_y_recarga_la_lista(estado):
    _abierto(estado)
    estado.invitaciones = [{"id": "4", "rol": "Lector", "email": "", "caduca": "12/12"}]
    object.__setattr__(estado, "respuesta", None)  # 204
    correr(S.anular, estado, "4")
    assert estado.llamadas == [("DELETE", "/api/groups/7/invitations/4", "tok", None)]
    assert estado.invitaciones == [] and not estado.ocupado


def test_anular_una_que_ya_no_vale_lo_dice_y_recarga(estado):
    _abierto(estado)
    object.__setattr__(estado, "respuesta", cliente_api.ApiError(404, "x"))
    object.__setattr__(estado, "vigentes", [VIGENTE])
    correr(S.anular, estado, "9")
    assert estado.error_invitacion == "Esa invitación ya no está vigente." and len(estado.invitaciones) == 1


def test_quien_no_es_admin_no_anula_ni_a_mano(estado):
    _abierto(estado, rol="lector")
    correr(S.anular, estado, "4")
    assert estado.llamadas == []


# ---------------------------------------------------------------- pasar una finca personal al grupo
def _finca(id, nombre, **cambios):
    return {"id": id, "name": nombre, "grupo_id": None, "is_active": True, "puede_editar": True, "es_propietario": True, **cambios}


def test_las_candidatas_son_las_personales_activas_editables_y_mias(estado):
    object.__setattr__(estado, "lista", DETALLE)
    object.__setattr__(estado, "parcelas", [
        _finca(1, "Huerta"), _finca(2, "De grupo", grupo_id=3), _finca(3, "De baja", is_active=False),
        _finca(4, "Solo lectura", puede_editar=False), _finca(5, "Ajena", es_propietario=False),
        _finca(6, "Mía", es_propietario=True)])
    correr(S.abrir, estado, "7")
    assert estado.candidatas == [{"id": "1", "nombre": "Huerta"}, {"id": "6", "nombre": "Mía"}]
    assert estado.finca_elegida == "1"


def test_pasar_la_finca_manda_el_grupo_y_recarga_las_candidatas(estado):
    _abierto(estado)
    estado.candidatas, estado.finca_elegida = [{"id": "1", "nombre": "Huerta"}], "1"
    object.__setattr__(estado, "respuesta", {"id": 1})
    correr(S.pasar_finca, estado)
    assert estado.llamadas == [("PUT", "/api/parcels/1/group", "tok", {"group_id": 7})]
    assert estado.aviso_finca == "«Huerta» ya es del grupo." and estado.candidatas == [] and not estado.ocupado


@pytest.mark.parametrize("error,texto", [
    (cliente_api.ApiError(409, "Ya hay una finca con ese nombre: cámbiale el nombre"),
     "Ya hay una finca con ese nombre: cámbiale el nombre"),
    (cliente_api.ApiError(409), "Esa finca ya no se puede pasar a este grupo."),
    (cliente_api.ApiError(404, "x"), "Ese grupo no existe o ya no estás en él."),
    (cliente_api.ApiError(403, "x"),
     "Solo el dueño de la finca puede pasarla a un grupo, y no siendo lector en él.")])
def test_los_errores_al_pasar_una_finca_se_explican(estado, error, texto):
    _abierto(estado)
    estado.candidatas, estado.finca_elegida = [{"id": "1", "nombre": "Huerta"}], "1"
    object.__setattr__(estado, "respuesta", error)
    correr(S.pasar_finca, estado)
    assert estado.error_finca == texto and estado.aviso_finca == "" and not estado.ocupado


def test_un_lector_no_ve_el_apartado_ni_pasa_fincas_a_mano(estado):
    _abierto(estado, rol="lector")
    estado.candidatas, estado.finca_elegida = [{"id": "1", "nombre": "Huerta"}], "1"
    correr(S.pasar_finca, estado)
    assert estado.llamadas == []
    object.__setattr__(estado, "lista", {**DETALLE, "mi_rol": "lector", "puede_crear_fincas": False})
    object.__setattr__(estado, "parcelas", [_finca(1, "Huerta")])
    correr(S.abrir, estado, "7")
    assert estado.grupo["puede_fincas"] == "0" and estado.candidatas == []


# ---------------------------------------------------------------- las fincas que ya son del grupo
def test_el_grupo_abierto_lista_sus_fincas_activas_tambien_a_un_lector(estado):
    parcelas = [_finca(1, "Personal"), _finca(2, "Del grupo", grupo_id=7, crop="aguacate"),
                _finca(3, "De baja", grupo_id=7, is_active=False), _finca(4, "De otro grupo", grupo_id=9)]
    for rol, puede in (("admin", True), ("lector", False)):
        object.__setattr__(estado, "lista", {**DETALLE, "mi_rol": rol, "puede_crear_fincas": puede})
        object.__setattr__(estado, "parcelas", parcelas)
        correr(S.abrir, estado, "7")
        assert estado.fincas_grupo == [{"id": "2", "nombre": "Del grupo", "cultivo": "aguacate"}], rol


def test_al_pasar_una_finca_aparece_en_las_del_grupo(estado):
    _abierto(estado)
    object.__setattr__(estado, "parcelas", [_finca(1, "Huerta", grupo_id=7)])
    estado.candidatas, estado.finca_elegida = [{"id": "1", "nombre": "Huerta"}], "1"
    object.__setattr__(estado, "respuesta", {"id": 1})
    correr(S.pasar_finca, estado)
    assert [f["nombre"] for f in estado.fincas_grupo] == ["Huerta"] and estado.candidatas == []


def test_invitar_con_un_usuario_sin_arroba_manda_username(estado):
    _abierto(estado)
    object.__setattr__(estado, "respuesta", {"id": 1, "code": "C", "url": "http://x/unirse?codigo=C"})
    correr(S.invitar, estado, {"role": "lector", "email": "diego"})
    assert estado.llamadas == [("POST", "/api/groups/7/invitations", "tok", {"role": "lector", "username": "diego"})]
