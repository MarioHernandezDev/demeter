"""Cálculos del panel de una parcela: de las respuestas de la API a lo que se pinta.

Son funciones puras (sin Reflex ni red) para poder probarlas sin servidor
(``tests/test_parcela_vista.py``). ``demeter/state/parcela.py`` las llama al cargar datos y
guarda el resultado en el estado; la página solo pinta.

Convenciones:
- Las fechas llegan en UTC (ISO 8601) y se muestran en la hora de la finca (Europe/Madrid).
- Los números se escriben a la española: coma decimal y punto en los miles (2.400).
"""

from __future__ import annotations

import csv
import dataclasses
import io
from datetime import date, datetime, timedelta, timezone
from typing import Any, Iterable
from zoneinfo import ZoneInfo

from demeter.state.types import (
    SensorHistory,
    SensorPrediction,
    SensorSnapshot,
    SensorStatus,
    Trend,
)
from demeter.theme import estado_sensor

ZONA = ZoneInfo("Europe/Madrid")

NOMBRES_TIPO: dict[str, str] = {
    "temperatura": "Temperatura",
    "humedad_suelo": "Humedad del suelo",
    "luminosidad": "Luminosidad",
    "humedad_ambiente": "Humedad ambiente",
    "nivel_deposito": "Nivel del depósito",
    "ph": "pH del suelo",
}

# Decimales con los que se muestra cada tipo (la temperatura se lee con una cifra decimal).
DECIMALES: dict[str, int] = {"temperatura": 1, "ph": 1}

# Escala de la barra «dónde está el valor respecto a su margen». No es el rango físico del
# sensor (demeter/api/ranges.py), sino el que tiene sentido ver en una finca.
ESCALA: dict[str, tuple[float, float]] = {
    "temperatura": (0, 45),
    "humedad_suelo": (0, 100),
    "humedad_ambiente": (0, 100),
    "nivel_deposito": (0, 100),
    "luminosidad": (0, 110),
    "ph": (0, 14),  # la escala entera del pH: así la barra no queda aplastada en un extremo
}

TEXTO_TENDENCIA: dict[str, str] = {
    Trend.RISING.value: "Subiendo",
    Trend.FALLING.value: "Bajando",
    Trend.STABLE.value: "Estable",
}

DIAS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


# ---------------------------------------------------------------- formato
def num(valor: float | None, decimales: int = 0) -> str:
    """``2400 → "2.400"``, ``23.72 → "23,7"`` (con 1 decimal). ``None → "—"``."""
    if valor is None:
        return "—"
    texto = f"{valor:,.{decimales}f}"  # 2,400.5
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


def decimales(tipo: str) -> int:
    return DECIMALES.get(tipo, 0)


def nombre_tipo(tipo: str) -> str:
    return NOMBRES_TIPO.get(tipo, tipo.replace("_", " ").capitalize())


def nombre_propio(tipo: str, descripcion: str | None) -> str:
    """El nombre que se le puso al sensor, o ``""`` si no tiene: vacío o igual que su tipo («Humedad del suelo»),
    que no distingue a un sensor de otro del mismo tipo."""
    texto = (descripcion or "").strip()
    return "" if texto.casefold() == nombre_tipo(tipo).casefold() else texto


def local(iso: str) -> datetime | None:
    """Texto ISO 8601 (UTC) → fecha en la hora de la finca. ``None`` si no se entiende."""
    if not iso:
        return None
    try:
        fecha = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if fecha.tzinfo is None:
        fecha = fecha.replace(tzinfo=timezone.utc)
    return fecha.astimezone(ZONA)


def hora(iso: str) -> str:
    """``"11:02"`` en la hora de la finca."""
    fecha = local(iso)
    return fecha.strftime("%H:%M") if fecha else ""


def fecha_corta(iso: str) -> str:
    """``"16/11 11:02"``."""
    fecha = local(iso)
    return f"{fecha.day}/{fecha.month} {fecha:%H:%M}" if fecha else ""


