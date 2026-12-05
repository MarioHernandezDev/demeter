"""«Añadir parcela»: el selector «¿De quién es?» (personal o de un grupo). Sin red: la API se sustituye por una falsa."""

import asyncio

import pytest

from demeter.state import api as cliente_api
from demeter.state.parcela_nueva import ParcelaNuevaState as E


class Falso:
    token = "tok"


@pytest.fixture
def estado(monkeypatch):
    s = E(_reflex_internal_init=True)
    poner = lambda n, x: object.__setattr__(s, n, x)  # noqa: E731
    poner("llamadas", [])

    async def get_state(_clase):
        return Falso()

    async def send(method, path, token, json=None, *a, **kw):
        s.llamadas.append((method, path, json if json is not None else a[0]))
        return {"id": 5, "name": "Pino", "area_m2": 100}

    async def get(path, token, params=None, **kw):
        return [{"id": 7, "name": "Riegos", "mi_rol": "tecnico", "puede_crear_fincas": True},
                {"id": 8, "name": "Solo leo", "mi_rol": "lector", "puede_crear_fincas": False}]

    poner("get_state", get_state)
    monkeypatch.setattr(cliente_api, "send", send)
    monkeypatch.setattr(cliente_api, "get", get)
    s.nombre, s.lugar, s.cultivo = "Pino", "Motril", "olivo"
    s.boundary, s.contorno_valido = {"type": "Polygon", "coordinates": []}, True
    return s


def correr(handler, estado, *args):
    async def go():
        r = handler.fn(estado, *args)
        if hasattr(r, "__aiter__"):
            return [x async for x in r]
        return [await r] if hasattr(r, "__await__") else [r]

    return asyncio.run(go())


def test_las_opciones_son_personal_y_los_grupos_donde_se_puede_crear(estado):
    correr(E.cargar_grupos, estado)
    assert estado.grupos_opciones == [{"id": "", "nombre": "Personal"}, {"id": "7", "nombre": "Riegos"}]


def test_con_un_grupo_el_post_lleva_group_id_y_personal_no(estado):
    correr(E.elegir_grupo, estado, "7")
    correr(E.crear, estado)
    assert estado.llamadas[0][2]["group_id"] == 7
    estado.llamadas.clear()
    correr(E.elegir_grupo, estado, "")
    correr(E.crear, estado)
    assert "group_id" not in estado.llamadas[0][2]
