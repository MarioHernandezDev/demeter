"""Lo que enseña la pantalla de parcelas, calculado a partir de las respuestas de la API (C4, #31).

Son funciones puras (sin Reflex ni red) para poder probarlas sin servidor: reciben el JSON tal
cual llega de la API y devuelven diccionarios listos para pintar. ``ParcelasState`` las llama.

Una «finca» es la tarjeta de una parcela. Sale de:

- ``GET /api/parcels``: nombre, municipio, cultivo y coordenadas.
- ``GET /api/parcels/{id}``: el contorno (``boundary``), si alguien lo ha dibujado.
- ``GET /api/dashboard?parcel_id=``: el último valor y el estado de cada sensor, sus últimas
  20 lecturas (``recent``), las alertas y el clima real.
- ``GET /api/parcels/{id}/irrigation``: el consejo de riego (``irrigate``, ``skip`` o ``wait``),
  calculado con la humedad, las zonas y la previsión. Solo se enseña cuando es una orden
  (:func:`bloque_riego`); si no, la frase de qué hacer se saca de los sensores.

Nada se inventa: si un dato no llega, la tarjeta no lo enseña (ver ``docs/arquitectura.md``).
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from demeter.despliegue import ruta

ZONA = ZoneInfo("Europe/Madrid")  # las horas se enseñan en hora de la Costa Tropical

# Nombre de cada magnitud en las tarjetas.
NOMBRES_TIPO: dict[str, str] = {
    "temperatura": "Temperatura",
    "humedad_suelo": "Humedad del suelo",
    "luminosidad": "Luminosidad",
    "humedad_ambiente": "Humedad ambiente",
    "nivel_deposito": "Depósito",
    "ph": "pH del suelo",
}

def nombre_propio(tipo: str, descripcion: str | None) -> str:
    """El nombre que se le puso al sensor, o ``""`` si no tiene: vacío o igual que su tipo («Humedad del suelo»),
    que no distingue a un sensor de otro del mismo tipo."""
    texto = (descripcion or "").strip()
    return "" if texto.casefold() in (NOMBRES_TIPO.get(tipo, "").casefold(), tipo.replace("_", " ").casefold()) else texto


def _zona(sensor: dict) -> str:
    """El nombre que el agricultor le dio al sensor o a su sitio («Bancal 3», «Estación norte»); vacío si no hay."""
    return nombre_propio(sensor.get("type", ""), sensor.get("description"))


def _tipo_legible(sensor: dict) -> str:
    """El tipo de sensor en claro («Humedad del suelo»), nunca su código («h001»)."""
    tipo = sensor.get("type", "")
    return NOMBRES_TIPO.get(tipo, tipo.replace("_", " ").capitalize() or "Sensor")


def _el_sensor(sensor: dict) -> str:
    """«el sensor de humedad del suelo (Bancal 3)»: cómo se nombra un sensor en una frase. El código (a001) no sale:
    el agricultor no lo conoce; queda solo en el texto de ayuda (``title``) de los puntos de la ficha."""
    zona = _zona(sensor)
    return f"el sensor de {_tipo_legible(sensor).lower()}" + (f" ({zona})" if zona else "")


# Foto de la tarjeta según el cultivo, mientras la BD no guarde una por parcela.
# Son las imágenes del prototipo (assets/proto/img).
FOTOS_CULTIVO: dict[str, str] = {
    "aguacate": ruta("/proto/img/mundos/avisar.webp"),
    "mango": ruta("/proto/img/mundos/regar.webp"),
    "tomate": ruta("/proto/img/mundos/medir.webp"),
}
FOTO_GENERICA = ruta("/proto/img/costa.webp")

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
# Si el sensor está sin señal, la línea se corta aquí (fracción del ancho) y el resto va punteado y gris:
# «aquí no hay datos». Las lecturas de la API no traen hora por punto, así que no es una escala de tiempo.
SPARK_HUECO = 0.28
# Minutos sin lecturas a partir de los que un sensor cuenta como callado aunque la API no lo diga aún.
OBSOLETO_MIN = 30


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


def _sensor_aviso(snaps: list[dict]) -> dict | None:
    """El sensor del que habla :func:`accion`: el primero fuera de margen o, si no hay, el primero sin señal."""
    return next((x for x in snaps if x.get("status") in ("LOW", "HIGH")), None) or \
        next((x for x in snaps if x.get("status") == "offline"), None)


def spark(valores: list[float], bajo: float | None = None, alto: float | None = None, hueco: bool = False) -> dict:
    """Puntos de la mini gráfica (``<polyline points>``) y la altura de la línea del umbral.

    La escala incluye el umbral para que se vea cuánto falta. Con menos de 2 valores no hay
    gráfica (``puntos`` vacío). Con ``hueco`` (sensor sin señal) la línea ocupa solo el principio
    y ``hueco`` devuelve los dos extremos de un trazo punteado hasta el final: no se pinta como
    si el último valor siguiera vigente.
    """
    vals = [float(v) for v in valores if v is not None]
    if len(vals) < 2:
        return {"puntos": "", "umbral_y": -1, "hueco": ""}
    umbrales = [u for u in (bajo, alto) if u is not None]
    lo, hi = min(vals + umbrales), max(vals + umbrales)
    if hi - lo < 1e-9:
        hi = lo + 1
    margen = 4

    def y(v: float) -> float:
        return round(SPARK_H - margen - (v - lo) / (hi - lo) * (SPARK_H - 2 * margen), 1)

    ancho = SPARK_W * (1 - SPARK_HUECO) if hueco else SPARK_W
    paso = ancho / (len(vals) - 1)
    puntos = " ".join(f"{round(i * paso, 1)},{y(v)}" for i, v in enumerate(vals))
    # La línea del umbral que se está incumpliendo (o el mínimo si no hay ninguno roto).
    umbral = None
    if bajo is not None and vals[-1] < bajo:
        umbral = bajo
    elif alto is not None and vals[-1] > alto:
        umbral = alto
    elif bajo is not None:
        umbral = bajo
    trazo = f"{round(ancho, 1)},{y(vals[-1])} {SPARK_W},{y(vals[-1])}" if hueco else ""
    return {"puntos": puntos, "umbral_y": y(umbral) if umbral is not None else -1, "hueco": trazo}


def desde_txt(texto: str | None, ahora: datetime) -> str:
    """Desde cuándo no hay datos, en hora de Madrid: «las 09:30», «ayer 21:40» o «el 28/11 21:40»."""
    d = _fecha(texto)
    if d is None:
        return ""
    local, hoy = d.astimezone(ZONA), ahora.astimezone(ZONA).date()
    dias = (hoy - local.date()).days
    if dias <= 0:
        return f"las {local:%H:%M}"
    if dias == 1:
        return f"ayer {local:%H:%M}"
    return f"el {local:%d/%m} {local:%H:%M}"


def obsoleto(snap: dict | None, ahora: datetime) -> bool:
    """¿El sensor lleva rato sin hablar? La API ya lo marca ``offline``; además, más de ``OBSOLETO_MIN`` min."""
    if not snap:
        return False
    if snap.get("status") == "offline":
        return True
    t = _fecha((snap.get("last") or {}).get("timestamp"))
    return t is not None and (ahora - t) > timedelta(minutes=OBSOLETO_MIN)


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


def _litros(valor: float) -> str:
    """1200 → «1.200», 86.5 → «87»: punto de millar, sin decimales (a esta escala sobran)."""
    return f"{round(valor):,}".replace(",", ".")


def _dia(d: datetime, ahora: datetime) -> str:
    dias = (d.astimezone(ZONA).date() - ahora.astimezone(ZONA).date()).days
    return "Hoy" if dias <= 0 else "Mañana" if dias == 1 else f"El {DIAS[d.astimezone(ZONA).weekday()]}"


def bloque_riego(riego: dict | None, snaps: list[dict], lluvia_txt: str, ahora: datetime) -> dict | None:
    """El bloque «Hoy: riega 1.200 L · bancal 3 · 10:35» o «No riegues: lluvia el jueves» de la ficha.

    Sale solo del consejo real de ``GET /api/parcels/{id}/irrigation``, que se calcula con la humedad
    de los sensores, las zonas dibujadas y la previsión. Se enseña únicamente cuando el consejo es
    una orden (``irrigate`` o ``skip``): con ``wait`` («aún no hace falta», «sin previsión», «sin
    zonas») no hay nada que decir y la ficha queda como estaba. Tampoco se enseña si algún sensor de
    humedad del suelo está sin señal: el consejo se apoyaría en una lectura vieja y no se riega a ciegas.

    Devuelve ``None`` o ``{"tipo": "regar"|"no_regar", "texto", "nota", "estimado"}`` (con ``litros`` si es «regar»). ``estimado`` es
    siempre verdadero: es una recomendación calculada, no una orden programada. ``nota`` avisa de
    depósitos justos.
    """
    if not riego or riego.get("action") not in ("irrigate", "skip"):
        return None
    if any(s["sensor"].get("type") == "humedad_suelo" and s.get("status") == "offline" for s in snaps):
        return None
    if riego["action"] == "skip":
        if lluvia_txt.startswith("Lluvia"):
            cuando = lluvia_txt[0].lower() + lluvia_txt[1:]
        else:
            f = riego.get("factors") or {}
            datos = [t for t in (
                f"{_num(f.get('rain_probability_pct'), '%')}" if f.get("rain_probability_pct") is not None else "",
                f"{_num(f.get('rain_mm_24h'), 'mm')}" if f.get("rain_mm_24h") is not None else "",
            ) if t]
            cuando = "lluvia prevista" + (f" ({', '.join(datos)})" if datos else "")
        return {"tipo": "no_regar", "texto": f"No riegues: {cuando}", "nota": "", "estimado": True}
    zonas = riego.get("zones") or []
    total = riego.get("total_liters") or sum(z.get("liters", 0) for z in zonas)
    if not zonas or total <= 0:
        return None
    inicio = min((_fecha(z.get("start_at")) for z in zonas if _fecha(z.get("start_at"))), default=None)
    partes = [f"{_dia(inicio, ahora) if inicio else 'Hoy'}: riega {_litros(total)} L"]
    partes.append(zonas[0].get("zone_name") or "la zona" if len(zonas) == 1 else f"{len(zonas)} zonas")
    if inicio:
        partes.append(f"{inicio.astimezone(ZONA):%H:%M}")
    nota = "" if riego.get("enough_water", True) else f"Depósitos justos: solo hay {_litros(riego.get('available_l') or 0)} L"
    return {"tipo": "regar", "texto": " · ".join(partes), "nota": nota, "estimado": True, "litros": int(round(float(total)))}


def _limites(snap: dict) -> tuple[float | None, float | None]:
    """Umbrales que mandan: los efectivos del snap (sensor o cultivo); sin ellos (API antigua), los del sensor."""
    sen = snap["sensor"]
    return (snap.get("effective_low", sen.get("threshold_low")), snap.get("effective_high", sen.get("threshold_high")))


def accion(snaps: list[dict], riego: dict | None, ahora: datetime, con_bloque: bool = False) -> dict:
    """Qué hacer en la finca: título, frase y tono (``alerta``/``sin_senal``/``ok``/``sin_datos``).

    Si falta agua y la API de riego aconseja regar, se usa su frase (litros y hora); si no, la
    frase se saca de los sensores. Con ``con_bloque`` la ficha ya enseña el bloque de riego aparte:
    aquí solo queda el dato del suelo, sin repetir litros ni hora.
    """
    fuera = [s for s in snaps if s.get("status") in ("LOW", "HIGH")]
    sin_senal = [s for s in snaps if s.get("status") == "offline"]
    if fuera:
        s = fuera[0]
        sensor, last = s["sensor"], s.get("last") or {}
        tipo, zona = sensor.get("type", ""), _zona(sensor)
        sitio = zona or "el suelo"  # «Regar Bancal 3» / «Regar el suelo»
        valor, unidad = last.get("value"), sensor.get("unit", "")
        bajo, alto = _limites(s)
        if s["status"] == "LOW":
            limite = f"mínimo {_num(bajo, unidad)}"
        else:
            limite = f"máximo {_num(alto, unidad)}"
        if tipo == "humedad_suelo" and s["status"] == "LOW":
            if riego and riego.get("action") == "irrigate" and riego.get("summary") and not con_bloque:
                return {"titulo": f"Regar {sitio}", "texto": riego["summary"], "tono": "alerta"}
            if con_bloque:
                return {"titulo": f"Regar {sitio}", "texto": f"El suelo está al {_num(valor, unidad)} ({limite}).", "tono": "alerta"}
            return {"titulo": f"Falta agua en {sitio}",
                    "texto": f"El suelo está al {_num(valor, unidad)} ({limite}). Revisa el riego.", "tono": "alerta"}
        nombre = NOMBRES_TIPO.get(tipo, tipo)
        alto_bajo = "baja" if s["status"] == "LOW" else "alta"
        return {"titulo": f"{nombre} {alto_bajo}" + (f" en {zona}" if zona else ""),
                "texto": f"Marca {_num(valor, unidad)} ({limite}).", "tono": "alerta"}
    if sin_senal:
        s = sin_senal[0]
        sensor, last = s["sensor"], s.get("last") or {}
        nombre = NOMBRES_TIPO.get(sensor.get("type", ""), "Sensor")
        cuanto = hace(last.get("timestamp"), ahora).removeprefix("hace ")
        desde = f" desde hace {cuanto}" if last.get("timestamp") else ""
        return {"titulo": f"{nombre} sin señal",
                "texto": f"{_el_sensor(sensor)[0].upper()}{_el_sensor(sensor)[1:]} no envía datos{desde}. Revísalo.",
                "tono": "sin_senal"}
    if not snaps or all(not s.get("last") for s in snaps):
        return {"titulo": "Esperando datos", "texto": "Los sensores aún no han enviado lecturas.", "tono": "sin_datos"}
    # Con todo en margen no se usa la frase larga del riego (podría citar otra humedad que los sensores):
    # el consejo, si es una orden, va aparte en su bloque (bloque_riego), con sus litros y su hora.
    return {"titulo": "Todo en margen.", "texto": "No hace falta hacer nada ahora.", "tono": "ok"}


def marca_riego(riego: dict | None, snaps: list[dict], bloque: dict | None) -> dict:
    """«Riego hoy» de la finca para la capa del mapa: ``estado`` (``regar``, ``no_regar`` o ``sin_dato``),
    los litros y el texto corto del marcador.

    No interpreta el consejo por su cuenta: parte del ``bloque`` que ya calculó :func:`bloque_riego` para
    la ficha, así que mapa y ficha dicen lo mismo de la misma finca (incluida la regla de no aconsejar
    con el sensor de suelo sin señal). Solo añade un caso que la ficha calla: ``wait`` («aún no hace
    falta») con humedad del suelo y previsión de verdad es «no regar»; sin alguna de las dos la API
    espera porque no puede decidir y eso es «sin dato», nunca «no regar».
    """
    sin = {"estado": "sin_dato", "litros": 0, "txt": "—"}
    if bloque and bloque["tipo"] == "regar":
        litros = bloque["litros"]
        return {"estado": "regar", "litros": litros, "txt": f"{_litros(litros)} L"}
    no_regar = {"estado": "no_regar", "litros": 0, "txt": "No regar"}
    if bloque:  # «skip»: llueve
        return no_regar
    if not riego or riego.get("action") != "wait":
        return sin
    if any(s["sensor"].get("type") == "humedad_suelo" and s.get("status") == "offline" for s in snaps):
        return sin
    factores = riego.get("factors") or {}
    hay_prevision = factores.get("rain_probability_pct") is not None or factores.get("rain_mm_24h") is not None
    return no_regar if factores.get("soil_moisture_pct") is not None and hay_prevision else sin


# ---------------------------------------------------------------------------------------- vista desde el sensor
# Lo que enseña la ficha de abajo de la «vista desde el sensor» del mapa (mapa.jsx): las tres cifras grandes (la
# lectura, el margen y desde cuándo está así) y la gráfica de las últimas 24 h con la franja del margen.
SERIE_PUNTOS = 48  # puntos de la gráfica: las lecturas de 24 h se resumen en medias de media hora

TEXTO_STATUS = {"LOW": "Por debajo del mínimo", "HIGH": "Por encima del máximo", "offline": "Sin señal", "ok": "En margen"}


def _corto(texto_hace: str) -> str:
    """«hace 42 min» → «42 min» (la etiqueta de debajo ya dice de qué es)."""
    return texto_hace.removeprefix("hace ")


def margen_sensor(bajo: float | None, alto: float | None, unidad: str) -> tuple[str, str]:
    """La segunda cifra de la ficha y su etiqueta: «25–60 %» / «margen», «25 %» / «mínimo»…"""
    if bajo is not None and alto is not None:
        return f"{_num(bajo)}–{_num(alto, unidad)}", "margen"
    if bajo is not None:
        return _num(bajo, unidad), "mínimo"
    if alto is not None:
        return _num(alto, unidad), "máximo"
    return "—", "sin margen"


def fuera_desde(lecturas: list[dict] | None, bajo: float | None, alto: float | None) -> datetime | None:
    """Cuándo empezó la racha de lecturas fuera de margen que sigue hasta ahora (None si la última está bien)."""
    serie = sorted(
        ((t, v) for r in lecturas or [] if (v := _valor(r)) is not None and (t := _fecha(r.get("timestamp")))),
        key=lambda x: x[0],
    )
    inicio = None
    for t, v in reversed(serie):
        if (bajo is not None and v < bajo) or (alto is not None and v > alto):
            inicio = t
        else:
            break
    return inicio


def _valor(r: dict) -> float | None:
    """El valor numérico de una lectura; None si falta o no es un número."""
    try:
        return None if r.get("value") is None else float(r["value"])
    except (TypeError, ValueError):
        return None


def _cubos_24h(lecturas: list[dict] | None, ahora: datetime) -> list[float | None] | None:
    """Una media cada media hora de las últimas 24 h (None donde el sensor no habló). None si no hay ninguna lectura
    utilizable dentro de la ventana."""
    inicio = ahora - timedelta(hours=HORAS_TIRA)
    paso = HORAS_TIRA * 3600 / SERIE_PUNTOS
    cubos: list[list[float]] = [[] for _ in range(SERIE_PUNTOS)]
    for r in lecturas or []:
        t, v = _fecha(r.get("timestamp")), _valor(r)
        if t is None or v is None or not (inicio <= t <= ahora):
            continue
        cubos[min(SERIE_PUNTOS - 1, int((t - inicio).total_seconds() // paso))].append(v)
    if not any(cubos):
        return None
    return [round(sum(c) / len(c), 2) if c else None for c in cubos]


def serie_sensor(lecturas: list[dict] | None, recientes: list[float] | None, ahora: datetime) -> list[float | None]:
    """Valores de la gráfica, de antiguo a reciente. Con lecturas de 24 h: una media cada media hora (None donde el
    sensor no habló, para que la línea se corte). Sin ellas (o sin ninguna dentro de las 24 h), las últimas lecturas
    que da el panel."""
    return _cubos_24h(lecturas, ahora) or [float(v) for v in recientes or [] if v is not None]


def sensor_mapa(snap: dict, estado: str, lecturas: list[dict] | None, ahora: datetime) -> dict:
    """Un sensor de la finca tal y como lo usan el mapa y la vista desde el sensor."""
    sen, last = snap["sensor"], snap.get("last") or {}
    unidad = sen.get("unit", "")
    bajo, alto = _limites(snap)
    margen, margen_lbl = margen_sensor(bajo, alto, unidad)
    if margen_lbl != "sin margen" and snap.get("threshold_source") in ("sensor", "cultivo"):
        margen_lbl += f" del {snap['threshold_source']}"  # de dónde sale el umbral que manda
    status = snap.get("status", "")
    cubos = _cubos_24h(lecturas, ahora)
    serie = cubos or [float(x) for x in snap.get("recent") or [] if x is not None]
    # Tercera cifra: desde cuándo está así.
    if estado == "alerta" and (t := fuera_desde(lecturas, bajo, alto)):
        dura, dura_lbl = _corto(hace(t.isoformat(), ahora)), "fuera de margen"
    elif estado == "sin_senal":
        dura, dura_lbl = (_corto(hace(last.get("timestamp"), ahora)) if last else "—"), "sin enviar datos"
    else:
        dura, dura_lbl = (_corto(hace(last.get("timestamp"), ahora)) if last else "—"), "última lectura"
    return {
        "id": sen.get("id", ""),
        "tipo": sen.get("type", ""),
        "nombre": _tipo_legible(sen),
        "zona": _zona(sen),
        "lat": sen.get("latitude"),
        "lon": sen.get("longitude"),
        "valor": last.get("value"),
        "valor_txt": _num(last.get("value"), unidad) if last else "—",
        "unidad": unidad,
        "bajo": bajo,
        "alto": alto,
        "estado": estado,
        "estado_txt": TEXTO_STATUS.get(status, "Esperando datos"),
        "margen": margen,
        "margen_lbl": margen_lbl,
        "dura": dura,
        "dura_lbl": dura_lbl,
        "serie": serie,
        "serie_24h": cubos is not None,  # «Últimas 24 h» o «Últimas lecturas»
    }


# ---------------------------------------------------------------------------------------- finca
def finca(
    parcela: dict, detalle: dict | None, panel: dict | None, riego: dict | None, ahora: datetime,
    lecturas: dict[str, list[dict]] | None = None, historico: dict[str, list[dict]] | None = None, rango: str = "24h",
) -> dict:
    """La tarjeta de una parcela, lista para pintar y para el mapa.

    ``lecturas`` (sensor → lecturas de 24 h) alimenta la gráfica de cada sensor; ``historico`` (sensor →
    tramos de ``/history`` del ``rango``) alimenta la franja: sin él, la franja sale vacía.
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
        # Texto de ayuda de cada punto: primero lo que entiende el agricultor; el código del sensor, al final.
        zona = _zona(sen)
        puntos.append({"estado": e, "titulo": " · ".join(t for t in (nombre, zona, valor, sen.get("id", "")) if t)})

    crit = {"nombre": "", "valor": "—", "alerta": False, "puntos": "", "umbral_y": -1, "hueco": "", "desde": ""}
    if critico:
        sen, last = critico["sensor"], critico.get("last") or {}
        callado = obsoleto(critico, ahora)
        crit = {
            "desde": desde_txt(last.get("timestamp"), ahora) if callado else "",
            "nombre": NOMBRES_TIPO.get(sen.get("type", ""), sen.get("type", "")),
            "valor": _num(last.get("value"), sen.get("unit", "")) if last else "—",
            "alerta": critico.get("status") in ("LOW", "HIGH"),
            **spark(critico.get("recent") or [], *_limites(critico), hueco=callado),
        }

    def ultimo(tipo: str) -> float | None:
        for s in snaps:
            if s["sensor"].get("type") == tipo and s.get("last"):
                return float(s["last"]["value"])
        return None

    deposito = ultimo("nivel_deposito")
    ultima = max((s["last"]["timestamp"] for s in snaps if s.get("last")), default=None, key=lambda t: _fecha(t) or ahora)
    boundary = (detalle or {}).get("boundary")
    sensores_mapa = [sensor_mapa(s, e, (lecturas or {}).get(s["sensor"].get("id", "")), ahora) for s, e in zip(snaps, estados)]
    lluvia_txt = lluvia((panel or {}).get("weather"), ahora)
    bloque = bloque_riego(riego, snaps, lluvia_txt, ahora) if parcela.get("is_active", True) else None
    hacer = accion(snaps, riego, ahora, con_bloque=bool(bloque and bloque["tipo"] == "regar"))
    aviso = _sensor_aviso(snaps)
    franja = tira([s["sensor"] for s in snaps], historico, ahora, rango) if historico is not None else []
    hoy_riego = marca_riego(riego if parcela.get("is_active", True) else None, snaps, bloque)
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
        "spark_hueco": crit["hueco"],
        "sin_datos_desde": crit["desde"],  # «las 09:30»; vacío si el sensor del dato grande habla
        "accion_titulo": hacer["titulo"],
        "accion_texto": hacer["texto"],
        "accion_tono": hacer["tono"],
        # el sensor del aviso (el mismo que usa la acción): de qué tipo es y qué le pasa, para la guía
        "aviso_tipo": (aviso or {}).get("sensor", {}).get("type", ""),
        "aviso_estado": (aviso or {}).get("status", ""),
        "aviso_zona": _zona((aviso or {}).get("sensor", {})),
        "humedad": ultimo("humedad_suelo"),
        "deposito": deposito,
        "deposito_txt": f"Depósito · {_num(deposito, '%')}" if deposito is not None else "",
        "lluvia_txt": lluvia_txt,
        "riego_tipo": bloque["tipo"] if bloque else "",  # «regar», «no_regar» o vacío (no se enseña)
        "riego_txt": bloque["texto"] if bloque else "",
        "riego_nota": bloque["nota"] if bloque else "",
        "hace_txt": hace(ultima, ahora),
        "en_aviso": False,  # lo pone etiquetar_aviso() con todas las fincas a la vista
        "sin_senal_txt": texto_sin_senal(estados.count("sin_senal"), len(snaps)),
        "sensores": sensores_mapa,
        "tira": franja,
        "tira_vacia": all(t["estado"] == "sin_datos" for t in franja),  # ninguna lectura en el rango (o aún sin pedir)
        "riego_marca": hoy_riego["estado"],
        "riego_marca_litros": hoy_riego["litros"],
        "riego_marca_txt": hoy_riego["txt"],
        # permiso del usuario en ESTA finca (lo calcula la API según su rol en el grupo de la finca)
        "puede_editar": bool(parcela.get("puede_editar", False)),
        "mi_rol": parcela.get("mi_rol", ""),
        "grupo_nombre": parcela.get("grupo_nombre") or "",
        "tareas": tareas(parcela.get("name", ""), int(parcela["id"]), panel, riego, bool(parcela.get("puede_editar", False))),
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


