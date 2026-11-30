"""Clima real de una parcela con Open-Meteo.

Open-Meteo es gratuito y no pide clave. Se le pasan las coordenadas de la parcela y devuelve el
tiempo actual, la previsión por horas y la de los próximos 7 días. Lo que se hace aquí:

- Se guarda la respuesta en memoria ``CACHE_TTL`` (10 min): el dashboard se refresca cada pocos
  segundos y no hay que llamar fuera cada vez.
- Cada respuesta buena se guarda también **en disco** (``CACHE_FILE``). Así, con el ordenador sin
  internet o recién arrancado (una demo sin wifi), se sigue enseñando el último clima conocido en
  vez de nada.
- Si la llamada falla, se sirve lo último que se tuvo, hasta ``STALE_MAX`` (48 h), con
  ``stale=True`` y ``updated_at`` de cuándo se bajó, y **solo con las horas y los días que aún no
  han pasado**: no se enseña como previsión algo que ya es pasado. Más viejo que eso, o si nunca se
  descargó nada, ``get_weather`` devuelve ``None`` y la API lo dice con claridad: **nunca se
  inventa un clima**.
- Tras un fallo no se reintenta hasta pasados ``RETRY_AFTER`` (60 s), para que un dashboard sin
  internet no se quede esperando cada vez.

Solo salen hacia Open-Meteo las coordenadas (redondeadas a 2 decimales, unos 1,1 km) de la parcela.
Los días se cuentan en la hora **local** de la parcela (Open-Meteo la deduce de las coordenadas); las
horas de la previsión se devuelven siempre en UTC.
"""

from __future__ import annotations

import json
import logging
import os
import tempfile
import threading
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Optional

from demeter.api import schemas as s

log = logging.getLogger(__name__)

BASE_URL = os.environ.get("DEMETER_WEATHER_URL", "https://api.open-meteo.com/v1/forecast")
CACHE_FILE = Path(os.environ.get("DEMETER_WEATHER_CACHE", "data/clima_cache.json"))
CACHE_TTL = timedelta(minutes=10)
STALE_MAX = timedelta(hours=48)
RETRY_AFTER = timedelta(seconds=60)
TIMEOUT_SECONDS = 5
FORECAST_HOURS = 24
FORECAST_DAYS = 7
_CACHE_VERSION = 1

# Códigos de tiempo de la OMM (WMO) que usa Open-Meteo: texto en español y tipo de icono.
_WMO: dict[int, tuple[str, str]] = {
    0: ("Despejado", "sun"), 1: ("Mayormente despejado", "sun"), 2: ("Parcialmente nublado", "partly"),
    3: ("Nublado", "cloud"), 45: ("Niebla", "fog"), 48: ("Niebla con escarcha", "fog"),
    51: ("Llovizna ligera", "drizzle"), 53: ("Llovizna", "drizzle"), 55: ("Llovizna intensa", "drizzle"),
    56: ("Llovizna helada", "drizzle"), 57: ("Llovizna helada intensa", "drizzle"),
    61: ("Lluvia ligera", "rain"), 63: ("Lluvia", "rain"), 65: ("Lluvia intensa", "rain"),
    66: ("Lluvia helada", "rain"), 67: ("Lluvia helada intensa", "rain"),
    71: ("Nieve ligera", "snow"), 73: ("Nieve", "snow"), 75: ("Nieve intensa", "snow"),
    77: ("Granos de nieve", "snow"),
    80: ("Chubascos ligeros", "rain"), 81: ("Chubascos", "rain"), 82: ("Chubascos violentos", "rain"),
    85: ("Chubascos de nieve", "snow"), 86: ("Chubascos de nieve intensos", "snow"),
    95: ("Tormenta", "storm"), 96: ("Tormenta con granizo", "storm"), 99: ("Tormenta con granizo fuerte", "storm"),
}

