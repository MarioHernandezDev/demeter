"""Pruebas de la guía de Demetreo en /parcelas («enséñame los avisos»).

La guía recorre las fincas con avisos, de la más urgente a la menos, y en cada una cuenta qué pasa y qué hacer con
los datos de su tarjeta. Aquí se prueban los textos (lógica pura), los eventos del estado y que la página la pinte.
"""

from pathlib import Path

import pytest

from demeter.state import parcelas as estado
from demeter.state import parcelas_vista as v

RAIZ = Path(__file__).resolve().parent.parent


def _f(i, nombre, est="ok", fuera=0, sin=0, activa=True, cultivo="aguacate", riego_tipo="", riego_txt="", puede_editar=True):
    """Una tarjeta mínima, con los campos que usan la guía y el filtrado."""
    return {
        "id": i, "nombre": nombre, "municipio": "Motril", "cultivo": cultivo, "activa": activa,
        "estado": est, "estado_txt": v.TEXTO_ESTADO[est], "urgencia": v.URGENCIA[est],
        "n_fuera": fuera, "n_sin_senal": sin, "n_sensores": 5,
        "accion_titulo": {"alerta": "Regar Bancal 3", "sin_senal": "Humedad del suelo sin señal"}.get(est, "Todo en margen."),
        "accion_texto": {"alerta": "El suelo está al 18 % (mínimo 25 %).",
                         "sin_senal": "El sensor del Bancal 1 no envía datos desde hace 2 h. Revísalo."}.get(est, "No hace falta hacer nada ahora."),
        "riego_tipo": riego_tipo, "riego_txt": riego_txt, "puede_editar": puede_editar,
    }


FINCAS = [
    _f(1, "Huerta del Río", "sin_senal", sin=1),
    _f(2, "Finca La Costa", "alerta", fuera=3, sin=1, riego_tipo="regar", riego_txt="Riega hoy 1.200 L a las 10:30."),
    _f(3, "Vega de Motril", "ok"),
    _f(4, "Cortijo viejo", "alerta", fuera=1, activa=False),
]


# ---------------------------------------------------------------- lógica pura
def test_la_guia_va_por_urgencia_y_salta_las_que_estan_bien_o_de_baja():
    assert v.fincas_guia(FINCAS) == [2, 1]
    assert v.fincas_guia([_f(3, "Vega", "ok")]) == []


def test_cada_paso_dice_que_pasa_y_que_hacer_con_los_datos_de_la_tarjeta():
    p = v.paso_guia(FINCAS, [2, 1], 0)
    assert p["id"] == 2 and p["nombre"] == "Finca La Costa" and p["animo"] == "alerta"
    assert p["etiqueta"] == "Aviso 1 de 2 · Fuera de margen"
    assert p["titulo"] == "Regar Bancal 3" and "18 %" in p["texto"]
    assert p["riego"] == "Riega hoy 1.200 L a las 10:30."
    assert p["ademas"] == "Además, 2 sensores más fuera de margen y 1 sin señal."
    assert p["primero"] and not p["cierre"] and p["total"] == 2
    assert [x["activo"] for x in p["puntos"]] == [True, False, False]  # dos fincas y el cierre

    s = v.paso_guia(FINCAS, [2, 1], 1)
    assert s["animo"] == "perdido" and s["etiqueta"] == "Aviso 2 de 2 · Sin señal"
    assert s["riego"] == "" and s["ademas"] == "" and not s["primero"]


def test_el_cierre_manda_a_hoy_toca_y_sin_avisos_dice_que_todo_esta_bien():
    c = v.paso_guia(FINCAS, [2, 1], 2)
    assert c["cierre"] and c["id"] == 0 and c["animo"] == "ok"
    assert "las 2 fincas" in c["texto"] and "Hoy toca" in c["texto"]
    assert "la finca con avisos" in v.paso_guia(FINCAS, [2], 1)["texto"]

    nada = v.paso_guia([_f(3, "Vega", "ok")], [], 0)
    assert nada["cierre"] and "en margen" in nada["nombre"] and nada["puntos"] == []


def test_un_paso_fuera_de_rango_o_de_una_finca_que_ya_no_esta_no_rompe():
    assert v.paso_guia(FINCAS, [2, 1], 99)["cierre"]
    assert v.paso_guia(FINCAS, [2, 1], -3)["id"] == 2
    ida = v.paso_guia(FINCAS, [77], 0)
    assert ida["id"] == 0 and not ida["cierre"] and "ya no está" in ida["nombre"]


def test_si_la_finca_vuelve_al_margen_durante_la_guia_demetreo_lo_dice():
    arreglada = [_f(2, "Finca La Costa", "ok")]
    p = v.paso_guia(arreglada, [2], 0)
    assert p["titulo"] == "Todo en margen" and p["animo"] == "ok"


