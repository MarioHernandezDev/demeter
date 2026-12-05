"""Pruebas de la lista de /parcelas: mini gráfica honesta, aviso de sin señal, riego, «Hoy toca» agrupado,
modo Lista y selector de cultivo (C4, #31). Son funciones puras: no hace falta servidor."""

from datetime import datetime, timezone

import pytest

from demeter.state import parcelas_vista as v

AHORA = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)  # 11:00 en Madrid


def _snap(sid, tipo="humedad_suelo", estado="ok", valor=40.0, ts="2026-12-01T09:59:00Z", recent=None, bajo=25, alto=60, unidad="%"):
    return {
        "sensor": {"id": sid, "type": tipo, "unit": unidad, "threshold_low": bajo, "threshold_high": alto, "description": f"Bancal {sid}"},
        "status": estado,
        "last": {"value": valor, "timestamp": ts} if ts else None,
        "recent": recent if recent is not None else [valor + i % 3 for i in range(20)],
    }


def _finca(pid=1, nombre="Finca La Costa", snaps=None, alertas=None, riego=None, cultivo="aguacate", weather=None):
    panel = {"sensors": snaps or [], "alerts": alertas or [], "weather": weather}
    return v.finca({"id": pid, "name": nombre, "crop": cultivo, "location": "Motril"}, None, panel, riego, AHORA)


# ---------------------------------------------------------------------------------------- mini gráfica
def test_la_mini_grafica_con_datos_recientes_ocupa_todo_el_ancho():
    s = v.spark([10, 12, 11, 13], 5, 20)
    assert s["hueco"] == "" and s["puntos"].split()[-1].startswith("160.0,")


def test_la_mini_grafica_sin_senal_se_corta_y_punteada_el_resto():
    s = v.spark([10, 12, 11, 13], 5, 20, hueco=True)
    ultimo_x = float(s["puntos"].split()[-1].split(",")[0])
    assert ultimo_x == pytest.approx(v.SPARK_W * (1 - v.SPARK_HUECO))
    ini, fin = s["hueco"].split()
    assert fin.startswith(f"{v.SPARK_W},") and ini.startswith(f"{round(ultimo_x, 1)},")
    # el trazo sin datos empieza a la altura del último valor: no inventa otra lectura
    assert ini.split(",")[1] == s["puntos"].split()[-1].split(",")[1]


def test_sin_dos_lecturas_no_hay_grafica():
    assert v.spark([10], hueco=True) == {"puntos": "", "umbral_y": -1, "hueco": ""}


def test_la_ficha_dice_desde_cuando_no_hay_datos_en_hora_de_madrid():
    f = _finca(snaps=[_snap("h1", estado="offline", ts="2026-12-01T08:30:17Z")])
    assert f["sin_datos_desde"] == "las 09:30"  # 08:30 UTC = 09:30 en Madrid
    assert f["spark_hueco"] != ""


def test_la_ficha_con_sensor_vivo_no_enseña_hueco_ni_aviso_de_hora():
    f = _finca(snaps=[_snap("h1")])
    assert f["spark_hueco"] == "" and f["sin_datos_desde"] == ""


def test_desde_ayer_y_otros_dias():
    assert v.desde_txt("2026-11-30T20:40:00Z", AHORA) == "ayer 21:40"
    assert v.desde_txt("2026-11-28T20:40:00Z", AHORA) == "el 28/11 21:40"
    assert v.desde_txt(None, AHORA) == ""


def test_un_sensor_que_lleva_mas_de_media_hora_callado_cuenta_como_obsoleto():
    assert v.obsoleto(_snap("h1", ts="2026-12-01T09:00:00Z"), AHORA)
    assert not v.obsoleto(_snap("h1", ts="2026-12-01T09:50:00Z"), AHORA)


# ---------------------------------------------------------------------------------------- aviso sin señal
def _apagada(pid, n=3, total=5, nombre=None):
    snaps = [_snap(f"s{pid}{i}", estado="offline" if i < n else "ok") for i in range(total)]
    return _finca(pid, nombre or f"Finca {pid}", snaps)


def test_el_aviso_junta_los_sensores_de_las_fincas_apagadas():
    fincas = [_apagada(1, 5, 5), _apagada(2, 3, 8), _apagada(3, 2, 4), _apagada(4, 1, 6)]
    a = v.aviso_sin_senal(fincas)
    # 1: 5/5, 2: 3 sensores, 3: la mitad; 4: un sensor suelto no cuenta
    assert a == {"hay": True, "sensores": 10, "fincas": 3,
                 "texto": "10 sensores sin señal en 3 fincas: revisa la pasarela o las baterías"}


def test_un_sensor_suelto_sin_senal_no_dispara_el_aviso():
    assert v.aviso_sin_senal([_apagada(1, 1, 6)])["hay"] is False