def opciones_cultivo(fincas: list[dict], estado: str = "todas", texto: str = "", cultivo: str = "") -> list[dict]:
    """Las filas del selector de cultivo: «Todos» y cada cultivo con su número de fincas.

    El recuento aplica el filtro de estado y la búsqueda pero **no** el de cultivo (si no, al elegir uno los demás
    saldrían a cero y no se sabría qué hay). Cada fila: ``valor`` (lo que recibe ``poner_cultivo``), ``nombre``,
    ``n`` y ``marcada``.
    """
    base = filtrar(fincas, estado, "", texto)
    nombres = sorted({f["cultivo"] for f in fincas if f["cultivo"]}, key=str.lower)
    filas = [{"valor": "todos", "nombre": "Todos", "n": len(base), "marcada": not cultivo}]
    for c in nombres:
        filas.append({
            "valor": c, "nombre": c.capitalize(),
            "n": sum(f["cultivo"].lower() == c.lower() for f in base),
            "marcada": c.lower() == (cultivo or "").lower(),
        })
    return filas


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


# ---------------------------------------------------------------------------------------- aviso de sin señal
AVISO_MIN_SENSORES = 3  # una finca «apagada» tiene al menos 3 sensores sin señal…
AVISO_MIN_FRACCION = 0.5  # …o la mitad de los suyos