def test_la_burbuja_invita_a_la_guia_solo_si_hay_avisos():
    b = v.burbuja_guia(FINCAS)
    assert b["hay"] and b["nombre"] == "Finca La Costa" and b["boton"] == "Enséñame las 2"
    assert v.burbuja_guia([FINCAS[0]])["boton"] == "Enséñamelo"
    assert not v.burbuja_guia([FINCAS[2], FINCAS[3]])["hay"]


# ---------------------------------------------------------------- eventos del estado
@pytest.fixture
def s():
    st = estado.ParcelasState(_reflex_internal_init=True)
    st.fincas = [dict(f) for f in FINCAS]
    return st


def test_empezar_lleva_el_mapa_a_la_mas_urgente_y_cierra_lo_que_estorba(s):
    s.cajon_hoy, s.hoja = True, "completa"
    estado.ParcelasState.empezar_guia.fn(s)
    assert s.guia_ids == [2, 1] and s.guia_paso == 0
    assert s.seleccionada == 2 and s.resaltada == 2  # vuela hasta ella, la resalta y abre su ficha
    assert not s.cajon_hoy and s.hoja == "asomada"


def test_empezar_quita_los_filtros_que_esconden_alguna_finca_con_avisos(s):
    s.filtro, s.busqueda = "margen", "vega"
    estado.ParcelasState.empezar_guia.fn(s)
    assert s.filtro == "todas" and s.busqueda == "" and s.cultivo == ""


def test_siguiente_anterior_y_terminar(s):
    E = estado.ParcelasState
    E.empezar_guia.fn(s)
    E.guia_siguiente.fn(s)
    assert s.guia_paso == 1 and s.seleccionada == 1
    E.guia_siguiente.fn(s)
    assert s.guia_paso == 2 and s.resaltada == 0 and s.seleccionada == 1  # cierre: la última queda elegida
    E.guia_siguiente.fn(s)
    assert s.guia_paso == 2  # no pasa del cierre
    E.guia_anterior.fn(s)
    assert s.guia_paso == 1 and s.resaltada == 1
    E.terminar_guia.fn(s)
    assert s.guia_paso == -1 and s.guia_ids == [] and s.resaltada == 0
    E.guia_anterior.fn(s)
    E.guia_siguiente.fn(s)
    assert s.guia_paso == -1  # con la guía cerrada, los botones no hacen nada


def test_desde_el_cierre_se_abre_hoy_toca(s):
    E = estado.ParcelasState
    E.empezar_guia.fn(s)
    E.guia_hoy_toca.fn(s)
    assert s.guia_paso == -1 and s.cajon_hoy and s.hoja == "completa"


# ---------------------------------------------------------------- página
@pytest.fixture(scope="module")
def html() -> str:
    from demeter.pages import parcelas as pagina

    return str(pagina.parcelas()).encode("ascii", "backslashreplace").decode("unicode_escape")


def test_la_pagina_pinta_la_burbuja_y_la_guia_con_sus_controles(html):
    for gancho in ("parc-guia", "empezar_guia", "guia_siguiente", "guia_anterior", "terminar_guia", "guia_hoy_toca",
                   "data-mascot-guia", "data-animo", "data-paso"):
        assert gancho in html, gancho
    assert "Guía de Demetreo" in html  # nombre accesible del bocadillo
    assert 'aria-live' in html


def test_mascota_js_dibuja_a_demetreo_en_la_guia_y_espera_para_avisar():
    js = (RAIZ / "assets" / "proto" / "mascota.js").read_text(encoding="utf-8")
    assert "demeterMascota" in js
    assert "guiaAbierta" in js  # el aviso emergente de alerta espera a que termine la guía


# ---------------------------------------------------------------- qué hacer y «Hecho, siguiente»
def _con_aviso(f, tipo, estado, zona="Bancal 3", tareas=None):
    return {**f, "aviso_tipo": tipo, "aviso_estado": estado, "aviso_zona": zona, "tareas": tareas or []}


def test_la_guia_dice_por_que_importa_y_que_hacer_segun_el_sensor_y_el_cultivo():
    seco = v.consejo(_con_aviso(FINCAS[1], "humedad_suelo", "LOW"))
    assert "aguacate" in seco["porque"] and len(seco["pasos"]) == 3
    assert "Bancal 3" in seco["pasos"][0]
    assert seco["pasos"][1] == "Riega hoy 1.200 L a las 10:30."  # con orden de riego, la de la API
    hongos = v.consejo(_con_aviso(FINCAS[2], "humedad_ambiente", "HIGH"))
    assert "hongos" in hongos["porque"] and hongos["pasos"][0].startswith("Ventila")
    callado = v.consejo(_con_aviso(FINCAS[0], "temperatura", "offline", "Invernadero"))
    assert "el sensor de temperatura (Invernadero)" in callado["porque"] and "batería" in callado["pasos"][0]
    assert v.consejo({**FINCAS[2], "aviso_tipo": "", "aviso_estado": ""}) == {"porque": "", "pasos": []}