def test_el_aviso_en_singular_y_las_fichas_quedan_marcadas():
    fincas = [_apagada(1, 1, 1), _apagada(2, 1, 6)]
    v.etiquetar_aviso(fincas)
    assert [f["en_aviso"] for f in fincas] == [True, False]
    assert v.aviso_sin_senal(fincas)["texto"].startswith("1 sensor sin señal en 1 finca:")
    assert fincas[0]["sin_senal_txt"] == "Sensor sin señal"
    assert fincas[1]["sin_senal_txt"] == "1 de 6 sensores sin señal"


def test_las_fincas_de_baja_no_cuentan_en_el_aviso():
    f = _apagada(1, 5, 5)
    f["activa"] = False
    assert v.aviso_sin_senal([f])["hay"] is False


# ---------------------------------------------------------------------------------------- riego
def _riego_irrigar(**kw):
    base = {
        "action": "irrigate", "summary": "Regar 1.234 L…", "total_liters": 1234.0, "available_l": 9000, "enough_water": True,
        "factors": {}, "zones": [{"zone_name": "Bancal 3", "liters": 1234.0, "start_at": "2026-12-01T09:35:00Z"}],
    }
    return {**base, **kw}


def test_el_riego_que_manda_regar_enseña_litros_zona_y_hora_de_madrid():
    b = v.bloque_riego(_riego_irrigar(), [_snap("h1")], "", AHORA)
    assert b["tipo"] == "regar" and b["texto"] == "Hoy: riega 1.234 L · Bancal 3 · 10:35" and b["estimado"] is True


def test_varias_zonas_y_deposito_justo():
    zonas = [{"zone_name": "A", "liters": 600, "start_at": "2026-12-01T09:35:00Z"}, {"zone_name": "B", "liters": 600, "start_at": "2026-12-01T10:05:00Z"}]
    b = v.bloque_riego(_riego_irrigar(zones=zonas, total_liters=1200.0, enough_water=False, available_l=800), [], "", AHORA)
    assert b["texto"] == "Hoy: riega 1.200 L · 2 zonas · 10:35"
    assert b["nota"] == "Depósitos justos: solo hay 800 L"


def test_un_riego_de_manana_lo_dice():
    zonas = [{"zone_name": "A", "liters": 600, "start_at": "2026-12-02T06:00:00Z"}]
    assert v.bloque_riego(_riego_irrigar(zones=zonas, total_liters=600.0), [], "", AHORA)["texto"].startswith("Mañana: riega 600 L")


def test_no_riegues_cita_la_lluvia_de_la_prevision_o_los_datos_del_consejo():
    skip = {"action": "skip", "summary": "…", "factors": {"rain_probability_pct": 80, "rain_mm_24h": 6.5}, "zones": []}
    assert v.bloque_riego(skip, [], "Lluvia el jueves", AHORA)["texto"] == "No riegues: lluvia el jueves"
    assert v.bloque_riego(skip, [], "", AHORA)["texto"] == "No riegues: lluvia prevista (80 %, 6,5 mm)"


def test_esperar_o_sin_consejo_no_pinta_bloque():
    assert v.bloque_riego({"action": "wait", "summary": "Sin zonas", "zones": []}, [], "", AHORA) is None
    assert v.bloque_riego(None, [], "", AHORA) is None
    assert v.bloque_riego(_riego_irrigar(zones=[], total_liters=0), [], "", AHORA) is None


def test_no_se_riega_a_ciegas_con_la_humedad_del_suelo_sin_senal():
    assert v.bloque_riego(_riego_irrigar(), [_snap("h1", estado="offline")], "", AHORA) is None


def test_la_ficha_con_riego_no_repite_litros_y_hora_en_la_accion():
    f = _finca(snaps=[_snap("h1", estado="LOW", valor=18)], riego=_riego_irrigar())
    assert f["riego_tipo"] == "regar" and "1.234" in f["riego_txt"]
    assert f["accion_titulo"].startswith("Regar") and "1.234" not in f["accion_texto"] and "18" in f["accion_texto"]


def test_la_ficha_sin_orden_de_riego_queda_como_estaba():
    f = _finca(snaps=[_snap("h1", estado="LOW", valor=18)], riego={"action": "wait", "summary": "x", "zones": []})
    assert f["riego_tipo"] == "" and f["accion_texto"].endswith("Revisa el riego.")
    ok = _finca(snaps=[_snap("h1")], riego=_riego_irrigar())
    assert ok["accion_titulo"] == "Todo en margen."  # la frase larga del riego no sustituye a los sensores


# ---------------------------------------------------------------------------------------- «Hoy toca» agrupado
def _alerta(i, sensor, tipo, leida=False):
    return {"id": i, "sensor_id": sensor, "type": tipo, "acknowledged": leida, "resolved_at": None}


