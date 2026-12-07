"""Lo que pinta «Datos de la finca» en el panel (#122; antes ``/insights``, E7 #6 e idea #58), en funciones puras.

Reciben el JSON de la API tal cual y devuelven diccionarios de **textos ya formateados** (y los
trazos de las gráficas en SVG), así el componente solo coloca cosas y todo esto se prueba sin
navegador (``tests/test_datos_finca_vista.py``):

- :func:`grafica_prediccion`: la gráfica de 24 h de un sensor (línea, banda y umbrales).
- :func:`resumen_24h`: mínimo, media y máximo de las últimas 24 h por tipo de sensor (#177).
- :func:`vista_riego`: el consejo de riego con su porqué y el horario por zonas.
- :func:`vista_cobertura`: cuánto de la finca vigilan los sensores de suelo (idea #57).
- :func:`vista_economia`: ingresos, gastos, saldo y movimientos de un periodo (idea #58).
- :func:`vista_agua_estimada` y :func:`recomendaciones`: lo que cuesta el riego de hoy y qué conviene hacer
  (juntan el consejo de riego, la cobertura de sensores y los movimientos; todo estimado, nada inventado).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from demeter.state.parcela_vista import ZONA, decimales, hora, local, nombre_propio, nombre_tipo, num

# ---------------------------------------------------------------- gráfica de predicción

ANCHO, ALTO = 300.0, 96.0  # viewBox del SVG
MARGEN_Y = 8.0  # aire arriba y abajo para que la línea no toque el borde

TENDENCIA = {"rising": ("Sube", "↗"), "falling": ("Baja", "↘"), "stable": ("Estable", "→")}


def _escala(valores: list[float]) -> tuple[float, float]:
    lo, hi = min(valores), max(valores)
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    pad = (hi - lo) * 0.08
    return lo - pad, hi + pad


def _y(v: float, escala: tuple[float, float]) -> float:
    lo, hi = escala
    return round(ALTO - MARGEN_Y - (v - lo) / (hi - lo) * (ALTO - 2 * MARGEN_Y), 1)


def _x(i: int, n: int) -> float:
    return round(i * ANCHO / max(1, n - 1), 1)


def grafica_prediccion(pred: dict[str, Any], sensor: dict[str, Any], ahora: datetime | None = None) -> dict[str, Any]:
    """Una tarjeta de predicción: trazos SVG (``linea``, ``banda``, umbrales) y textos.

    ``pred`` es ``GET /api/sensors/{id}/prediction``; ``sensor``, el de ``/api/parcels/{id}/sensors``.
    Los umbrales solo se dibujan si caen dentro de lo que se ve (si no, la gráfica se aplastaría).
    """
    puntos = pred.get("points") or []
    unidad = sensor.get("unit", "")
    tipo = sensor.get("type", "")
    dec = decimales(tipo)
    base = {
        "id": sensor.get("id", ""), "nombre": nombre_tipo(tipo), "descripcion": nombre_propio(tipo, sensor.get("description")),
        "unidad": unidad, "hay": bool(puntos),
    }
    if not puntos:
        return {**base, "linea": "", "banda": "", "y_bajo": -1.0, "y_alto": -1.0, "cruce_x": -1.0,
                "cruce_y": -1.0, "tendencia": "", "flecha": "", "tono": "", "aviso": "Sin datos suficientes para predecir",
                "desde": "", "hasta": "", "ahora": "", "dentro_24h": ""}
    vals = [p["value"] for p in puntos]
    bajos = [p["lower"] for p in puntos]
    altos = [p["upper"] for p in puntos]
    low, high = sensor.get("threshold_low"), sensor.get("threshold_high")
    escala = _escala(vals + bajos + altos)
    n = len(puntos)
    linea = "M" + " L".join(f"{_x(i, n)},{_y(v, escala)}" for i, v in enumerate(vals))
    arriba = [f"{_x(i, n)},{_y(v, escala)}" for i, v in enumerate(altos)]
    abajo = [f"{_x(i, n)},{_y(v, escala)}" for i, v in reversed(list(enumerate(bajos)))]
    banda = "M" + " L".join(arriba + abajo) + " Z"

    def umbral(u):
        return _y(u, escala) if u is not None and escala[0] <= u <= escala[1] else -1.0

    cruce = pred.get("crossing")
    cruce_x = cruce_y = -1.0
    if cruce:
        idx = next((i for i, p in enumerate(puntos) if p["time"] == cruce["at"]), None)
        if idx is not None:
            cruce_x, cruce_y = _x(idx, n), _y(puntos[idx]["value"], escala)
    texto, flecha = TENDENCIA.get(pred.get("trend", ""), ("", ""))
    if cruce:
        lado = "por debajo de su mínimo" if cruce["type"] == "LOW" else "por encima de su máximo"
        cuando = local(cruce["at"])
        dia = ""
        if cuando is not None:
            hoy = (ahora or datetime.now(ZONA)).astimezone(ZONA).date()
            dia = "hoy" if cuando.date() == hoy else "mañana" if cuando.date() == hoy + timedelta(days=1) else f"el {cuando.day}/{cuando.month}"
        aviso = f"Se espera {lado} {dia} a las {hora(cruce['at'])} ({num(cruce['value'], dec)} {unidad})".replace("  ", " ")
        tono = "alerta"
    elif low is not None and vals[0] < low:
        aviso, tono = f"Ya está por debajo de su mínimo ({num(low, dec)} {unidad}): mira sus avisos", "alerta"
    elif high is not None and vals[0] > high:
        aviso, tono = f"Ya está por encima de su máximo ({num(high, dec)} {unidad}): mira sus avisos", "alerta"
    else:
        aviso, tono = "No se espera que salga de su margen en 24 h", "ok"
    return {
        **base, "linea": linea, "banda": banda, "y_bajo": umbral(low), "y_alto": umbral(high),
        "cruce_x": cruce_x, "cruce_y": cruce_y, "tendencia": texto, "flecha": flecha, "tono": tono, "aviso": aviso,
        "desde": hora(puntos[0]["time"]), "hasta": hora(puntos[-1]["time"]),
        "ahora": f"{num(vals[0], dec)} {unidad}", "dentro_24h": f"{num(vals[-1], dec)} {unidad}",
    }


# ---------------------------------------------------------------- consejo de riego

ACCION = {
    "irrigate": ("Regar", "riego"),
    "skip": ("No regar: va a llover", "lluvia"),
    "wait": ("Esperar", "espera"),
}


def resumen_24h(sensores: list[dict[str, Any]], historias: list[dict[str, Any] | None]) -> list[dict[str, str]]:
    """Una fila por tipo de sensor con el mín/media/máx de las últimas 24 h y la hora del mín y del máx (#177).

    ``historias`` es ``GET /api/sensors/{id}/history?range=24h`` de cada sensor (``None`` si falló). La media
    pesa por lecturas; la hora es la del tramo de 10 min donde cayó. Un tipo sin lecturas no sale.
    """
    tipos: dict[str, dict[str, Any]] = {}
    for sensor, h in zip(sensores, historias):
        for p in (h or {}).get("points") or []:
            t = tipos.setdefault(sensor.get("type", ""), {"unidad": sensor.get("unit", ""), "n": 0, "suma": 0.0, "min": p, "max": p})
            t["n"] += p["count"]
            t["suma"] += p["avg"] * p["count"]
            if p["min"] < t["min"]["min"]:
                t["min"] = p
            if p["max"] > t["max"]["max"]:
                t["max"] = p
    filas = []
    for tipo, t in tipos.items():
        if not t["n"]:
            continue
        dec, u = decimales(tipo), t["unidad"]
        filas.append({
            "tipo": nombre_tipo(tipo),
            "min": f"{num(t['min']['min'], dec)} {u}".strip(), "min_hora": hora(t["min"]["time"]),
            "media": f"{num(t['suma'] / t['n'], dec)} {u}".strip(),
            "max": f"{num(t['max']['max'], dec)} {u}".strip(), "max_hora": hora(t["max"]["time"]),
        })
    return filas


def vista_riego(advice: dict[str, Any] | None) -> dict[str, Any]:
    """El consejo de riego en textos. ``None`` (no se pudo pedir) → tarjeta vacía con aviso."""
    if not advice:
        return {"hay": False, "titulo": "", "tono": "", "resumen": "No se pudo calcular el consejo de riego.",
                "litros": "", "agua": "", "factores": [], "zonas": []}
    titulo, tono = ACCION.get(advice.get("action", ""), ("", ""))
    f = advice.get("factors") or {}
    factores = [
        {"k": "Humedad del suelo", "v": "—" if f.get("soil_moisture_pct") is None else f"{num(f['soil_moisture_pct'], 1)} %"},
        {"k": "Probabilidad de lluvia", "v": "—" if f.get("rain_probability_pct") is None else f"{num(f['rain_probability_pct'])} %"},
        {"k": "Lluvia en 24 h", "v": "—" if f.get("rain_mm_24h") is None else f"{num(f['rain_mm_24h'], 1)} mm"},
        {"k": "Nivel de los depósitos", "v": "—" if f.get("tank_level_pct") is None else f"{num(f['tank_level_pct'])} %"},
    ]
    zonas = [
        {
            "nombre": z.get("zone_name", ""), "litros": f"{num(z.get('liters'))} L", "hora": hora(z.get("start_at", "")),
            "duracion": f"{z.get('duration_min', 0)} min", "razon": z.get("reason", ""),
        }
        for z in advice.get("zones") or []
    ]
    total = advice.get("total_liters") or 0
    return {
        "hay": True, "titulo": titulo, "tono": tono, "resumen": advice.get("summary", ""),
        "litros": f"{num(total)} L" if total else "",
        "agua": f"{num(advice.get('available_l'))} L disponibles" + ("" if advice.get("enough_water", True) else " (no alcanzan)"),
        "factores": factores, "zonas": zonas,
    }


# ---------------------------------------------------------------- cobertura de sensores (idea #57)


def vista_cobertura(plan: dict[str, Any] | None) -> dict[str, Any]:
    """Cuánto vigilan los sensores de suelo y cuántos harían falta para llegar al objetivo."""
    if not plan:
        return {"hay": False, "antes": "", "despues": "", "ancho_antes": "0%", "ancho_despues": "0%", "texto": ""}
    antes, despues = plan.get("coverage_before_pct", 0), plan.get("coverage_after_pct", 0)
    nuevos = len(plan.get("proposals") or [])
    if despues == 0:
        texto = "Dibuja las zonas de cultivo de la finca para calcular dónde poner sensores."
    elif nuevos == 0:
        texto = f"Los {plan.get('existing', 0)} sensores de suelo ya vigilan lo que hace falta."
    else:
        texto = (f"Con {nuevos} sensor{'es' if nuevos != 1 else ''} de suelo más, bien colocado{'s' if nuevos != 1 else ''}, "
                 f"pasarías del {num(antes)} % al {num(despues)} % de la finca vigilada.")
    return {
        "hay": True, "antes": f"{num(antes)} %", "despues": f"{num(despues)} %",
        "ancho_antes": f"{min(100, max(0, antes)):.0f}%", "ancho_despues": f"{min(100, max(0, despues)):.0f}%",
        "texto": texto,
    }


# ---------------------------------------------------------------- economía (idea #58)

PERIODOS: dict[str, str] = {"mes": "Este mes", "trimestre": "Últimos 3 meses", "anio": "Este año", "todo": "Todo"}
CATEGORIAS = {"agua": "Agua", "abono": "Abono", "venta": "Ventas", "semillas": "Semillas", "mano_obra": "Mano de obra",
              "maquinaria": "Maquinaria", "otros": "Otros"}


def euros(valor: float) -> str:
    """``1850 → "1.850,00 €"``; los negativos con signo menos."""
    signo = "−" if valor < 0 else ""
    return f"{signo}{num(abs(valor), 2)} €"


def desde_periodo(periodo: str, hoy: date) -> date | None:
    """Primer día que entra en el periodo (``None`` = todo)."""
    if periodo == "mes":
        return hoy.replace(day=1)
    if periodo == "trimestre":
        return hoy - timedelta(days=90)
    if periodo == "anio":
        return hoy.replace(month=1, day=1)
    return None


def _fecha(valor: str) -> date | None:
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return None


def vista_economia(movimientos: list[dict[str, Any]], periodo: str = "todo", hoy: date | None = None) -> dict[str, Any]:
    """Ingresos, gastos y saldo del periodo, el desglose por categoría y la lista de movimientos.

    ``movimientos`` es ``GET /api/parcels/{id}/transactions``. Las barras del desglose son
    proporcionales al importe mayor; el agua sale aparte porque es lo que más mira un regante.
    """
    hoy = hoy or datetime.now(ZONA).date()
    inicio = desde_periodo(periodo, hoy)
    filas = []
    for m in movimientos:
        cuando = _fecha(m.get("occurred_on", ""))
        if cuando is None or (inicio is not None and cuando < inicio) or cuando > hoy:
            continue
        filas.append((cuando, m))
    filas.sort(key=lambda x: (x[0], x[1].get("id", 0)), reverse=True)
    ingresos = sum(m["amount"] for _, m in filas if m.get("kind") == "income")
    gastos = sum(m["amount"] for _, m in filas if m.get("kind") == "expense")
    por_cat: dict[tuple[str, str], float] = {}
    for _, m in filas:
        clave = (m.get("kind", ""), m.get("category", "otros"))
        por_cat[clave] = por_cat.get(clave, 0) + m["amount"]
    mayor = max(por_cat.values(), default=0) or 1
    categorias = [
        {"nombre": CATEGORIAS.get(cat, cat.replace("_", " ").capitalize()), "importe": euros(v if kind == "income" else -v),
         "ancho": f"{100 * v / mayor:.0f}%", "tipo": "ingreso" if kind == "income" else "gasto"}
        for (kind, cat), v in sorted(por_cat.items(), key=lambda x: -x[1])
    ]
    agua = sum(m["amount"] for _, m in filas if m.get("kind") == "expense" and m.get("category") == "agua")
    lista = [
        {"fecha": f"{c.day}/{c.month}/{c.year}", "concepto": m.get("description") or CATEGORIAS.get(m.get("category", ""), m.get("category", "")),
         "categoria": CATEGORIAS.get(m.get("category", ""), m.get("category", "")),
         "importe": euros(m["amount"] if m.get("kind") == "income" else -m["amount"]),
         "tipo": "ingreso" if m.get("kind") == "income" else "gasto"}
        for c, m in filas
    ]
    saldo = ingresos - gastos
    return {
        "ingresos": euros(ingresos), "gastos": euros(-gastos) if gastos else euros(0), "saldo": euros(saldo),
        "tono_saldo": "ok" if saldo >= 0 else "alerta", "agua": euros(-agua) if agua else euros(0),
        "agua_pct": f"{100 * agua / gastos:.0f} % de los gastos" if gastos else "",
        "categorias": categorias, "movimientos": lista,
        "vacio": "No hay movimientos en este periodo." if not lista else "",
    }


# ---------------------------------------------------------------- agua estimada y recomendaciones

SENSORES_A_RECOMENDAR = 3  # no se aconsejan 15 sensores a la vez: se empieza por los que más superficie ganan
PRECIO_AGUA_M3 = 0.60  # €/m³: precio de referencia del agua de riego (orientativo; cada comunidad de regantes pone el suyo)


def vista_agua_estimada(advice: dict[str, Any] | None) -> dict[str, Any]:
    """Lo que costaría el riego que se aconseja hoy, a ``PRECIO_AGUA_M3``. Es una estimación, no un gasto apuntado.

    Con ``wait``/``skip`` la API da 0 litros: no hay riego que costar y se dice tal cual.
    """
    litros = float((advice or {}).get("total_liters") or 0)
    base = {"precio": f"{num(PRECIO_AGUA_M3, 2)} €/m³"}
    if not advice:
        return {**base, "hay": False, "hoy": "", "mes": "", "texto": "Sin consejo de riego no se puede estimar el gasto de agua."}
    if litros <= 0:
        return {**base, "hay": False, "hoy": euros(0), "mes": "",
                "texto": "Hoy no toca regar: el gasto de agua estimado de hoy es 0 €."}
    hoy = litros / 1000 * PRECIO_AGUA_M3
    return {**base, "hay": True, "hoy": euros(hoy), "mes": euros(hoy * 30),
            "texto": f"Regar hoy ({num(litros)} L) costaría unos {euros(hoy)}; si todos los días fueran así, unos {euros(hoy * 30)} al mes."}


def _gasto_agua(movimientos: list[dict[str, Any]], desde: date, hasta: date) -> float:
    total = 0.0
    for m in movimientos:
        cuando = _fecha(m.get("occurred_on", ""))
        if cuando and desde <= cuando <= hasta and m.get("kind") == "expense" and m.get("category") == "agua":
            total += m["amount"]
    return total


def recomendaciones(
    advice: dict[str, Any] | None, plan: dict[str, Any] | None, movimientos: list[dict[str, Any]], hoy: date | None = None,
) -> list[dict[str, str]]:
    """Qué conviene hacer, en frases listas para mostrar: ``[{"tono": "ok|aviso|info", "titulo", "texto"}]``.

    Solo usa lo que la app ya sabe: el consejo de riego (agua disponible, lluvia), el plan de sensores (cobertura) y
    los movimientos apuntados. Nada de precios de productos: lo que no se puede saber no se aconseja.
    """
    hoy = hoy or datetime.now(ZONA).date()
    out: list[dict[str, str]] = []

    # --- agua
    if advice:
        litros = float(advice.get("total_liters") or 0)
        disponible = float(advice.get("available_l") or 0)
        accion = advice.get("action")
        if accion == "irrigate" and not advice.get("enough_water", True):
            falta = max(0.0, litros - disponible)
            out.append({"tono": "aviso", "titulo": "Falta agua para regar hoy",
                        "texto": f"El riego pide {num(litros)} L y hay {num(disponible)} L: faltan unos {num(falta)} L. Llena el depósito o riega por turnos."})
        elif accion == "irrigate" and litros > 0 and disponible > 0:
            dias = disponible / litros
            tono = "aviso" if dias < 3 else "ok"
            out.append({"tono": tono, "titulo": "Autonomía del depósito",
                        "texto": f"Con el agua de ahora ({num(disponible)} L) y el riego de hoy, alcanza para unos {num(dias, 1)} días. "
                                 + ("Conviene rellenar pronto." if dias < 3 else "Vas bien.")})
        elif accion == "skip":
            out.append({"tono": "ok", "titulo": "Va a llover: no riegues",
                        "texto": "Se espera lluvia. Aprovecha para no gastar agua y dejar el depósito como está."})
        nivel = (advice.get("factors") or {}).get("tank_level_pct")
        if nivel is not None and nivel < 25 and accion != "irrigate":
            out.append({"tono": "aviso", "titulo": "Depósito bajo",
                        "texto": f"El depósito está al {num(nivel)} %. Planifica rellenarlo antes del próximo riego."})

    # --- sensores
    if plan and plan.get("proposals"):
        primeras = plan["proposals"][:SENSORES_A_RECOMENDAR]  # el plan va de mayor a menor ganancia: empezar por ahí
        n, total = len(primeras), len(plan["proposals"])
        antes = plan.get("coverage_before_pct", 0)
        con_ellas = min(100.0, antes + sum(p.get("covers_pct", 0) for p in primeras))
        resto = f" El plan completo tiene {total} posiciones." if total > n else ""
        out.append({"tono": "info", "titulo": f"Faltan sensores de suelo: vigilas el {num(antes)} % de la finca",
                    "texto": f"Empieza por {n} sensor{'es' if n != 1 else ''} más, en las primeras posiciones del plan (sección Predicción): "
                             f"subirías al {num(con_ellas)} %.{resto}"})
    elif plan and plan.get("coverage_after_pct", 0) > 0:
        out.append({"tono": "ok", "titulo": "Sensores bien repartidos",
                    "texto": "Los sensores de suelo ya cubren lo que hace falta: no necesitas comprar más."})

    # --- dinero
    if not movimientos:
        out.append({"tono": "info", "titulo": "Apunta tus gastos",
                    "texto": "Aún no hay movimientos. Con «+ Apuntar» en Economía verás ingresos, gastos y saldo, y podré avisarte si el agua se encarece."})
    else:
        este_mes = hoy.replace(day=1)
        fin_anterior = este_mes - timedelta(days=1)
        ahora = _gasto_agua(movimientos, este_mes, hoy)
        antes = _gasto_agua(movimientos, fin_anterior.replace(day=1), fin_anterior)
        if antes > 0 and ahora > antes * 1.2:
            out.append({"tono": "aviso", "titulo": "El gasto de agua sube",
                        "texto": f"Este mes llevas {euros(ahora)} en agua frente a {euros(antes)} el mes pasado "
                                 f"(+{100 * (ahora - antes) / antes:.0f} %). Revisa fugas o riegos de más."})
        saldo = sum(m["amount"] if m.get("kind") == "income" else -m["amount"] for m in movimientos
                    if (c := _fecha(m.get("occurred_on", ""))) and este_mes <= c <= hoy)
        if saldo < 0:
            out.append({"tono": "aviso", "titulo": "Saldo negativo este mes",
                        "texto": f"Este mes gastas más de lo que ingresas ({euros(saldo)})."})
    return out
