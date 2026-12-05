"""Pruebas de los cálculos del panel de una parcela (``demeter/state/parcela_vista.py``)
y de los tipos nuevos del contrato (histórico agregado y predicción)."""

from datetime import datetime, timezone

from demeter.state import parcela_vista as v
from demeter.state.types import (
    Parcel,
    SensorHistory,
    SensorPrediction,
    SensorSnapshot,
    SensorType,
)

SENSOR = {
    "id": "h001", "parcel_id": 1, "type": "humedad_suelo", "unit": "%",
    "description": "Bancal 3", "threshold_low": 25.0, "threshold_high": 60.0,
}
AHORA = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)  # 10:00 en Madrid


def snap(status="ok", value=40.0, **sensor):
    return SensorSnapshot.from_api({
        "sensor": {**SENSOR, **sensor}, "status": status, "recent": [30, 35, 40],
        "last": {"sensor_id": sensor.get("id", "h001"), "timestamp": "2026-11-30T09:00:00Z", "value": value},
    })


HISTORIA = {
    "sensor_id": "h001", "type": "humedad_suelo", "unit": "%", "range": "24h",
    "since": "2026-11-29T09:00:00Z", "until": "2026-11-30T09:00:00Z", "bucket_minutes": 60,
    "threshold_low": 25, "threshold_high": 60,
    "points": [
        {"time": "2026-11-30T07:00:00Z", "min": 26, "avg": 28, "max": 30, "count": 6},
        {"time": "2026-11-30T08:00:00Z", "min": 18, "avg": 20, "max": 22, "count": 6},
    ],
    "summary": {"min": 18, "avg": 24, "max": 30, "count": 12},
}
PREDICCION = {
    "sensor_id": "h001", "type": "humedad_suelo", "unit": "%", "generated_at": "2026-11-30T09:00:00Z",
    "step_minutes": 60, "model": "regresion-lineal-v1", "trend": "falling",
    "crossing": {"type": "LOW", "at": "2026-11-30T14:00:00Z", "value": 24.6},
    "points": [
        {"time": "2026-11-30T10:00:00Z", "value": 19, "lower": 17, "upper": 21},
        {"time": "2026-11-30T11:00:00Z", "value": 18, "lower": 15, "upper": 21},
    ],
}


# ---------------------------------------------------------------- contrato
def test_tipos_nuevos_del_contrato():
    assert SensorType.NIVEL_DEPOSITO.value == "nivel_deposito"
    p = Parcel.from_api({"id": 1, "name": "Finca", "location": "Almuñécar", "crop": "aguacate", "area": 1})
    assert p.crop == "aguacate" and p.is_active
    h = SensorHistory.from_api(HISTORIA)
    assert h.points[1].avg == 20 and h.summary.max == 30
    assert SensorHistory.from_api({"sensor_id": "h001", "points": []}).summary is None
    pred = SensorPrediction.from_api(PREDICCION)
    assert pred.crossing.type == "LOW" and pred.points[0].upper == 21
    assert SensorPrediction.from_api({**PREDICCION, "crossing": None}).crossing is None


# ---------------------------------------------------------------- formato
def test_numeros_a_la_espanola():
    assert v.num(2400) == "2.400"
    assert v.num(23.72, 1) == "23,7"
    assert v.num(None) == "—"


def test_horas_en_la_hora_de_la_finca():
    assert v.hora("2026-11-30T09:02:00Z") == "10:02"  # invierno: UTC+1
    assert v.hora("2026-07-01T09:02:00Z") == "11:02"  # verano: UTC+2
    assert v.cuando("2026-11-30T14:00:00Z", AHORA) == "hoy a las 15:00"
    assert v.cuando("2026-12-01T02:00:00Z", AHORA) == "mañana a las 03:00"
    assert v.hora("no es fecha") == ""


def test_texto_del_margen():
    assert v.margen(25, 60, "%") == "25–60 %"
    assert v.margen(20, None, "%") == "mín. 20 %"
    assert v.margen(None, 100, "klx") == "máx. 100 klx"
    assert v.margen(None, None, "%") == "sin umbrales"
    assert v.margen(8.0, 35.0, "ºC", "temperatura") == "8–35 ºC"  # enteros sin decimales
    assert v.margen(8.5, 35.0, "ºC", "temperatura") == "8,5–35 ºC"


# ---------------------------------------------------------------- estado de la parcela
def test_estado_de_la_parcela_gana_lo_mas_grave():
    assert v.estado_parcela(["ok", "offline", "LOW"]) == "alerta"
    assert v.estado_parcela(["ok", "offline", "sin_datos"]) == "offline"
    assert v.estado_parcela(["ok", "sin_datos"]) == "ok"
    assert v.estado_parcela(["sin_datos"]) == "sin_datos"
    assert v.estado_parcela([]) == "sin_datos"
    assert set(v.ESTADOS_PARCELA) == {"alerta", "offline", "sin_datos", "ok"}


