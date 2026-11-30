"""«Añadir parcela» de /parcelas (C7, issue #31): validación del formulario y traducción de los errores de la API.

Sin red: la llamada HTTP se aísla cambiando ``api.send`` (como la API real, que prueban ``test_api_crear_parcela.py``).
"""

import asyncio
from pathlib import Path

import pytest

from demeter.state import alta_parcela as alta
from demeter.state import api

RAIZ = Path(__file__).resolve().parent.parent


def _ok(**cambios):
    datos = {"nombre": "Finca Nueva", "municipio": "Motril", "cultivo": "Aguacate", "lat": "36,7412", "lon": "-3.521"}
    datos.update(cambios)
    return alta.validar(datos["nombre"], datos["municipio"], datos["cultivo"], datos["lat"], datos["lon"])


def test_un_formulario_completo_vale_y_acepta_la_coma_decimal():
    v = _ok()
    assert v.ok and v.datos == {"name": "Finca Nueva", "location": "Motril", "crop": "Aguacate", "latitude": 36.7412, "longitude": -3.521}


def test_los_obligatorios_se_marcan_uno_a_uno():
    v = alta.validar("  ", "", "", "", "")
    assert set(v.errores) == {"nombre", "municipio", "cultivo", "coords"}
    assert not v.ok and v.datos == {}


@pytest.mark.parametrize(
    "lat, lon, campo",
    [("91", "0", "coords"), ("-91", "0", "coords"), ("0", "181", "coords"), ("0", "-181", "coords"), ("abc", "0", "coords"), ("36.7", "", "coords"), ("nan", "0", "coords")],
)
def test_las_coordenadas_fuera_de_rango_o_que_no_son_numeros_no_valen(lat, lon, campo):
    assert campo in _ok(lat=lat, lon=lon).errores


def test_los_extremos_del_rango_valen():
    assert _ok(lat="90", lon="180").ok and _ok(lat="-90", lon="-180").ok


def test_los_textos_largos_no_valen():
    v = alta.validar("x" * 101, "y" * 101, "z" * 61, "1", "1")
    assert set(v.errores) == {"nombre", "municipio", "cultivo"}


def test_se_conserva_la_escritura_de_un_cultivo_que_ya_existe():
    v = alta.validar("A", "B", "aguacate ", "1", "1", ["Aguacate", "Mango"])
    assert v.datos["crop"] == "Aguacate"


def test_las_coordenadas_se_redondean_a_6_decimales_y_se_escriben_sin_ceros_de_sobra():
    assert alta.redondear(36.74123456789) == 36.741235
    assert alta.formatear_coordenada(-3.5) == "-3.5"
    assert alta.formatear_coordenada(36.7412) == "36.7412"
    assert alta.formatear_coordenada(37.0) == "37"


def test_solo_tecnico_y_admin_pueden_crear():
    assert alta.puede_crear("admin") and alta.puede_crear("tecnico")
    assert not alta.puede_crear("lector") and not alta.puede_crear("")


def _con_api(monkeypatch, *, devuelve=None, falla=None):
    llamadas = []

    async def falsa(method, path, token, json=None):
        llamadas.append((method, path, token, json))
        if falla is not None:
            raise falla
        return devuelve

    monkeypatch.setattr(api, "send", falsa)
    return llamadas


def test_enviar_hace_el_post_con_el_token_y_devuelve_la_parcela(monkeypatch):
    llamadas = _con_api(monkeypatch, devuelve={"id": 7, "name": "Finca Nueva"})
    datos = _ok().datos
    res = asyncio.run(alta.enviar("tok", datos))
    assert res.ok and res.parcela["id"] == 7
    assert llamadas == [("POST", "/api/parcels", "tok", datos)]


@pytest.mark.parametrize(
    "status, detalle, trozo, campo",
    [
        (403, "Se necesita rol tecnico", "solo lectura", None),
        (409, "Ya existe", "nombre", "nombre"),
        (422, "[{'loc': ('body', 'latitude'), 'msg': 'x'}]", "no ha aceptado", "coords"),
        (422, "El contorno no encierra una superficie", "no ha aceptado", "coords"),
        (0, "", "No se puede conectar", None),
        (500, "", "error 500", None),
    ],
)
def test_cada_error_de_la_api_sale_en_espanol_y_en_su_campo(monkeypatch, status, detalle, trozo, campo):
    _con_api(monkeypatch, falla=api.ApiError(status, detalle))
    res = asyncio.run(alta.enviar("tok", _ok().datos))
    assert not res.ok and trozo.lower() in (res.error + " ".join(res.errores.values())).lower()
    assert (campo in res.errores) if campo else not res.errores


def test_un_401_pide_volver_a_entrar(monkeypatch):
    _con_api(monkeypatch, falla=api.ApiError(401, "caducado"))
    res = asyncio.run(alta.enviar("tok", _ok().datos))
    assert res.caducada and "caducado" in res.error


def test_una_respuesta_rara_no_rompe_nada(monkeypatch):
    _con_api(monkeypatch, devuelve=None)
    assert "inesperado" in asyncio.run(alta.enviar("tok", _ok().datos)).error


def test_los_limites_del_cliente_son_los_de_la_api():
    """Si cambia el esquema de la API, esta validación tiene que cambiar con él."""
    from demeter.api.schemas import ParcelCreate

    campos = ParcelCreate.model_fields
    maximos = {nombre: next(m.max_length for m in campos[nombre].metadata if hasattr(m, "max_length")) for nombre in ("name", "location", "crop")}
    assert maximos == {"name": alta.MAX_NOMBRE, "location": alta.MAX_MUNICIPIO, "crop": alta.MAX_CULTIVO}


def test_la_chincheta_solo_sale_con_el_alta_abierta_y_coordenadas_validas():
    """``alta_pin`` es lo que pinta el mapa: [lat, lon] o vacío (sin chincheta)."""
    from types import SimpleNamespace

    from demeter.state.parcelas import ParcelasState

    pin = ParcelasState.alta_pin._fget
    assert pin(SimpleNamespace(alta_abierta=True, alta_lat="36,7412", alta_lon="-3.52")) == [36.7412, -3.52]
    assert pin(SimpleNamespace(alta_abierta=False, alta_lat="36", alta_lon="-3")) == []
    assert pin(SimpleNamespace(alta_abierta=True, alta_lat="", alta_lon="-3")) == []
    assert pin(SimpleNamespace(alta_abierta=True, alta_lat="95", alta_lon="-3")) == []
    assert pin(SimpleNamespace(alta_abierta=True, alta_lat="x", alta_lon="y")) == []