def finca_apagada(f: dict) -> bool:
    """¿Tantos sensores callados que parece un fallo común (pasarela, baterías) y no un sensor suelto?"""
    n, total = f.get("n_sin_senal", 0), f.get("n_sensores", 0)
    return bool(f.get("activa", True)) and n > 0 and (n >= AVISO_MIN_SENSORES or n / total >= AVISO_MIN_FRACCION)


def etiquetar_aviso(fincas: list[dict]) -> None:
    """Marca ``en_aviso`` en las fincas cubiertas por el aviso único: su ficha no repite el mensaje largo."""
    for f in fincas:
        f["en_aviso"] = finca_apagada(f)


def aviso_sin_senal(fincas: list[dict]) -> dict:
    """El aviso único de arriba del panel: ``{"hay", "sensores", "fincas", "texto"}``.

    Cuenta los sensores sin señal de las fincas «apagadas» (ver :func:`finca_apagada`). Sin ninguna
    finca así, ``hay`` es falso y no se pinta nada.
    """
    afectadas = [f for f in fincas if finca_apagada(f)]
    sensores = sum(f["n_sin_senal"] for f in afectadas)
    if not afectadas:
        return {"hay": False, "sensores": 0, "fincas": 0, "texto": ""}
    uno, una = sensores == 1, len(afectadas) == 1
    texto = (
        f"{sensores} sensor{'' if uno else 'es'} sin señal en {len(afectadas)} finca{'' if una else 's'}: "
        "revisa la pasarela o las baterías"
    )
    return {"hay": True, "sensores": sensores, "fincas": len(afectadas), "texto": texto}


