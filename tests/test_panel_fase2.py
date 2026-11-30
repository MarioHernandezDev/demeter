"""Fase 2 del panel de parcela: agua (``vista_agua``) y avisos de «lo que pide atención»."""

from datetime import datetime, timezone

from demeter.components.clima_panel import tarjeta_7_dias
from demeter.state import parcela_vista as v
from demeter.state.types import SensorPrediction, SensorSnapshot

AHORA = datetime(2026, 11, 30, 9, 0, tzinfo=timezone.utc)  # 10:00 en Madrid
SUELO = {
    "id": "h001", "parcel_id": 1, "type": "humedad_suelo", "unit": "%",
    "description": "Bancal 3", "threshold_low": 25.0, "threshold_high": 60.0,
}
DEPOSITO = {"id": "d001", "parcel_id": 1, "type": "nivel_deposito", "unit": "%", "description": "Balsa", "threshold_low": 20.0}
AGUA = {
    "parcel_id": 1, "total_capacity_l": 50000, "available_l": 30000, "level_pct": 60,
    "tanks": [{"id": 1, "parcel_id": 1, "name": "Balsa norte", "capacity_l": 50000,
               "level_sensor_id": "d001", "level_pct": 60, "available_l": 30000}],
    "distribution": [{"zone_id": 3, "zone_name": "Bancal 3", "liters": 2400, "share_pct": 75, "reason": "suelo seco"}],
}


def snap(sensor, status="ok", value=40.0):
    return SensorSnapshot.from_api({
        "sensor": sensor, "status": status,
        "last": {"sensor_id": sensor["id"], "timestamp": "2026-11-30T09:00:00Z", "value": value},
    })


# ---------------------------------------------------------------- agua
def test_agua_con_deposito_autonomia_y_reparto():
    a = v.vista_agua(AGUA, {"total_liters": 3200}, [snap(DEPOSITO, value=60)])
    assert a["hay"] and a["total"] == "30.000 L" and a["pct"] == "60 %"
    assert a["autonomia"] == "≈ 9 días regando lo que pide hoy el cultivo"
    dep = a["depositos"][0]
    assert dep == {"nombre": "Balsa norte", "pct": "60 %", "ancho": "60%", "litros": "30.000 de 50.000 L", "clase": ""}
    assert a["reparto"][0]["litros"] == "2.400 L" and a["reparto"][0]["pct"] == "75 %"


def test_deposito_bajo_y_sin_riego_no_hay_autonomia():
    a = v.vista_agua(AGUA, {"total_liters": 0}, [snap(DEPOSITO, "LOW", 12)])
    assert a["depositos"][0]["clase"] == "warn"
    assert a["autonomia"] == ""
    assert v.vista_agua(AGUA, {"total_liters": 90000}, [])["autonomia"] == "menos de 1 día de riego"


def test_sin_depositos():
    assert v.vista_agua(None, None, [])["hay"] is False
    assert v.vista_agua({**AGUA, "tanks": []}, None, [])["hay"] is False
    sin_nivel = {**AGUA, "tanks": [{**AGUA["tanks"][0], "level_pct": None, "available_l": None}]}
    dep = v.vista_agua(sin_nivel, None, [])["depositos"][0]
    assert dep["pct"] == "sin dato" and dep["ancho"] == "0%" and dep["litros"] == ""


# ---------------------------------------------------------------- avisos
PRED = SensorPrediction.from_api({
    "sensor_id": "h001", "trend": "falling",
    "crossing": {"type": "LOW", "at": "2026-11-30T14:00:00Z", "value": 24.6},
})
RIEGO = {"zones": [{"zone_id": 3, "zone_name": "Bancal 3"}]}


def test_avisos_ordenados_de_lo_urgente_a_lo_informativo():
    programados = [
        {"id": 2, "zone_id": None, "start_at": "2026-12-01T05:00:00Z", "minutes": 20, "status": "programado", "is_due": False},
        {"id": 1, "zone_id": 3, "start_at": "2026-11-30T08:00:00Z", "minutes": 30, "status": "programado", "is_due": True},
        {"id": 3, "zone_id": 3, "start_at": "2026-11-29T08:00:00Z", "minutes": 30, "status": "hecho", "is_due": False},
    ]
    out = v.avisos([snap(SUELO)], {"h001": PRED}, programados, RIEGO, "Lluvia mañana", AHORA)
    assert [a["tono"] for a in out] == ["alerta", "info", "prevision", "info"]
    assert out[0]["texto"].startswith("Toca regar Bancal 3 (30 min, programado hoy a las 09:00)")
    assert out[1]["texto"] == "Próximo riego programado mañana a las 06:00: toda la parcela, 20 min."
    assert out[2]["texto"] == "Humedad del suelo (Bancal 3): saldrá del margen por abajo hoy a las 15:00 (25 %)."
    assert out[3]["texto"] == "Lluvia mañana."


def test_sin_prevision_para_un_sensor_que_ya_esta_fuera():
    # Si ya está bajo, lo dice la frase principal (parcelas_vista.accion): no se repite.
    assert v.avisos([snap(SUELO, "LOW", 19)], {"h001": PRED}, [], None, "", AHORA) == []


def test_el_panel_quita_el_deposito_de_ejemplo_de_la_tarjeta_de_clima():
    assert "fc__water" in str(tarjeta_7_dias())
    assert "fc__water" not in str(tarjeta_7_dias(con_deposito=False))