def test_todos_los_consejos_se_pueden_rellenar():
    for (tipo, estado) in v.CONSEJOS:
        c = v.consejo(_con_aviso(FINCAS[1], tipo, estado))
        assert c["porque"] and c["pasos"] and "{" not in c["porque"] + "".join(c["pasos"])


def _tarea(*ids, hecha=False):
    return {"clave": "x", "alertas": [{"id": i, "hecha": hecha} for i in ids]}


def test_hecho_solo_si_hay_tareas_pendientes_y_permiso_y_el_cierre_cuenta_lo_resuelto():
    fincas = [_con_aviso(FINCAS[1], "humedad_suelo", "LOW", tareas=[_tarea(10, 11)]),
              _con_aviso(FINCAS[0], "humedad_suelo", "offline", tareas=[_tarea(12, hecha=True)])]
    assert v.pendientes(fincas[0]) == [10, 11] and v.pendientes(fincas[1]) == []
    assert v.paso_guia(fincas, [2, 1], 0, [])["puede_hecho"]
    solo_lectura = [{**fincas[0], "puede_editar": False}, fincas[1]]
    assert not v.paso_guia(solo_lectura, [2, 1], 0, [])["puede_hecho"]  # sin permiso en ESA finca no tacha
    assert not v.paso_guia(fincas, [2, 1], 1, [])["puede_hecho"]  # nada que tachar
    p = v.paso_guia(fincas, [2, 1], 0, [2])
    assert p["hecha"] and not p["puede_hecho"]
    cierre = v.paso_guia(fincas, [2, 1], 2, [2])
    assert "Has resuelto 1 de 2" in cierre["texto"] and [x["hecha"] for x in cierre["puntos"]] == [True, False, False]
    todo = v.paso_guia(fincas, [2, 1], 2, [2, 1])
    assert todo["nombre"] == "¡Todo hecho!" and "los 2 avisos" in todo["texto"]


def test_hecho_siguiente_tacha_las_tareas_de_la_finca_y_pasa(s, monkeypatch):
    E = estado.ParcelasState
    s.fincas = [_con_aviso(f, "humedad_suelo", "LOW", tareas=[_tarea(20 + f["id"])]) if f["id"] in (1, 2) else f
                for f in s.fincas]
    pedidas = []

    async def marcar(self, ids, hecha):
        pedidas.append(list(ids))
        return set(ids)

    monkeypatch.setattr(E, "_marcar", marcar)
    monkeypatch.setattr(E, "_tras_marcar", lambda self, p, h, hecha: None)
    E.empezar_guia.fn(s)

    async def correr():
        async for _ in E.guia_hecho.fn(s):
            pass

    import asyncio

    asyncio.run(correr())
    assert pedidas == [[22]] and s.guia_hechas == [2] and s.guia_paso == 1


# ---------------------------------------------------------------- voz y «¿Qué hago?» del aviso de alerta
def test_el_altavoz_se_enciende_y_se_apaga(s):
    E = estado.ParcelasState
    s.guia_voz = "0"
    E.alternar_voz.fn(s)
    assert s.guia_voz == "1"
    E.alternar_voz.fn(s)
    assert s.guia_voz == "0"


def test_desde_el_aviso_de_alerta_la_guia_empieza_por_esa_finca(s):
    s._empezar_guia(1)  # Huerta del Río (sin señal) va segunda por urgencia, pero la pidió el aviso
    assert s.guia_ids == [1, 2] and s.seleccionada == 1
    s._cerrar_guia()
    s._empezar_guia(99)  # una finca que ya no tiene avisos: la guía normal
    assert s.guia_ids == [2, 1]


def test_la_pagina_tiene_el_altavoz_y_parcelas_js_lee_con_la_voz_del_navegador(html):
    assert "parc-guia__voz" in html and "alternar_voz" in html and "data-voz" in html
    js = (RAIZ / "assets" / "parcelas" / "parcelas.js").read_text(encoding="utf-8")
    assert "SpeechSynthesisUtterance" in js and 'lang = "es-ES"' in js and "sin-voz" in js


def test_el_aviso_de_alerta_ofrece_que_hago_y_abre_la_guia_en_esa_finca():
    js = (RAIZ / "assets" / "proto" / "mascota.js").read_text(encoding="utf-8")
    assert "¿Qué hago?" in js and "/parcelas?guia=" in js and "PopStateEvent" in js
    py = (RAIZ / "demeter" / "state" / "parcelas.py").read_text(encoding="utf-8")
    assert 'query_parameters.get("guia"' in py