def cuando(iso: str, ahora: datetime | None = None) -> str:
    """``"hoy a las 15:00"``, ``"mañana a las 03:00"`` o ``"el 18/11 a las 09:00"``."""
    fecha = local(iso)
    if fecha is None:
        return ""
    hoy = (ahora or datetime.now(timezone.utc)).astimezone(ZONA).date()
    dias = (fecha.date() - hoy).days
    dia = "hoy" if dias == 0 else "mañana" if dias == 1 else f"el {fecha.day}/{fecha.month}"
    return f"{dia} a las {fecha:%H:%M}"


def etiqueta_eje(iso: str, rango: str) -> str:
    """Etiqueta del eje X según el rango: hora en 24 h, día y hora en 7 días, día en 30 días."""
    fecha = local(iso)
    if fecha is None:
        return ""
    if rango == "24h":
        return f"{fecha:%H:%M}"
    if rango == "7d":
        return f"{DIAS[fecha.weekday()]} {fecha.day} · {fecha:%H}h"
    return f"{fecha.day}/{fecha.month} {fecha:%H}h"


def margen(low: float | None, high: float | None, unidad: str, tipo: str = "") -> str:
    """``"25–60 %"``, ``"mín. 20 %"``, ``"máx. 100 klx"`` o ``"sin umbrales"``."""
    def d_(x: float) -> int:
        return 0 if float(x).is_integer() else decimales(tipo)

    if low is not None and high is not None:
        return f"{num(low, d_(low))}–{num(high, d_(high))} {unidad}"
    if low is not None:
        return f"mín. {num(low, d_(low))} {unidad}"
    if high is not None:
        return f"máx. {num(high, d_(high))} {unidad}"
    return "sin umbrales"


# ---------------------------------------------------------------- estado de la parcela
# De más grave a menos: una alerta gana a un sensor sin señal, y este a uno que aún no ha hablado.
ESTADOS_PARCELA: dict[str, dict[str, str]] = {
    "alerta": {"etiqueta": "Necesita atención", "clase": "warn"},
    "offline": {"etiqueta": "Algún sensor sin señal", "clase": "off"},
    "sin_datos": {"etiqueta": "Esperando datos", "clase": "wait"},
    "ok": {"etiqueta": "Todo en margen", "clase": "ok"},
}


def estado_parcela(estados: Iterable[str]) -> str:
    """El estado más grave de los sensores de la parcela (clave de :data:`ESTADOS_PARCELA`)."""
    vistos = set(estados)
    if vistos & {SensorStatus.LOW.value, SensorStatus.HIGH.value}:
        return "alerta"
    if SensorStatus.OFFLINE.value in vistos:
        return "offline"
    if not vistos or vistos == {SensorStatus.SIN_DATOS.value}:
        return "sin_datos"
    return "ok"


def resumen_sensores(snaps: list[SensorSnapshot]) -> str:
    """``"5 sensores · 1 fuera de margen · 1 sin señal"``."""
    n = len(snaps)
    partes = [f"{n} sensor" if n == 1 else f"{n} sensores"]
    fuera = sum(s.status in (SensorStatus.LOW.value, SensorStatus.HIGH.value) for s in snaps)
    off = sum(s.status == SensorStatus.OFFLINE.value for s in snaps)
    if fuera:
        partes.append(f"{fuera} fuera de margen")
    if off:
        partes.append(f"{off} sin señal")
    return " · ".join(partes)


def sensor_por_defecto(snaps: list[SensorSnapshot], pedido: str = "") -> str:
    """El sensor que se abre en la gráfica: el pedido en la URL si existe; si no, el primero
    fuera de margen; si no, el primero sin señal; si no, el primero."""
    ids = [s.sensor.id for s in snaps]
    if pedido in ids:
        return pedido
    for grupo in ((SensorStatus.LOW.value, SensorStatus.HIGH.value), (SensorStatus.OFFLINE.value,)):
        for s in snaps:
            if s.status in grupo:
                return s.sensor.id
    return ids[0] if ids else ""