def texto_sin_senal(n: int, total: int) -> str:
    """Línea discreta de una ficha cubierta por el aviso: «5 de 7 sensores sin señal»."""
    if total <= 1:
        return "Sensor sin señal"
    return f"{n} de {total} sensores sin señal"


# ---------------------------------------------------------------------------------------- 24 horas
HORAS_TIRA = 24
CERCA = 0.10  # «cerca del margen»: a menos de un 10 % del rango del umbral
TEXTO_HORA = {
    "ok": "en margen",
    "cerca": "cerca del margen",
    "alerta": "fuera de margen",
    "sin_senal": "algún sensor callado",
    "sin_datos": "sin lecturas",
}
PESO_HORA = {"alerta": 0, "cerca": 1, "ok": 2}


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


CASILLAS_TIRA = 24  # siempre 24: parcelas.js y mapa.jsx cuentan con ellas; cada una dura 1 h, 7 h o 30 h
RANGOS_TIRA = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}
TEXTO_RANGO_TIRA = {"24h": "24 horas", "7d": "7 días", "30d": "30 días"}
# Duración de los tramos de ``/history`` en cada rango (la API no la repite en cada punto).
TRAMO_TIRA = {"24h": timedelta(minutes=10), "7d": timedelta(hours=1), "30d": timedelta(hours=6)}
# Marcas bajo la franja: se reparten con space-between, así que van equiespaciadas.
MARCAS_TIRA = {
    "24h": ["hace 24 h", "hace 12 h", "ahora"],
    "7d": [*(f"hace {d} d" for d in range(7, 0, -1)), "ahora"],
    "30d": ["hace 30 d", "hace 20 d", "hace 10 d", "ahora"],
}
DIAS_CORTOS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")
MESES_CORTOS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def tira(sensores: list[dict], historico: dict[str, list[dict]], ahora: datetime, rango: str = "24h") -> list[dict]:
    """La finca en 24 casillas a lo largo de ``rango`` (24 h, 7 d o 30 d), de la más antigua a la actual.

    ``sensores``: los de la finca (como los da la API); ``historico``: id del sensor → ``points`` de
    ``GET /api/sensors/{id}/history?range=``. Un rango desconocido cuenta como «24h».

    Cada casilla toma el peor estado de sus sensores, mirando el mínimo y el máximo de cada tramo. Si en
    ella no habla ninguno, «sin lecturas»; si hablan unos sí y otros no, «algún sensor callado».

    Cada casilla lleva además ``hm`` (cuándo empieza, en hora local), ``cuando`` (el texto corto del viaje
    en el tiempo) y ``dato`` (la media del sensor que peor estaba, ponderada por ``count``, «18 %»; vacío
    si no hubo lecturas).
    """
    rango = rango if rango in RANGOS_TIRA else "24h"
    inicio, paso = ahora - RANGOS_TIRA[rango], RANGOS_TIRA[rango] / CASILLAS_TIRA
    # casilla → sensor → tramos (estado, media, nº de lecturas)
    cubos: list[dict[str, list[tuple[str, float, int]]]] = [{} for _ in range(CASILLAS_TIRA)]
    for sen in sensores:
        sid, bajo, alto = sen.get("id", ""), sen.get("threshold_low"), sen.get("threshold_high")
        for p in historico.get(sid) or []:
            t = _fecha(p.get("time"))
            if t is None or not (inicio - TRAMO_TIRA[rango] <= t <= ahora) or p.get("min") is None or p.get("max") is None:
                continue
            i = max(0, min(CASILLAS_TIRA - 1, int((t - inicio) / paso)))
            estado = min((_estado_valor(p["min"], bajo, alto), _estado_valor(p["max"], bajo, alto)), key=PESO_HORA.get)
            media = p["avg"] if p.get("avg") is not None else (p["min"] + p["max"]) / 2
            cubos[i].setdefault(sid, []).append((estado, float(media), p.get("count") or 1))
    por_id = {sen.get("id", ""): sen for sen in sensores}
    casillas = []
    for i, cubo in enumerate(cubos):
        dato = ""
        if not cubo:
            estado = "sin_datos"
        else:
            peores = {sid: min((e for e, _, _ in tr), key=PESO_HORA.get) for sid, tr in cubo.items()}
            estado = min(peores.values(), key=PESO_HORA.get)
            peor = estado  # el dato es el del primer sensor que está en el peor estado de la casilla
            if estado != "alerta" and len(cubo) < len(sensores):
                estado = "sin_senal"
            sid = next(k for k, e in peores.items() if e == peor)
            media = sum(m * n for _, m, n in cubo[sid]) / sum(n for _, _, n in cubo[sid])
            dato = _num(media, por_id[sid].get("unit", ""))
        local = (inicio + paso * i).astimezone(ZONA)
        if rango == "24h":
            hm = local.strftime("%H:%M")
            hace_h = CASILLAS_TIRA - 1 - i
            cuando = "La última hora" if hace_h == 0 else f"Hace {hace_h + 1} h"
            titulo = f"{cuando} ({hm}): {TEXTO_HORA[estado]}"
        else:
            hm = f"{DIAS_CORTOS[local.weekday()]} {local:%H:%M}" if rango == "7d" else f"{local.day} {MESES_CORTOS[local.month - 1]}"
            cuando = hm
            titulo = f"{hm}: {TEXTO_HORA[estado]}"
        casillas.append({"estado": estado, "titulo": titulo + (f" · {dato}" if dato else ""), "hm": hm, "cuando": cuando, "dato": dato})
    return casillas


