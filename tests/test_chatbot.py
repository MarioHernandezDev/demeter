"""Chatbot de Demetreo (árbol de decisiones): que el árbol esté bien hecho y las frases con datos."""

import pytest

from demeter.services.chatbot import ARBOL, DATOS, INICIO, destinos, texto_dato


def alcanzables():
    vistos, pendientes = set(), [INICIO]
    while pendientes:
        n = pendientes.pop()
        if n not in vistos:
            vistos.add(n)
            pendientes += destinos(ARBOL[n])
    return vistos


# ---------------------------------------------------------------- el árbol


def test_todas_las_opciones_llevan_a_un_nodo_que_existe():
    rotos = [(n, d) for n, nodo in ARBOL.items() for d in destinos(nodo) if d not in ARBOL]
    assert rotos == []


def test_no_hay_callejones_sin_salida():
    assert [n for n, nodo in ARBOL.items() if not nodo.opciones] == []


def test_desde_cualquier_nodo_se_vuelve_al_principio():
    for nombre in ARBOL:
        vistos, pendientes = set(), [nombre]
        while pendientes:
            n = pendientes.pop()
            if n not in vistos:
                vistos.add(n)
                pendientes += destinos(ARBOL[n])
        assert INICIO in vistos, nombre


def test_todos_los_nodos_se_pueden_alcanzar():
    assert alcanzables() == set(ARBOL)


def test_datos_y_enlaces_validos():
    for nombre, nodo in ARBOL.items():
        assert nodo.dato is None or nodo.dato in DATOS, nombre
        assert nodo.enlace is None or nodo.enlace[1].startswith("/"), nombre
        assert nodo.texto.strip(), nombre


def test_los_consejos_son_los_de_la_guia():
    nodo = ARBOL["aviso_suelo_seco"]
    assert nodo.pasos and "Riega hoy" in " ".join(nodo.pasos)
    assert "{" not in nodo.texto and all("{" not in p for p in nodo.pasos)  # plantillas rellenas
    assert ARBOL["aviso_sin_senal"].animo == "perdido"


def test_menu_de_inicio_no_es_eterno():
    assert 3 <= len(ARBOL[INICIO].opciones) <= 6  # pocas opciones, fáciles de leer en el móvil


# ---------------------------------------------------------------- frases con datos


def test_sin_datos_lo_dice():
    for dato in DATOS:
        assert "no consigo" in texto_dato(dato, None)


def test_riego_usa_el_resumen_del_consejo():
    assert texto_dato("riego", {"summary": "Regar 2.000 L a las 07:00."}) == "Regar 2.000 L a las 07:00."


def test_agua_suma_y_detalla_los_depositos():
    t = texto_dato("agua", {"available_l": 14150, "tanks": [
        {"name": "Balsa norte", "available_l": 12400, "level_pct": 62},
        {"name": "Depósito sur", "available_l": 1750, "level_pct": 35}]})
    assert t.startswith("14.150 litros") and "Balsa norte: 12.400 L (62 %)" in t
    assert "no tiene depósitos" in texto_dato("agua", {"tanks": []})


def test_alertas_solo_las_activas_y_como_mucho_tres():
    alertas = [{"message": f"Aviso {i}", "resolved_at": None} for i in range(5)] + [
        {"message": "Vieja", "resolved_at": "2026-12-01T10:00:00Z"}]
    t = texto_dato("alertas", alertas)
    assert t.startswith("Tienes 5 avisos") and "Aviso 2" in t and "Aviso 3" not in t and "y 2 más" in t
    assert "Vieja" not in t
    assert "Todo en orden" in texto_dato("alertas", [])


@pytest.mark.parametrize("cruce,esperado", [(None, "Nada fuera de lo normal"),
                                            ({"type": "LOW"}, "bajará de su mínimo")])
def test_prediccion(cruce, esperado):
    sensor = {"id": "h001", "type": "humedad_suelo"}
    assert esperado in texto_dato("prediccion", [(sensor, {"crossing": cruce}), ({"id": "t1"}, None)])


def test_economia():
    assert texto_dato("economia", {"income": 2770, "expense": 535.15, "balance": 2234.85}) == \
        "Ingresos 2.770,00 €, gastos 535,15 €: vas ganando 2.234,85 €."
    assert "vas perdiendo" in texto_dato("economia", {"income": 0, "expense": 10, "balance": -10})


# ---------------------------------------------------------------- burbujas del estado


def test_burbujas_y_opciones_para_la_interfaz():
    from demeter.state.chatbot_state import burbuja_demetreo, burbuja_usuario, opciones

    b = burbuja_demetreo(ARBOL["riego"], "Regar 2.000 L.")
    assert b["quien"] == "demetreo" and b["texto"].endswith("Regar 2.000 L.")
    assert (b["enlace_texto"], b["enlace_ruta"]) == ("Programar el riego en el panel", "/parcelas")  # sin finca, a elegirla
    assert burbuja_usuario("¿Riego hoy?") == {"quien": "tu", "texto": "¿Riego hoy?", "pasos": [], "animo": "",
                                              "enlace_texto": "", "enlace_ruta": ""}
    assert opciones(ARBOL[INICIO])[0] == {"texto": "¿Riego hoy?", "destino": "riego"}


# ---------------------------------------------------------------- finca del chat (propia, sin depender del panel)

FINCAS = [{"id": 4, "name": "La Costa"}, {"id": 7, "name": "El Llano"}]


def test_finca_por_parametro_seleccionada_o_primera():
    from demeter.state.chatbot_state import elegir_pid

    assert elegir_pid(FINCAS, pedida="7", ruta="/dashboard") == 7
    assert elegir_pid(FINCAS, pedida="99", ruta="/dashboard") == 4  # una que no es suya no vale
    assert elegir_pid(FINCAS, ruta="/parcelas", seleccionada=7) == 7
    assert elegir_pid(FINCAS, pedida="4", ruta="/parcelas", seleccionada=7) == 4  # el parámetro manda
    assert elegir_pid(FINCAS, ruta="/parcelas", seleccionada=0) == 4
    assert elegir_pid(FINCAS, ruta="/alertas", seleccionada=7) == 4  # «seleccionada» solo cuenta en /parcelas
    assert elegir_pid([], ruta="/parcelas") == 0


def test_los_enlaces_al_panel_van_a_la_finca_del_chat():
    from demeter.state.chatbot_state import burbuja_demetreo, ruta_enlace

    assert ruta_enlace("/dashboard#datos", 7) == "/dashboard?parcela=7#datos"
    assert ruta_enlace("/dashboard", 7) == "/dashboard?parcela=7"
    assert ruta_enlace("/dashboard#datos", 0) == "/parcelas"  # sin finca, a elegirla
    assert ruta_enlace("/alertas", 7) == "/alertas"
    assert burbuja_demetreo(ARBOL["ayuda_gasto"], pid=7)["enlace_ruta"] == "/dashboard?parcela=7#datos"
    for nodo in ARBOL.values():
        assert "/insights" not in burbuja_demetreo(nodo, pid=3)["enlace_ruta"]


def test_el_estado_no_depende_de_insights():
    import inspect

    from demeter.state import chatbot_state

    assert "InsightsState" not in inspect.getsource(chatbot_state)
