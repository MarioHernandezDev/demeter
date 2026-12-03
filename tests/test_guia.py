"""Guía de Demetreo con foco («Editar finca» y cada paso del asistente)."""

import re
from pathlib import Path

from demeter.state.guia import GUIAS, TODAS, GuiaState
from demeter.state.parcela_nueva import PASOS

G = GuiaState


def _g():
    return G(_reflex_internal_init=True)


def test_hay_guia_para_cada_paso_del_asistente_y_para_editar_finca():
    assert set(PASOS) | {"finca"} == set(GUIAS)


def test_cada_foco_existe_en_su_pagina():
    paginas = "".join(Path(f"demeter/pages/{p}.py").read_text(encoding="utf-8") for p in ("parcela_nueva", "editar_finca"))
    hay = set(re.findall(r'data_foco="([^"]+)"', paginas)) | {"capa-arboles"}  # "capa-" + clave
    hay |= {"Plantación", "Riego", "Agua", "Construcciones"}  # data_foco=nombre de cada grupo del catálogo
    for clave, pasos in GUIAS.items():
        for p in pasos:
            assert not p["foco"] or p["foco"] in hay, (clave, p["foco"])


def test_sale_sola_una_vez_por_pantalla_y_se_repite_con_el_boton():
    g = _g()
    G.al_ver.fn(g, "datos")
    assert g.guia == "datos" and g.paso == 0 and g.actual["foco"] == GUIAS["datos"][0]["foco"]
    G.anterior.fn(g)
    assert g.paso == 0
    for _ in GUIAS["datos"][1:]:
        G.siguiente.fn(g)
    assert g.actual["ultimo"] == "si"
    G.siguiente.fn(g)  # en el último, «Entendido» la cierra y queda recordada
    assert g.paso == -1 and g.vistas == "datos"
    G.al_ver.fn(g, "datos")
    assert g.paso == -1  # ya vista
    G.al_ver.fn(g, "como")
    assert g.guia == "como" and g.paso == 0  # la del paso siguiente sí sale
    G.terminar.fn(g)
    assert g.vistas == "datos,como"
    G.empezar.fn(g, "datos")
    assert g.guia == "datos" and g.paso == 0


def test_omitir_apaga_todas_pero_el_boton_la_sigue_abriendo():
    g = _g()
    G.al_ver.fn(g, "finca")
    G.omitir.fn(g)
    assert g.paso == -1 and g.vistas == TODAS
    for clave in GUIAS:
        G.al_ver.fn(g, clave)
        assert g.paso == -1
    G.empezar.fn(g, "bancales")
    assert g.guia == "bancales" and g.paso == 0


def test_al_cambiar_de_paso_no_se_queda_abierta_la_del_anterior():
    g = _g()
    G.al_ver.fn(g, "contorno")
    g.vistas = "bancales"
    G.al_ver.fn(g, "bancales")
    assert g.paso == -1