# ---------------------------------------------------------------------------------------- hoy toca
def _tarea_texto(tipo_alerta: str, sensor: dict, riego: dict | None) -> tuple[str, str]:
    """(qué hacer, cuándo) para una alerta abierta."""
    tipo = sensor.get("type", "")
    zona = _zona(sensor)
    sitio = zona or "el suelo"
    if tipo_alerta == "OFFLINE":
        return f"Revisar {_el_sensor(sensor)}", "hoy: no envía datos"
    if tipo == "humedad_suelo" and tipo_alerta == "LOW":
        if riego and riego.get("action") == "irrigate" and riego.get("summary"):
            return f"Regar {sitio}", riego["summary"]
        return f"Regar {sitio}", "hoy: el suelo está por debajo del mínimo"
    if tipo == "humedad_suelo":
        return f"Revisar si hay encharcamiento en {zona or 'el suelo'}", "hoy: el suelo está por encima del máximo"
    if tipo == "nivel_deposito" and tipo_alerta == "LOW":
        return f"Rellenar {zona or 'el depósito'}", "hoy: el depósito está bajo"
    nombre = NOMBRES_TIPO.get(tipo, tipo).lower()
    return f"Vigilar la {nombre}" + (f" en {zona}" if zona else ""), "hoy: " + ("por debajo del mínimo" if tipo_alerta == "LOW" else "por encima del máximo")


