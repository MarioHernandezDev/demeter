"""Aviso de alerta nueva con Demetreo (``demeter/state/avisos.py`` y ``assets/proto/mascota.js``).

Demetreo se asoma con las alertas **reales** de la API, en cualquier pantalla con sesión, con la misma frase que la
tarjeta de la finca en Parcelas. Ya no salen alertas de ejemplo en las pantallas con datos.
"""

from datetime import datetime, timezone
from pathlib import Path

from demeter.state import avisos

RAIZ = Path(__file__).resolve().parent.parent
AHORA = datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)
SUELO = {"id": "h001", "parcel_id": 1, "type": "humedad_suelo", "unit": "%", "description": "Bancal 3",
         "threshold_low": 30, "threshold_high": 60}


def _alerta(i, tipo="LOW", valor=18.0, umbral=25.0, sensor="h001", leida=False):
    return {"id": i, "sensor_id": sensor, "type": tipo, "value": valor, "threshold": umbral, "acknowledged": leida,
            "timestamp": "2026-12-01T17:59:00Z", "message": "Sin datos desde hace más de 10 min"}


def test_cuenta_que_pasa_y_que_hacer_con_el_margen_de_cuando_salto():
    a = avisos.aviso_de(_alerta(7), SUELO, "Finca La Costa", AHORA)
    assert a["id"] == 7 and a["k"] == "Alerta nueva · Finca La Costa"
    assert a["t"] == "Falta agua en Bancal 3"
    assert a["s"] == "El suelo está al 18 % (mínimo 25 %). Revisa el riego."  # 25: el de la alerta, no el 30 de ahora
    assert a["href"] == "/dashboard?parcela=1"


def test_alta_sin_senal_y_varias_a_la_vez():
    temp = {**SUELO, "id": "t001", "type": "temperatura", "unit": "ºC", "description": "Invernadero"}
    alta = avisos.aviso_de(_alerta(8, "HIGH", 37.2, 35, "t001"), temp, "Finca La Costa", AHORA, nuevas=3)
    assert alta["k"] == "3 alertas nuevas · Finca La Costa"
    assert alta["t"] == "Temperatura alta en Invernadero" and "37,2 ºC" in alta["s"] and "máximo 35 ºC" in alta["s"]
    callado = avisos.aviso_de(_alerta(9, "OFFLINE", None, None), SUELO, "Finca La Costa", AHORA)
    assert callado["t"] == "Humedad del suelo sin señal" and "no envía datos" in callado["s"]


def test_un_sensor_que_ya_no_existe_no_rompe_el_aviso():
    a = avisos.aviso_de(_alerta(5, "OFFLINE", None, None, "zz9"), None, "", AHORA)
    assert a["k"] == "Alerta nueva" and a["t"] == "Un sensor sin señal" and a["href"] == "/alertas"


def test_solo_son_nuevas_las_posteriores_y_sin_leer():
    lista = [_alerta(3), _alerta(5, leida=True), _alerta(6), _alerta(4)]
    assert [a["id"] for a in avisos.nuevas_desde(lista, 3)] == [6, 4]
    assert avisos.nuevas_desde(lista, 6) == []


def test_el_layout_pasa_la_alerta_a_mascota_y_arranca_la_vigilancia():
    import reflex as rx

    from demeter.components.layout import layout

    html = str(layout(rx.el.p("x")))
    assert '"data-aviso-real":""' in html and "aviso_id" in html
    assert "data-aviso-real" not in str(layout(rx.el.p("x"), barra="portada"))  # sin sesión no se vigila


def test_mascota_avisa_con_la_alerta_real_y_ya_no_inventa_en_pantallas_con_datos():
    js = (RAIZ / "assets" / "proto" / "mascota.js").read_text(encoding="utf-8")
    assert "[data-aviso-real]" in js and "Ver en el panel" in js
    assert "!nodoReal()" in js  # la alerta de ejemplo de los 8 s solo en el prototipo
    assert "peek.isConnected" in js  # la copia del script de la página anterior deja de escuchar