def _panel_alertas():
    snaps = [_snap(f"o{i}", tipo="temperatura", estado="offline", unidad="ºC") for i in range(5)]
    snaps += [_snap("h1"), _snap("h2")]
    alertas = [_alerta(10 + i, f"o{i}", "OFFLINE") for i in range(5)]
    alertas += [_alerta(30, "h1", "LOW"), _alerta(31, "h2", "LOW")]
    return {"sensors": snaps, "alerts": alertas}


def test_las_alertas_se_agrupan_por_finca_y_tipo_con_su_recuento():
    ts = v.tareas("Huerta del Río", 2, _panel_alertas(), None)
    por_tono = {t["tono"]: t for t in ts}
    assert len(ts) == 2
    assert por_tono["sin_senal"]["texto"] == "Huerta del Río · 5 sensores sin señal" and por_tono["sin_senal"]["n"] == 5
    assert por_tono["alerta"]["texto"] == "Huerta del Río · humedad del suelo fuera de margen (2)"
    assert por_tono["alerta"]["clave"] == "2:fuera:humedad_suelo" and por_tono["alerta"]["alerta_id"] == 30


def test_una_alerta_sola_conserva_su_texto_concreto():
    panel = {"sensors": [_snap("h1")], "alerts": [_alerta(7, "h1", "LOW")]}
    (t,) = v.tareas("La Costa", 1, panel, None)
    assert t["n"] == 1 and t["texto"] == "Regar Bancal h1 · La Costa"


def test_fuera_de_margen_va_antes_que_sin_senal_y_los_hechos_al_final():
    a = v.tareas("A", 1, _panel_alertas(), None)  # 5 sin señal + 2 fuera de margen
    b = v.tareas("B", 2, {"sensors": [_snap("t", tipo="temperatura")], "alerts": [_alerta(50, "t", "HIGH", leida=True)]}, None)
    orden = v.ordenar_tareas(a + b)
    assert [t["tono"] for t in orden] == ["alerta", "sin_senal", "alerta"] and orden[-1]["hecha"]


def test_marcar_un_grupo_marca_todas_sus_alertas_y_se_puede_deshacer():
    f = {"tareas": v.tareas("A", 1, _panel_alertas(), None)}
    grupo = next(t for t in f["tareas"] if t["tono"] == "sin_senal")
    ids = {a["id"] for a in grupo["alertas"]}
    v.marcar_alertas([f], ids, True)
    assert grupo["hecha"] and grupo["pendientes"] == 0
    assert not next(t for t in f["tareas"] if t["tono"] == "alerta")["hecha"]  # el otro grupo sigue pendiente
    v.marcar_alertas([f], ids, False)
    assert not grupo["hecha"] and grupo["pendientes"] == 5


def test_un_grupo_a_medio_leer_cuenta_lo_que_falta():
    panel = _panel_alertas()
    panel["alerts"][5]["acknowledged"] = True
    grupo = next(t for t in v.tareas("A", 1, panel, None) if t["tono"] == "alerta")
    assert not grupo["hecha"] and grupo["pendientes"] == 1 and "1 aviso sin leer de 2" in grupo["cuando"]


def test_la_pastilla_cuenta_tareas_y_avisos():
    ts = v.tareas("A", 1, _panel_alertas(), None)
    assert v.texto_pastilla(ts) == "2 tareas · 7 avisos"
    v.marcar_alertas([{"tareas": ts}], {30, 31}, True)
    assert v.texto_pastilla(ts) == "1 de 2 por hacer · 5 avisos"
    v.marcar_alertas([{"tareas": ts}], {10, 11, 12, 13, 14}, True)
    assert v.texto_pastilla(ts) == "Todo hecho" and v.texto_pastilla([]) == "Nada pendiente"
    uno = v.tareas("A", 1, {"sensors": [_snap("h1")], "alerts": [_alerta(7, "h1", "LOW")]}, None)
    assert v.texto_pastilla(uno) == "1 tarea · 1 aviso"


def test_el_estado_marca_grupos_y_respeta_el_permiso():
    from demeter.state import parcelas as estado

    assert hasattr(estado.ParcelasState, "marcar_grupo") and hasattr(estado.ParcelasState, "marcar_tarea")
    assert estado.MAX_TAREAS == 5


# ---------------------------------------------------------------------------------------- modo Lista
@pytest.fixture(scope="module")
def html() -> str:
    from demeter.pages import parcelas as pagina

    return str(pagina.parcelas()).encode("ascii", "backslashreplace").decode("unicode_escape")