# ---------------------------------------------------------------- tarjetas de sensor
@dataclasses.dataclass(frozen=True)
class TarjetaSensor:
    """Lo que pinta una tarjeta de sensor (módulo 3 del panel)."""

    id: str
    nombre: str
    descripcion: str
    valor: str  # ya formateado; "—" sin datos
    unidad: str
    estado: str  # SensorStatus
    etiqueta: str  # «En rango», «Bajo»…
    clase: str  # "", "warn", "off", "wait" (theme.ESTADOS_SENSOR)
    hora: str  # de la última lectura
    margen: str
    # Barra del margen, en % del ancho (ESCALA): dónde empieza y cuánto mide la franja buena
    # y dónde está el valor (-1 = sin valor).
    banda_ini: float = 0
    banda_ancho: float = 0
    pos_valor: float = -1
    tendencia: str = ""  # Trend o "" si no hay predicción
    texto_tendencia: str = ""
    prevision: str = ""  # «Bajará de 25 % hoy a las 15:00» o ""
    sparkline: str = ""  # puntos de un <polyline> en una caja 100 × 30
    bateria: str = ""  # «15 %» o "" si el sensor no manda batería
    bateria_baja: bool = False


def _pc(valor: float, escala: tuple[float, float]) -> float:
    lo, hi = escala
    return round(max(0.0, min(100.0, (valor - lo) / (hi - lo) * 100)), 1)


def sparkline(valores: list[float], ancho: float = 100, alto: float = 30) -> str:
    """Puntos ``"x,y x,y …"`` de un ``<polyline>`` con los últimos valores."""
    if len(valores) < 2:
        return ""
    mn, mx = min(valores), max(valores)
    rango = (mx - mn) or 1
    paso = ancho / (len(valores) - 1)
    return " ".join(
        f"{i * paso:.1f},{2 + (1 - (v - mn) / rango) * (alto - 4):.1f}" for i, v in enumerate(valores)
    )


def texto_prevision(pred: SensorPrediction | None, unidad: str, tipo: str, ahora: datetime | None = None) -> str:
    """Frase de la salida de umbral prevista, o ``""`` si no se espera ninguna."""
    if pred is None or pred.crossing is None:
        return ""
    c = pred.crossing
    lado = "por abajo" if c.type == "LOW" else "por arriba"
    return f"Saldrá del margen {lado} {cuando(c.at, ahora)} ({num(c.value, decimales(tipo))} {unidad})"


BATERIA_BAJA = 20  # % de batería por debajo del cual el sensor se marca en el gemelo


def tarjeta(snap: SensorSnapshot, pred: SensorPrediction | None = None, ahora: datetime | None = None) -> TarjetaSensor:
    s = snap.sensor
    d = decimales(s.type)
    escala = ESCALA.get(s.type, (0, 100))
    valor = snap.last.value if snap.last else None
    pinta = estado_sensor(snap.status)
    lo = s.threshold_low if s.threshold_low is not None else escala[0]
    hi = s.threshold_high if s.threshold_high is not None else escala[1]
    tendencia = pred.trend if pred else ""
    bat = snap.last.battery if snap.last else None
    return TarjetaSensor(
        id=s.id,
        nombre=nombre_tipo(s.type),
        descripcion=nombre_propio(s.type, s.description),
        valor=num(valor, d),
        unidad=s.unit,
        estado=snap.status,
        etiqueta=pinta["etiqueta"],
        clase=pinta["clase"],
        hora=hora(snap.last.timestamp) if snap.last else "",
        margen=margen(s.threshold_low, s.threshold_high, s.unit, s.type),
        banda_ini=_pc(lo, escala),
        banda_ancho=round(_pc(hi, escala) - _pc(lo, escala), 1),
        pos_valor=_pc(valor, escala) if valor is not None else -1,
        tendencia=tendencia,
        texto_tendencia=TEXTO_TENDENCIA.get(tendencia, ""),
        prevision=texto_prevision(pred, s.unit, s.type, ahora),
        sparkline=sparkline(snap.recent),
        bateria=f"{num(bat)} %" if bat is not None else "",
        bateria_baja=bat is not None and bat < BATERIA_BAJA,
    )


