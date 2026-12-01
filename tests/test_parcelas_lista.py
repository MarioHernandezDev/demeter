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