def test_el_modo_lista_es_un_control_con_su_estado():
    from demeter.pages import parcelas as pagina
    from demeter.state import parcelas as estado

    assert {m for m, _ in pagina.MODOS} == {"fichas", "lista"}
    assert estado.ParcelasState.__fields__["modo_lista"].default is False
    assert hasattr(estado.ParcelasState, "poner_modo")


def test_la_fila_comparte_clave_data_id_y_resaltado_con_la_ficha(html):
    assert "parc-fila" in html and "parc-fila__btn" in html
    assert "parc-card parc-fila" in html.replace("\n", "")  # misma clase: entrada, FLIP y destello siguen funcionando
    assert "listitem" in html and "list" in html
    assert "ver_en_mapa" in html  # pulsar la fila es «Ver en el mapa»
    assert "data-modo" in html


def test_la_lista_y_el_flip_conocen_el_modo(html):
    from pathlib import Path

    raiz = Path(__file__).resolve().parent.parent / "assets" / "parcelas"
    assert "data-modo" in html
    assert "dataset.modo" in (raiz / "parcelas.js").read_text(encoding="utf-8")
    css = (raiz / "parcelas.css").read_text(encoding="utf-8")
    assert ".parc-fila__btn" in css and "height: 50px" in css


# ---------------------------------------------------------------------------------------- selector de cultivo
def _tres():
    return [
        _finca(1, "A", [_snap("a")], cultivo="aguacate"),
        _finca(2, "B", [_snap("b", estado="LOW", valor=10)], cultivo="mango"),
        _finca(3, "C", [_snap("c")], cultivo="aguacate"),
    ]


def test_los_recuentos_por_cultivo_salen_de_las_fincas_sin_filtrar_por_cultivo():
    filas = v.opciones_cultivo(_tres())
    assert [(f["valor"], f["n"]) for f in filas] == [("todos", 3), ("aguacate", 2), ("mango", 1)]
    assert filas[0]["marcada"] and not filas[1]["marcada"]
    # elegir un cultivo no pone a cero a los demás
    filas = v.opciones_cultivo(_tres(), cultivo="mango")
    assert [(f["n"], f["marcada"]) for f in filas] == [(3, False), (2, False), (1, True)]


def test_los_recuentos_respetan_el_filtro_de_estado_y_la_busqueda():
    assert [f["n"] for f in v.opciones_cultivo(_tres(), estado="avisos")] == [1, 0, 1]
    assert [f["n"] for f in v.opciones_cultivo(_tres(), texto="aguacate")] == [2, 2, 0]


def test_el_selector_de_cultivo_es_propio_y_accesible(html):
    from pathlib import Path

    from demeter.state import parcelas as estado

    assert "<select" not in html.lower() and "parc-cultivo__btn" in html and "parc-cultivo__op" in html
    assert 'role:"listbox"' in html.replace(" ", "") and "aria-haspopup" in html and "aria-selected" in html
    assert all(hasattr(estado.ParcelasState, n) for n in ("alternar_cultivo", "cerrar_cultivo", "poner_cultivo"))
    from demeter.pages import parcelas as pagina

    for tecla in ("Escape", "ArrowDown", "ArrowUp", "pointerdown"):
        assert tecla in pagina.CULTIVO_TECLAS
    css = (Path(__file__).resolve().parent.parent / "assets" / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    assert "width: 248px" in css and "scale: .96" in css and "rotate: 180deg" in css
    mov = (Path(__file__).resolve().parent.parent / "assets" / "parcelas" / "movimiento.css").read_text(encoding="utf-8")
    assert ".parc-cultivo__pop" in mov  # sin animación con el teclado (html.parc-tecla)


def test_el_permiso_de_tachar_es_el_de_cada_finca_y_no_el_rol_de_la_cuenta():
    panel = {"sensors": [_snap("h1")], "alerts": [_alerta(7, "h1", "LOW")], "weather": None}
    # «lector» de cuenta que es técnico en esta finca: la API manda puede_editar=True
    con = v.finca({"id": 1, "name": "A", "mi_rol": "tecnico", "puede_editar": True, "grupo_nombre": "G"}, None, panel, None, AHORA)
    sin = v.finca({"id": 2, "name": "B", "mi_rol": "lector", "puede_editar": False}, None, panel, None, AHORA)
    assert con["puede_editar"] and con["mi_rol"] == "tecnico" and con["grupo_nombre"] == "G" and con["tareas"][0]["puede"]
    assert not sin["puede_editar"] and not sin["tareas"][0]["puede"]


def test_el_nombre_del_grupo_llega_a_la_finca_y_si_no_hay_va_vacio():
    assert v.finca({"id": 1, "name": "A", "grupo_nombre": "Demo"}, None, None, None, AHORA)["grupo_nombre"] == "Demo"
    assert v.finca({"id": 2, "name": "B", "grupo_nombre": None}, None, None, None, AHORA)["grupo_nombre"] == ""
