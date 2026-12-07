"""Textos y filtros de la página de Alertas (``demeter/state/alertas_vista.py``, issue #172)."""

from datetime import datetime, timedelta, timezone

import pytest

from demeter.state import alertas_vista as v

AHORA = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)  # 13:00 en Motril
FINCA = {"id": 1, "name": "Finca La Costa", "crop": "aguacate"}
SUELO = {"id": "h001", "type": "humedad_suelo", "unit": "%", "description": "Bancal 3"}
TEMP = {"id": "t001", "type": "temperatura", "unit": "ºC", "description": "Estación norte"}


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def alerta(id=1, sensor="h001", tipo="LOW", hace=timedelta(minutes=9), vista=False, resuelta=None, valor=19.5, umbral=25):
    return {"id": id, "sensor_id": sensor, "type": tipo, "timestamp": iso(AHORA - hace), "acknowledged": vista,
            "resolved_at": iso(AHORA - resuelta) if resuelta else None, "value": valor, "threshold": umbral,
            "message": "19,5 % por debajo del umbral (25 %)"}


# ---------------------------------------------------------------- una alerta


def test_fila_escribe_lo_que_pasa_donde_y_cuanto():
    f = v.fila(alerta(), SUELO, FINCA, AHORA)
    assert f["titulo"] == "Humedad del suelo por debajo del mínimo"
    assert f["donde"] == "Bancal 3 · Finca La Costa · h001"
    assert f["medida"] == "19,5 % · mínimo 25 %"
    assert (f["activa"], f["vista"], f["estado_txt"], f["vista_txt"]) == (True, False, "Activa", "Sin ver")
    assert f["hace"] == "hace 9 min" and f["cuando"] == "03/12 12:51"  # hora de la finca
    assert f["panel"] == "/dashboard?parcela=1&sensor=h001"
    assert "Riega hoy" in " ".join(f["pasos"]) and "aguacate" in f["porque"]


def test_alta_temperatura_y_resuelta():
    f = v.fila(alerta(sensor="t001", tipo="HIGH", valor=38.4, umbral=35, resuelta=timedelta(hours=2)), TEMP, FINCA, AHORA)
    assert f["titulo"] == "Temperatura por encima del máximo"
    assert f["medida"] == "38,4 ºC · máximo 35,0 ºC"
    assert f["estado_txt"] == "Resuelta hace 2 h" and not f["activa"]


def test_sin_senal_no_tiene_valor_y_lo_explica():
    f = v.fila(alerta(tipo="OFFLINE", valor=None, umbral=None), SUELO, FINCA, AHORA)
    assert f["titulo"] == "Humedad del suelo sin señal" and f["icono"] == "sin_senal"
    assert "sin enviar datos" in f["medida"]
    assert f["pasos"] and "batería" in " ".join(f["pasos"])


def test_sensor_desconocido_no_rompe_ni_enlaza():
    f = v.fila(alerta(sensor="zzz"), None, None, AHORA)
    assert f["titulo"].startswith("Sensor") and f["panel"] == "" and f["donde"] == "zzz"


def test_la_etiqueta_para_lector_de_pantalla_lo_dice_todo():
    f = v.fila(alerta(vista=True), SUELO, FINCA, AHORA)
    assert f["etiqueta"] == "Humedad del suelo por debajo del mínimo, Bancal 3, activa, vista, hace 9 min"


@pytest.mark.parametrize("delta,texto", [(timedelta(seconds=20), "ahora mismo"), (timedelta(minutes=5), "hace 5 min"),
                                         (timedelta(hours=3), "hace 3 h"), (timedelta(days=1, hours=1), "hace 1 día"),
                                         (timedelta(days=4), "hace 4 días")])
def test_hace(delta, texto):
    assert v.hace(AHORA - delta, AHORA) == texto


# ---------------------------------------------------------------- listas


def filas():
    return [
        v.fila(alerta(1), SUELO, FINCA, AHORA),
        v.fila(alerta(2, "t001", "HIGH", timedelta(hours=26), vista=True, valor=38, umbral=35), TEMP, FINCA, AHORA),
        v.fila(alerta(3, tipo="OFFLINE", hace=timedelta(days=3), resuelta=timedelta(days=2), valor=None, umbral=None),
               SUELO, {"id": 2, "name": "Huerta del Río"}, AHORA),
        v.fila(alerta(4, hace=timedelta(days=10), vista=True, resuelta=timedelta(days=9)), SUELO, FINCA, AHORA),
    ]


@pytest.mark.parametrize("estado,ids", [("todas", {"1", "2", "3", "4"}), ("sin_ver", {"1", "3"}),
                                        ("activas", {"1", "2"}), ("resueltas", {"3", "4"})])
def test_filtrar_por_estado(estado, ids):
    assert {f["id"] for f in v.filtrar(filas(), estado)} == ids


def test_filtrar_por_finca_y_tipo():
    assert {f["id"] for f in v.filtrar(filas(), "todas", finca="2")} == {"3"}
    assert {f["id"] for f in v.filtrar(filas(), "todas", tipo="HIGH")} == {"2"}
    assert v.filtrar(filas(), "sin_ver", finca="1", tipo="HIGH") == []


def test_agrupa_por_dia_del_mas_reciente_al_mas_antiguo():
    grupos = v.agrupar(filas(), AHORA)
    assert [g["dia"] for g in grupos][:3] == ["Hoy", "Ayer", "lunes 30 de noviembre"]
    assert grupos[0]["n"] == "1 aviso" and grupos[0]["alertas"][0]["id"] == "1"


def test_contar_y_frase():
    c = v.contar(filas(), AHORA)
    assert c == {"sin_ver": 2, "activas": 2, "resueltas": 2, "semana": 3, "todas": 4}
    assert v.frase_resumen(c) == "Tienes 2 activas y 2 sin ver."
    assert v.frase_resumen(v.contar([], AHORA)) == "No hay ninguna alerta. Todo en orden."


def test_textos_cuando_no_hay_nada():
    assert v.vacio("todas", False)[0] == "Sin alertas"  # «Todo en orden» ya lo dice el pie (#230)
    assert v.vacio("sin_ver", True)[0] == "Lo has visto todo"
    assert v.vacio("todas", True)[0] == "Nada con estos filtros"


def test_marcar_como_vista_depende_del_permiso_de_la_finca_de_la_alerta():
    assert v.fila(alerta(), SUELO, {**FINCA, "puede_editar": True}, AHORA)["puede"]
    assert not v.fila(alerta(), SUELO, {**FINCA, "puede_editar": False}, AHORA)["puede"]
    assert not v.fila(alerta(), SUELO, FINCA, AHORA)["puede"]  # sin dato, lo mínimo