def _categoria(a: dict, sensor: dict) -> str:
    """Qué agrupa a las alertas de una finca: todas las de sensores callados juntas y, de las demás, las del
    mismo tipo de sensor (humedad del suelo, temperatura…)."""
    return "sin_senal" if a.get("type") == "OFFLINE" else f"fuera:{sensor.get('type', '')}"


def _plural(n: int, uno: str, varios: str) -> str:
    return f"{n} {uno if n == 1 else varios}"


def armar_tarea(t: dict) -> dict:
    """Rellena lo que se deriva de las alertas de una tarea (``t["alertas"]``): recuento, ``hecha``, texto y detalle.

    Una tarea con varias alertas se cuenta en bloque («5 sensores sin señal»); con una, lleva el texto concreto
    de esa alerta. Está *hecha* cuando todas sus alertas están leídas. Se vuelve a llamar al marcarlas.
    """
    alertas = t["alertas"]
    n = len(alertas)
    pend = sum(not a["hecha"] for a in alertas)
    t.update(n=n, pendientes=pend, hecha=pend == 0, alerta_id=min(a["id"] for a in alertas))
    if n == 1:
        t["texto"], t["cuando"] = f"{alertas[0]['texto']} · {t['finca']}", alertas[0]["cuando"]
    elif t["tono"] == "sin_senal":
        t["texto"] = f"{t['finca']} · {_plural(n, 'sensor sin señal', 'sensores sin señal')}"
        t["cuando"] = "hoy: revisa la pasarela o las baterías"
    else:
        t["texto"] = f"{t['finca']} · {t['nombre_tipo']} fuera de margen ({n})"
        t["cuando"] = f"hoy: {n} avisos sin leer" if pend == n else f"hoy: {_plural(pend, 'aviso', 'avisos')} sin leer de {n}"
    return t


def tareas(nombre_finca: str, finca_id: int, panel: dict | None, riego: dict | None, puede_editar: bool = False) -> list[dict]:
    """«Hoy toca»: las alertas activas de la finca, agrupadas por tipo (una tarea por grupo).

    Una tarea agrupada se tacha de golpe: marca como leídas todas sus alertas (``alertas``: id, hecha…).
    """
    snaps = {s["sensor"]["id"]: s["sensor"] for s in (panel or {}).get("sensors") or []}
    grupos: dict[str, dict] = {}
    for a in (panel or {}).get("alerts") or []:
        if a.get("resolved_at"):
            continue
        sensor = snaps.get(a.get("sensor_id"), {"id": a.get("sensor_id", "")})
        texto, cuando = _tarea_texto(a.get("type", ""), sensor, riego)
        cat = _categoria(a, sensor)
        g = grupos.setdefault(cat, {
            "clave": f"{finca_id}:{cat}",
            "finca_id": finca_id,
            "finca": nombre_finca,
            "puede": puede_editar,  # ¿puede el usuario tacharla? Lo decide su finca, no el rol de la cuenta
            "tono": "sin_senal" if a.get("type") == "OFFLINE" else "alerta",
            "nombre_tipo": NOMBRES_TIPO.get(sensor.get("type", ""), sensor.get("type", "sensor")).lower(),
            "alertas": [],
        })
        g["alertas"].append({"id": int(a["id"]), "hecha": bool(a.get("acknowledged")), "texto": texto, "cuando": cuando})
    return [armar_tarea(g) for g in grupos.values()]


def ordenar_tareas(lista: list[dict]) -> list[dict]:
    """Pendientes primero; dentro, fuera de margen antes que sin señal, y las de más avisos antes."""
    return sorted(lista, key=lambda t: (t["hecha"], t["tono"] != "alerta", -t["n"], t["texto"].lower()))


def marcar_alertas(fincas: list[dict], ids: set[int], hecha: bool) -> None:
    """Pone ``hecha`` a las alertas con esos ids en las tareas de todas las fincas y recalcula las tareas."""
    for f in fincas:
        for t in f.get("tareas", []):
            if any(a["id"] in ids for a in t["alertas"]):
                for a in t["alertas"]:
                    if a["id"] in ids:
                        a["hecha"] = hecha
                armar_tarea(t)


def texto_pastilla(tareas_: list[dict]) -> str:
    """«3 tareas · 14 avisos»; con algo tachado, «2 de 3 por hacer · 9 avisos»; sin nada, «Nada pendiente»."""
    if not tareas_:
        return "Nada pendiente"
    pendientes = [t for t in tareas_ if not t["hecha"]]
    if not pendientes:
        return "Todo hecho"
    avisos = _plural(sum(t["pendientes"] for t in pendientes), "aviso", "avisos")
    if len(pendientes) == len(tareas_):
        return f"{_plural(len(tareas_), 'tarea', 'tareas')} · {avisos}"
    return f"{len(pendientes)} de {len(tareas_)} por hacer · {avisos}"


