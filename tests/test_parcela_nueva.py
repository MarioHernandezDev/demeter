"""Reglas del asistente «Añadir parcela» que no necesitan servidor."""

from demeter.api import schemas as s
from demeter.api.geo import rectangle
from demeter.state.parcela_nueva import cuerpo, cultivo_final, faltan, formato_area


def test_cultivo_final_usa_el_texto_libre_con_otro():
    assert cultivo_final("mango", "kiwi") == "mango"
    assert cultivo_final("otro", "  kiwi ") == "kiwi"
    assert cultivo_final("otro", "") == ""


def test_faltan_dice_lo_que_falta_en_una_frase():
    assert faltan("A", "B", "C") == ""
    assert faltan("", "B", "C") == "Falta el nombre"
    assert faltan(" ", "", "C") == "Falta el nombre y el municipio o paraje"
    assert faltan("", "", "") == "Falta el nombre, el municipio o paraje y el cultivo"


def test_el_cuerpo_cumple_el_esquema_de_la_api():
    boundary = rectangle(36.75, -3.53, 100, 60).model_dump()
    b = cuerpo("  Huerta ", "Motril", "aguacate", boundary)
    p = s.ParcelCreate(**b)
    assert p.name == "Huerta" and p.boundary is not None


def test_formato_area():
    assert formato_area(9600) == "9.600 m²"
    assert formato_area(18200) == "1,82 ha"
    assert formato_area(20000) == "2 ha"
