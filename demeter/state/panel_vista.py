"""Cálculos del centro de mando del panel (``/dashboard``): el plano 2D, las etiquetas de los
sensores sobre el gemelo y la tarjeta de riego. Funciones puras, sin Reflex (se prueban solas).

- :func:`pines`: un sensor por etiqueta, con su valor y su sitio (lon/lat) para el 3D.
- :func:`plano`: el contorno de la parcela (y sus muros, si tiene) dibujado en una caja
  ``ANCHO × ALTO`` de SVG, con los sensores colocados en % de esa caja. Es lo que se ve cuando
  la parcela aún no tiene gemelo 3D.
- :func:`riego`: la tarjeta de abajo (consejo de riego de ``GET /api/parcels/{id}/irrigation``).
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from demeter.state import parcela_vista as vista

ANCHO, ALTO, MARGEN = 1000, 640, 70
R_TIERRA = 6371008.8
MINUTOS_POR_DEFECTO = 15
MINUTOS_MAX = 60


# ---------------------------------------------------------------- sensores
def pines(snaps_raw: list[dict[str, Any]], tarjetas: list[vista.TarjetaSensor]) -> list[dict[str, Any]]:
    """``[{id, nombre, valor, clase, lon, lat}]``: lo que flota sobre el gemelo.

    ``snaps_raw`` es ``sensors`` de ``GET /api/dashboard`` (trae latitud y longitud); el texto
    sale de las tarjetas ya pintadas, así el 3D y las tarjetas dicen lo mismo."""
    sitio = {}
    for s in snaps_raw:
        sen = s.get("sensor") or {}
        if sen.get("id"):
            sitio[sen["id"]] = (sen.get("longitude"), sen.get("latitude"))
    out = []
    for t in tarjetas:
        lon, lat = sitio.get(t.id, (None, None))
        valor = t.valor if t.valor == "—" else f"{t.valor} {t.unidad}".strip()
        out.append({"id": t.id, "nombre": t.nombre, "valor": valor, "clase": t.clase, "lon": lon, "lat": lat,
                    "bateria": t.bateria, "bateria_baja": t.bateria_baja})
    return out


# ---------------------------------------------------------------- plano 2D
def _proyector(anillo: list[list[float]]):
    """Equirrectangular alrededor del centro del anillo (de sobra para una finca): lon/lat → metros."""
    lon0 = sum(p[0] for p in anillo) / len(anillo)
    lat0 = sum(p[1] for p in anillo) / len(anillo)
    k = math.cos(math.radians(lat0))

    def a_m(lon: float, lat: float) -> tuple[float, float]:
        return (math.radians(lon - lon0) * R_TIERRA * k, math.radians(lat - lat0) * R_TIERRA)

    return a_m


def plano(
    boundary: dict[str, Any] | None,
    muros: list[dict[str, Any]] | None,
    sensores: list[dict[str, Any]],
) -> dict[str, Any]:
    """El contorno en coordenadas de la caja SVG (norte arriba) y los sensores en % de la caja.

    Devuelve ``{hay, contorno, muros, pines, escala_px, escala_txt}``; ``hay`` es False sin contorno.
    """
    vacio = {"hay": False, "contorno": "", "muros": [], "pines": [], "escala_px": 0, "escala_txt": ""}
    anillo = ((boundary or {}).get("coordinates") or [[]])[0]
    if len(anillo) < 3:
        return vacio
    a_m = _proyector(anillo)
    pts = [a_m(lon, lat) for lon, lat, *_ in anillo]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    ancho_m, alto_m = max(xs) - min(xs) or 1.0, max(ys) - min(ys) or 1.0
    esc = min((ANCHO - 2 * MARGEN) / ancho_m, (ALTO - 2 * MARGEN) / alto_m)  # px por metro
    cx, cy = (max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2

    def caja(lon: float, lat: float) -> tuple[float, float]:
        x, y = a_m(lon, lat)
        return (ANCHO / 2 + (x - cx) * esc, ALTO / 2 - (y - cy) * esc)

    def puntos(coords) -> str:
        return " ".join(f"{x:.1f},{y:.1f}" for x, y in (caja(c[0], c[1]) for c in coords))

    lineas = [puntos(m.get("coordinates") or []) for m in (muros or []) if len(m.get("coordinates") or []) >= 2]
    colocados = []
    for s in sensores:
        if s.get("lon") is None or s.get("lat") is None:
            continue
        x, y = caja(float(s["lon"]), float(s["lat"]))
        colocados.append({**s, "left": f"{x / ANCHO * 100:.2f}%", "top": f"{y / ALTO * 100:.2f}%"})
    # barra de escala: un número redondo de metros que mida unos 120 px
    objetivo = 120 / esc
    paso = next((m for m in (1, 2, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000) if m >= objetivo), 1000)
    return {
        "hay": True,
        "contorno": puntos(anillo),
        "muros": lineas,
        "pines": colocados,
        "escala_px": round(paso * esc, 1),
        "escala_txt": f"{paso} m",
    }


# ---------------------------------------------------------------- riego
ACCIONES = {"irrigate": "Regar", "wait": "Esperar", "skip": "No regar"}


def _faltan(desde: datetime, hasta: datetime) -> str:
    minutos = int((hasta - desde).total_seconds() // 60)
    if minutos <= 0:
        return ""
    h, m = divmod(minutos, 60)
    return f"{h} h {m} min" if h else f"{m} min"


def riego(advice: dict[str, Any] | None, ahora: datetime | None = None, zona: int = 0) -> dict[str, Any]:
    """Lo que pinta la tarjeta de riego a partir del consejo de la API.

    ``kick`` (zona y cuándo), ``litros`` y ``minutos`` (los propone el consejo), ``caudal`` (L/min,
    para recalcular los litros al mover la barra), ``zona_id``, ``inicio`` (ISO, para programar),
    ``frase`` (resumen del consejo), ``accion`` y los factores en texto. Con ``zona`` (la que se pidió desde
    «Editar finca») se usa esa zona del consejo o, si el consejo no la trae, al menos su id para programar."""
    ahora = ahora or datetime.now(timezone.utc)
    base = {
        "hay": False, "accion": "", "kick": "Riego", "frase": "", "litros": "", "minutos": MINUTOS_POR_DEFECTO,
        "caudal": 0.0, "zona_id": 0, "inicio": "", "suelo": "", "lluvia": "", "deposito": "", "suficiente": True,
    }
    if not advice:
        return base
    f = advice.get("factors") or {}
    zonas = advice.get("zones") or []
    out = {
        **base,
        "hay": True,
        "accion": ACCIONES.get(advice.get("action", ""), ""),
        "frase": advice.get("summary", ""),
        "suelo": "" if f.get("soil_moisture_pct") is None else f"{vista.num(f['soil_moisture_pct'])} %",
        "lluvia": "" if f.get("rain_probability_pct") is None else f"{vista.num(f['rain_probability_pct'])} %",
        "deposito": "" if f.get("tank_level_pct") is None else f"{vista.num(f['tank_level_pct'])} %",
        "suficiente": bool(advice.get("enough_water", True)),
    }
    if zona and not any(int(z.get("zone_id") or 0) == zona for z in zonas):
        return {**out, "zona_id": zona}
    if not zonas:
        return out
    z = next((z for z in zonas if int(z.get("zone_id") or 0) == zona), zonas[0])
    minutos = int(z.get("duration_min") or 0) or MINUTOS_POR_DEFECTO
    litros = float(z.get("liters") or 0)
    inicio = str(z.get("start_at") or "")
    cuando_ = vista.local(inicio)
    partes = ["Riego", z.get("zone_name", "")]
    if cuando_ is not None:
        falta = _faltan(ahora, cuando_)
        partes.append(f"faltan {falta} para las {cuando_:%H:%M}" if falta else f"desde las {cuando_:%H:%M}")
    return {
        **out,
        "kick": " · ".join(p for p in partes if p),
        "litros": vista.num(litros),
        "minutos": min(minutos, MINUTOS_MAX),
        "caudal": litros / minutos if minutos else 0.0,
        "zona_id": int(z.get("zone_id") or 0),
        "inicio": inicio,
    }