# ---------------------------------------------------------------------------------------- guía de Demetreo
# «Demetreo, enséñame los avisos»: la mascota recorre una a una las fincas con algún aviso, de la más urgente a la
# menos, y en cada una cuenta qué pasa y qué hacer con los datos de su tarjeta. Al final, un paso de cierre.
ANIMO_GUIA = {"alerta": "alerta", "sin_senal": "perdido"}  # cara de Demetreo (mascota.js); el cierre, «ok»


# Lo que la guía añade a la ficha: por qué importa el aviso y qué hacer, paso a paso, según el tipo de sensor y lo
# que le pasa (LOW: por debajo del margen, HIGH: por encima, offline: sin señal). {cultivo} y {sitio} se rellenan
# con los de la finca. Son consejos generales de campo, no un diagnóstico: el técnico manda.
CONSEJOS: dict[tuple[str, str], dict[str, Any]] = {
    ("humedad_suelo", "LOW"): {
        "porque": "Con el suelo seco, el {cultivo} deja de crecer y, si además hace calor, puede tirar flor y fruto.",
        "pasos": ["Comprueba que el goteo de {sitio} riega: goteros, filtro y presión.",
                  "Riega hoy, mejor a primera hora o al atardecer.",
                  "Vuelve a mirar el sensor en un par de horas."],
    },
    ("humedad_suelo", "HIGH"): {
        "porque": "Con el suelo encharcado las raíces se ahogan y aparecen hongos; el aguacate lo sufre mucho.",
        "pasos": ["Para o retrasa el próximo riego.",
                  "Busca una fuga o un gotero que se haya quedado abierto en {sitio}.",
                  "Mira que el agua drena y no se queda en charcos."],
    },
    ("temperatura", "HIGH"): {
        "porque": "Con tanto calor el {cultivo} pierde agua muy rápido y la fruta se puede quemar.",
        "pasos": ["Si es invernadero, abre la ventilación o pon el sombreo.",
                  "Asegúrate de que el riego llega: el calor seca antes el suelo.",
                  "Deja podas y tratamientos para cuando refresque."],
    },
    ("temperatura", "LOW"): {
        "porque": "El frío frena el {cultivo} y, cerca de 0 °C, puede helar brotes y fruta.",
        "pasos": ["Si puede helar, riega antes de la noche: el suelo húmedo guarda el calor.",
                  "Cierra el invernadero o cubre las plantas jóvenes.",
                  "Vigila la temperatura de madrugada."],
    },
    ("humedad_ambiente", "HIGH"): {
        "porque": "Con tanta humedad en el aire salen hongos en hojas y fruta.",
        "pasos": ["Ventila: abre las ventanas si es invernadero.",
                  "No riegues por aspersión hasta que baje.",
                  "Revisa hojas y frutos por si salen manchas."],
    },
    ("humedad_ambiente", "LOW"): {
        "porque": "Con el aire tan seco el {cultivo} transpira de más y se estresa aunque el suelo esté bien.",
        "pasos": ["Comprueba que el suelo tiene agua suficiente.",
                  "En invernadero, sombrea en las horas centrales."],
    },
    ("luminosidad", "LOW"): {
        "porque": "Con poca luz la planta hace menos fotosíntesis y crece menos.",
        "pasos": ["Si es invernadero, limpia la cubierta o quita el sombreo.",
                  "Si es un día nublado, no hace falta hacer nada: vigílalo unos días."],
    },
    ("luminosidad", "HIGH"): {
        "porque": "Tanta luz directa puede quemar hojas y fruta.",
        "pasos": ["Pon malla de sombreo en las horas centrales.",
                  "Asegúrate de que el riego llega."],
    },
    ("nivel_deposito", "LOW"): {
        "porque": "Si el depósito se vacía, el riego se para sin avisar.",
        "pasos": ["Rellena el depósito o abre la toma de agua.",
                  "Comprueba que la bomba no se ha quedado en seco."],
    },
    ("nivel_deposito", "HIGH"): {
        "porque": "El depósito está casi lleno y puede rebosar.",
        "pasos": ["Cierra la entrada de agua.",
                  "Revisa la boya o el sensor de nivel."],
    },
}
CONSEJO_SIN_SENAL: dict[str, Any] = {
    "porque": "Mientras {el_sensor} no envíe datos no sabrás si {lo_que_mide} está bien; el resto de la finca sigue vigilado.",
    "pasos": ["Mira si tiene batería y la luz encendida.",
              "Comprueba que no se ha soltado ni lo tapan tierra, agua o ramas.",
              "Si en una hora sigue sin enviar, avisa al técnico."],
}


def consejo(f: dict) -> dict[str, Any]:
    """Por qué importa el aviso de la finca y qué hacer (``porque`` y ``pasos``); vacío si no hay aviso."""
    tipo, estado = f.get("aviso_tipo", ""), f.get("aviso_estado", "")
    cultivo = f.get("cultivo") or "cultivo"
    sitio = f.get("aviso_zona") or "la finca"
    if estado == "offline":
        sensor = {"type": tipo, "description": f.get("aviso_zona", "")}
        base, datos = CONSEJO_SIN_SENAL, {"el_sensor": _el_sensor(sensor),
                                         "lo_que_mide": f"la {NOMBRES_TIPO.get(tipo, 'medida').lower()}"}
    else:
        base, datos = CONSEJOS.get((tipo, estado)), {}
        if not base:
            return {"porque": "", "pasos": []}
    datos.update(cultivo=cultivo, sitio=sitio)
    pasos = list(base["pasos"])
    if (tipo, estado) == ("humedad_suelo", "LOW") and f.get("riego_tipo") == "regar" and f.get("riego_txt"):
        pasos[1] = f["riego_txt"]  # con orden de riego de la API, sus litros y su hora en vez del consejo general
    return {"porque": base["porque"].format(**datos), "pasos": [p.format(**datos) for p in pasos]}


def pendientes(f: dict) -> list[int]:
    """Los ids de las alertas de «Hoy toca» de la finca que aún no están tachadas."""
    return [a["id"] for t in f.get("tareas", []) for a in t["alertas"] if not a["hecha"]]


def fincas_guia(fincas: list[dict]) -> list[int]:
    """Los ids de las fincas que enseña la guía: activas, fuera de margen o sin señal, por urgencia."""
    return [f["id"] for f in ordenar(fincas) if f["activa"] and f["estado"] in ANIMO_GUIA]


