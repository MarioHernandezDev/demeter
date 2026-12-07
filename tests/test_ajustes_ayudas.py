"""Ayudas de Ajustes (issue #172): margen recomendado, pista de «Guardar», filtro, búsqueda y orden por urgencia."""

import pytest

from demeter.state import ajustes_vista as v


def fila(id, estado="ok", nombre="Bancal 3", tipo="Humedad del suelo"):
    return {"id": id, "estado": estado, "nombre": nombre, "tipo": tipo, "estado_txt": estado}


@pytest.mark.parametrize("bajo,alto,texto", [(8, 35, "8 – 35 ºC"), (20, None, "desde 20 ºC"), (None, 100, "hasta 100 ºC"),
                                             (None, None, "sin límites")])
def test_rango_txt(bajo, alto, texto):
    assert v.rango_txt(bajo, alto, "ºC") == texto


def test_recomendacion_dice_si_ya_esta_puesto():
    r = v.recomendacion("temperatura", v.validar("8", "35"), "ºC")
    assert r == {"rec_txt": "8 – 35 ºC", "rec_min": "8", "rec_max": "35", "es_recomendado": True}
    assert not v.recomendacion("temperatura", v.validar("10", "35"), "ºC")["es_recomendado"]
    assert v.recomendacion("luminosidad", v.validar("", "100"), "klx")["rec_txt"] == "hasta 100 klx"
    assert v.recomendacion("desconocido", v.validar("1", "2"), "")["rec_txt"] == ""


def test_cada_tipo_de_sensor_tiene_recomendado_y_cuadra_con_el_seed():
    from demeter.db.seed import SENSORS, THRESHOLDS  # el seed pone el margen de cada tipo con THRESHOLDS
    for _codigo, _finca, tipo, _desc in SENSORS:
        assert tipo in v.RECOMENDADO, tipo
    for tipo, (bajo, alto) in THRESHOLDS.items():
        assert v.RECOMENDADO[tipo] == (bajo, alto), tipo


@pytest.mark.parametrize("cambiado,valido,fase,texto", [
    (False, True, "", "Cambia el nombre, el mínimo o el máximo y pulsa Guardar."),
    (True, False, "", "Corrige el valor marcado para poder guardar."),
    (True, True, "", "Tienes cambios sin guardar."),
    (True, True, "guardando", ""),
])
def test_pista_explica_por_que_no_se_puede_guardar(cambiado, valido, fase, texto):
    assert v.pista(cambiado, valido, fase) == texto


def test_filtrar_pone_lo_urgente_arriba_y_busca():
    filas = [fila("t001"), fila("h001", "fuera"), fila("l001", "sin_senal", nombre="Cubierta"), fila("a001", "sin_datos")]
    assert [f["id"] for f in v.filtrar(filas)] == ["h001", "l001", "a001", "t001"]
    assert [f["id"] for f in v.filtrar(filas, "atencion")] == ["h001", "l001"]
    assert [f["id"] for f in v.filtrar(filas, "ok")] == ["t001"]
    assert [f["id"] for f in v.filtrar(filas, q="cubierta")] == ["l001"]
    assert [f["id"] for f in v.filtrar(filas, q="T001")] == ["t001"]


def test_fila_trae_las_ayudas():
    base = {"id": "t001", "tipo_id": "temperatura", "nombre": "Estación", "tipo": "Temperatura", "unidad": "ºC",
            "bajo": 8.0, "alto": 35.0, "estado": "ok", "estado_txt": "En margen", "estado_detalle": "", "valor": "20 ºC",
            "valor_num": 20.0, "hace": "hace 1 min"}
    f = v.fila(base, None, None, None)
    assert f["es_recomendado"] and f["pista"].startswith("Cambia")
    f = v.fila(base, None, {"min": "10", "max": "35"}, None)
    assert not f["es_recomendado"] and f["pista"] == "Tienes cambios sin guardar." and f["rec_txt"] == "8 – 35 ºC"


def test_frase_pendientes():
    assert v.frase_pendientes(0) == ""
    assert v.frase_pendientes(1) == "Tienes cambios sin guardar en 1 sensor."
    assert v.frase_pendientes(3) == "Tienes cambios sin guardar en 3 sensores."
