"""Fichas ampliadas del catálogo (calendario, enfermedades, compañeros, agua) y los filtros de la pantalla."""

import pytest

from demeter.db.cultivos_datos import CULTIVOS
from demeter.services import fichas_cultivo as fc
from demeter.state.cultivos import (
    categorias_con_cuenta, calendario, datos_de_lista, ficha_ampliada, filtrar_catalogo,
)


def test_todos_los_cultivos_tienen_ficha_y_viceversa():
    assert {fc.clave(c.nombre) for c in CULTIVOS} == set(fc.FICHAS)


@pytest.mark.parametrize("f", fc.FICHAS.values(), ids=lambda f: f.nombre)
def test_cada_ficha_es_coherente(f):
    assert f.categoria in fc.CATEGORIAS
    assert f.cosecha, "todo cultivo se cosecha alguna vez"
    assert all(1 <= m <= 12 for m in f.siembra + f.cosecha)
    assert f.enfermedades and set(f.enfermedades) <= set(fc.ENFERMEDADES)
    nombres = set(fc.FICHAS)
    assert all(fc.clave(c) in nombres for c in f.companeros + f.evitar)
    assert not set(map(fc.clave, f.companeros)) & set(map(fc.clave, f.evitar))  # nadie es compañero y enemigo a la vez


def test_los_meses_dan_la_vuelta_al_ano():
    assert fc.meses("11-2") == (11, 12, 1, 2)
    assert fc.meses("3-4,9-10") == (3, 4, 9, 10)
    assert fc.meses("6") == (6,)
    assert fc.meses("") == fc.meses("—") == ()


def test_agua_orientativa_sale_del_kc():
    agua = fc.agua_orientativa(1.0)
    assert agua == {"l_m2": 4.0, "m3_ha": 40.0, "euros_ha": 24.0}
    assert fc.agua_orientativa(None) is None


def test_la_tarjeta_dice_si_toca_sembrar_o_cosechar():
    tomate = {"id": 1, "name": "Tomate", "scientific_name": "Solanum lycopersicum"}
    assert datos_de_lista(tomate, 3)["siembra_ahora"] == "1" and datos_de_lista(tomate, 3)["cosecha_ahora"] == ""
    assert datos_de_lista(tomate, 7)["cosecha_ahora"] == "1"
    raro = datos_de_lista({"id": 2, "name": "Fruta del dragón", "scientific_name": None}, 3)
    assert raro["icono"] == "🌱" and raro["cat"] == "" and raro["scientific_name"] == ""  # sin ficha, no falla


def test_filtros_por_texto_categoria_y_epoca():
    lista = [datos_de_lista({"id": i, "name": c.nombre, "scientific_name": c.cientifico}, 3) for i, c in enumerate(CULTIVOS)]
    assert len(filtrar_catalogo(lista)) == len(CULTIVOS)
    citricos = filtrar_catalogo(lista, categoria="citrico")
    assert citricos and all(c["cat"] == "citrico" for c in citricos)
    marzo = filtrar_catalogo(lista, epoca="siembra")
    assert marzo and all(c["siembra_ahora"] == "1" for c in marzo)
    assert [c["name"] for c in filtrar_catalogo(lista, q="MAIZ")] == ["Maíz"]
    assert filtrar_catalogo(lista, q="maiz", categoria="citrico") == []


def test_las_categorias_traen_su_cuenta_y_solo_las_que_tienen_cultivos():
    lista = [datos_de_lista({"id": 1, "name": "Limonero", "scientific_name": ""}, 1),
             datos_de_lista({"id": 2, "name": "Naranjo", "scientific_name": ""}, 1)]
    assert categorias_con_cuenta(lista) == [{"key": "citrico", "icono": "🍋", "nombre": "Cítricos", "n": "2"}]


def test_calendario_de_12_meses_con_el_mes_actual_marcado():
    cal = calendario(fc.ficha("Fresa"), 3)
    assert len(cal) == 12 and cal[2]["actual"] == "1" and sum(m["actual"] == "1" for m in cal) == 1
    assert cal[8]["estado"] == "siembra" and cal[1]["estado"] == "cosecha"
    assert all(m["estado"] == "" for m in calendario(None, 1))


def test_ficha_ampliada_de_un_cultivo_con_y_sin_ficha():
    f = ficha_ampliada("Aguacate", 0.75, 5)
    assert f["icono"] == "🥑" and f["enfermedades"] and f["companeros"] and f["agua"]["l_m2"] == "3,0"
    vacia = ficha_ampliada("Fruta del dragón", None, 5)
    assert vacia["enfermedades"] == [] and vacia["agua"] == {} and vacia["cat_nombre"] == ""
