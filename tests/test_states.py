"""Estados de carga, vacío y error de las pantallas de datos de la interfaz (C6, issue #34).

Cada pantalla que pide datos a la API tiene que decir siempre qué pasa: mientras carga (esqueletos), cuando no hay
nada que enseñar (un texto que explica qué hacer) y cuando la API falla (un aviso con ``role="alert"`` y un texto
para el usuario, no un código). Aquí se prueban los de ``/parcelas``; los de Ajustes están en ``test_ajustes.py``.
"""

import asyncio
from pathlib import Path

import httpx
import pytest

from demeter.state import parcelas as estado

RAIZ = Path(__file__).resolve().parent.parent


def _cargar(manejador) -> tuple[list[dict], str]:
    """Llama a ``cargar_fincas`` con una API falsa que responde con ``manejador(request)``."""
    real = httpx.AsyncClient

    def cliente(*a, **k):
        return real(transport=httpx.MockTransport(manejador), timeout=k.get("timeout"))

    estado.httpx.AsyncClient = cliente
    try:
        return asyncio.run(estado.cargar_fincas("http://api", {}, con_tira=False))
    finally:
        estado.httpx.AsyncClient = real


# ---------------------------------------------------------------- errores de la API, en palabras
def test_sin_servidor_se_dice_que_no_hay_conexion_y_que_se_reintenta():
    def caido(request):
        raise httpx.ConnectError("sin red", request=request)

    fincas, error = _cargar(caido)
    assert fincas == [] and "No se puede conectar" in error and "reintentará" in error


@pytest.mark.parametrize(
    "codigo, texto",
    [
        (401, "La sesión ha caducado"),
        (503, "reflex db migrate"),
        (500, "no ha podido dar la lista de parcelas"),
    ],
)
def test_cada_error_de_la_api_tiene_su_texto(codigo, texto):
    fincas, error = _cargar(lambda request: httpx.Response(codigo, json={"detail": "x"}))
    assert fincas == [] and texto in error
    assert str(codigo) not in error  # el usuario no ve códigos HTTP


def test_sin_parcelas_no_es_un_error():
    fincas, error = _cargar(lambda request: httpx.Response(200, json=[]))
    assert fincas == [] and error == ""


def test_si_falla_el_detalle_de_una_parcela_sale_igual_esperando_datos():
    def api(request):
        if request.url.path == "/api/parcels":
            return httpx.Response(200, json=[{"id": 1, "name": "Finca La Costa", "crop": "aguacate", "is_active": True}])
        return httpx.Response(500)

    fincas, error = _cargar(api)
    assert error == "" and len(fincas) == 1 and fincas[0]["nombre"] == "Finca La Costa"


# ---------------------------------------------------------------- la pantalla los enseña
@pytest.fixture(scope="module")
def html() -> str:
    from demeter.pages import parcelas as pagina

    return str(pagina.parcelas()).encode("ascii", "backslashreplace").decode("unicode_escape")


def test_mientras_carga_hay_esqueletos_y_el_estado_empieza_cargando(html):
    assert estado.ParcelasState.get_fields()["cargando"].default is True
    assert "parc-card--esqueleto" in html


def test_vacio_con_y_sin_filtros_dice_que_hacer(html):
    assert "Aún no tienes parcelas." in html
    assert "No hay fincas con estos filtros." in html
    assert "Ninguna finca coincide con la búsqueda." in html  # paleta de búsqueda
    assert "Nada pendiente: todas las fincas están en margen." in html  # «Hoy toca» vacío
    assert "Sin lecturas en 24 h" in html  # franja sin datos


def test_el_error_sale_como_aviso_accesible(html):
    assert "parc-error" in html and 'role:"alert"' in html.replace(" ", "")


def test_el_aviso_de_error_tiene_estilo_en_claro_y_oscuro():
    css = (RAIZ / "assets" / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    assert ".parc-error" in css and ".parc-vacio" in css
