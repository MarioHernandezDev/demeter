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
        return s.lista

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
