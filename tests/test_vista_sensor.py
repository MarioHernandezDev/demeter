"""Pruebas de los datos de la «vista desde el sensor» del mapa de /parcelas (#31): margen, desde cuándo está fuera,
serie de la gráfica y el sensor tal y como lo recibe mapa.jsx. Son funciones puras: no hace falta servidor."""

import json
from datetime import datetime, timedelta, timezone

from demeter.state import parcelas_vista as v

AHORA = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)


def _lect(minutos_atras, valor):
    return {"value": valor, "timestamp": (AHORA - timedelta(minutes=minutos_atras)).isoformat()}


def _snap(sid="S1", estado="ok", valor=40.0, minutos=3, bajo=25, alto=60, recent=None, unidad="%"):
    return {
        "sensor": {"id": sid, "type": "humedad_suelo", "unit": unidad, "threshold_low": bajo, "threshold_high": alto,
                   "description": "Bancal 3", "latitude": 36.7, "longitude": -3.5},
        "status": estado,
        "last": {"value": valor, "timestamp": (AHORA - timedelta(minutes=minutos)).isoformat()} if minutos is not None else None,
        "recent": recent if recent is not None else [valor] * 3,
    }


# ------------------------------------------------------------------------------------ margen_sensor
def test_margen_con_los_dos_umbrales():
    assert v.margen_sensor(25, 60, "%") == ("25–60 %", "margen")


def test_margen_solo_minimo_o_solo_maximo():
    assert v.margen_sensor(25, None, "%") == ("25 %", "mínimo")
    assert v.margen_sensor(None, 38.5, "ºC") == ("38,5 ºC", "máximo")


def test_margen_sin_umbrales():
    assert v.margen_sensor(None, None, "%") == ("—", "sin margen")


# ------------------------------------------------------------------------------------ fuera_desde
def test_fuera_desde_la_racha_que_sigue_empieza_en_su_primera_lectura():
    lect = [_lect(90, 40), _lect(60, 20), _lect(30, 18), _lect(5, 15)]  # desordenar no importa
    assert v.fuera_desde(list(reversed(lect)), 25, 60) == AHORA - timedelta(minutes=60)


def test_fuera_desde_si_la_racha_se_corto_no_hay_nada():
    assert v.fuera_desde([_lect(60, 20), _lect(30, 18), _lect(5, 40)], 25, 60) is None


def test_fuera_desde_sin_lecturas_o_con_basura():
    assert v.fuera_desde(None, 25, 60) is None
    assert v.fuera_desde([], 25, 60) is None
    assert v.fuera_desde([{"value": None, "timestamp": "x"}, {"value": 1}, {"value": "no", "timestamp": AHORA.isoformat()}], 25, 60) is None


def test_fuera_desde_sin_umbrales_nunca_esta_fuera():
    assert v.fuera_desde([_lect(5, 1000)], None, None) is None


# ------------------------------------------------------------------------------------ serie_sensor
def test_serie_con_lecturas_son_48_cubos_con_huecos():
    s = v.serie_sensor([_lect(5, 40), _lect(10, 50), _lect(600, 30)], [1, 2], AHORA)
    assert len(s) == v.SERIE_PUNTOS == 48
    assert s[-1] == 45.0  # media de las dos lecturas de los últimos 30 min
    assert s.count(None) == 46 and s[28] == 30.0  # hace 600 min: (1440-600)/30 = cubo 28
    json.dumps(s)


def test_serie_ignora_lecturas_sin_fecha_sin_valor_o_viejas():
    lect = [{"value": 5}, {"value": None, "timestamp": AHORA.isoformat()}, _lect(60 * 30, 9), _lect(1, 7)]
    s = v.serie_sensor(lect, [], AHORA)
    assert [x for x in s if x is not None] == [7.0]


def test_serie_sin_lecturas_usa_las_recientes_del_panel():
    assert v.serie_sensor(None, [1, None, 3], AHORA) == [1.0, 3.0]
    assert v.serie_sensor([], [4, 5], AHORA) == [4.0, 5.0]
    assert v.serie_sensor([_lect(60 * 30, 9)], [4, 5], AHORA) == [4.0, 5.0]  # nada dentro de las 24 h
    assert v.serie_sensor(None, None, AHORA) == []