_lock = threading.Lock()
_cache: dict[tuple[float, float], tuple[datetime, s.Weather]] = {}
_failed_at: dict[tuple[float, float], datetime] = {}
_disk_loaded = False


def describe(code: Optional[int]) -> str:
    return _WMO[code][0] if code in _WMO else ""


def condition(code: Optional[int]) -> Optional[str]:
    """Tipo de icono (``sun``, ``rain``…) de un código de tiempo, o ``None`` si no se conoce."""
    return _WMO[code][1] if code in _WMO else None


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _key_text(key: tuple[float, float]) -> str:
    return f"{key[0]:.2f},{key[1]:.2f}"


def _fetch_json(latitude: float, longitude: float) -> dict:
    """La llamada a Open-Meteo. Aparte para poder sustituirla en las pruebas."""
    query = urllib.parse.urlencode({
        "latitude": latitude, "longitude": longitude, "timezone": "auto", "forecast_days": FORECAST_DAYS,
        "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation,weather_code",
        "hourly": "temperature_2m,precipitation_probability,precipitation",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max,"
                 "precipitation_sum,weather_code",
    })
    request = urllib.request.Request(f"{BASE_URL}?{query}", headers={"User-Agent": "demeter-api"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return json.load(response)


def parse(parcel_id: int, data: dict, now: datetime) -> s.Weather:
    """Convierte la respuesta de Open-Meteo en ``Weather``. Lanza ``ValueError`` si no es válida.

    Las horas de Open-Meteo vienen en la hora local de la parcela (sin zona) y con
    ``utc_offset_seconds``: se pasan a UTC. Si falta el desfase se entiende que ya vienen en UTC.
    """
    try:
        offset = timedelta(seconds=int(data.get("utc_offset_seconds", 0)))

        def to_utc(text: str) -> datetime:
            return datetime.fromisoformat(text).replace(tzinfo=timezone.utc) - offset

        cur = data["current"]
        hourly = data["hourly"]
        code = cur.get("weather_code")
        current = s.WeatherNow(
            temperature_c=float(cur["temperature_2m"]),
            humidity_pct=float(cur["relative_humidity_2m"]),
            wind_kmh=float(cur["wind_speed_10m"]),
            rain_mm=float(cur.get("precipitation") or 0.0),
            description=describe(code), condition=condition(code),
        )
        forecast = []
        for i, text in enumerate(hourly["time"]):
            when = to_utc(text)
            if when <= now:
                continue  # la previsión empieza en la próxima hora en punto
            temp = hourly["temperature_2m"][i]
            if temp is None:
                continue
            forecast.append(s.WeatherHour(
                time=when, temperature_c=float(temp),
                rain_probability_pct=float(hourly["precipitation_probability"][i] or 0.0),
                rain_mm=float(hourly["precipitation"][i] or 0.0),
            ))
            if len(forecast) == FORECAST_HOURS:
                break
        daily = _parse_daily(data.get("daily"))
    except (KeyError, IndexError, TypeError, ValueError) as e:
        raise ValueError(f"Respuesta de Open-Meteo no válida: {e}") from e
    if not forecast:
        raise ValueError("Open-Meteo no devolvió previsión")
    return s.Weather(parcel_id=parcel_id, updated_at=now, current=current, forecast=forecast, daily=daily)


def _parse_daily(block: Optional[dict]) -> list[s.WeatherDay]:
    """La previsión diaria. Es opcional: si Open-Meteo no la manda, la lista va vacía."""
    if not block:
        return []
    days = []
    for i, text in enumerate(block["time"]):
        high, low = block["temperature_2m_max"][i], block["temperature_2m_min"][i]
        if high is None or low is None:
            continue
        code = block["weather_code"][i]
        days.append(s.WeatherDay(
            date=date.fromisoformat(text), temperature_max_c=float(high), temperature_min_c=float(low),
            rain_probability_pct=float(block["precipitation_probability_max"][i] or 0.0),
            rain_mm=float(block["precipitation_sum"][i] or 0.0),
            description=describe(code), condition=condition(code),
        ))
    return days[:FORECAST_DAYS]


# ---------------------------------------------------------------- disco


def _save_to_disk() -> None:
    """Guarda en disco lo que hay en memoria. Si falla (carpeta sin permiso…), no pasa nada."""
    try:
        payload = {"version": _CACHE_VERSION, "items": {
            _key_text(key): {"fetched_at": at.isoformat(), "weather": weather.model_dump(mode="json")}
            for key, (at, weather) in _cache.items()
        }}
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile("w", dir=CACHE_FILE.parent, suffix=".tmp", delete=False,
                                         encoding="utf-8") as tmp:
            json.dump(payload, tmp)
        os.replace(tmp.name, CACHE_FILE)  # el fichero nunca se queda a medias
    except OSError as e:
        log.warning("No se pudo guardar el clima en disco: %s", e)


def _load_from_disk() -> None:
    """Carga el clima guardado la primera vez. Un fichero que falta o está roto se ignora."""
    global _disk_loaded
    if _disk_loaded:
        return
    _disk_loaded = True
    try:
        payload = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        if payload.get("version") != _CACHE_VERSION:
            return
        for text, item in payload["items"].items():
            lat, lon = (float(x) for x in text.split(","))
            _cache.setdefault((lat, lon), (datetime.fromisoformat(item["fetched_at"]),
                                           s.Weather.model_validate(item["weather"])))
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        log.warning("Se ignora el clima guardado en disco (no se puede leer): %s", e)


def _still_valid(weather: s.Weather, now: datetime, tz_offset: timedelta) -> s.Weather:
    """Quita lo que ya es pasado: las horas anteriores a ahora y los días anteriores a hoy."""
    today = (now + tz_offset).date()
    return weather.model_copy(update={
        "forecast": [h for h in weather.forecast if h.time > now],
        "daily": [d for d in weather.daily if d.date >= today],
    })


# ---------------------------------------------------------------- uso


def get_weather(parcel_id: int, latitude: float, longitude: float) -> Optional[s.Weather]:
    """El clima de la parcela, o ``None`` si no se puede saber (sin internet y sin nada guardado)."""
    key = (round(latitude, 2), round(longitude, 2))
    now = _now()
    with _lock:
        _load_from_disk()
        cached = _cache.get(key)
        if cached and now - cached[0] < CACHE_TTL:
            return cached[1].model_copy(update={"parcel_id": parcel_id})
        failed = _failed_at.get(key)
        recently_failed = failed is not None and now - failed < RETRY_AFTER

    if not recently_failed:
        try:
            weather = parse(parcel_id, _fetch_json(*key), now)
            with _lock:
                _cache[key] = (now, weather)
                _failed_at.pop(key, None)
                _save_to_disk()
            return weather
        except Exception as e:  # sin internet, tiempo agotado, servicio caído, JSON raro…
            log.warning("No se pudo obtener el clima de Open-Meteo: %s", e)
            with _lock:
                _failed_at[key] = now

    if cached and now - cached[0] < STALE_MAX:
        # Los días van por hora local: se usa la hora local de la parcela (aprox. por longitud)
        # solo para decidir qué día es «hoy»; un error de una hora no cambia lo que se enseña.
        tz_offset = timedelta(hours=round(longitude / 15))
        old = _still_valid(cached[1], now, tz_offset)
        return old.model_copy(update={"parcel_id": parcel_id, "stale": True})
    return None


def clear_cache(disk: bool = False) -> None:
    """Vacía la memoria (y, con ``disk=True``, el fichero). Pensado para las pruebas."""
    global _disk_loaded
    with _lock:
        _cache.clear()
        _failed_at.clear()
        _disk_loaded = False
        if disk:
            try:
                CACHE_FILE.unlink()
            except OSError:
                pass
