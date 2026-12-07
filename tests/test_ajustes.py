"""Pruebas de /ajustes («Márgenes de los sensores», C5, #32): validación, permiso, errores, % fuera del margen,
el estado (guardar y sus fallos) y que la página tiene lo esencial. Sin red: la API se sustituye por una falsa."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path

import pytest

from demeter.pages import ajustes as pagina
from demeter.state import ajustes_vista as v
from demeter.state import api as cliente_api
from demeter.state.ajustes import AjustesState as S

RAIZ = Path(__file__).resolve().parent.parent
AHORA = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------------------- permiso
def test_el_permiso_es_el_de_la_finca_elegida_y_no_el_rol_de_la_cuenta():
    s = S(_reflex_internal_init=True)
    object.__setattr__(s, "_editables", ["1"])  # cuenta «lector», pero técnico en la finca 1
    for pid, puede in ((1, True), (2, False)):
        s.parcela_id = pid
        s._poner_permiso()
        assert s.puede_editar is puede


# ---------------------------------------------------------------------------------------- campos
def test_la_coma_decimal_y_el_punto_valen():
    assert v.leer_numero("12,5") == (12.5, "")
    assert v.leer_numero(" 12.5 ") == (12.5, "")
    assert v.leer_numero("-3") == (-3.0, "")
    assert v.leer_numero(",5") == (0.5, "")


def test_vacio_es_sin_limite():
    assert v.leer_numero("") == (None, "") and v.leer_numero("   ") == (None, "")


@pytest.mark.parametrize("texto", ["abc", "1,2,3", "1e3", "12 5", "--4", "inf", "nan"])
def test_lo_que_no_es_un_numero_da_error(texto):
    valor, error = v.leer_numero(texto)
    assert valor is None and error == v.MSG_NUMERO


def test_un_numero_enorme_da_error():
    assert v.leer_numero("99999999")[1] == v.MSG_GRANDE


def test_el_numero_se_escribe_con_coma_y_sin_ceros_de_mas():
    assert [v.numero_txt(x) for x in (25.0, 12.5, 0.0, -0.0, 7.25, None)] == ["25", "12,5", "0", "0", "7,25", ""]


def test_minimo_mayor_o_igual_que_maximo_no_vale():
    assert v.validar("30", "20").err_orden == v.MSG_ORDEN
    assert v.validar("20", "20").err_orden == v.MSG_ORDEN
    assert v.validar("20", "30").valido
    assert v.validar("", "30").valido and v.validar("20", "").valido and v.validar("", "").valido
    assert not v.validar("x", "30").valido and v.validar("x", "30").err_min


# ---------------------------------------------------------------------------------------- qué se manda
def test_solo_se_manda_el_lado_que_cambia():
    m = v.validar("10", "35")
    assert v.cambios(m, 8.0, 35.0) == {"threshold_low": 10.0}
    assert v.cambios(v.validar("8", "40"), 8.0, 35.0) == {"threshold_high": 40.0}
    assert v.cambios(v.validar("8", "35"), 8.0, 35.0) == {}


def test_vaciar_un_campo_manda_null():
    assert v.cambios(v.validar("", "35"), 8.0, 35.0) == {"threshold_low": None}
    assert v.cambios(v.validar("8", ""), 8.0, None) == {}


# ---------------------------------------------------------------------------------------- errores de la API
def test_errores_traducidos():
    assert v.mensaje_error(403) == "No tienes permiso para cambiar márgenes."
    assert v.mensaje_error(422, "El umbral mínimo debe ser menor que el máximo") == "El mínimo tiene que ser menor que el máximo."
    assert "conectar" in v.mensaje_error(0)
    assert "ya no existe" in v.mensaje_error(404)
    assert "servidor" in v.mensaje_error(500)


def test_un_422_con_otro_detalle_lo_enseña_con_margen_en_vez_de_umbral():
    assert v.mensaje_error(422, "El umbral no puede ser raro") == "El margen no puede ser raro."
    assert v.mensaje_error(422, "[{'loc': ['body']}]") == "El servidor no ha aceptado esos valores."
    assert v.mensaje_error(422, "") == "El servidor no ha aceptado esos valores."


# ---------------------------------------------------------------------------------------- % fuera
def _pts(*tramos):
    return [list(t) for t in tramos]


def test_todo_dentro_o_todo_fuera_es_exacto():
    dentro = _pts((10, 15, 20, 60), (12, 14, 18, 60))
    assert v.pct_fuera(dentro, 5, 30) == 0
    assert v.pct_fuera(dentro, 30, 40) == 100
    assert v.pct_fuera(dentro, None, 9) == 100


def test_sin_limites_o_sin_lecturas():
    assert v.pct_fuera(_pts((1, 2, 3, 10)), None, None) == 0
    assert v.pct_fuera([], 1, 2) is None
    assert v.pct_fuera(_pts((1, 2, 3, 0)), 1, 2) is None


def test_un_tramo_que_cruza_el_limite_se_estima_y_pesa_por_sus_lecturas():
    # un tramo de 100 lecturas entre 0 y 10 con media 5: el límite en 5 deja fuera la mitad
    assert v.pct_fuera(_pts((0, 5, 10, 100)), 5, None) == pytest.approx(50)
    # dos tramos: uno entero fuera (30 lecturas) y otro entero dentro (70)
    assert v.pct_fuera(_pts((0, 1, 2, 30), (10, 11, 12, 70)), 5, None) == pytest.approx(30)


def test_lecturas_constantes_en_el_limite_cuentan_dentro():
    assert v.pct_fuera(_pts((5, 5, 5, 10)), 5, 5.0) == 0


def test_la_frase_dice_el_porcentaje_con_el_formato_pedido():
    assert v.frase_fuera(12.4, False) == ("Con este margen, el 12 % de las lecturas de la semana habría quedado fuera.", "aviso")
    assert v.frase_fuera(0.4, False)[0] == "Con este margen, menos del 1 % de las lecturas de la semana habría quedado fuera."
    assert "ninguna" in v.frase_fuera(0, False)[0]
    assert "no avisará nunca" in v.frase_fuera(0, True)[0]
    assert "Aún no hay lecturas" in v.frase_fuera(None, False)[0]


# ---------------------------------------------------------------------------------------- la fila de la pantalla
def _snap(sid="t001", bajo=8.0, alto=35.0, estado="ok", valor=21.5, activo=True):
    return {
        "sensor": {"id": sid, "type": "temperatura", "unit": "ºC", "description": "Estación norte",
                   "threshold_low": bajo, "threshold_high": alto, "is_active": activo},
        "status": estado,
        "last": {"value": valor, "timestamp": "2026-12-01T09:55:00Z"} if valor is not None else None,
    }


HISTORIA = {"summary": {"min": 10.0, "avg": 17.0, "max": 24.0, "count": 100},
            "points": [{"min": 10.0, "avg": 12.0, "max": 14.0, "count": 50}, {"min": 16.0, "avg": 20.0, "max": 24.0, "count": 50}]}


def test_el_estado_y_el_nombre_legibles_con_el_codigo_aparte():
    b = v.sensor_base(_snap(estado="HIGH", valor=40.0), AHORA)
    assert b["nombre"] == "Estación norte" and b["tipo"] == "Temperatura" and b["id"] == "t001"
    assert b["estado"] == "fuera" and b["estado_txt"] == "Fuera de margen" and "máximo" in b["estado_detalle"]
    assert b["valor"] == "40 ºC" and b["hace"] == "hace 5 min"
    assert v.sensor_base(_snap(estado="offline"), AHORA)["estado_txt"] == "Sin señal"
    assert v.sensor_base(_snap(estado="ok"), AHORA)["estado_txt"] == "En margen"
    assert v.sensor_base(_snap(valor=None, estado="sin_datos"), AHORA)["valor"] == "—"


def test_editar_mueve_la_barra_y_recalcula_el_porcentaje_sin_pedir_nada():
    base, semana = v.sensor_base(_snap(), AHORA), v.semana_de(HISTORIA)
    guardado = v.fila(base, semana, None, None)
    assert not guardado["cambiado"] and guardado["frase"].startswith("Con este margen, ninguna")
    editado = v.fila(base, semana, {"min": "15", "max": "35"}, None)
    assert editado["cambiado"] and editado["puede_guardar"]
    assert editado["b0"] > guardado["b0"]  # la banda se estrecha por la izquierda
    assert "habría quedado fuera" in editado["frase"] and editado["antes"] == "Con el margen guardado: ninguna."


def test_con_el_orden_al_reves_se_enseña_el_margen_guardado_y_no_se_puede_guardar():
    f = v.fila(v.sensor_base(_snap(), AHORA), v.semana_de(HISTORIA), {"min": "30", "max": "20"}, None)
    assert f["err_orden"] and not f["puede_guardar"] and f["error"] == v.MSG_ORDEN
    assert f["frase"].startswith("Con este margen, ninguna")  # el del guardado, no un 100 % absurdo


def test_un_campo_con_error_lo_dice_con_su_nombre():
    f = v.fila(v.sensor_base(_snap(), AHORA), v.semana_de(HISTORIA), {"min": "x", "max": "35"}, None)
    assert f["error"].startswith("Mínimo: escribe un número") and not f["puede_guardar"]


def test_escribir_lo_mismo_con_otro_formato_no_cuenta_como_cambio():
    f = v.fila(v.sensor_base(_snap(), AHORA), None, {"min": "8,0", "max": "35"}, None)
    assert not f["cambiado"] and not f["puede_guardar"]


def test_sin_semana_no_hay_barra_de_semana_ni_porcentaje():
    f = v.fila(v.sensor_base(_snap(), AHORA), v.semana_de(None), None, None)
    assert not f["hay_semana"] and "Aún no hay lecturas" in f["frase"] and f["resumen"] == "Sin lecturas esta semana."


# ---------------------------------------------------------------------------------------- el estado
class Falso:
    def __init__(self, role="tecnico"):
        self.token, self.username, self.role = "tok", "ana", role

    is_authenticated = True


@pytest.fixture
def estado(monkeypatch):
    s = S(_reflex_internal_init=True)
    poner = lambda n, x: object.__setattr__(s, n, x)  # noqa: E731  (el estado no admite atributos sueltos)
    poner("llamadas", [])
    poner("falso", Falso())
    poner("respuesta", {"threshold_low": 10.0, "threshold_high": 35.0})

    async def get_state(_clase):
        return s.falso

    async def send(method, path, token, json=None, **kw):
        s.llamadas.append((method, path, token, json))
        if isinstance(s.respuesta, Exception):
            raise s.respuesta
        return s.respuesta

    poner("get_state", get_state)
    monkeypatch.setattr(cliente_api, "send", send)
    s.puede_editar = True
    s.sensores = [v.sensor_base(_snap(), AHORA)]
    s.semana = {"t001": v.semana_de(HISTORIA)}
    return s


def correr(handler, estado, *args):
    async def go():
        salidas = []
        r = handler.fn(estado, *args)
        if hasattr(r, "__aiter__"):
            async for x in r:
                salidas.append(x)
        elif hasattr(r, "__await__"):
            salidas.append(await r)
        else:
            salidas.append(r)
        return [x for x in salidas if x is not None]

    return asyncio.run(go())


def test_guardar_manda_solo_lo_cambiado_y_deja_lo_guardado(estado):
    correr(S.poner_campo, estado, "t001", "min", "10")
    assert estado.filas[0]["puede_guardar"]
    correr(S.guardar, estado, "t001")
    assert estado.llamadas == [("PATCH", "/api/sensors/t001", "tok", {"threshold_low": 10.0})]
    assert estado.sensores[0]["bajo"] == 10.0 and "t001" not in estado.borradores
    assert estado.estados["t001"] == {"fase": "guardado", "texto": "Guardado"}


def test_cambiar_el_nombre_manda_description_y_cambia_el_titular(estado):
    # #227: el nombre va en el mismo «Guardar», recortado, sin tocar el margen.
    correr(S.poner_campo, estado, "t001", "nombre", "  Bancal 1 norte ")
    assert estado.filas[0]["puede_guardar"]
    object.__setattr__(estado, "respuesta", {"threshold_low": 8.0, "threshold_high": 35.0, "description": "Bancal 1 norte"})
    correr(S.guardar, estado, "t001")
    assert estado.llamadas[0][3] == {"description": "Bancal 1 norte"}
    assert estado.sensores[0]["nombre"] == "Bancal 1 norte" and estado.sensores[0]["tipo"] != ""


def test_vaciar_el_maximo_manda_null(estado):
    correr(S.poner_campo, estado, "t001", "max", "")
    object.__setattr__(estado, "respuesta", {"threshold_low": 8.0, "threshold_high": None})
    correr(S.guardar, estado, "t001")
    assert estado.llamadas[0][3] == {"threshold_high": None} and estado.sensores[0]["alto"] is None


def test_con_datos_no_validos_no_se_llama_a_la_api(estado):
    correr(S.poner_campo, estado, "t001", "min", "50")  # 50 ≥ 35
    correr(S.guardar, estado, "t001")
    assert estado.llamadas == []


def test_sin_cambios_no_se_llama_a_la_api(estado):
    correr(S.guardar, estado, "t001")
    assert estado.llamadas == []


def test_el_lector_no_puede_editar_ni_guardando_a_mano(estado):
    estado.puede_editar = False
    correr(S.poner_campo, estado, "t001", "min", "10")
    assert estado.borradores == {}  # los campos no cambian el borrador
    estado.puede_editar = True
    correr(S.poner_campo, estado, "t001", "min", "10")
    estado.puede_editar = False  # el permiso se pierde (otra finca) con el borrador ya escrito
    correr(S.guardar, estado, "t001")
    assert estado.llamadas == [] and estado.estados["t001"]["texto"] == "No tienes permiso para cambiar márgenes."


@pytest.mark.parametrize("error,texto", [
    (cliente_api.ApiError(403, "no"), "No tienes permiso"),
    (cliente_api.ApiError(422, "El umbral mínimo debe ser menor que el máximo"), "El mínimo tiene que ser menor"),
    (cliente_api.ApiError(0, "sin red"), "No se puede conectar"),
])
def test_los_errores_de_la_api_se_ven_en_la_tarjeta_y_no_se_pierde_lo_escrito(estado, error, texto):
    correr(S.poner_campo, estado, "t001", "min", "10")
    object.__setattr__(estado, "respuesta", error)
    correr(S.guardar, estado, "t001")
    assert estado.estados["t001"]["fase"] == "error" and texto in estado.estados["t001"]["texto"]
    assert estado.borradores["t001"]["min"] == "10" and estado.sensores[0]["bajo"] == 8.0


def test_una_sesion_caducada_cierra_la_sesion(estado):
    correr(S.poner_campo, estado, "t001", "min", "10")
    object.__setattr__(estado, "respuesta", cliente_api.ApiError(401, "caducó"))
    salidas = correr(S.guardar, estado, "t001")
    assert "sesion_caducada" in repr(salidas)


def test_restablecer_vuelve_a_lo_guardado(estado):
    correr(S.poner_campo, estado, "t001", "min", "12")
    correr(S.restablecer, estado, "t001")
    assert estado.borradores == {} and not estado.filas[0]["cambiado"]


# ---------------------------------------------------------------------------------------- la página
@pytest.fixture(scope="module")
def html() -> str:
    return str(pagina.ajustes()).encode("ascii", "backslashreplace").decode("unicode_escape")


def test_la_pagina_tiene_los_textos_y_roles_clave(html):
    for texto in ("Márgenes de ", "los sensores", "Mínimo", "Máximo", "Guardar", "Restablecer", "Guardando…",
                  "solo un técnico o un admin de ella puede cambiar los márgenes", "No hay sensores en esta parcela",
                  "Reintentar", "Mi cuenta", "desde la siguiente lectura"):
        assert texto in html, texto
    assert "status" in html  # la región viva de «Guardado»
    for clase in ("aj-barra", "aj-carril", "aj-asa", "aj-frase", "aj-sk", "aj-fincas"):
        assert clase in html, clase
    assert "slider" in html and "alert" in html


def test_la_interfaz_dice_margen_y_no_umbral(html):
    visible = html.replace("threshold", "")
    assert "umbral" not in visible.lower()


def test_ya_no_es_la_maqueta_y_usa_la_sesion_y_el_estado(html):
    assert not (RAIZ / "demeter" / "pages" / "plantillas" / "ajustes.html").exists()
    assert "data-thr" not in html and "app.js" not in html
    assert "ajustes_state" in html.lower() and "puede_editar" in html


def test_los_archivos_de_la_pantalla_existen_y_siguen_el_tema():
    css = (RAIZ / "assets" / "ajustes" / "ajustes.css").read_text(encoding="utf-8")
    assert "html.dark .aj" in css and "prefers-reduced-motion" in css and "transition: all" not in css
    assert "Schibsted" not in css and "font-family: 'Inter'" not in css
    js = (RAIZ / "assets" / "ajustes" / "ajustes.js").read_text(encoding="utf-8")
    assert "pointerdown" in js and "ArrowRight" in js