# ------------------------------------------------------------------------------------ sensor_mapa
def test_sensor_en_alerta_cuenta_desde_cuando_esta_fuera():
    lect = [_lect(300, 40), _lect(125, 20), _lect(60, 18), _lect(2, 15)]
    s = v.sensor_mapa(_snap(estado="LOW", valor=15, minutos=2), "alerta", lect, AHORA)
    assert (s["dura"], s["dura_lbl"]) == ("2 h", "fuera de margen")
    assert s["estado"] == "alerta" and s["estado_txt"] == "Por debajo del mínimo"
    assert s["valor_txt"] == "15 %" and s["margen"] == "25–60 %" and s["margen_lbl"] == "margen"
    assert s["serie_24h"] is True and len(s["serie"]) == 48
    json.dumps(s)


def test_sensor_sin_senal_cuenta_desde_su_ultima_lectura():
    s = v.sensor_mapa(_snap(estado="offline", minutos=42), "sin_senal", None, AHORA)
    assert (s["dura"], s["dura_lbl"]) == ("42 min", "sin enviar datos")
    assert s["estado_txt"] == "Sin señal" and s["serie_24h"] is False and s["serie"] == [40.0] * 3


def test_sensor_ok_enseña_la_ultima_lectura():
    s = v.sensor_mapa(_snap(minutos=3), "ok", [_lect(3, 40)], AHORA)
    assert (s["dura"], s["dura_lbl"]) == ("3 min", "última lectura")
    assert s["estado_txt"] == "En margen" and s["lat"] == 36.7 and s["lon"] == -3.5


def test_sensor_sin_lecturas_ni_umbrales_no_falla():
    s = v.sensor_mapa(_snap(estado="", minutos=None, bajo=None, alto=None, recent=[]), "sin_datos", None, AHORA)
    assert s["valor"] is None and s["valor_txt"] == "—" and s["dura"] == "—"
    assert s["margen"] == "—" and s["margen_lbl"] == "sin margen" and s["estado_txt"] == "Esperando datos"
    assert s["serie"] == [] and s["serie_24h"] is False
    json.dumps(s)


def test_alerta_sin_lecturas_de_24h_cae_a_la_ultima_lectura():
    s = v.sensor_mapa(_snap(estado="HIGH", valor=70, minutos=1), "alerta", None, AHORA)
    assert (s["dura"], s["dura_lbl"]) == ("1 min", "última lectura")


# ------------------------------------------------------------------------------------ finca()
CLAVES = {"id", "tipo", "nombre", "zona", "lat", "lon", "valor", "valor_txt", "unidad", "bajo", "alto", "estado",
          "estado_txt", "margen", "margen_lbl", "dura", "dura_lbl", "serie", "serie_24h"}


def test_finca_trae_sensores_con_las_claves_de_la_vista():
    snaps = [_snap("S1", "LOW", 15, 2), _snap("S2", "offline", 30, 50), _snap("S3")]
    panel = {"sensors": snaps, "alerts": [], "weather": None}
    f = v.finca({"id": 1, "name": "Finca", "crop": "aguacate"}, None, panel, None, AHORA, {"S1": [_lect(60, 15), _lect(2, 15)]})
    assert [s["id"] for s in f["sensores"]] == ["S1", "S2", "S3"]
    assert all(set(s) == CLAVES for s in f["sensores"])
    assert [s["estado"] for s in f["sensores"]] == ["alerta", "sin_senal", "ok"]
    assert f["sensores"][0]["dura"] == "1 h" and f["sensores"][0]["serie_24h"] is True
    assert f["sensores"][2]["serie_24h"] is False
    json.dumps(f["sensores"])


def test_finca_sin_panel_no_tiene_sensores():
    assert v.finca({"id": 1, "name": "F"}, None, None, None, AHORA)["sensores"] == []


def test_sensor_mapa_usa_el_umbral_efectivo_y_dice_de_donde_sale():
    snap = {**_snap(bajo=10, alto=30), "effective_low": 20, "effective_high": 40, "threshold_source": "cultivo"}
    s = v.sensor_mapa(snap, "ok", None, AHORA)
    assert (s["margen"], s["margen_lbl"], s["bajo"], s["alto"]) == ("20–40 %", "margen del cultivo", 20, 40)
    # API antigua: sin claves efectivas, el del sensor y sin sufijo
    s = v.sensor_mapa(_snap(bajo=10, alto=30), "ok", None, AHORA)
    assert (s["margen"], s["margen_lbl"]) == ("10–30 %", "margen")