def test_resumen_y_sensor_por_defecto():
    snaps = [snap(id="t001"), snap("offline", id="a001"), snap("LOW", 19, id="h001")]
    assert v.resumen_sensores(snaps) == "3 sensores · 1 fuera de margen · 1 sin señal"
    assert v.sensor_por_defecto(snaps) == "h001"  # el que está fuera de margen
    assert v.sensor_por_defecto(snaps, pedido="t001") == "t001"  # el de la URL manda
    assert v.sensor_por_defecto(snaps, pedido="x999") == "h001"  # salvo que no exista
    assert v.sensor_por_defecto(snaps[:2]) == "a001"
    assert v.sensor_por_defecto([]) == ""


# ---------------------------------------------------------------- tarjeta
def test_tarjeta_de_un_sensor_bajo_con_prevision():
    t = v.tarjeta(snap("LOW", 19), SensorPrediction.from_api(PREDICCION), AHORA)
    assert (t.nombre, t.valor, t.etiqueta, t.clase) == ("Humedad del suelo", "19", "Bajo", "warn")
    assert (t.banda_ini, t.banda_ancho, t.pos_valor) == (25, 35, 19)
    assert t.texto_tendencia == "Bajando"
    assert t.prevision == "Saldrá del margen por abajo hoy a las 15:00 (25 %)"
    assert t.hora == "10:00" and t.sparkline.count(",") == 3


def test_tarjeta_sin_datos_ni_prediccion():
    s = SensorSnapshot.from_api({"sensor": {**SENSOR, "type": "temperatura", "unit": "ºC", "threshold_low": None, "threshold_high": 35}})
    t = v.tarjeta(s)
    assert (t.valor, t.pos_valor, t.clase, t.hora) == ("—", -1, "wait", "")
    assert t.banda_ini == 0 and t.tendencia == "" and t.prevision == "" and t.sparkline == ""


# ---------------------------------------------------------------- gráfica
def test_serie_de_la_grafica_une_historico_y_prevision():
    filas = v.serie_grafica(SensorHistory.from_api(HISTORIA), SensorPrediction.from_api(PREDICCION))
    assert [f["t"] for f in filas] == ["08:00", "09:00", "10:00", "11:00", "12:00"]
    assert filas[0] == {"t": "08:00", "media": 28, "rango": [26, 30]}
    assert filas[1]["prevista"] == 20  # la última real empalma con la previsión
    assert filas[2] == {"t": "10:00", "prevista": 19.5, "banda": [18.5, 20.5]}  # interpolada
    assert filas[3] == {"t": "11:00", "prevista": 19, "banda": [17, 21]}
    assert v.serie_grafica(None, None) == []


def test_en_24_h_la_prevision_va_en_tramos_de_10_min():
    hist = SensorHistory.from_api({**HISTORIA, "bucket_minutes": 10})
    filas = v.serie_grafica(hist, SensorPrediction.from_api(PREDICCION))
    assert len(filas) == 2 + 18  # 3 h de previsión en tramos de 10 min


def test_en_30_dias_la_prevision_va_en_tramos_de_6_h():
    hist = SensorHistory.from_api({**HISTORIA, "range": "30d", "bucket_minutes": 360})
    puntos = [{"time": f"2026-11-30T{h:02d}:00:00Z", "value": h, "lower": h, "upper": h} for h in range(10, 22)]
    pred = SensorPrediction.from_api({**PREDICCION, "points": puntos})
    filas = v.serie_grafica(hist, pred)
    assert [f.get("prevista") for f in filas[2:]] == [14, 20]


def test_franja_del_margen():
    filas = v.serie_grafica(SensorHistory.from_api(HISTORIA), None)
    assert v.franja_margen(filas, 25, 60) == ("25", "60")
    assert v.franja_margen(filas, 25, None) == ("25", "30")  # hasta el dato más alto
    assert v.franja_margen(filas, None, 60) == ("18", "60")
    assert v.franja_margen(filas, None, None) == ("", "")


def test_estadisticas_tabla_y_csv():
    h = SensorHistory.from_api(HISTORIA)
    stats = v.estadisticas(h)
    assert [s["v"] for s in stats] == ["18", "24", "30", "1,0"]  # 1 tramo de 1 h por debajo de 25 %
    assert stats[-1]["clase"] == "warn"
    filas = v.filas_tabla(h)
    assert filas[0]["fecha"] == "30/11 09:00" and filas[0]["estado"] == "Bajo" and filas[1]["estado"] == "Normal"
    csv = v.csv_historico(h).splitlines()
    assert csv[0] == "inicio_tramo,minimo,media,maximo,lecturas,unidad"
    assert csv[1].startswith("2026-11-30T08:00:00+01:00,26,28,30,6,%")
    assert v.estadisticas(SensorHistory.from_api({"sensor_id": "h001"})) == []


def test_bateria_en_la_tarjeta():
    """#179: el porcentaje se ve; por debajo del mínimo se marca baja; sin batería, nada."""
    def con(bat):
        s = snap()
        return v.tarjeta(SensorSnapshot.from_api({
            "sensor": SENSOR, "status": "ok", "last": {**vars(s.last), "battery": bat},
        }))

    assert (con(64).bateria, con(64).bateria_baja) == ("64 %", False)
    assert (con(12.4).bateria, con(12.4).bateria_baja) == ("12 %", True)
    sin = v.tarjeta(snap())
    assert (sin.bateria, sin.bateria_baja) == ("", False)
