"""Lógica de ``/ajustes`` («Márgenes de los sensores») sin Reflex ni red: funciones puras y fáciles de probar (C5, #32).

Un **margen** es el intervalo en el que un sensor está bien: por debajo del mínimo o por encima del máximo salta
una alerta. En la API y en el código se llaman ``threshold_low`` / ``threshold_high`` (umbral); en la interfaz,
siempre «margen».

Qué hay aquí:

- el permiso (:func:`puede_editar_umbrales`),
- leer lo que se escribe en los campos (coma decimal, vacío = sin límite) y validarlo (:func:`validar`),
- qué mandar a la API (:func:`cambios`) y cómo explicar sus errores (:func:`mensaje_error`),
- cuántas lecturas de la semana habrían quedado fuera de un margen (:func:`pct_fuera`),
- la geometría de la barra del margen (:func:`dominio`, :func:`pos`) y, con todo junto, la fila que pinta
  la pantalla (:func:`fila`).
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from typing import Any, NamedTuple

from demeter.state.parcelas_vista import NOMBRES_TIPO, ZONA

# --------------------------------------------------------------------------------------------- permiso
ROLES_EDITORES = ("admin", "tecnico")


def puede_editar_umbrales(role: str) -> bool:
    """¿Este rol puede cambiar los márgenes de un sensor?

    Es la regla de ``PATCH /api/sensors/{id}`` desde la PR #106: **admin y técnico**; el lector recibe 403.
    Es el único sitio donde la interfaz lo decide (la API lo vuelve a comprobar). Si la regla cambia, se
    cambia solo aquí.
    """
    return role in ROLES_EDITORES


# --------------------------------------------------------------------------------------------- campos
MAX_ABS = 1_000_000  # un margen mayor que esto es un error de tecleo, no un dato
_NUMERO = re.compile(r"[+-]?(\d+([.,]\d*)?|[.,]\d+)")

MSG_NUMERO = "Escribe un número, por ejemplo 12,5."
MSG_GRANDE = "Ese número es demasiado grande."
MSG_ORDEN = "El mínimo tiene que ser menor que el máximo."


def numero_txt(valor: float | None) -> str:
    """Un margen como se escribe en el campo: ``25`` · ``12,5`` · vacío si no hay límite (coma decimal)."""
    if valor is None:
        return ""
    texto = f"{round(float(valor), 2):.2f}".rstrip("0").rstrip(".")
    return "0" if texto in ("-0", "") else texto.replace(".", ",")


def leer_numero(texto: str) -> tuple[float | None, str]:
    """Lo escrito en un campo → ``(valor, error)``. Vacío es válido y significa «sin límite» (``None``).

    Acepta coma o punto decimal. No admite miles ni notación científica: en un campo de margen solo
    se escriben cifras sencillas.
    """
    limpio = (texto or "").strip()
    if not limpio:
        return None, ""
    if not _NUMERO.fullmatch(limpio):
        return None, MSG_NUMERO
    valor = float(limpio.replace(",", "."))
    if not math.isfinite(valor) or abs(valor) > MAX_ABS:
        return None, MSG_GRANDE
    return valor, ""


class Margen(NamedTuple):
    """Resultado de validar los dos campos: los valores y, si hay, qué está mal y dónde."""

    minimo: float | None
    maximo: float | None
    err_min: str = ""
    err_max: str = ""
    err_orden: str = ""

    @property
    def valido(self) -> bool:
        return not (self.err_min or self.err_max or self.err_orden)


def validar(minimo_txt: str, maximo_txt: str) -> Margen:
    """Valida los dos campos antes de enviar: números válidos y, si hay los dos, mínimo < máximo."""
    minimo, err_min = leer_numero(minimo_txt)
    maximo, err_max = leer_numero(maximo_txt)
    orden = ""
    if not err_min and not err_max and minimo is not None and maximo is not None and minimo >= maximo:
        orden = MSG_ORDEN
    return Margen(minimo, maximo, err_min, err_max, orden)


def cambios(margen: Margen, guardado_min: float | None, guardado_max: float | None) -> dict[str, float | None]:
    """El cuerpo del ``PATCH``: **solo** el lado que ha cambiado (la API no toca lo que no se envía).

    ``None`` es un valor válido: el servidor lo entiende como «quitar ese límite». Sin cambios, ``{}``.
    """
    cuerpo: dict[str, float | None] = {}
    if margen.minimo != guardado_min:
        cuerpo["threshold_low"] = margen.minimo
    if margen.maximo != guardado_max:
        cuerpo["threshold_high"] = margen.maximo
    return cuerpo


def mensaje_error(status: int, detalle: str = "") -> str:
    """Un error de la API al guardar, explicado en castellano y con «margen» en lugar de «umbral»."""
    if status == 0:
        return "No se puede conectar con el servidor. Inténtalo de nuevo."
    if status == 403:
        return "No tienes permiso para cambiar márgenes."
    if status == 404:
        return "Este sensor ya no existe. Recarga la página."
    if status == 422:
        d = (detalle or "").strip()
        # El detalle de un 422 de validación de campos es una lista de Python, no una frase.
        if not d or d[0] in "[{":
            return "El servidor no ha aceptado esos valores."
        if "menor" in d and "máximo" in d:
            return MSG_ORDEN
        return d.replace("umbrales", "márgenes").replace("umbral", "margen").rstrip(".") + "."
    if status >= 500:
        return "El servidor no ha podido guardar el margen. Inténtalo de nuevo."
    return "No se ha podido guardar el margen."


# --------------------------------------------------------------------------------------------- lecturas fuera
def _cdf(x: float, mn: float, avg: float, mx: float) -> float:
    """Fracción de lecturas de un tramo por debajo de ``x``, sabiendo solo su mínimo, media y máximo.

    Se supone la mitad de las lecturas entre el mínimo y la media y la otra mitad entre la media y el
    máximo, repartidas por igual en cada mitad. Es una estimación: la API da el histórico agregado
    (un tramo por hora), no las lecturas sueltas.
    """
    if x <= mn:
        return 0.0
    if x >= mx:
        return 1.0
    if x < avg:
        return 0.5 * (x - mn) / (avg - mn)
    if mx == avg:
        return 1.0
    return 0.5 + 0.5 * (x - avg) / (mx - avg)


def pct_fuera(puntos: list[list[float]], bajo: float | None, alto: float | None) -> float | None:
    """% de las lecturas de la semana que habrían quedado fuera del margen ``[bajo, alto]``.

    ``puntos`` son los tramos de ``GET /api/sensors/{id}/history?range=7d``: ``[mín., media, máx., nº de
    lecturas]``. Un tramo entero dentro o entero fuera cuenta exacto; uno que cruza el límite se estima
    (:func:`_cdf`). ``None`` si no hay lecturas; 0 si no hay ningún límite.
    """
    total = fuera = 0.0
    for p in puntos:
        mn, avg, mx, n = float(p[0]), float(p[1]), float(p[2]), float(p[3])
        if n <= 0:
            continue
        total += n
        if mx <= mn:  # todas iguales
            if (bajo is not None and mn < bajo) or (alto is not None and mn > alto):
                fuera += n
            continue
        parte = 0.0
        if bajo is not None:
            parte += _cdf(bajo, mn, avg, mx)
        if alto is not None:
            parte += 1.0 - _cdf(alto, mn, avg, mx)
        fuera += n * min(1.0, parte)
    return None if total <= 0 else 100.0 * fuera / total


def pct_txt(pct: float) -> str:
    """«menos del 1 %» o «12 %» (el 0 exacto no llega aquí: se dice «ninguna»)."""
    return "menos del 1 %" if pct < 1 else f"{round(pct)} %"


def frase_fuera(pct: float | None, sin_limites: bool) -> tuple[str, str]:
    """La frase de debajo de la barra y su tono (``ok`` · ``aviso`` · ``info``)."""
    if sin_limites:
        return "Sin ningún margen, este sensor no avisará nunca.", "aviso"
    if pct is None:
        return "Aún no hay lecturas de la semana con las que comparar.", "info"
    if pct == 0:
        return "Con este margen, ninguna lectura de la semana habría quedado fuera.", "ok"
    tono = "aviso" if pct >= 10 else "info"
    articulo = "" if pct < 1 else "el "
    return f"Con este margen, {articulo}{pct_txt(pct)} de las lecturas de la semana habría quedado fuera.", tono


# --------------------------------------------------------------------------------------------- barra
def dominio(valores: list[float]) -> tuple[float, float]:
    """El rango que enseña la barra: de lo más bajo a lo más alto que hay que dibujar, con un 10 % de aire."""
    if not valores:
        return 0.0, 100.0
    lo, hi = min(valores), max(valores)
    if hi - lo < 1e-9:
        lo, hi = lo - 1, hi + 1
    aire = (hi - lo) * 0.10
    return lo - aire, hi + aire


def pos(valor: float, d0: float, d1: float) -> float:
    """Dónde cae ``valor`` en la barra, de 0 a 100, sin salirse."""
    return round(max(0.0, min(100.0, 100.0 * (valor - d0) / (d1 - d0))), 2)


def paso(d0: float, d1: float) -> float:
    """Cuánto cambia un valor al arrastrar un extremo (un 1 % del rango, redondeado a 1, 0,1, 0,01…)."""
    p = 10 ** math.floor(math.log10(max((d1 - d0) / 100, 1e-6)))
    return max(p, 0.01)


# --------------------------------------------------------------------------------------------- textos
# Estado de cada sensor: (clase, texto corto). La clase la lee ajustes.css.
ESTADOS: dict[str, tuple[str, str]] = {
    "ok": ("ok", "En margen"),
    "LOW": ("fuera", "Fuera de margen"),
    "HIGH": ("fuera", "Fuera de margen"),
    "offline": ("sin_senal", "Sin señal"),
    "sin_datos": ("sin_datos", "Esperando datos"),
}
DETALLE_ESTADO = {"LOW": "por debajo del mínimo", "HIGH": "por encima del máximo"}
ORDEN_TIPO = {t: i for i, t in enumerate(NOMBRES_TIPO)}  # temperatura, humedad_suelo, luminosidad…


def _fecha(texto: str | None) -> datetime | None:
    if not texto:
        return None
    try:
        return datetime.fromisoformat(texto.replace("Z", "+00:00")).astimezone(timezone.utc)
    except ValueError:
        return None


def hace_txt(texto: str | None, ahora: datetime) -> str:
    """«ahora» · «hace 5 min» · «hace 3 h» · «el 28/11 21:40»: cuánto hace de la última lectura."""
    d = _fecha(texto)
    if d is None:
        return ""
    seg = max(0, int((ahora - d).total_seconds()))
    if seg < 90:
        return "ahora"
    if seg < 3600:
        return f"hace {seg // 60} min"
    if seg < 86400:
        return f"hace {seg // 3600} h"
    return f"el {d.astimezone(ZONA):%d/%m %H:%M}"


def valor_txt(valor: float | None, unidad: str) -> str:
    """«23,7 ºC» · «41 %» (coma decimal); «—» si no hay lectura."""
    if valor is None:
        return "—"
    return f"{numero_txt(valor)} {unidad}".strip()


def ordenar(sensores: list[dict]) -> list[dict]:
    """Los sensores de una finca por tipo (temperatura, humedad del suelo…) y después por código."""
    return sorted(sensores, key=lambda s: (ORDEN_TIPO.get(s["tipo_id"], 99), s["id"]))


def sensor_base(snap: dict, ahora: datetime) -> dict[str, Any]:
    """Lo que no cambia al editar: un sensor de ``GET /api/dashboard`` en el formato de la pantalla."""
    sen, ultima = snap.get("sensor") or {}, snap.get("last") or {}
    tipo = sen.get("type", "")
    unidad = sen.get("unit", "")
    estado = "baja" if sen.get("is_active") is False else snap.get("status", "sin_datos")
    clase, texto = ("baja", "Dado de baja") if estado == "baja" else ESTADOS.get(estado, ESTADOS["sin_datos"])
    nombre_tipo = NOMBRES_TIPO.get(tipo, tipo)
    desc = (sen.get("description") or "").strip()
    return {
        "id": sen.get("id", ""),
        "tipo_id": tipo,
        "nombre": desc or nombre_tipo,
        "tipo": nombre_tipo if desc and desc != nombre_tipo else "",
        "unidad": unidad,
        "bajo": sen.get("threshold_low"),
        "alto": sen.get("threshold_high"),
        "estado": clase,
        "estado_txt": texto,
        "estado_detalle": DETALLE_ESTADO.get(estado, ""),
        "valor": valor_txt(ultima.get("value"), unidad) if ultima else "—",
        "valor_num": ultima.get("value"),
        "hace": hace_txt(ultima.get("timestamp"), ahora) if ultima else "",
    }


def semana_de(historia: dict | None) -> dict[str, Any]:
    """El histórico de 7 días de un sensor, reducido a lo que usa la pantalla (puntos y resumen)."""
    if not historia:
        return {"puntos": [], "min": None, "avg": None, "max": None, "n": 0}
    resumen = historia.get("summary") or {}
    puntos = [[p["min"], p["avg"], p["max"], p["count"]] for p in historia.get("points") or []]
    return {"puntos": puntos, "min": resumen.get("min"), "avg": resumen.get("avg"), "max": resumen.get("max"),
            "n": resumen.get("count", 0)}


def _minuscula(texto: str) -> str:
    return texto[:1].lower() + texto[1:]


def _num(valor: float | None, borde: float) -> str:
    """El número de un extremo para ``aria-valuenow`` (con punto); sin límite, el borde de la barra."""
    return str(round(borde if valor is None else valor, 4))


def _lado(valor: float | None, unidad: str) -> str:
    return "sin límite" if valor is None else f"{numero_txt(valor)} {unidad}"


def fila(base: dict, semana: dict | None, borrador: dict | None, estado: dict | None) -> dict[str, Any]:
    """Todo lo que pinta una tarjeta de sensor, a partir de lo guardado, la semana y lo que se está editando.

    ``borrador`` son los textos de los campos si se han tocado (``{"min": "12,5", "max": ""}``); sin él, se
    ven los márgenes guardados. ``estado`` es el de guardar (``{"fase": "guardando"|"guardado"|"error",
    "texto": …}``). Se recalcula en cada pulsación: la barra y la frase se mueven mientras se escribe.
    """
    semana = semana or semana_de(None)
    bajo, alto = base["bajo"], base["alto"]
    min_txt = borrador["min"] if borrador and "min" in borrador else numero_txt(bajo)
    max_txt = borrador["max"] if borrador and "max" in borrador else numero_txt(alto)
    margen = validar(min_txt, max_txt)
    cambiado = (min_txt, max_txt) != (numero_txt(bajo), numero_txt(alto)) and (
        not margen.valido or (margen.minimo, margen.maximo) != (bajo, alto)
    )

    # Qué margen dibujar: el que se está escribiendo (un lado mal escrito se queda como estaba guardado).
    # Con el orden al revés (mín. ≥ máx.) no hay margen que dibujar: se enseña el guardado.
    efectivo_bajo = bajo if margen.err_min or margen.err_orden else margen.minimo
    efectivo_alto = alto if margen.err_max or margen.err_orden else margen.maximo
    hay_semana = bool(semana["puntos"]) and semana["min"] is not None
    valores = [v for v in (bajo, alto, efectivo_bajo, efectivo_alto, base["valor_num"]) if v is not None]
    if hay_semana:
        valores += [semana["min"], semana["max"]]
    d0, d1 = dominio(valores)

    pct = pct_fuera(semana["puntos"], efectivo_bajo, efectivo_alto) if hay_semana else None
    frase, tono = frase_fuera(pct, efectivo_bajo is None and efectivo_alto is None)
    antes = ""
    if cambiado and hay_semana and (efectivo_bajo, efectivo_alto) != (bajo, alto):
        p0 = pct_fuera(semana["puntos"], bajo, alto)
        antes = "Con el margen guardado: " + ("ninguna" if p0 == 0 else pct_txt(p0)) + "."

    b0 = pos(efectivo_bajo, d0, d1) if efectivo_bajo is not None else 0.0
    b1 = pos(efectivo_alto, d0, d1) if efectivo_alto is not None else 100.0
    s0 = pos(semana["min"], d0, d1) if hay_semana else 0.0
    s1 = pos(semana["max"], d0, d1) if hay_semana else 0.0
    # La parte de la semana que cae dentro del margen (para pintarla en verde sobre el resto, en terracota).
    i0, i1 = max(b0, s0), min(b1, s1)
    if i1 < i0:
        i1 = i0

    unidad = base["unidad"]
    if hay_semana:
        resumen = (f"Esta semana: de {numero_txt(semana['min'])} a {numero_txt(semana['max'])} {unidad}, "
                   f"media {numero_txt(semana['avg'])} {unidad}.")
    else:
        resumen = "Sin lecturas esta semana."
    etiqueta = f"Margen: mínimo {_lado(efectivo_bajo, unidad)}, máximo {_lado(efectivo_alto, unidad)}. {resumen} {frase}"

    # Un solo texto de error para los dos campos (lo lee el lector de pantalla con ``aria-describedby``).
    partes = [f"{lado}: {_minuscula(e)}" for lado, e in (("Mínimo", margen.err_min), ("Máximo", margen.err_max)) if e]
    error = " ".join(partes) or margen.err_orden

    estado = estado or {}
    return {
        **{k: base[k] for k in ("id", "nombre", "tipo", "unidad", "estado", "estado_txt", "estado_detalle", "valor", "hace")},
        "min_txt": min_txt, "max_txt": max_txt,
        "err_min": margen.err_min, "err_max": margen.err_max, "err_orden": margen.err_orden,
        "error": error, "cambiado": cambiado, "valido": margen.valido,
        "puede_guardar": cambiado and margen.valido,
        # barra (posiciones de 0 a 100) y rango que usa el arrastre
        "b0": b0, "b1": b1, "s0": s0, "s1": s1, "i0": i0, "i1": i1,
        "media": pos(semana["avg"], d0, d1) if hay_semana else 0.0,
        "ahora": pos(base["valor_num"], d0, d1) if base["valor_num"] is not None else -1.0,
        "hay_semana": hay_semana, "sin_min": efectivo_bajo is None, "sin_max": efectivo_alto is None,
        "d0": round(d0, 4), "d1": round(d1, 4), "paso": paso(d0, d1),
        # para el ``role="slider"`` de cada extremo: valor numérico (con punto) y su texto
        "vn_min": _num(efectivo_bajo, round(d0, 4)), "vn_max": _num(efectivo_alto, round(d1, 4)),
        "vt_min": _lado(efectivo_bajo, unidad), "vt_max": _lado(efectivo_alto, unidad),
        "resumen": resumen, "frase": frase, "tono": tono, "antes": antes, "etiqueta": etiqueta,
        "fase": estado.get("fase", ""), "texto": estado.get("texto", ""),
        # ayudas de la pantalla (#172): tipo, margen recomendado y qué hacer para poder guardar
        "tipo_id": base.get("tipo_id", ""),
        **recomendacion(base.get("tipo_id", ""), margen, unidad),
        "pista": pista(cambiado, margen.valido, estado.get("fase", "")),
    }


# --------------------------------------------------------------------------------------------- ayudas (#172)
# Márgenes recomendados por tipo de sensor para la Costa Tropical (los mismos del seed): un punto de partida que se
# aplica con un clic. ``None`` = sin límite por ese lado (la luz no tiene mínimo; el depósito no tiene máximo).
RECOMENDADO: dict[str, tuple[float | None, float | None]] = {
    "temperatura": (8.0, 35.0),
    "humedad_suelo": (25.0, 60.0),
    "humedad_ambiente": (30.0, 85.0),
    "luminosidad": (None, 100.0),
    "nivel_deposito": (20.0, None),
}
FILTROS: dict[str, str] = {"todos": "Todos", "atencion": "Necesitan atención", "ok": "En margen"}
PRIORIDAD = {"fuera": 0, "sin_senal": 1, "sin_datos": 2, "ok": 3, "baja": 4}  # lo urgente arriba


def rango_txt(bajo: float | None, alto: float | None, unidad: str) -> str:
    """«8 – 35 ºC», «desde 20 %», «hasta 100 klx» o «sin límites»."""
    u = f" {unidad}" if unidad else ""
    if bajo is not None and alto is not None:
        return f"{numero_txt(bajo)} – {numero_txt(alto)}{u}"
    if bajo is not None:
        return f"desde {numero_txt(bajo)}{u}"
    if alto is not None:
        return f"hasta {numero_txt(alto)}{u}"
    return "sin límites"


def recomendacion(tipo: str, margen: Margen, unidad: str) -> dict[str, Any]:
    """El margen recomendado del tipo y si lo que hay en los campos ya es ese."""
    rec = RECOMENDADO.get(tipo)
    if rec is None:
        return {"rec_txt": "", "rec_min": "", "rec_max": "", "es_recomendado": True}
    igual = margen.valido and (margen.minimo, margen.maximo) == rec
    return {"rec_txt": rango_txt(rec[0], rec[1], unidad), "rec_min": numero_txt(rec[0]), "rec_max": numero_txt(rec[1]),
            "es_recomendado": igual}


def pista(cambiado: bool, valido: bool, fase: str) -> str:
    """Una frase bajo los botones que dice qué falta, para que «Guardar» desactivado no sea un misterio."""
    if fase in ("guardando", "guardado"):
        return ""
    if not cambiado:
        return "Cambia el mínimo o el máximo y pulsa Guardar."
    if not valido:
        return "Corrige el valor marcado para poder guardar."
    return "Tienes cambios sin guardar."


def necesita_atencion(f: dict[str, Any]) -> bool:
    return f.get("estado") in ("fuera", "sin_senal")


def filtrar(filas: list[dict[str, Any]], filtro: str = "todos", q: str = "") -> list[dict[str, Any]]:
    """Las tarjetas que dejan pasar el filtro y la búsqueda, con lo urgente arriba."""
    q = q.strip().lower()

    def pasa(f):
        if filtro == "atencion" and not necesita_atencion(f):
            return False
        if filtro == "ok" and f.get("estado") != "ok":
            return False
        if q and not any(q in str(f.get(k, "")).lower() for k in ("nombre", "id", "tipo", "estado_txt")):
            return False
        return True

    return sorted((f for f in filas if pasa(f)), key=lambda f: PRIORIDAD.get(f.get("estado", ""), 5))


def frase_pendientes(n: int) -> str:
    if not n:
        return ""
    return f"Tienes cambios sin guardar en {n} sensor" + ("" if n == 1 else "es") + "."