# ---------------------------------------------------------------- gráfica del sensor
def _interpolar(puntos: list[tuple[datetime, float, float, float]], cuando_: datetime) -> tuple[float, float, float]:
    """Valor, inferior y superior en ``cuando_`` por interpolación lineal entre los puntos."""
    for (t0, *a), (t1, *b) in zip(puntos, puntos[1:]):
        if t0 <= cuando_ <= t1:
            k = (cuando_ - t0) / (t1 - t0) if t1 > t0 else 1.0
            return tuple(x + (y - x) * k for x, y in zip(a, b))  # type: ignore[return-value]
    return tuple(puntos[-1][1:])  # type: ignore[return-value]


def serie_grafica(hist: SensorHistory | None, pred: SensorPrediction | None) -> list[dict[str, Any]]:
    """Filas para la gráfica: histórico (media y franja mín–máx) seguido de la predicción.

    Claves de cada fila: ``t`` (etiqueta del eje), ``media``, ``rango`` ``[mín, máx]``,
    ``prevista`` y ``banda`` ``[inferior, superior]``. Una fila solo lleva las claves que tiene;
    la última del histórico lleva también ``prevista`` para que las dos líneas se toquen.

    El eje X es por categorías (una fila = un hueco), así que la predicción, que va de hora en
    hora, se remuestrea al tramo del histórico (10 min en 24 h, 1 h en 7 días, 6 h en 30 días)
    interpolando: si no, en 24 h saldría seis veces más estrecha de lo que es.
    """
    if hist is None:
        return []
    filas: list[dict[str, Any]] = [
        {"t": etiqueta_eje(p.time, hist.range), "media": round(p.avg, 2), "rango": [round(p.min, 2), round(p.max, 2)]}
        for p in hist.points
    ]
    if pred is None or not pred.points or not filas:
        return filas
    inicio = local(hist.points[-1].time)
    media = filas[-1]["media"]
    puntos = [(inicio, media, media, media)] if inicio else []
    puntos += [(f, p.value, p.lower, p.upper) for p in pred.points if (f := local(p.time)) is not None]
    if inicio is None or len(puntos) < 2:
        return filas
    filas[-1]["prevista"] = media
    filas[-1]["banda"] = [media, media]
    paso = timedelta(minutes=max(1, hist.bucket_minutes))
    fin = puntos[-1][0]
    t = inicio + paso
    while t <= fin:
        valor, inferior, superior = _interpolar(puntos, t)
        filas.append({
            "t": etiqueta_eje(t.astimezone(timezone.utc).isoformat(), hist.range),
            "prevista": round(valor, 2),
            "banda": [round(inferior, 2), round(superior, 2)],
        })
        t += paso
    return filas


def franja_margen(filas: list[dict[str, Any]], low: float | None, high: float | None) -> tuple[str, str]:
    """Límites de la franja verde de la gráfica, como texto (Recharts los quiere así desde Reflex).

    Sin umbral bajo, la franja empieza en el valor más bajo de la gráfica; sin alto, acaba en el
    más alto. Sin ninguno de los dos no hay franja: ``("", "")``.
    """
    if low is None and high is None:
        return "", ""
    valores = [x for f in filas for k in ("rango", "banda") for x in f.get(k, [])]
    valores += [f[k] for f in filas for k in ("media", "prevista") if k in f]
    if not valores:
        return (str(low) if low is not None else "", str(high) if high is not None else "")
    y1 = low if low is not None else min(min(valores), high)  # type: ignore[type-var]
    y2 = high if high is not None else max(max(valores), low)  # type: ignore[type-var]
    return f"{y1:g}", f"{y2:g}"


def fuera_de_margen(media: float, low: float | None, high: float | None) -> bool:
    return (low is not None and media < low) or (high is not None and media > high)


def horas_fuera(hist: SensorHistory) -> float:
    """Horas del rango en que la media del tramo estuvo fuera de los umbrales."""
    tramos = sum(fuera_de_margen(p.avg, hist.threshold_low, hist.threshold_high) for p in hist.points)
    return tramos * hist.bucket_minutes / 60


