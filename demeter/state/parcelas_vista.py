"""Lo que enseña la pantalla de parcelas, calculado a partir de las respuestas de la API (C4, #31).

Son funciones puras (sin Reflex ni red) para poder probarlas sin servidor: reciben el JSON tal
cual llega de la API y devuelven diccionarios listos para pintar. ``ParcelasState`` las llama.

Una «finca» es la tarjeta de una parcela. Sale de:

- ``GET /api/parcels``: nombre, municipio, cultivo y coordenadas.
- ``GET /api/parcels/{id}``: el contorno (``boundary``), si alguien lo ha dibujado.
- ``GET /api/dashboard?parcel_id=``: el último valor y el estado de cada sensor, sus últimas
  20 lecturas (``recent``), las alertas y el clima real.
- ``GET /api/parcels/{id}/irrigation``: el consejo de riego. Hoy solo tiene datos de ejemplo
  para algunas fincas; si falta, la frase de qué hacer se saca de los sensores.

Nada se inventa: si un dato no llega, la tarjeta no lo enseña (ver ``docs/arquitectura.md``).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

ZONA = ZoneInfo("Europe/Madrid")  # las horas se enseñan en hora de la Costa Tropical

# Nombre de cada magnitud en las tarjetas.
NOMBRES_TIPO: dict[str, str] = {
    "temperatura": "Temperatura",
    "humedad_suelo": "Humedad del suelo",
    "luminosidad": "Luminosidad",
    "humedad_ambiente": "Humedad ambiente",
    "nivel_deposito": "Depósito",
}

# Foto de la tarjeta según el cultivo, mientras la BD no guarde una por parcela.
# Son las imágenes del prototipo (assets/proto/img).
FOTOS_CULTIVO: dict[str, str] = {
    "aguacate": "/proto/img/mundos/avisar.webp",
    "mango": "/proto/img/mundos/regar.webp",
    "tomate": "/proto/img/mundos/medir.webp",
}
FOTO_GENERICA = "/proto/img/costa.webp"

# Estado de la finca entera, de más a menos urgente. El número ordena la lista.
URGENCIA: dict[str, int] = {"alerta": 0, "sin_senal": 1, "sin_datos": 2, "ok": 3}
TEXTO_ESTADO: dict[str, str] = {
    "alerta": "Fuera de margen",
    "sin_senal": "Sin señal",
    "sin_datos": "Esperando datos",
    "ok": "En margen",
}

DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")

# Lluvia que cuenta como «va a llover» en la previsión por horas.
LLUVIA_MM = 0.5
LLUVIA_PROB = 60

# Tamaño de la mini gráfica de cada tarjeta (viewBox del SVG).
SPARK_W, SPARK_H = 160, 40


# ---------------------------------------------------------------------------------------- fechas
def _fecha(texto: str | None) -> datetime | None:
    """ISO 8601 de la API («…Z» o «…+00:00») → datetime con zona. Nada o basura → None."""
    if not texto:
        return None
    try:
        d = datetime.fromisoformat(str(texto).replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def hace(texto: str | None, ahora: datetime) -> str:
    """«hace 40 s», «hace 3 min», «hace 2 h», «hace 3 días»; sin fecha → «sin datos»."""
    d = _fecha(texto)
    if d is None:
        return "sin datos"
    s = max(0, int((ahora - d).total_seconds()))
    if s < 60:
        return f"hace {s} s"
    if s < 3600:
        return f"hace {s // 60} min"
    if s < 86400:
        return f"hace {s // 3600} h"
    dias = s // 86400
    return f"hace {dias} día{'s' if dias > 1 else ''}"


def _num(valor: float | None, unidad: str = "") -> str:
    """19.0 → «19 %», 23.66 → «23,7 ºC». Coma decimal, como se escribe en España."""
    if valor is None:
        return "—"
    v = round(float(valor), 1)
    texto = f"{v:.0f}" if v == int(v) else f"{v:.1f}".replace(".", ",")
    return f"{texto} {unidad}".strip()


# ---------------------------------------------------------------------------------------- piezas
def partes_valor(texto: str) -> dict[str, str]:
    """«41,3 %» → ``{"ent": "41", "dec": "3", "uni": "%"}``.

    Las cifras grandes de las tarjetas pintan la coma en un hueco más estrecho (si no, en
    una fuente de cifras tabulares queda un hueco raro). Un texto que no es número («—»)
    se devuelve entero en ``ent``.
    """
    m = re.fullmatch(r"(-?\d+)(?:,(\d+))?\s*(.*)", (texto or "").strip())
    if not m:
        return {"ent": texto or "—", "dec": "", "uni": ""}
    return {"ent": m.group(1), "dec": m.group(2) or "", "uni": m.group(3)}


def foto_cultivo(cultivo: str | None) -> str:
    return FOTOS_CULTIVO.get((cultivo or "").strip().lower(), FOTO_GENERICA)


def estado_sensor(status: str) -> str:
    """Estado de la API (``ok``/``LOW``/``HIGH``/``offline``/``sin_datos``) → el de la tarjeta."""
    return {"LOW": "alerta", "HIGH": "alerta", "offline": "sin_senal", "ok": "ok"}.get(status, "sin_datos")


def estado_finca(estados: list[str]) -> str:
    """El peor estado de sus sensores. Sin sensores → «sin_datos»."""
    if not estados:
        return "sin_datos"
    return min(estados, key=lambda e: URGENCIA[e])


def _sensor_critico(snaps: list[dict]) -> dict | None:
    """El sensor que enseña la tarjeta: el primero fuera de margen; si no, la humedad del suelo
    (lo que más decide el riego); si no, el primero con datos."""
    if not snaps:
        return None
    for s in snaps:
        if s.get("status") in ("LOW", "HIGH"):
            return s
    for s in snaps:
        if s["sensor"].get("type") == "humedad_suelo" and s.get("last"):
            return s
    return next((s for s in snaps if s.get("last")), snaps[0])


def spark(valores: list[float], bajo: float | None = None, alto: float | None = None) -> dict:
    """Puntos de la mini gráfica (``<polyline points>``) y la altura de la línea del umbral.

    La escala incluye el umbral para que se vea cuánto falta. Con menos de 2 valores no hay
    gráfica (``puntos`` vacío).
    """
    vals = [float(v) for v in valores if v is not None]
    if len(vals) < 2:
        return {"puntos": "", "umbral_y": -1}
    umbrales = [u for u in (bajo, alto) if u is not None]
    lo, hi = min(vals + umbrales), max(vals + umbrales)
    if hi - lo < 1e-9:
        hi = lo + 1
    margen = 4

    def y(v: float) -> float:
        return round(SPARK_H - margen - (v - lo) / (hi - lo) * (SPARK_H - 2 * margen), 1)

    paso = SPARK_W / (len(vals) - 1)
    puntos = " ".join(f"{round(i * paso, 1)},{y(v)}" for i, v in enumerate(vals))
    # La línea del umbral que se está incumpliendo (o el mínimo si no hay ninguno roto).
    umbral = None
    if bajo is not None and vals[-1] < bajo:
        umbral = bajo
    elif alto is not None and vals[-1] > alto:
        umbral = alto
    elif bajo is not None:
        umbral = bajo
    return {"puntos": puntos, "umbral_y": y(umbral) if umbral is not None else -1}


def lluvia(weather: dict | None, ahora: datetime) -> str:
    """Frase corta con la próxima lluvia de la previsión de Open-Meteo, o vacía si no hay clima."""
    if not weather:
        return ""
    horas = weather.get("forecast") or []
    for h in horas:
        if (h.get("rain_mm") or 0) >= LLUVIA_MM or (h.get("rain_probability_pct") or 0) >= LLUVIA_PROB:
            cuando = _fecha(h.get("time"))
            if cuando is None:
                continue
            local, hoy = cuando.astimezone(ZONA), ahora.astimezone(ZONA).date()
            dias = (local.date() - hoy).days
            if dias <= 0:
                return f"Lluvia hoy hacia las {local:%H}:00"
            if dias == 1:
                return "Lluvia mañana"
            return f"Lluvia el {DIAS[local.weekday()]}"
    if not horas:
        return ""
    return f"Sin lluvia en {max(1, len(horas) // 24)} días" if len(horas) >= 48 else f"Sin lluvia en {len(horas)} h"


def accion(snaps: list[dict], riego: dict | None, ahora: datetime) -> dict:
    """Qué hacer en la finca: título, frase y tono (``alerta``/``sin_senal``/``ok``/``sin_datos``).

    Si falta agua y la API de riego aconseja regar, se usa su frase (litros y hora); si no, la
    frase se saca de los sensores.
    """
    fuera = [s for s in snaps if s.get("status") in ("LOW", "HIGH")]
    sin_senal = [s for s in snaps if s.get("status") == "offline"]
    if fuera:
        s = fuera[0]
        sensor, last = s["sensor"], s.get("last") or {}
        tipo, sitio = sensor.get("type", ""), sensor.get("description") or sensor.get("id", "")
        valor, unidad = last.get("value"), sensor.get("unit", "")
        if s["status"] == "LOW":
            limite = f"mínimo {_num(sensor.get('threshold_low'), unidad)}"
        else:
            limite = f"máximo {_num(sensor.get('threshold_high'), unidad)}"
        if tipo == "humedad_suelo" and s["status"] == "LOW":
            if riego and riego.get("action") == "irrigate" and riego.get("summary"):
                return {"titulo": f"Regar {sitio}", "texto": riego["summary"], "tono": "alerta"}
            return {"titulo": f"Falta agua en {sitio}",
                    "texto": f"El suelo está al {_num(valor, unidad)} ({limite}). Revisa el riego.", "tono": "alerta"}
        nombre = NOMBRES_TIPO.get(tipo, tipo)
        alto_bajo = "baja" if s["status"] == "LOW" else "alta"
        return {"titulo": f"{nombre} {alto_bajo} en {sitio}",
                "texto": f"Marca {_num(valor, unidad)} ({limite}).", "tono": "alerta"}
    if sin_senal:
        s = sin_senal[0]
        sensor, last = s["sensor"], s.get("last") or {}
        nombre = NOMBRES_TIPO.get(sensor.get("type", ""), "Sensor")
        cuanto = hace(last.get("timestamp"), ahora).removeprefix("hace ")
        desde = f" desde hace {cuanto}" if last.get("timestamp") else ""
        return {"titulo": f"{nombre} sin señal",
                "texto": f"El sensor {sensor.get('id', '')} no envía datos{desde}. Revísalo.",
                "tono": "sin_senal"}
    if not snaps or all(not s.get("last") for s in snaps):
        return {"titulo": "Esperando datos", "texto": "Los sensores aún no han enviado lecturas.", "tono": "sin_datos"}
    # Con todo en margen no se usa la frase del riego: hoy sale de datos de ejemplo y podría
    # contradecir a los sensores (p. ej. citar otra humedad).
    return {"titulo": "Todo en margen.", "texto": "No hace falta hacer nada ahora.", "tono": "ok"}


# ---------------------------------------------------------------------------------------- finca
def finca(
    parcela: dict, detalle: dict | None, panel: dict | None, riego: dict | None, ahora: datetime,
    lecturas: dict[str, list[dict]] | None = None,
) -> dict:
    """La tarjeta de una parcela, lista para pintar y para el mapa.

    ``lecturas`` (sensor → lecturas de 24 h) es opcional: sin ella la tira de 24 h sale vacía.
    """
    snaps = list((panel or {}).get("sensors") or [])
    estados = [estado_sensor(s.get("status", "")) for s in snaps]
    est = estado_finca(estados)
    critico = _sensor_critico(snaps)
    cultivo = (parcela.get("crop") or "").strip()

    puntos = []
    for s, e in zip(snaps, estados):
        sen, last = s["sensor"], s.get("last") or {}
        nombre = NOMBRES_TIPO.get(sen.get("type", ""), sen.get("type", ""))
        valor = _num(last.get("value"), sen.get("unit", "")) if last else "sin datos"
        puntos.append({"estado": e, "titulo": f"{sen.get('id', '')} · {nombre} · {valor}"})

    crit = {"nombre": "", "valor": "—", "alerta": False, "puntos": "", "umbral_y": -1}
    if critico:
        sen, last = critico["sensor"], critico.get("last") or {}
        crit = {
            "nombre": NOMBRES_TIPO.get(sen.get("type", ""), sen.get("type", "")),
            "valor": _num(last.get("value"), sen.get("unit", "")) if last else "—",
            "alerta": critico.get("status") in ("LOW", "HIGH"),
            **spark(critico.get("recent") or [], sen.get("threshold_low"), sen.get("threshold_high")),
        }

    def ultimo(tipo: str) -> float | None:
        for s in snaps:
            if s["sensor"].get("type") == tipo and s.get("last"):
                return float(s["last"]["value"])
        return None

    deposito = ultimo("nivel_deposito")
    ultima = max((s["last"]["timestamp"] for s in snaps if s.get("last")), default=None, key=lambda t: _fecha(t) or ahora)
    boundary = (detalle or {}).get("boundary")
    sensores_mapa = [
        {
            "id": s["sensor"].get("id", ""),
            "tipo": s["sensor"].get("type", ""),
            "lat": s["sensor"].get("latitude"),
            "lon": s["sensor"].get("longitude"),
            "valor": (s.get("last") or {}).get("value"),
            "estado": e,
        }
        for s, e in zip(snaps, estados)
    ]
    hacer = accion(snaps, riego, ahora)
    return {
        "id": int(parcela["id"]),
        "nombre": parcela.get("name", ""),
        "municipio": parcela.get("location", ""),
        "cultivo": cultivo,
        "cultivo_txt": cultivo.capitalize() if cultivo else "Sin cultivo",
        "activa": bool(parcela.get("is_active", True)),
        "lat": parcela.get("latitude"),
        "lon": parcela.get("longitude"),
        "boundary": boundary,
        "foto": foto_cultivo(cultivo),
        "estado": est,
        "estado_txt": TEXTO_ESTADO[est],
        "urgencia": URGENCIA[est],
        "n_sensores": len(snaps),
        "n_fuera": estados.count("alerta"),
        "n_sin_senal": estados.count("sin_senal"),
        "alertas": len([a for a in (panel or {}).get("alerts") or [] if not a.get("resolved_at")]),
        "puntos": puntos,
        "critico_nombre": crit["nombre"],
        "critico_valor": crit["valor"],
        "critico_ent": partes_valor(crit["valor"])["ent"],
        "critico_dec": partes_valor(crit["valor"])["dec"],
        "critico_num": bool(re.fullmatch(r"-?\d+", partes_valor(crit["valor"])["ent"])),  # ¿hay cifra que contar?
        "critico_uni": partes_valor(crit["valor"])["uni"],
        "critico_alerta": crit["alerta"],
        "spark": crit["puntos"],
        "spark_umbral_y": crit["umbral_y"],
        "accion_titulo": hacer["titulo"],
        "accion_texto": hacer["texto"],
        "accion_tono": hacer["tono"],
        "humedad": ultimo("humedad_suelo"),
        "deposito": deposito,
        "deposito_txt": f"Depósito · {_num(deposito, '%')}" if deposito is not None else "",
        "lluvia_txt": lluvia((panel or {}).get("weather"), ahora),
        "hace_txt": hace(ultima, ahora),
        "sensores": sensores_mapa,
        "tira": tira_24h([s["sensor"] for s in snaps], lecturas, ahora) if lecturas is not None else [],
        "tareas": tareas(parcela.get("name", ""), int(parcela["id"]), panel, riego),
    }


# ---------------------------------------------------------------------------------------- lista
def ordenar(fincas: list[dict]) -> list[dict]:
    """Por urgencia: fuera de margen, sin señal, esperando datos y en margen. Dentro de cada
    grupo, la que más sensores tiene mal primero; a igualdad, por nombre. Las de baja, al final."""
    return sorted(
        fincas,
        key=lambda f: (not f["activa"], f["urgencia"], -(f["n_fuera"] + f["n_sin_senal"]), f["nombre"].lower()),
    )


def filtrar(fincas: list[dict], estado: str = "todas", cultivo: str = "", texto: str = "") -> list[dict]:
    """``estado``: ``todas``, ``avisos`` (fuera de margen o sin señal) o ``margen``.

    ``texto`` busca en el nombre, el municipio y el cultivo, sin distinguir mayúsculas.
    """
    texto = (texto or "").strip().lower()
    out = []
    for f in fincas:
        if estado == "avisos" and f["estado"] not in ("alerta", "sin_senal"):
            continue
        if estado == "margen" and f["estado"] != "ok":
            continue
        if cultivo and f["cultivo"].lower() != cultivo.lower():
            continue
        if texto and texto not in f"{f['nombre']} {f['municipio']} {f['cultivo']}".lower():
            continue
        out.append(f)
    return out


def resumen(fincas: list[dict]) -> dict[str, Any]:
    """Cifras de la cabecera: cuántas fincas, sensores y cuántos con avisos."""
    return {
        "fincas": len(fincas),
        "sensores": sum(f["n_sensores"] for f in fincas),
        "fuera": sum(f["n_fuera"] for f in fincas),
        "sin_senal": sum(f["n_sin_senal"] for f in fincas),
        "con_avisos": sum(f["estado"] in ("alerta", "sin_senal") for f in fincas),
        "en_margen": sum(f["estado"] == "ok" for f in fincas),
    }


# ---------------------------------------------------------------------------------------- 24 horas
HORAS_TIRA = 24
CERCA = 0.10  # «cerca del límite»: a menos de un 10 % del rango del umbral
TEXTO_HORA = {
    "ok": "en margen",
    "cerca": "cerca del límite",
    "alerta": "fuera de margen",
    "sin_senal": "algún sensor callado",
    "sin_datos": "sin lecturas",
}


def _estado_valor(v: float, bajo: float | None, alto: float | None) -> str:
    """Estado de una lectura frente a sus umbrales: ``alerta``, ``cerca`` u ``ok``."""
    if (bajo is not None and v < bajo) or (alto is not None and v > alto):
        return "alerta"
    if bajo is not None and alto is not None:
        margen = (alto - bajo) * CERCA
    else:
        margen = abs(bajo if bajo is not None else alto or 0) * CERCA
    if (bajo is not None and v < bajo + margen) or (alto is not None and v > alto - margen):
        return "cerca"
    return "ok"


def tira_24h(sensores: list[dict], lecturas: dict[str, list[dict]], ahora: datetime) -> list[dict]:
    """La finca hora a hora en las últimas 24 h, de la más antigua a la actual.

    ``sensores``: los de la finca (como los da la API); ``lecturas``: id del sensor → sus
    lecturas de las últimas 24 h (``GET /api/sensors/{id}/data?since=``).

    Cada hora toma el peor estado de sus sensores. Si en esa hora no habla ninguno, «sin
    lecturas»; si hablan unos sí y otros no, «algún sensor callado».
    """
    inicio = ahora - timedelta(hours=HORAS_TIRA)
    # hora → sensor → estados de sus lecturas en esa hora
    cubos: list[dict[str, list[str]]] = [{} for _ in range(HORAS_TIRA)]
    for sen in sensores:
        sid = sen.get("id", "")
        for r in lecturas.get(sid) or []:
            t = _fecha(r.get("timestamp"))
            if t is None or not (inicio <= t <= ahora) or r.get("value") is None:
                continue
            i = min(HORAS_TIRA - 1, int((t - inicio).total_seconds() // 3600))
            cubos[i].setdefault(sid, []).append(
                _estado_valor(float(r["value"]), sen.get("threshold_low"), sen.get("threshold_high"))
            )
    peso = {"alerta": 0, "cerca": 1, "ok": 2}
    tira = []
    for i, cubo in enumerate(cubos):
        if not cubo:
            estado = "sin_datos"
        else:
            peores = [min(e, key=peso.get) for e in cubo.values()]
            estado = min(peores, key=peso.get)
            if estado != "alerta" and len(cubo) < len(sensores):
                estado = "sin_senal"
        hace_h = HORAS_TIRA - 1 - i
        cuando = "La última hora" if hace_h == 0 else f"Hace {hace_h + 1} h"
        tira.append({"estado": estado, "titulo": f"{cuando}: {TEXTO_HORA[estado]}"})
    return tira


# ---------------------------------------------------------------------------------------- hoy toca
def _tarea_texto(tipo_alerta: str, sensor: dict, riego: dict | None) -> tuple[str, str]:
    """(qué hacer, cuándo) para una alerta abierta."""
    tipo = sensor.get("type", "")
    sitio = sensor.get("description") or sensor.get("id", "")
    if tipo_alerta == "OFFLINE":
        return f"Revisar el sensor {sensor.get('id', '')} ({sitio})", "hoy: no envía datos"
    if tipo == "humedad_suelo" and tipo_alerta == "LOW":
        if riego and riego.get("action") == "irrigate" and riego.get("summary"):
            return f"Regar {sitio}", riego["summary"]
        return f"Regar {sitio}", "hoy: el suelo está por debajo del mínimo"
    if tipo == "humedad_suelo":
        return f"Revisar si hay encharcamiento en {sitio}", "hoy: el suelo está por encima del máximo"
    if tipo == "nivel_deposito" and tipo_alerta == "LOW":
        return f"Rellenar {sitio}", "hoy: el depósito está bajo"
    nombre = NOMBRES_TIPO.get(tipo, tipo).lower()
    return f"Vigilar la {nombre} en {sitio}", "hoy: " + ("por debajo del mínimo" if tipo_alerta == "LOW" else "por encima del máximo")


def tareas(nombre_finca: str, finca_id: int, panel: dict | None, riego: dict | None) -> list[dict]:
    """«Hoy toca»: una tarea por alerta activa de la finca. Hecha = alerta marcada como leída."""
    snaps = {s["sensor"]["id"]: s["sensor"] for s in (panel or {}).get("sensors") or []}
    out = []
    for a in (panel or {}).get("alerts") or []:
        if a.get("resolved_at"):
            continue
        sensor = snaps.get(a.get("sensor_id"), {"id": a.get("sensor_id", "")})
        texto, cuando = _tarea_texto(a.get("type", ""), sensor, riego)
        out.append({
            "alerta_id": int(a["id"]),
            "finca_id": finca_id,
            "texto": f"{texto} · {nombre_finca}",
            "cuando": cuando,
            "hecha": bool(a.get("acknowledged")),
            "tono": "sin_senal" if a.get("type") == "OFFLINE" else "alerta",
        })
    return out


def ordenar_tareas(lista: list[dict]) -> list[dict]:
    """Pendientes primero; dentro, las de agua/umbral antes que las de sensores callados."""
    return sorted(lista, key=lambda t: (t["hecha"], t["tono"] != "alerta", t["texto"].lower()))
