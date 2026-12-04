"""Pantalla de cultivos (#174, #175): la lógica pura del estado y que el texto no hable de «óptimo»."""

from pathlib import Path

from demeter.state.api import ApiError
from demeter.state.cultivos import (
    SIN_LIMITE, TODA_LA_FINCA, error_plantar, error_terminar, fecha_txt, filas_margenes, filtrar, nombre_sitio,
)

CULTIVOS = [
    {"id": "1", "name": "Limón", "scientific_name": "Citrus limon"},
    {"id": "2", "name": "Aguacate", "scientific_name": "Persea americana"},
]


def test_busqueda_sin_acentos_ni_mayusculas():
    assert [c["id"] for c in filtrar(CULTIVOS, "LIMON")] == ["1"]
    assert [c["id"] for c in filtrar(CULTIVOS, "persea")] == ["2"]
    assert len(filtrar(CULTIVOS, "  ")) == 2
    assert filtrar(CULTIVOS, "mango") == []


def test_margenes_con_lado_sin_limite():
    filas = filas_margenes([
        {"sensor_type": "temperatura", "min_value": 12.5, "max_value": None},
        {"sensor_type": "humedad_suelo", "min_value": None, "max_value": 60},
    ])
    assert filas[0] == {"sensor": "Temperatura", "desde": "12,5 ºC", "hasta": SIN_LIMITE}
    assert filas[1] == {"sensor": "Humedad del suelo", "desde": SIN_LIMITE, "hasta": "60 %"}
    assert SIN_LIMITE == "sin límite"


def test_nombre_del_sitio():
    assert nombre_sitio({"zone_id": None, "zone_name": None}) == TODA_LA_FINCA
    assert nombre_sitio({"zone_id": 3, "zone_name": "Bancal norte"}) == "Bancal norte"


def test_fecha_en_formato_espanol():
    assert fecha_txt("2026-03-05") == "05/03/2026"
    assert fecha_txt("2026-03-05T10:00:00") == "05/03/2026"


def test_errores_de_plantar_y_terminar():
    assert error_plantar(ApiError(409)) == "Ese cultivo ya está plantado en ese sitio"
    assert error_plantar(ApiError(409, "La parcela está de baja")) == "La parcela está de baja"
    assert "no se encuentra" in error_plantar(ApiError(404)).lower()
    assert "anterior" in error_terminar(ApiError(422))
    assert "terminada" in error_terminar(ApiError(409))
    assert "ya no existe" in error_terminar(ApiError(404))


def test_el_texto_de_la_pantalla_no_dice_optimo():
    raiz = Path(__file__).resolve().parent.parent
    for ruta in ("demeter/pages/cultivos.py", "demeter/state/cultivos.py"):
        assert "óptimo" not in (raiz / ruta).read_text(encoding="utf8").lower()
