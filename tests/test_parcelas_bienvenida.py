"""Pruebas del recorrido de bienvenida de Demetreo en /parcelas (y su enlace en Ajustes)."""

from pathlib import Path

import pytest

from demeter.state import parcelas as estado
from demeter.state import parcelas_vista as v

RAIZ = Path(__file__).resolve().parent.parent
E = estado.ParcelasState


def test_pasos_de_la_bienvenida_y_fuera_de_rango():
    p = v.paso_bienvenida(0)
    assert p["zona"] == "buscador" and p["etiqueta"] == "Paso 1 de 4" and p["primero"] and not p["ultimo"]
    u = v.paso_bienvenida(3)
    assert u["zona"] == "hoy" and u["ultimo"] and not u["primero"]
    assert "Pulsa /" in p["extra"] and "Pulsa /" not in p["texto"] and u["extra"] == ""  # la tecla solo con teclado
    assert v.paso_bienvenida(-1) is None and v.paso_bienvenida(4) is None


def test_la_bienvenida_sale_la_primera_vez_y_con_el_enlace_de_ajustes():
    assert v.entra_bienvenida("0", {}, False)
    assert not v.entra_bienvenida("1", {}, False)
    assert v.entra_bienvenida("1", {"bienvenida": "1"}, False)  # «Ver la bienvenida» de Ajustes
    assert not v.entra_bienvenida("0", {"guia": "3"}, False)  # la guía del aviso manda
    assert not v.entra_bienvenida("0", {}, True)


@pytest.fixture
def s():
    return E(_reflex_internal_init=True)


def test_siguiente_anterior_y_el_ultimo_paso_cierra_y_recuerda(s):
    s.bienvenida_paso = 0
    E.bienvenida_anterior.fn(s)
    assert s.bienvenida_paso == 0
    E.bienvenida_siguiente.fn(s)
    E.bienvenida_siguiente.fn(s)
    assert s.bienvenida_paso == 2 and s.bienvenida_zona == "franja"
    E.bienvenida_anterior.fn(s)
    assert s.bienvenida_paso == 1
    E.bienvenida_siguiente.fn(s)
    E.bienvenida_siguiente.fn(s)
    assert s.bienvenida_paso == 3
    E.bienvenida_siguiente.fn(s)
    assert s.bienvenida_paso == -1 and s.bienvenida_vista == "1" and s.bienvenida_zona == ""


def test_franja_y_hoy_abren_la_hoja_entera(s):
    s.bienvenida_paso = 1
    E.bienvenida_siguiente.fn(s)
    assert s.bienvenida_zona == "franja" and s.hoja == "completa"
    E.bienvenida_anterior.fn(s)
    assert s.bienvenida_zona == "capas" and s.hoja == "asomada"
    E.bienvenida_siguiente.fn(s)
    E.cerrar_bienvenida.fn(s)  # al cerrar en un paso de la hoja, vuelve a asomada
    assert s.bienvenida_paso == -1 and s.hoja == "asomada"


def test_la_x_cierra_y_empezar_la_guia_la_cierra(s):
    s.bienvenida_paso = 1
    E.cerrar_bienvenida.fn(s)
    assert s.bienvenida_paso == -1 and s.bienvenida_vista == "1"
    s.bienvenida_paso = 2
    E.empezar_guia.fn(s)
    assert s.bienvenida_paso == -1



def test_el_boton_de_ayuda_la_abre_otra_vez_y_cierra_la_guia(s):
    s.bienvenida_vista, s.guia_paso, s.guia_ids = "1", 0, [3]
    E.ver_bienvenida.fn(s)
    assert s.bienvenida_paso == 0 and s.guia_paso == -1 and s.guia_ids == []

@pytest.fixture(scope="module")
def html() -> str:
    from demeter.pages import parcelas as pagina

    return str(pagina.parcelas()).encode("ascii", "backslashreplace").decode("unicode_escape")


def test_la_pagina_lleva_la_bienvenida(html):
    assert "Bienvenida de Demetreo" in html and "data-bienvenida" in html
    assert "Omitir" in html and "Ver el tutorial" in html
    for gancho in ("bienvenida_siguiente", "bienvenida_anterior", "cerrar_bienvenida", "ver_bienvenida"):
        assert gancho in html, gancho


def test_el_css_resalta_la_zona_y_anima_solo_si_no_hay_reduccion_de_movimiento():
    css = (RAIZ / "assets" / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    assert '[data-bienvenida="buscador"]' in css and '[data-bienvenida="hoy"]' in css
    fuera, _, dentro = css.partition("@media (prefers-reduced-motion: no-preference) {\n  .parc[data-bienvenida")
    assert dentro and "parc-resalte" in dentro and "animation: parc-resalte" not in fuera


def test_ajustes_ofrece_ver_la_bienvenida():
    py = (RAIZ / "demeter" / "pages" / "ajustes.py").read_text(encoding="utf-8")
    assert "Ver la bienvenida" in py and "/parcelas?bienvenida=1" in py
