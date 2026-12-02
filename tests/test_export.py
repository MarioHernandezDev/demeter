"""Exportar lecturas a CSV (E6, issue #8): el servicio y los dos endpoints de la API."""

import csv
import io
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from demeter.api import schemas as s
from demeter.api.app import api
from demeter.services import export

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
SENSOR = s.Sensor(id="h001", parcel_id=1, type="humedad_suelo", unit="%")

client = TestClient(api)
KEY = {"X-API-Key": "demo-ingest-key"}


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def leer(texto: str, sep=","):
    return list(csv.reader(io.StringIO(texto.lstrip("﻿")), delimiter=sep))


# ------------------------------------------------------------------ servicio


def test_ventana_por_defecto_es_la_ultima_semana():
    start, end = export.window(None, None, NOW)
    assert end == NOW and end - start == timedelta(days=7)


def test_ventana_sin_desde_es_la_semana_antes_de_hasta():
    hasta = NOW - timedelta(days=30)
    assert export.window(None, hasta, NOW) == (hasta - timedelta(days=7), hasta)


def test_fechas_sin_zona_son_utc():
    start, _ = export.window(datetime(2026, 12, 1), None, NOW)
    assert start == datetime(2026, 12, 1, tzinfo=timezone.utc)


@pytest.mark.parametrize("desde,hasta", [
    (NOW, NOW - timedelta(hours=1)),  # al revés
    (NOW - timedelta(days=100), NOW),  # demasiado largo
])
def test_ventana_no_valida(desde, hasta):
    with pytest.raises(export.ExportError):
        export.window(desde, hasta, NOW)


def test_csv_una_fila_por_lectura_con_hora_utc_y_local():
    filas = export.rows_for(SENSOR, [(NOW, 22.5), (NOW + timedelta(minutes=1), 22.0)])
    t = leer(export.to_csv(filas))
    assert t[0] == list(export.COLUMNS)
    assert t[1] == ["h001", "humedad_suelo", "%", "2026-12-02T10:00:00Z", "2026-12-02 11:00:00", "22.5"]
    assert len(t) == 3


def test_hora_local_respeta_el_horario_de_verano():
    julio = datetime(2026, 7, 1, 10, 0, tzinfo=timezone.utc)
    fila = next(export.rows_for(SENSOR, [(julio, 1.0)]))
    assert fila[4] == "2026-07-01 12:00:00"  # +2 en verano


def test_formato_excel_punto_y_coma_coma_decimal_y_bom():
    texto = export.to_csv(export.rows_for(SENSOR, [(NOW, 22.5)]), "excel")
    assert texto.startswith("﻿")
    assert leer(texto, ";")[1][-1] == "22,5"


def test_csv_vacio_solo_lleva_cabecera():
    assert leer(export.to_csv([])) == [list(export.COLUMNS)]


def test_nombre_del_fichero():
    assert export.filename("h001", NOW - timedelta(days=7), NOW) == "h001_2026-11-25_2026-12-02.csv"
    assert export.filename("a/b c", NOW, NOW).startswith("a_b_c_")


# ------------------------------------------------------------------ API


@pytest.fixture
def lecturas(api_db):
    ahora = datetime.now(timezone.utc).replace(microsecond=0)
    for sensor, valores in (("t001", [20.0, 21.0, 22.0]), ("h001", [30.0, 29.5])):
        body = {"readings": [{"timestamp": (ahora - timedelta(minutes=5 * (len(valores) - i))).isoformat(),
                              "value": v} for i, v in enumerate(valores)]}
        assert client.post(f"/api/sensors/{sensor}/data/batch", json=body, headers=KEY).status_code == 200
    return ahora


def test_api_exporta_un_sensor(lecturas):
    r = client.get("/api/sensors/t001/export.csv", headers=auth("lector"))
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert 'attachment; filename="t001_' in r.headers["content-disposition"]
    filas = leer(r.text)
    assert [f[5] for f in filas[1:]] == ["20", "21", "22"]
    assert {f[0] for f in filas[1:]} == {"t001"}


def test_api_exporta_toda_la_parcela_ordenada_por_sensor(lecturas):
    r = client.get("/api/parcels/1/export.csv", headers=auth())
    filas = leer(r.text)[1:]
    ids = [f[0] for f in filas]
    assert "h001" in ids and "t001" in ids
    assert ids == sorted(ids)  # por sensor; dentro de cada uno, por fecha


def test_api_formato_excel(lecturas):
    r = client.get("/api/sensors/t001/export.csv?format=excel", headers=auth())
    assert r.content.startswith("﻿".encode())
    assert leer(r.text, ";")[0] == list(export.COLUMNS)


def test_api_filtra_por_fechas(lecturas):
    desde = (lecturas - timedelta(minutes=12)).isoformat()
    r = client.get("/api/sensors/t001/export.csv", params={"from": desde}, headers=auth())
    assert [f[5] for f in leer(r.text)[1:]] == ["21", "22"]


def test_api_errores(lecturas):
    assert client.get("/api/sensors/t001/export.csv").status_code == 401
    assert client.get("/api/sensors/zzz/export.csv", headers=auth()).status_code == 404
    assert client.get("/api/parcels/999/export.csv", headers=auth()).status_code == 404
    assert client.get("/api/sensors/t001/export.csv?format=pdf", headers=auth()).status_code == 422
    malo = {"from": lecturas.isoformat(), "to": (lecturas - timedelta(days=1)).isoformat()}
    assert client.get("/api/sensors/t001/export.csv", params=malo, headers=auth()).status_code == 422