PASOS_BIENVENIDA = [
    {"zona": "buscador", "titulo": "Busca tu finca",
     "texto": "Escribe el nombre de una finca o de un cultivo y te llevo a ella.",
     "extra": "Pulsa / para ir directo al buscador."},  # solo con teclado: en táctil se oculta por CSS
    {"zona": "capas", "titulo": "Cambia lo que ves en el mapa",
     "texto": "Con las capas el mapa pinta la humedad, los depósitos, el riego… Elige la que te interese."},
    {"zona": "franja", "titulo": "Cómo estuvo cada finca",
     "texto": "La franja de abajo enseña las últimas horas de cada finca. Con «Reproducir» las ves pasar en el mapa."},
    {"zona": "hoy", "titulo": "Lo que toca hoy",
     "texto": "«Hoy toca» junta en un sitio lo que hay que hacer hoy. Tacha lo que ya hayas hecho."},
]


def paso_bienvenida(i: int) -> dict[str, Any] | None:
    """El paso ``i`` del recorrido de bienvenida de Demetreo, o ``None`` si ``i`` está fuera de rango."""
    total = len(PASOS_BIENVENIDA)
    if not 0 <= i < total:
        return None
    return {"extra": "", **PASOS_BIENVENIDA[i], "etiqueta": f"Paso {i + 1} de {total}", "primero": i == 0, "ultimo": i == total - 1}


def entra_bienvenida(vista_previa: str, query: dict, guia_activa: bool) -> bool:
    """¿Se abre la bienvenida al entrar? Siempre con ``?bienvenida=1``; si no, solo la primera vez y sin guía."""
    if query.get("bienvenida") == "1":
        return True
    return vista_previa != "1" and "guia" not in query and not guia_activa


def burbuja_guia(fincas: list[dict]) -> dict[str, Any]:
    """La burbuja de Demetreo sobre la franja de 24 h, que invita a empezar la guía.

    ``hay`` es falso si no hay avisos (no se pinta). ``nombre`` y ``titulo`` son de la finca más urgente;
    ``boton``, el texto del botón según cuántas fincas hay que mirar.
    """
    ids = fincas_guia(fincas)
    if not ids:
        return {"hay": False, "nombre": "", "titulo": "", "boton": ""}
    f = next(x for x in fincas if x["id"] == ids[0])
    n = len(ids)
    return {
        "hay": True,
        "nombre": f["nombre"],
        "titulo": f["accion_titulo"],
        "boton": "Enséñamelo" if n == 1 else f"Enséñame las {n}",
    }


def _ademas(f: dict) -> str:
    """«Además, 2 sensores más fuera de margen y 1 sin señal.»: lo que no cabe en la frase principal."""
    partes = []
    if f["n_fuera"] > 1:
        partes.append(f"{_plural(f['n_fuera'] - 1, 'sensor más', 'sensores más')} fuera de margen")
    if f["estado"] == "alerta" and f["n_sin_senal"]:
        partes.append(f"{f['n_sin_senal']} sin señal")
    elif f["estado"] == "sin_senal" and f["n_sin_senal"] > 1:
        partes.append(f"{_plural(f['n_sin_senal'] - 1, 'sensor más', 'sensores más')} sin señal")
    return f"Además, {' y '.join(partes)}." if partes else ""


def paso_guia(
    fincas: list[dict], ids: list[int], paso: int, hechas: list[int] | None = None,
) -> dict[str, Any]:
    """Lo que dice Demetreo en el paso ``paso`` de la guía (``ids``: las fincas de :func:`fincas_guia`).

    Los pasos ``0 … len(ids) - 1`` son las fincas; ``len(ids)`` es el cierre. Los datos se leen de las tarjetas
    actuales, así que si una finca vuelve al margen durante la guía, Demetreo lo dice. ``hechas``: las fincas que ya
    se dieron por hechas en esta guía. Claves: ``id`` (0 en el cierre), ``animo``, ``etiqueta`` («Aviso 1 de 3 ·
    Fuera de margen»), ``nombre``, ``titulo``, ``texto``, ``porque``, ``pasos``, ``riego``, ``ademas``, ``puntos``
    (uno por paso, con ``activo`` y ``hecha``), ``primero``, ``cierre``, ``total``, ``puede_hecho`` (hay tareas que
    tachar y el usuario puede editar la finca del paso) y ``hecha`` (esta finca ya se dio por hecha).
    """
    hechas = hechas or []
    total = len(ids)
    paso = max(0, min(paso, total))
    puntos = [{"activo": i == paso, "hecha": i < total and ids[i] in hechas} for i in range(total + 1)] if total else []
    base = {"id": 0, "riego": "", "ademas": "", "porque": "", "pasos": [], "puntos": puntos, "primero": paso == 0,
            "total": total, "puede_hecho": False, "hecha": False}
    por_id = {f["id"]: f for f in fincas}
    if paso == total:
        if not total:
            return {**base, "animo": "ok", "etiqueta": "Guía", "nombre": "Hoy todo está en margen 🌱",
                    "titulo": "", "texto": "No hay ninguna finca con avisos. Vuelve cuando quieras.", "cierre": True}
        n = len([i for i in ids if i in hechas])
        if n == total:
            texto = ("Has resuelto el aviso de hoy." if total == 1 else f"Has resuelto los {total} avisos de hoy.") + \
                " Si vuelve a pasar algo, te aviso."
            nombre = "¡Todo hecho!"
        elif n:
            texto = f"Has resuelto {n} de {total} avisos de hoy. Lo que queda está en «Hoy toca»."
            nombre = "Eso es todo por ahora"
        else:
            vistas = "la finca" if total == 1 else f"las {total} fincas"
            texto = f"Ya has visto {vistas} con avisos. Cuando lo arregles, márcalo en «Hoy toca»."
            nombre = "Eso es todo por ahora"
        return {**base, "animo": "ok", "etiqueta": "Fin de la guía", "nombre": nombre, "titulo": "", "cierre": True,
                "texto": texto}
    f = por_id.get(ids[paso])
    etiqueta = f"Aviso {paso + 1} de {total}"
    if not f:  # se ha dado de baja o ya no se ve: Demetreo no se inventa nada
        return {**base, "animo": "perdido", "etiqueta": etiqueta, "nombre": "Esta finca ya no está",
                "titulo": "", "texto": "Pasa a la siguiente.", "cierre": False}
    return {
        **base,
        "id": f["id"],
        "animo": ANIMO_GUIA.get(f["estado"], "ok"),
        "etiqueta": f"{etiqueta} · {f['estado_txt']}",
        "nombre": f["nombre"],
        "titulo": f["accion_titulo"].rstrip("."),
        "texto": f["accion_texto"],
        # el riego va como paso de «qué hacer» cuando falta agua; si no, en su línea aparte
        "riego": f["riego_txt"] if f.get("riego_tipo") == "regar" and f.get("aviso_tipo") != "humedad_suelo" else "",
        "ademas": _ademas(f),
        **consejo(f),
        "puede_hecho": f.get("puede_editar", False) and bool(pendientes(f)) and f["id"] not in hechas,
        "hecha": f["id"] in hechas,
        "cierre": False,
    }