def estadisticas(hist: SensorHistory | None) -> list[dict[str, str]]:
    """Mínimo, media, máximo y horas fuera de margen del rango (claves ``k``, ``v``, ``u``, ``clase``)."""
    if hist is None or hist.summary is None:
        return []
    d = decimales(hist.type)
    fuera = horas_fuera(hist)
    return [
        {"k": "Mínimo", "v": num(hist.summary.min, d), "u": hist.unit, "clase": ""},
        {"k": "Media", "v": num(hist.summary.avg, d), "u": hist.unit, "clase": ""},
        {"k": "Máximo", "v": num(hist.summary.max, d), "u": hist.unit, "clase": ""},
        {"k": "Fuera de margen", "v": num(fuera, 1 if 0 < fuera < 10 else 0), "u": "h", "clase": "warn" if fuera else ""},
    ]


def filas_tabla(hist: SensorHistory | None, cuantas: int = 8) -> list[dict[str, str]]:
    """Los últimos tramos, del más reciente al más antiguo (claves ``fecha``, ``valor``,
    ``rango``, ``estado``, ``clase``)."""
    if hist is None:
        return []
    d = decimales(hist.type)
    filas = []
    for p in reversed(hist.points[-cuantas:]):
        estado = (
            "Bajo" if hist.threshold_low is not None and p.avg < hist.threshold_low
            else "Alto" if hist.threshold_high is not None and p.avg > hist.threshold_high
            else "Normal"
        )
        filas.append({
            "fecha": fecha_corta(p.time),
            "valor": f"{num(p.avg, d)} {hist.unit}",
            "rango": f"{num(p.min, d)}–{num(p.max, d)}",
            "estado": estado,
            "clase": "" if estado == "Normal" else "warn",
        })
    return filas


def csv_historico(hist: SensorHistory) -> str:
    """El histórico del rango en CSV (hora local, punto decimal para que lo lea cualquier hoja)."""
    salida = io.StringIO()
    w = csv.writer(salida)
    w.writerow(["inicio_tramo", "minimo", "media", "maximo", "lecturas", "unidad"])
    for p in hist.points:
        fecha = local(p.time)
        w.writerow([fecha.isoformat() if fecha else p.time, p.min, p.avg, p.max, p.count, hist.unit])
    return salida.getvalue()


# ---------------------------------------------------------------- agua (módulo 6a)
def vista_agua(agua: dict | None, riego: dict | None, snaps: list[SensorSnapshot]) -> dict[str, Any]:
    """Depósitos, total, autonomía y reparto propuesto, todo en texto para pintar.

    ``agua`` es ``GET /api/parcels/{id}/water``; ``riego``, ``GET …/irrigation`` (para la
    autonomía: días que dura el agua regando lo que pide el cultivo hoy).
    """
    if not agua or not agua.get("tanks"):
        return {"hay": False, "total": "", "pct": "", "autonomia": "", "depositos": [], "reparto": []}
    estados = {s.sensor.id: s.status for s in snaps}
    depositos = []
    for t in agua["tanks"]:
        pct = t.get("level_pct")
        bajo = estados.get(t.get("level_sensor_id") or "") == SensorStatus.LOW.value
        depositos.append({
            "nombre": t.get("name", ""),
            "pct": "sin dato" if pct is None else f"{num(pct)} %",
            "ancho": f"{max(0.0, min(100.0, pct or 0)):.0f}%",
            "litros": "" if t.get("available_l") is None else f"{num(t['available_l'])} de {num(t.get('capacity_l'))} L",
            "clase": "warn" if bajo else "",
        })
    disponible = float(agua.get("available_l") or 0)
    diaria = float((riego or {}).get("total_liters") or 0)
    autonomia = ""
    if diaria > 0:
        dias = disponible / diaria
        autonomia = "menos de 1 día de riego" if dias < 1 else f"≈ {num(dias)} días regando lo que pide hoy el cultivo"
    reparto = [
        {"zona": r.get("zone_name", ""), "litros": f"{num(r.get('liters'))} L", "pct": f"{num(r.get('share_pct'))} %", "motivo": r.get("reason", "")}
        for r in agua.get("distribution") or []
    ]
    return {
        "hay": True,
        "total": f"{num(disponible)} L",
        "pct": f"{num(agua.get('level_pct'))} %",
        "autonomia": autonomia,
        "depositos": depositos,
        "reparto": reparto,
    }


