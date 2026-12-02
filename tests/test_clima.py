"""Pruebas del clima real (Open-Meteo): conversión, caché, reserva si falla y rutas.

Ninguna llama a internet: ``conftest.py`` hace fallar la llamada y aquí se sustituye por una falsa.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.services import weather

client = TestClient(api)


def respuesta(ahora=None, horas=30, temp=19.3, code=2, prob=40, lluvia=0.0):
    """Una respuesta con la forma de la de Open-Meteo (horas en UTC, sin zona)."""
    ahora = ahora or datetime.now(timezone.utc)
    inicio = ahora.replace(minute=0, second=0, microsecond=0) - timedelta(hours=2)
    tiempos = [(inicio + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M") for i in range(horas)]
    return {
        "current": {"time": ahora.strftime("%Y-%m-%dT%H:%M"), "temperature_2m": temp,
                    "relative_humidity_2m": 60, "wind_speed_10m": 10.1, "precipitation": 0.0,
                    "weather_code": code},
        "hourly": {"time": tiempos, "temperature_2m": [temp + i / 10 for i in range(horas)],
                   "precipitation_probability": [prob] * horas, "precipitation": [lluvia] * horas},
    }


@pytest.fixture
def red(monkeypatch):
    """Internet falso: cuenta las llamadas y se le puede mandar fallar."""
    estado = {"llamadas": [], "falla": False, "data": respuesta()}

    def falso(latitude, longitude):
        estado["llamadas"].append((latitude, longitude))
        if estado["falla"]:
            raise OSError("sin internet")
        return estado["data"]

    monkeypatch.setattr(weather, "_fetch_json", falso)
    return estado


@pytest.fixture
def con_bd(api_db):
    return api_db


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


# ---------------------------------------------------------------- conversión


def test_convierte_la_respuesta_y_la_prevision_empieza_en_la_proxima_hora():
    ahora = datetime.now(timezone.utc)
    w = weather.parse(1, respuesta(ahora), ahora)
    assert (w.current.temperature_c, w.current.humidity_pct, w.current.wind_kmh) == (19.3, 60, 10.1)
    assert w.current.description == "Parcialmente nublado"
    assert len(w.forecast) == 24 and all(h.time > ahora for h in w.forecast)
    assert w.forecast[0].time.minute == 0 and w.forecast[0].time.tzinfo is not None
    assert w.source == "Open-Meteo" and w.stale is False


def test_valores_nulos_de_probabilidad_y_lluvia_cuentan_como_cero():
    ahora = datetime.now(timezone.utc)
    data = respuesta(ahora)
    data["hourly"]["precipitation_probability"] = [None] * 30
    data["hourly"]["precipitation"] = [None] * 30
    w = weather.parse(1, data, ahora)
    assert {h.rain_probability_pct for h in w.forecast} == {0.0}


@pytest.mark.parametrize("estropear", [
    lambda d: d.pop("current"), lambda d: d.pop("hourly"),
    lambda d: d["current"].pop("temperature_2m"), lambda d: d["current"].update(temperature_2m="x"),
    lambda d: d["hourly"].update(time=[]), lambda d: d["hourly"].update(temperature_2m=[]),
])
def test_una_respuesta_rara_es_un_error_claro(estropear):
    ahora = datetime.now(timezone.utc)
    data = respuesta(ahora)
    estropear(data)
    with pytest.raises(ValueError):
        weather.parse(1, data, ahora)


def test_describe_los_codigos_del_tiempo():
    assert weather.describe(0) == "Despejado" and weather.describe(95) == "Tormenta"
    assert weather.describe(12345) == "" and weather.describe(None) == ""


# ---------------------------------------------------------------- caché y reserva


def test_la_segunda_peticion_sale_de_la_cache(red):
    assert weather.get_weather(1, 36.7452, -3.5101) is not None
    assert weather.get_weather(2, 36.7452, -3.5101).parcel_id == 2  # otra parcela, mismo sitio
    assert len(red["llamadas"]) == 1


def test_solo_salen_las_coordenadas_redondeadas(red):
    weather.get_weather(1, 36.745234, -3.510187)
    assert red["llamadas"] == [(36.75, -3.51)]


def test_la_cache_caduca_a_los_10_minutos(red, monkeypatch):
    t0 = datetime.now(timezone.utc)
    monkeypatch.setattr(weather, "_now", lambda: t0)
    weather.get_weather(1, 36.7, -3.5)
    monkeypatch.setattr(weather, "_now", lambda: t0 + timedelta(minutes=11))
    weather.get_weather(1, 36.7, -3.5)
    assert len(red["llamadas"]) == 2


def test_si_falla_se_sirven_los_ultimos_datos_marcados_como_antiguos(red, monkeypatch):
    t0 = datetime.now(timezone.utc)
    monkeypatch.setattr(weather, "_now", lambda: t0)
    assert weather.get_weather(1, 36.7, -3.5).stale is False
    red["falla"] = True
    monkeypatch.setattr(weather, "_now", lambda: t0 + timedelta(minutes=30))
    w = weather.get_weather(1, 36.7, -3.5)
    assert w is not None and w.stale is True
    monkeypatch.setattr(weather, "_now", lambda: t0 + timedelta(hours=47))  # aún sirve
    assert weather.get_weather(1, 36.7, -3.5).stale is True
    monkeypatch.setattr(weather, "_now", lambda: t0 + timedelta(hours=49))  # ya demasiado viejo
    assert weather.get_weather(1, 36.7, -3.5) is None


def test_sin_datos_guardados_y_sin_internet_no_se_inventa_nada(red):
    red["falla"] = True
    assert weather.get_weather(1, 36.7, -3.5) is None


def test_tras_un_fallo_no_se_reintenta_hasta_pasado_un_minuto(red, monkeypatch):
    red["falla"] = True
    t0 = datetime.now(timezone.utc)
    monkeypatch.setattr(weather, "_now", lambda: t0)
    weather.get_weather(1, 36.7, -3.5)
    monkeypatch.setattr(weather, "_now", lambda: t0 + timedelta(seconds=30))
    weather.get_weather(1, 36.7, -3.5)
    assert len(red["llamadas"]) == 1
    red["falla"] = False
    monkeypatch.setattr(weather, "_now", lambda: t0 + timedelta(seconds=61))
    assert weather.get_weather(1, 36.7, -3.5) is not None and len(red["llamadas"]) == 2


# ---------------------------------------------------------------- rutas


def test_ruta_de_clima_con_internet(red, con_bd):
    r = client.get("/api/parcels/3/weather", headers=auth("lector"))  # la finca 3 ya funciona
    assert r.status_code == 200
    d = r.json()
    assert d["parcel_id"] == 3 and len(d["forecast"]) == 24 and d["stale"] is False
    assert d["current"]["description"] == "Parcialmente nublado"


def test_ruta_de_clima_sin_internet_503_y_el_dashboard_sigue_vivo(red, con_bd):
    red["falla"] = True
    r = client.get("/api/parcels/1/weather", headers=auth())
    assert r.status_code == 503 and "clima" in r.json()["detail"]
    dash = client.get("/api/dashboard?parcel_id=1", headers=auth())
    assert dash.status_code == 200 and dash.json()["weather"] is None
    assert len(dash.json()["sensors"]) == 5  # lo demás no se ve afectado


def test_el_dashboard_lleva_el_clima_real(red, con_bd):
    d = client.get("/api/dashboard?parcel_id=2", headers=auth()).json()
    assert d["weather"]["current"]["temperature_c"] == 19.3 and d["weather"]["source"] == "Open-Meteo"


def test_clima_permisos_404_y_parcela_de_baja(red, con_bd):
    assert client.get("/api/parcels/1/weather").status_code == 401
    assert client.get("/api/parcels/99/weather", headers=auth()).status_code == 404
    client.patch("/api/parcels/2", json={"is_active": False}, headers=auth())
    assert client.get("/api/parcels/2/weather", headers=auth("lector")).status_code == 404
    assert client.get("/api/parcels/2/weather", headers=auth("admin")).status_code == 200


# ---------------------------------------------------------------- previsión de 7 días


def con_dias(data, ahora, dias=7, offset=0):
    """Añade el bloque ``daily`` de Open-Meteo (un día por entrada) a una respuesta de prueba."""
    hoy = (ahora + timedelta(seconds=offset)).date()
    fechas = [(hoy + timedelta(days=i)).isoformat() for i in range(dias)]
    data["daily"] = {
        "time": fechas, "temperature_2m_max": [24 + i for i in range(dias)],
        "temperature_2m_min": [14 + i for i in range(dias)],
        "precipitation_probability_max": [i * 10 for i in range(dias)],
        "precipitation_sum": [i * 0.5 for i in range(dias)],
        "weather_code": [0, 1, 3, 61, 95, 71, 45][:dias],
    }
    return data


def test_la_prevision_diaria_trae_siete_dias_con_icono_y_texto():
    ahora = datetime.now(timezone.utc)
    w = weather.parse(1, con_dias(respuesta(ahora), ahora), ahora)
    assert len(w.daily) == 7 and w.daily[0].date == ahora.date()
    d = w.daily[0]
    assert (d.temperature_max_c, d.temperature_min_c, d.rain_probability_pct) == (24, 14, 0)
    assert [x.condition for x in w.daily] == ["sun", "sun", "cloud", "rain", "storm", "snow", "fog"]
    assert w.daily[3].description == "Lluvia ligera" and w.daily[3].rain_mm == 1.5
    assert w.current.condition == "partly"  # code 2 de la respuesta de prueba


def test_sin_bloque_diario_la_lista_va_vacia_y_un_dia_sin_temperaturas_se_salta():
    ahora = datetime.now(timezone.utc)
    assert weather.parse(1, respuesta(ahora), ahora).daily == []
    data = con_dias(respuesta(ahora), ahora)
    data["daily"]["temperature_2m_max"][2] = None
    assert len(weather.parse(1, data, ahora).daily) == 6


def test_las_horas_locales_de_open_meteo_se_pasan_a_utc():
    # Madrid en invierno: UTC+1. Open-Meteo manda 10:00 local, que son las 09:00 UTC.
    ahora = datetime(2026, 11, 30, 8, 30, tzinfo=timezone.utc)
    data = {"utc_offset_seconds": 3600,
            "current": {"temperature_2m": 12, "relative_humidity_2m": 60, "wind_speed_10m": 5,
                        "precipitation": 0, "weather_code": 0},
            "hourly": {"time": ["2026-11-30T09:00", "2026-11-30T10:00", "2026-11-30T11:00"],
                       "temperature_2m": [10, 11, 12], "precipitation_probability": [0, 0, 0],
                       "precipitation": [0, 0, 0]}}
    w = weather.parse(1, data, ahora)
    assert [h.time.hour for h in w.forecast] == [9, 10]  # las 09:00 locales (08:00 UTC) ya pasaron
    assert all(h.time.tzinfo is not None for h in w.forecast)


def test_las_condiciones_de_los_codigos_de_tiempo():
    for code, icono in ((0, "sun"), (2, "partly"), (3, "cloud"), (45, "fog"), (53, "drizzle"),
                        (65, "rain"), (73, "snow"), (82, "rain"), (99, "storm")):
        assert weather.condition(code) == icono, code
    assert weather.condition(1234) is None and weather.condition(None) is None


def test_la_api_devuelve_los_siete_dias(red, api_db):
    ahora = datetime.now(timezone.utc)
    red["data"] = con_dias(respuesta(ahora), ahora)
    d = client.get("/api/parcels/1/weather", headers=auth("lector")).json()
    assert len(d["daily"]) == 7 and d["daily"][0]["condition"] == "sun" and "date" in d["daily"][0]


# ---------------------------------------------------------------- guardado en disco


def test_el_clima_se_guarda_en_disco_y_sobrevive_a_un_reinicio(red, monkeypatch):
    t0 = datetime.now(timezone.utc)
    monkeypatch.setattr(weather, "_now", lambda: t0)
    original = weather.get_weather(1, 36.7, -3.5)
    assert weather.CACHE_FILE.exists() and original is not None
    # «Reinicio» media hora después: se pierde la memoria y no hay internet
    weather.clear_cache()
    red["falla"] = True
    monkeypatch.setattr(weather, "_now", lambda: t0 + timedelta(minutes=30))
    w = weather.get_weather(1, 36.7, -3.5)
    assert w is not None and w.stale is True and w.current == original.current
    assert w.updated_at == original.updated_at  # dice de cuándo es, no de cuándo se leyó


def test_un_reinicio_con_el_clima_de_hace_pocos_minutos_lo_da_por_bueno_sin_llamar_fuera(red):
    weather.get_weather(1, 36.7, -3.5)
    weather.clear_cache()
    llamadas = len(red["llamadas"])
    w = weather.get_weather(1, 36.7, -3.5)
    assert w is not None and w.stale is False and len(red["llamadas"]) == llamadas


def test_sin_fichero_ni_internet_no_hay_clima(red):
    red["falla"] = True
    assert not weather.CACHE_FILE.exists()
    assert weather.get_weather(1, 36.7, -3.5) is None


@pytest.mark.parametrize("contenido", ["", "no es json", "[]", '{"version": 99, "items": {}}',
                                       '{"version": 1, "items": {"36.70,-3.50": {"fetched_at": "x"}}}'])
def test_un_fichero_roto_o_de_otra_version_se_ignora(red, contenido):
    weather.CACHE_FILE.write_text(contenido, encoding="utf-8")
    red["falla"] = True
    assert weather.get_weather(1, 36.7, -3.5) is None
    red["falla"] = False
    weather.clear_cache()
    assert weather.get_weather(1, 36.7, -3.5) is not None  # y con internet se vuelve a escribir bien
    assert '"version": 1' in weather.CACHE_FILE.read_text(encoding="utf-8")


def test_el_fichero_guardado_tiene_la_forma_esperada_y_no_deja_temporales(red):
    import json

    weather.get_weather(1, 36.7452, -3.5101)
    payload = json.loads(weather.CACHE_FILE.read_text(encoding="utf-8"))
    assert payload["version"] == 1 and list(payload["items"]) == ["36.75,-3.51"]  # coordenadas redondeadas
    assert "forecast" in payload["items"]["36.75,-3.51"]["weather"]
    assert [p.name for p in weather.CACHE_FILE.parent.iterdir()] == [weather.CACHE_FILE.name]


def test_si_no_se_puede_escribir_en_disco_el_clima_funciona_igual(red, monkeypatch, tmp_path):
    bloqueado = tmp_path / "es_un_fichero"
    bloqueado.write_text("x")
    monkeypatch.setattr(weather, "CACHE_FILE", bloqueado / "clima.json")  # no se puede crear dentro de un fichero
    assert weather.get_weather(1, 36.7, -3.5) is not None


def test_al_servir_lo_viejo_se_quitan_las_horas_y_los_dias_que_ya_pasaron(red, monkeypatch):
    # Hora fija (media mañana en UTC): 30 h después caen siempre en el día siguiente + 1 madrugada. Con la hora real, a partir
    # de las ~22:00 en España esas 30 h cruzan dos medianoches y se pierden dos días en vez de uno (el test fallaba de noche).
    t0 = datetime.now(timezone.utc).replace(hour=10, minute=0, second=0, microsecond=0)
    red["data"] = con_dias(respuesta(t0), t0)
    monkeypatch.setattr(weather, "_now", lambda: t0)
    nuevo = weather.get_weather(1, 36.7, -3.5)
    assert len(nuevo.forecast) == 24 and len(nuevo.daily) == 7
    red["falla"] = True
    monkeypatch.setattr(weather, "_now", lambda: t0 + timedelta(hours=30))
    viejo = weather.get_weather(1, 36.7, -3.5)
    assert viejo.stale is True and viejo.updated_at == nuevo.updated_at
    assert all(h.time > t0 + timedelta(hours=30) for h in viejo.forecast) and len(viejo.forecast) < 24
    assert len(viejo.daily) == 6 and viejo.daily[0].date > nuevo.daily[0].date  # el día de ayer ya no sale


def test_la_ruta_enseña_el_clima_guardado_sin_internet_y_marca_que_es_antiguo(red, api_db, monkeypatch):
    t0 = datetime.now(timezone.utc)
    monkeypatch.setattr(weather, "_now", lambda: t0)
    client.get("/api/parcels/1/weather", headers=auth())  # con internet: se guarda en disco
    weather.clear_cache()
    red["falla"] = True
    monkeypatch.setattr(weather, "_now", lambda: t0 + timedelta(hours=2))
    r = client.get("/api/parcels/1/weather", headers=auth("lector"))
    assert r.status_code == 200 and r.json()["stale"] is True
    dash = client.get("/api/dashboard?parcel_id=1", headers=auth()).json()
    assert dash["weather"]["stale"] is True