# ---------------------------------------------------------------- atención (módulo 2)
def _zona(zone_id: int | None, riego: dict | None) -> str:
    if zone_id is None:
        return "toda la parcela"
    nombres = {z.get("zone_id"): z.get("zone_name") for z in (riego or {}).get("zones") or []}
    return nombres.get(zone_id) or f"zona {zone_id}"


def avisos(
    snaps: list[SensorSnapshot],
    preds: dict[str, SensorPrediction],
    programados: list[dict],
    riego: dict | None,
    lluvia_texto: str = "",
    ahora: datetime | None = None,
) -> list[dict[str, str]]:
    """Lo que acompaña a la frase principal: riegos programados que tocan o vienen, salidas de
    umbral previstas de sensores que hoy están bien y la próxima lluvia. Claves ``texto`` y ``tono``
    (``alerta`` | ``prevision`` | ``info``), de lo más urgente a lo menos."""
    out: list[dict[str, str]] = []
    pendientes = sorted((p for p in programados if p.get("status") == "programado"), key=lambda p: p.get("start_at", ""))
    for p in pendientes:
        minutos = f"{num(p.get('minutes'))} min"
        if p.get("is_due"):
            out.append({"texto": f"Toca regar {_zona(p.get('zone_id'), riego)} ({minutos}, programado {cuando(p['start_at'], ahora)}). Márcalo como hecho al terminar.", "tono": "alerta"})
    proximo = next((p for p in pendientes if not p.get("is_due")), None)
    if proximo:
        out.append({"texto": f"Próximo riego programado {cuando(proximo['start_at'], ahora)}: {_zona(proximo.get('zone_id'), riego)}, {num(proximo.get('minutes'))} min.", "tono": "info"})
    for s in snaps:
        pred = preds.get(s.sensor.id)
        if s.status == SensorStatus.OK.value and pred and pred.crossing:
            sitio = s.sensor.description or s.sensor.id
            out.append({"texto": f"{nombre_tipo(s.sensor.type)} ({sitio}): {texto_prevision(pred, s.sensor.unit, s.sensor.type, ahora).lower()}.", "tono": "prevision"})
    if lluvia_texto:
        out.append({"texto": lluvia_texto + ".", "tono": "info"})
    return out


# ---------------------------------------------------------------- tareas propias (las que apunta una persona)
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def hoy_finca() -> date:
    return datetime.now(ZONA).date()


def dia_corto(d: date, hoy: date) -> str:
    """``mañana``, o ``mar 8 dic``."""
    if d == hoy + timedelta(days=1):
        return "mañana"
    return f"{DIAS[d.weekday()]} {d.day} {MESES[d.month - 1]}"


def tareas_propias(propias: list[dict], hoy: date) -> tuple[list[dict], list[dict]]:
    """Reparte las tareas de ``GET /api/parcels/{id}/tasks`` en las de hoy (con las atrasadas sin hacer)
    y las próximas (pendientes, por fecha). Las de hoy llevan la forma de las tareas de alertas."""
    de_hoy, proximas = [], []
    for t in propias:
        try:
            dia = date.fromisoformat(str(t.get("due_on")))
        except ValueError:
            continue
        hecha = bool(t.get("done"))
        if dia > hoy:
            if not hecha:
                proximas.append({"id": int(t["id"]), "texto": t.get("title", ""), "cuando": dia_corto(dia, hoy),
                                 "dia": dia.isoformat()})
            continue
        cuando = "hoy · apuntada por ti" if dia == hoy else f"atrasada · era para el {dia_corto(dia, hoy)}"
        de_hoy.append({"texto": t.get("title", ""), "cuando": cuando, "tono": "propia" if dia == hoy else "alerta",
                       "hecha": hecha, "n": 1, "alerta_id": 0, "propia_id": int(t["id"])})
    proximas.sort(key=lambda p: (p["dia"], p["id"]))
    return de_hoy, proximas
