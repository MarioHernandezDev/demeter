"""Estado del asistente «Añadir parcela» (``/parcelas/nueva``): fases 1 y 3 del gemelo digital.

Pasos: ``datos`` → ``como`` → ``contorno`` (aquí se crea) → ``bancales`` → ``gemelo`` → ``listo``. El dibujo vive en el
componente React (:mod:`demeter.components.editor_contorno`), que avisa aquí de cada cambio; este
estado guarda el contorno, el formulario y crea la parcela con ``POST /api/parcels``.

En ``bancales`` el editor muestra los muros y deja corregirlos (dibujar, borrar, marcar como
revisado); aquí se piden al motor (``POST /api/gemelo/detectar``) y se ajustan al relieve
(``POST /api/gemelo/ajustar``). Cuando el estado cambia los muros (detección o imán) sube
``version`` y el editor los toma como nuevos, con su deshacer. El editor devuelve los muros
corregidos con ``poner_muros`` cada vez que cambian. Guardarlos en la parcela llega con el gemelo
3D (fase 4); mientras, el editor los conserva como borrador en el navegador.

Las reglas que no dependen de Reflex (qué paso se puede abrir, el cuerpo de la petición) son
funciones sueltas para poder probarlas sin servidor.
"""

from __future__ import annotations

import asyncio
import math

import reflex as rx

from demeter.api.geo import forma_medidas, polygon_area_m2
from demeter.api.schemas import Polygon as _Polygon
from demeter.services import sensores_catalogo
from demeter.state import api
from demeter.state.auth import AuthState

PASOS = ("datos", "como", "contorno", "bancales", "gemelo", "listo")
TITULOS = {
    "datos": "Datos", "como": "Cómo", "contorno": "Contorno", "bancales": "Bancales", "gemelo": "3D", "listo": "Listo",
}
CON_PARCELA = ("bancales", "gemelo", "listo")
# Capas del editor de la finca (fase 6): «bancales» (muros) y las de elementos de assets/gemelo/elementos.jsx
CAPAS_EDITOR = ("bancales", "zonas", "arboles", "sensores")
TIPOS_ZONA = {  # fase 9c: qué hay en cada zona de cultivo
    "arboles": ("Árboles", "Frutales: aguacate, mango, olivo…", "#6fcf5a"),
    "cultivo": ("Cultivo", "Hortícola al aire libre", "#e0b84a"),
    "invernadero": ("Invernadero", "Cultivo bajo plástico", "#bcd7e6"),
}
CULTIVOS_ZONA = {  # lo que se puede elegir en cada tipo de zona (el primero, por defecto)
    "arboles": ("aguacate", "mango", "chirimoya", "olivo", "almendro", "cítricos"),
    "cultivo": ("hortalizas", "tomate", "pimiento", "judía", "patata", "lechuga"),
    "invernadero": ("tomate", "pimiento", "pepino", "calabacín", "judía", "sandía"),
}


def cultivo_por_defecto(tipo: str, cultivo_parcela: str = "") -> str:
    """El cultivo de una zona nueva: el de la parcela si encaja con el tipo; si no, el primero."""
    opciones = CULTIVOS_ZONA.get(tipo, CULTIVOS_ZONA["cultivo"])
    return cultivo_parcela if cultivo_parcela in opciones else opciones[0]
TIPOS_ELEMENTOS = ("tree", "greenhouse", "pipe")  # los que guarda PUT /api/parcels/{id}/elementos  # pasos a los que solo se llega con la parcela creada
TIMEOUT_DETECCION_S = 120  # la primera vez descarga la ortofoto del IGN: puede tardar
UMBRAL_DUDA = 0.7  # por debajo de esta confianza un muro detectado se marca «por revisar»
ZOOM_DIBUJO = 15.5  # por debajo no se distinguen los árboles: mejor acercarse antes de dibujar
CULTIVOS = ("aguacate", "mango", "chirimoya", "olivo", "almendro", "cítricos", "hortalizas")
ROLES_EDITORES = ("admin", "tecnico")


def cultivo_final(cultivo: str, otro: str) -> str:
    """El cultivo que se guarda: el chip elegido o, con «otro», lo que se haya escrito."""
    return (otro if cultivo == "otro" else cultivo).strip()


def cuerpo(nombre: str, lugar: str, cultivo: str, boundary: dict) -> dict:
    """Cuerpo de ``POST /api/parcels``: el servidor calcula el centro y los m² del contorno."""
    return {"name": nombre.strip(), "location": lugar.strip(), "crop": cultivo.strip(), "boundary": boundary}


def faltan(nombre: str, lugar: str, cultivo: str) -> str:
    """Qué falta en el formulario (vacío si está completo), en una frase."""
    huecos = [t for t, v in (("el nombre", nombre), ("el municipio o paraje", lugar), ("el cultivo", cultivo)) if not v.strip()]
    if not huecos:
        return ""
    return "Falta " + (huecos[0] if len(huecos) == 1 else ", ".join(huecos[:-1]) + " y " + huecos[-1])


def muros_de_deteccion(respuesta: dict) -> list[dict]:
    """Los muros de ``/api/gemelo/detectar`` en el formato del editor (con ``id`` y ``origen``)."""
    return [
        {"id": f"a{i}", "coordinates": m["coordinates"], "conf": float(m.get("conf", 1.0)), "origen": "auto", "revisado": False}
        for i, m in enumerate(respuesta.get("muros") or [])
        if len(m.get("coordinates") or []) >= 2
    ]


def aplicar_ajuste(muros: list[dict], ids: list[str], respuesta: dict) -> list[dict]:
    """Sustituye la forma de los muros ``ids`` por la que devolvió ``/api/gemelo/ajustar`` (mismo orden).

    Los que el imán movió quedan como ``ajustado`` y revisados (el relieve confirma el escalón);
    los que no tenían escalón cerca no cambian."""
    nuevos = dict(zip(ids, respuesta.get("muros") or []))
    salida = []
    for m in muros:
        a = nuevos.get(m["id"])
        if a and a.get("movido_m", 0) > 0:
            m = {**m, "coordinates": a["coordinates"], "origen": "ajustado", "revisado": True}
        salida.append(m)
    return salida


def cuerpo_terreno(muros: list[dict], alturas: list[dict]) -> dict:
    """Cuerpo de ``PUT /api/parcels/{id}/terreno`` a partir de los muros del editor."""
    origenes = ("auto", "manual", "ajustado")
    return {
        "muros": [
            {"coordinates": m["coordinates"], "origen": m.get("origen") if m.get("origen") in origenes else "manual"}
            for m in muros
            if len(m.get("coordinates") or []) >= 2
        ],
        "alturas": [{"punto": a["punto"], "cota_m": float(a["cota_m"])} for a in alturas if a.get("punto")],
    }


def cuerpo_elementos(elementos: list[dict], tipos: tuple[str, ...] = TIPOS_ELEMENTOS) -> dict:
    """Cuerpo de ``PUT /api/parcels/{id}/elementos``: solo los tipos editables y sus campos."""
    return {
        "elementos": [
            {"type": e["type"], "subtype": e.get("subtype"), "height_m": e.get("height_m"), "geometry": e["geometry"]}
            for e in elementos
            if e.get("type") in tipos and isinstance(e.get("geometry"), dict)
        ]
    }


def dentro_de(elementos: list[dict], boundary: dict, margen: float = 0.0002) -> list[dict]:
    """Los elementos con todos sus puntos en la caja del contorno (+~20 m), la misma regla que el servidor
    (``gemelo_parcela._validar``): uno fuera hace fallar todo el guardado con un 422."""
    try:
        ring = boundary["coordinates"][0]
    except (KeyError, IndexError, TypeError):
        return elementos
    w, e_ = min(p[0] for p in ring) - margen, max(p[0] for p in ring) + margen
    s_, n = min(p[1] for p in ring) - margen, max(p[1] for p in ring) + margen

    def puntos(g):
        c = g.get("coordinates")
        return [c] if g.get("type") == "Point" else c[0] if g.get("type") == "Polygon" else c

    def ok(el):
        try:
            return all(w <= p[0] <= e_ and s_ <= p[1] <= n for p in puntos(el["geometry"]))
        except (KeyError, IndexError, TypeError):
            return True  # geometría rara: que la valide el servidor
    return [el for el in elementos if ok(el)]


MARCO_MIN_M, MARCO_MAX_M = 1.0, 20.0  # marco de plantación razonable (m)


def metros(valor, defecto: float) -> float:
    """Un número de metros del formulario del marco, acotado (coma o punto decimal)."""
    try:
        v = float(str(valor).replace(",", "."))
    except (TypeError, ValueError):
        return defecto
    return round(min(MARCO_MAX_M, max(MARCO_MIN_M, v)), 1)


def anillos_bancales(gemelo: dict) -> list[list[list[float]]]:
    """Los contornos ``[[lon, lat], ...]`` de los bancales de un gemelo (para «Rellenar»)."""
    salida = []
    for b in gemelo.get("bancales") or []:
        c = (b.get("contorno") or {}).get("coordinates") or []
        if c and len(c[0]) >= 4:
            salida.append(c[0])
    return salida


def densidad_txt(n_arboles: int, area_m2: float) -> str:
    """Árboles por hectárea, para el panel (``—`` si no se sabe)."""
    if not area_m2 or not n_arboles:
        return "—"
    return f"{round(n_arboles / (area_m2 / 10_000))}".replace(",", ".") + " /ha"


def con_cultivo(elementos: list[dict], cultivo: str) -> list[dict]:
    """Todos los árboles pasan a ``cultivo`` (el resto de elementos no cambia)."""
    return [{**e, "subtype": cultivo} if e.get("type") == "tree" else e for e in elementos]


SEPARACION_ARBOLES_M = 1.5  # un árbol nuevo no se pone a menos de esto de otro (fase 7b)


def anadir_arboles(elementos: list[dict], puntos: list[list[float]], cultivo: str) -> tuple[list[dict], int]:
    """Añade árboles en ``puntos`` ``[lon, lat]`` sin repetir los que ya hay (a menos de 1,5 m).

    Devuelve la lista nueva y cuántos se han añadido."""
    if not puntos:
        return elementos, 0
    k = math.cos(math.radians(puntos[0][1]))
    a_m = lambda p: (p[0] * 111_320 * k, p[1] * 110_540)  # noqa: E731
    celda = lambda x, y: (math.floor(x / SEPARACION_ARBOLES_M), math.floor(y / SEPARACION_ARBOLES_M))  # noqa: E731
    ocupadas: dict[tuple[int, int], list[tuple[float, float]]] = {}

    def libre(x: float, y: float) -> bool:
        cx, cy = celda(x, y)
        return not any(
            math.hypot(ox - x, oy - y) < SEPARACION_ARBOLES_M
            for dx in (-1, 0, 1) for dy in (-1, 0, 1) for ox, oy in ocupadas.get((cx + dx, cy + dy), [])
        )

    def marcar(x: float, y: float) -> None:
        ocupadas.setdefault(celda(x, y), []).append((x, y))

    for e in elementos:
        g = e.get("geometry") or {}
        if e.get("type") == "tree" and g.get("type") == "Point":
            marcar(*a_m(g["coordinates"]))
    nuevos = []
    for p in puntos:
        x, y = a_m(p)
        if libre(x, y):
            marcar(x, y)
            nuevos.append({"type": "tree", "subtype": cultivo or None, "height_m": None,
                           "geometry": {"type": "Point", "coordinates": [round(p[0], 7), round(p[1], 7)]}})
    return elementos + nuevos, len(nuevos)


def sensores_como_elementos(sensores: list[dict]) -> list[dict]:
    """Los sensores activos con posición, como elementos del editor (``type="sensor"``, ``id`` = su código)."""
    return [
        {"type": "sensor", "subtype": s["type"], "id": s["id"], "height_m": None,
         "geometry": {"type": "Point", "coordinates": [s["longitude"], s["latitude"]]}}
        for s in sensores
        if s.get("is_active", True) and s.get("latitude") is not None and s.get("longitude") is not None
    ]


def plan_sensores(elementos: list[dict], guardados: dict[str, list[float]]) -> dict:
    """Qué hay que hacer en la API al guardar los sensores del editor.

    ``nuevos``: índices (en ``elementos``) de los sensores sin código → ``POST``; ``movidos``:
    ``(código, lon, lat)`` de los que cambiaron de sitio → ``PATCH``; ``quitados``: códigos que ya no
    están → baja (``PATCH is_active=false``; conservan sus lecturas)."""
    nuevos, movidos, vistos = [], [], set()
    for i, e in enumerate(elementos):
        if e.get("type") != "sensor":
            continue
        lon, lat = e["geometry"]["coordinates"][:2]
        codigo = e.get("id")
        if not codigo:
            nuevos.append(i)
            continue
        vistos.add(codigo)
        antes = guardados.get(codigo)
        if antes is None or abs(antes[0] - lon) > 1e-7 or abs(antes[1] - lat) > 1e-7:
            movidos.append((codigo, lon, lat))
    quitados = [c for c in guardados if c not in vistos]
    return {"nuevos": nuevos, "movidos": movidos, "quitados": quitados}


def zonas_como_elementos(zonas: list[dict]) -> list[dict]:
    """Las zonas de cultivo de la API como polígonos del editor (``type="zone"``, ``subtype`` = su tipo)."""
    from demeter.gemelo.sensores_sitio import tipo_por_cultivo

    return [
        {"type": "zone", "subtype": z.get("kind") or tipo_por_cultivo(z.get("crop")), "id": z["id"],
         "height_m": None, "geometry": z["boundary"], "crop": z.get("crop")}
        for z in zonas
        if isinstance(z.get("boundary"), dict)
    ]


def nombres_zonas(elementos: list[dict], guardadas: dict[str, dict]) -> list[str]:
    """El nombre de cada zona del editor: el guardado si ya existía; si no, «Árboles 2», «Invernadero 1»…"""
    usados = {str(g.get("name")) for g in guardadas.values()}
    cuenta: dict[str, int] = {}
    salida = []
    for e in elementos:
        if e.get("type") != "zone":
            continue
        g = guardadas.get(str(e.get("id"))) if e.get("id") is not None else None
        if g:
            salida.append(str(g["name"]))
            continue
        base = TIPOS_ZONA.get(e.get("subtype") or "", ("Zona",))[0]
        while True:
            cuenta[base] = cuenta.get(base, 0) + 1
            nombre = f"{base} {cuenta[base]}"
            if nombre not in usados:
                break
        usados.add(nombre)
        salida.append(nombre)
    return salida


def cuerpo_zonas(elementos: list[dict], guardadas: dict[str, dict], cultivo: str) -> dict:
    """Cuerpo de ``PUT /api/parcels/{id}/zonas`` con las zonas dibujadas."""
    zonas = [e for e in elementos if e.get("type") == "zone" and isinstance(e.get("geometry"), dict)]
    nombres = nombres_zonas(zonas, guardadas)
    out = []
    for e, nombre in zip(zonas, nombres):
        tipo = e.get("subtype") if e.get("subtype") in TIPOS_ZONA else "cultivo"
        g = guardadas.get(str(e.get("id"))) or {}
        crop = e.get("crop") or g.get("crop") or cultivo_por_defecto(tipo, cultivo)
        out.append({**({"id": e["id"]} if e.get("id") is not None else {}), "name": nombre, "kind": tipo,
                    "crop": crop, "boundary": e["geometry"]})
    return {"zonas": out}


def cuerpo_recomendar(boundary: dict, cultivo: str, elementos: list[dict], guardadas: dict[str, dict],
                      depositos: dict[str, dict]) -> dict:
    """Cuerpo de ``POST /api/gemelo/sensores-recomendados`` con lo que hay ahora en el editor."""
    zonas = cuerpo_zonas(elementos, guardadas, cultivo)["zonas"]
    return {
        "boundary": boundary, "cultivo": cultivo or "",
        "zonas": [{"nombre": z["name"], "tipo": z["kind"], "cultivo": z.get("crop") or "", "boundary": z["boundary"]}
                  for z in zonas],
        "arboles": [e["geometry"]["coordinates"][:2] for e in elementos if e.get("type") == "tree"],
        "sensores": [{"tipo": e.get("subtype") or "humedad_suelo", "codigo": e.get("id") or "",
                      "lon": e["geometry"]["coordinates"][0], "lat": e["geometry"]["coordinates"][1]}
                     for e in elementos if e.get("type") == "sensor"],
        "depositos": [{"nombre": d.get("name") or "Depósito", "lon": d["longitude"], "lat": d["latitude"]}
                      for d in depositos.values()
                      if not d.get("level_sensor_id") and d.get("latitude") is not None and d.get("longitude") is not None],
    }


def sensores_recomendados(recs: list[dict], elementos: list[dict], minimo_m: float = 1.0) -> list[dict]:
    """Las propuestas que faltan como sensores nuevos del editor (sin las ya cubiertas ni las repetidas)."""
    puestos = [(e.get("subtype"), e["geometry"]["coordinates"]) for e in elementos if e.get("type") == "sensor"]
    nuevos = []
    for r in recs:
        if r.get("ya_hay"):
            continue
        lon, lat = r["coordinates"][:2]
        k = math.cos(math.radians(lat))
        cerca = any(t == r["tipo"] and math.hypot((c[0] - lon) * 111_320 * k, (c[1] - lat) * 110_540) < minimo_m
                    for t, c in puestos)
        if cerca:
            continue
        e = {"type": "sensor", "subtype": r["tipo"], "height_m": None, "geometry": {"type": "Point", "coordinates": [lon, lat]}}
        nuevos.append(e)
        puestos.append((r["tipo"], [lon, lat]))
    return nuevos


def litros_de(texto) -> float | None:
    """Lo que se escribe en «Tamaño del depósito», en litros: ``20000``, ``20.000`` o ``20 000``
    (punto o espacio de miles) y coma decimal. ``None`` si no es un número mayor que 0."""
    t = str(texto or "").strip().replace(" ", "").replace(".", "").replace(",", ".")
    try:
        v = float(t)
    except ValueError:
        return None
    return v if 0 < v <= 100_000_000 else None


def texto_litros(litros: float) -> str:
    """``20.000 L · 20 m³``: con punto de miles, como el resto de la app."""
    txt = f"{litros:,.0f} L".replace(",", ".")
    if litros < 1000:
        return txt
    m3 = litros / 1000
    m3_txt = f"{round(m3):,}".replace(",", ".") if m3 >= 10 else f"{m3:.1f}".replace(".", ",").removesuffix(",0")
    return f"{txt} · {m3_txt} m³"


def deposito_de(t: dict) -> dict:
    """Un depósito de la API como fila del editor (los litros como texto, porque se escriben)."""
    cap = float(t["capacity_l"])
    return {"id": t["id"], "name": t["name"], "litros": str(int(cap)) if cap == int(cap) else str(cap),
            "level_sensor_id": t.get("level_sensor_id")}


def foto_deposito(t: dict) -> dict:
    """Lo que hay guardado de un depósito, para saber qué ha cambiado al guardar."""
    return {k: t.get(k) for k in ("name", "capacity_l", "level_sensor_id", "latitude", "longitude")}


def plan_depositos(depositos: list[dict], guardados: dict[str, dict], nivel: dict[str, list[float]]) -> dict:
    """Qué hay que hacer en la API con los depósitos del editor al guardar.

    ``nivel``: sensores «Nivel de depósito» que hay en el mapa (código → ``[lon, lat]``). Un depósito sin
    sensor se enlaza con el primero que esté libre, y se coloca donde está su sensor. Uno cuyo sensor ya
    no está se queda sin sensor. Devuelve ``nuevos`` (índice, cuerpo del POST), ``cambios`` (id, campos
    del PATCH), ``quitados`` (ids a borrar) e ``invalidos`` (índices sin un tamaño válido: no se tocan)."""
    usados = {d.get("level_sensor_id") for d in depositos if d.get("level_sensor_id") in nivel}
    libres = [c for c in nivel if c not in usados]
    nuevos, cambios, invalidos = [], [], []
    for i, d in enumerate(depositos):
        cap = litros_de(d.get("litros"))
        if cap is None:
            invalidos.append(i)
            continue
        sensor = d.get("level_sensor_id") if d.get("level_sensor_id") in nivel else None
        if sensor is None and libres:
            sensor = libres.pop(0)
        body = {"name": str(d.get("name") or "").strip() or f"Depósito {i + 1}", "capacity_l": cap,
                "level_sensor_id": sensor}
        if sensor is not None:
            body["longitude"], body["latitude"] = nivel[sensor][0], nivel[sensor][1]
        if d.get("id") is None:
            nuevos.append((i, body))
        else:
            antes = guardados.get(str(d["id"]), {})
            cambio = {k: v for k, v in body.items() if antes.get(k) != v}
            if cambio:
                cambios.append((d["id"], cambio))
    vivos = {str(d.get("id")) for d in depositos if d.get("id") is not None}
    quitados = [int(k) for k in guardados if k not in vivos]
    return {"nuevos": nuevos, "cambios": cambios, "quitados": quitados, "invalidos": invalidos}


def muros_guardados(gemelo: dict) -> list[dict]:
    """Los muros de ``GET /api/parcels/{id}/gemelo`` en el formato del editor (ya revisados)."""
    return [
        {"id": f"g{i}", "coordinates": m["coordinates"], "conf": 1.0, "origen": m.get("origen") or "manual", "revisado": True}
        for i, m in enumerate(gemelo.get("muros") or [])
    ]


LADO_DETECTOR_M = 450  # el detector no trabaja con zonas más grandes (demeter/gemelo/servicio.py)
PROPORCION_DUDOSOS = 0.3  # con más de un 30 % de muros dudosos, mejor revisar o dibujar a mano
LLANO_PCT = 5.0  # por debajo de esta pendiente media lo normal es que no haya bancales (fase 5b)


def lado_m(boundary: dict) -> int:
    """Lado mayor (m) de la caja del contorno ``[lon, lat]``: para saber si el detector llega."""
    ring = (boundary or {}).get("coordinates", [[]])[0]
    if len(ring) < 3:
        return 0
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    k = math.cos(math.radians(sum(lats) / len(lats)))
    ancho = math.radians(max(lons) - min(lons)) * 6_371_008.8 * k
    alto = math.radians(max(lats) - min(lats)) * 6_371_008.8
    return round(max(ancho, alto))


def consejo_deteccion(detectado: bool, n_auto: int, n_dudosos: int, lado: int, pendiente: float | None = None) -> dict:
    """El aviso del paso «Bancales» sobre la detección automática (fases 5 y 5b).

    ``{"nivel": "info" | "aviso", "texto": ..., "a_mano": bool, "sin_bancales": bool}``; ``a_mano`` =
    ofrecer «Dibujar a mano»; ``sin_bancales`` = ofrecer «No tiene bancales» (parcela casi plana).
    ``pendiente``: pendiente media en % (``None`` si no se sabe). Sin nada que decir: ``{}``.
    """
    if pendiente is not None and pendiente < LLANO_PCT and not detectado:
        return {
            "nivel": "aviso", "a_mano": False, "sin_bancales": True,
            "texto": f"Tu parcela es casi plana ({pendiente:.1f} % de pendiente media): es muy posible que no "
                     "tenga bancales. Si no los tiene, pulsa «No tiene bancales» y sigue con los árboles.".replace(".", ",", 1),
        }
    if lado > LADO_DETECTOR_M:
        return {
            "nivel": "aviso", "a_mano": True,
            "texto": f"Tu parcela mide unos {lado} m de lado y la detección automática solo llega a "
                     f"{LADO_DETECTOR_M} m. Dibuja los muros a mano: es rápido siguiendo la ortofoto.",
        }
    if not detectado:
        return {
            "nivel": "info", "a_mano": True,
            "texto": "La detección automática es orientativa (en pruebas): acierta bien en bancales limpios, "
                     "pero con arbolado denso se equivoca más. Si lo prefieres, dibuja los muros a mano.",
        }
    if n_auto == 0:
        return {
            "nivel": "aviso", "a_mano": True,
            "texto": "No he encontrado muros en la ortofoto. Si tu finca tiene bancales, dibújalos a mano "
                     "siguiendo el borde de arriba de cada uno.",
        }
    if n_dudosos > PROPORCION_DUDOSOS * n_auto:
        return {
            "nivel": "aviso", "a_mano": True,
            "texto": f"Hay muchos muros dudosos ({n_dudosos} de {n_auto}). Revísalos uno a uno o, si van muy "
                     "desencaminados, bórralos y dibújalos a mano.",
        }
    return {
        "nivel": "info", "a_mano": False,
        "texto": "Revisa siempre el resultado sobre la ortofoto: la detección es orientativa.",
    }


def por_revisar(muros: list[dict]) -> int:
    """Muros detectados con confianza baja que nadie ha revisado todavía."""
    return sum(1 for m in muros if m.get("origen") == "auto" and not m.get("revisado") and m.get("conf", 1) < UMBRAL_DUDA)


def formato_area(m2: float) -> str:
    """``9 600 m²`` o ``1,82 ha`` (como en el editor)."""
    if m2 >= 10_000:
        return f"{m2 / 10_000:.2f}".replace(".", ",").rstrip("0").rstrip(",") + " ha"
    return f"{round(m2):,}".replace(",", ".") + " m²"


class ParcelaNuevaState(rx.State):
    """Asistente «Añadir parcela»."""

    paso: str = "datos"
    zoom: float = 0.0

    # Lo que manda el editor
    boundary: dict = {}
    area_m2: float = 0.0
    perimetro_m: int = 0
    lado_max_m: int = 0
    contorno_valido: bool = False
    motivo: str = ""

    # Formulario
    nombre: str = ""
    lugar: str = ""
    cultivo: str = ""
    cultivo_otro: str = ""
    grupos_opciones: list[dict[str, str]] = []  # «¿De quién es?»: «Personal» (valor vacío) y mis grupos donde puedo crear fincas
    grupo_elegido: str = ""  # id del grupo elegido; vacío = personal

    enviando: bool = False
    error: str = ""
    error_nombre: str = ""
    creada_id: int = 0
    creada_nombre: str = ""
    creada_area: float = 0.0

    # Bancales (fase 3)
    muros: list[dict] = []  # lo que hay ahora en el editor
    muros_entrada: list[dict] = []  # lo que el estado le manda al editor (detección, imán)
    version: int = 0  # sube cada vez que el estado manda muros nuevos
    metros_muro: int = 0
    detectando: bool = False
    ajustando: bool = False
    detectado: bool = False
    n_auto: int = 0  # muros que encontró la última detección (para el aviso)
    # fase 5 del gemelo: lo que propuso la detección, para compartirlo (con permiso) frente a lo corregido
    muros_auto: list[dict] = []
    modelo_det: str = ""
    compartir: bool = False
    detectado_ahora: bool = False  # se ha detectado en esta sesión (no cuentan los muros ya guardados)
    dibujar_pedido: int = 0  # al subir, el editor activa la herramienta Dibujar
    pendiente_pct: float = -1.0  # pendiente media de la parcela (%); −1 = no se sabe (fase 5b)
    confirmar_llano: bool = False  # se está preguntando «¿seguro que tiene bancales?»
    llano_confirmado: bool = False  # ya dijo que sí: no se vuelve a preguntar
    hay_mdt02: bool = False
    aviso: str = ""

    # Gemelo 3D (fase 4)
    editando: bool = False  # «Editar gemelo» de una parcela que ya existía (?editar=ID)
    # ?editar=ID de una parcela que aún no tiene contorno («Dibujar contorno» del panel): se dibuja con
    # el paso «contorno», se guarda en ella (PUT …/boundary) y se sigue a «bancales».
    contorno_de: int = 0
    contorno_de_nombre: str = ""
    # ?contorno=ID («Cambiar el borde», fase 7): el mismo paso con el contorno que ya tiene, para moverlo
    cambiando_borde: bool = False

    # Modo manual (editor de fincas, fase 2): el contorno sale de unas medidas, no de dibujarlo
    manual: bool = False
    forma: str = "rect"  # «rect» o «l»
    medidas: dict[str, str] = {"ancho": "100", "largo": "50", "giro": "0", "hueco_ancho": "50", "hueco_largo": "25"}
    centro_vista: list[float] = []  # [lon, lat] del centro del mapa (ya centrado en el municipio)
    centro_forma: list[float] = []  # donde se puso la forma; vacío = aún no está en el mapa
    forma_mapa: list[list[float]] = []  # esquinas [lon, lat] que el editor toma como contorno…
    version_forma: int = 0  # …cada vez que sube
    error_forma: str = ""
    guardando: bool = False
    guardado: bool = False  # el gemelo de ahora ya está en la parcela
    version3d: int = 0  # al subir, el visor vuelve a pedir la escena
    alturas: list[dict] = []  # cotas fijadas a mano: [{punto: [lon, lat], cota_m}]
    cambios_alturas: int = 0  # cotas cambiadas en el 3D desde la última vez que se guardó
    n_bancales: int = 0
    desnivel_m: float = 0.0

    # Editor por capas (fase 6)
    capa: str = "bancales"
    elementos: list[dict] = []  # árboles, invernaderos, tuberías que hay ahora en el editor
    elementos_entrada: list[dict] = []  # lo que el estado le manda al editor
    version_elementos: int = 0
    cultivo_parcela: str = ""  # cultivo por defecto de los árboles nuevos
    previa3d: bool = False  # vista previa 3D desde el editor
    # Árboles (fase 7)
    marco_entre: float = 4.0  # m entre árboles de una fila
    marco_calle: float = 6.0  # m entre filas
    bancales_anillos: list[list[list[float]]] = []  # bancales guardados: lo que «Rellenar» llena
    rellenar_todo_pedido: int = 0  # al subir, el editor rellena todos los bancales (fase 7b)
    # Sensores (fase 9)
    sensor_tipo: str = "humedad_suelo"  # el elegido en la lista para «Poner»
    sensores_guardados: dict[str, list[float]] = {}  # código → [lon, lat] de los que ya están en la API
    # Zonas y recomendación de sensores (fase 9c)
    zona_tipo: str = "arboles"
    zona_cultivo: str = "aguacate"  # el cultivo de las zonas que se dibujen (p. ej. «todo olivos»)
    zonas_guardadas: dict[str, dict] = {}  # id → {name, crop} de las que ya están en la API
    recomendaciones: list[dict] = []
    avisos_recomendacion: list[str] = []
    recomendando: bool = False
    # De dónde sale el agua (fase 9b): «deposito» (con su tamaño) o «red» (pública o de regantes)
    origen_agua: str = "deposito"
    origen_guardado: str = "deposito"
    tipo_suelo: str = "franco"  # arenoso, franco o arcilloso (issue #128): cambia el consejo de riego
    suelo_guardado: str = "franco"
    depositos: list[dict] = []  # filas del editor: id (None si es nuevo), name, litros (texto), level_sensor_id
    depositos_guardados: dict[str, dict] = {}  # id → lo que hay en la API
    buscando_arboles: bool = False
    paso_arboles: str = ""  # «Descargando la ortofoto (10 %)»: progreso del trabajo en segundo plano

    # ---------------------------------------------------------------- derivados
    @rx.var
    def indice(self) -> int:
        return PASOS.index(self.paso) if self.paso in PASOS else 0

    @rx.var
    def area_txt(self) -> str:
        return formato_area(self.area_m2) if self.area_m2 else "—"

    @rx.var
    def creada_area_txt(self) -> str:
        return formato_area(self.creada_area) if self.creada_area else "—"

    @rx.var
    def falta(self) -> str:
        return faltan(self.nombre, self.lugar, cultivo_final(self.cultivo, self.cultivo_otro))

    @rx.var
    def puede_crear(self) -> bool:
        return self.contorno_valido and not self.falta and not self.enviando

    @rx.var
    def n_muros(self) -> int:
        return len(self.muros)

    @rx.var
    def n_dudosos(self) -> int:
        return por_revisar(self.muros)

    @rx.var
    def consejo(self) -> dict[str, str]:
        pendiente = self.pendiente_pct if self.pendiente_pct >= 0 else None
        c = consejo_deteccion(self.detectado_ahora, self.n_auto, por_revisar(self.muros), lado_m(self.boundary), pendiente)
        return {
            "nivel": c.get("nivel", ""), "texto": c.get("texto", ""),
            "a_mano": "si" if c.get("a_mano") else "", "sin_bancales": "si" if c.get("sin_bancales") else "",
        }

    @rx.var
    def ocupado(self) -> bool:
        return self.detectando or self.ajustando or self.guardando or self.buscando_arboles or self.recomendando

    @rx.var
    def n_arboles(self) -> int:
        return sum(1 for e in self.elementos if e.get("type") == "tree")

    @rx.var
    def defecto_elemento(self) -> dict[str, str]:
        if self.capa == "sensores":
            return {"subtype": self.sensor_tipo}
        if self.capa == "zonas":
            return {"subtype": self.zona_tipo, "crop": self.zona_cultivo}
        return {"subtype": self.cultivo_parcela} if self.capa == "arboles" and self.cultivo_parcela else {}

    @rx.var
    def n_sensores(self) -> int:
        return sum(1 for e in self.elementos if e.get("type") == "sensor")

    @rx.var
    def catalogo_sensores(self) -> list[dict]:
        """La lista de sensores, con cuántos de cada tipo hay puestos."""
        cuenta: dict[str, int] = {}
        for e in self.elementos:
            if e.get("type") == "sensor":
                cuenta[e.get("subtype") or ""] = cuenta.get(e.get("subtype") or "", 0) + 1
        salida = []
        for x in sensores_catalogo.lista():
            umbrales = " · ".join(
                f"{t} {v:g}" for t, v in (("bajo", x["umbral_bajo"]), ("alto", x["umbral_alto"])) if v is not None
            ) or "sin umbrales"
            apagado = x["tipo"] == "nivel_deposito" and self.origen_agua == "red"
            salida.append({**x, "umbrales": umbrales, "puestos": cuenta.get(x["tipo"], 0), "apagado": apagado})
        return salida

    @rx.var
    def tipos_zona(self) -> list[dict]:
        """Los tres tipos de zona con cuántas hay dibujadas y sus m²."""
        n: dict[str, int] = {}
        m2: dict[str, float] = {}
        for e in self.elementos:
            if e.get("type") != "zone":
                continue
            t = e.get("subtype") or "cultivo"
            n[t] = n.get(t, 0) + 1
            try:
                m2[t] = m2.get(t, 0.0) + polygon_area_m2(_Polygon.model_validate(e["geometry"]))
            except (ValueError, KeyError, TypeError):
                pass
        return [
            {"tipo": t, "nombre": nombre, "para": para, "color": color, "n": n.get(t, 0),
             "m2": (f"{m2[t]:,.0f} m²".replace(",", ".") if m2.get(t) else "")}
            for t, (nombre, para, color) in TIPOS_ZONA.items()
        ]

    @rx.var
    def cultivos_zona(self) -> list[str]:
        return list(CULTIVOS_ZONA.get(self.zona_tipo, ()))

    @rx.var
    def lista_zonas(self) -> list[dict]:
        """Las zonas dibujadas, para cambiar el cultivo de cada una."""
        nombres = nombres_zonas(self.elementos, self.zonas_guardadas)
        salida, k = [], 0
        for i, e in enumerate(self.elementos):
            if e.get("type") != "zone":
                continue
            tipo = e.get("subtype") if e.get("subtype") in TIPOS_ZONA else "cultivo"
            crop = e.get("crop") or cultivo_por_defecto(tipo, self.cultivo_parcela)
            opciones = list(CULTIVOS_ZONA[tipo])
            salida.append({"i": i, "nombre": nombres[k], "color": TIPOS_ZONA[tipo][2], "cultivo": crop,
                           "opciones": opciones if crop in opciones else [crop, *opciones]})
            k += 1
        return salida

    @rx.var
    def n_zonas(self) -> int:
        return sum(1 for e in self.elementos if e.get("type") == "zone")

    @rx.var
    def recomendaciones_vista(self) -> list[dict]:
        nombres = {x["tipo"]: (x["nombre"], x["color"]) for x in sensores_catalogo.lista()}
        orden = {"alta": 0, "media": 1, "baja": 2}
        recs = sorted(self.recomendaciones, key=lambda r: (bool(r.get("ya_hay")), orden.get(r.get("prioridad"), 3)))
        return [
            {**r, "nombre": nombres.get(r["tipo"], (r["tipo"], "#fff"))[0], "color": nombres.get(r["tipo"], ("", "#fff"))[1],
             "cubierto": bool(r.get("ya_hay")), "ya_hay": r.get("ya_hay") or "",
             "donde": f'{r["coordinates"][1]:.6f}, {r["coordinates"][0]:.6f}'}
            for r in recs
        ]

    @rx.var
    def n_recomendados_nuevos(self) -> int:
        return len(sensores_recomendados(self.recomendaciones, self.elementos))

    @rx.var
    def depositos_vista(self) -> list[dict]:
        """Los depósitos como se pintan: tamaño leído, sensor enlazado (o el que se enlazará al guardar)."""
        en_mapa = [e.get("id") for e in self.elementos
                   if e.get("type") == "sensor" and e.get("subtype") == "nivel_deposito"]
        codigos = {c for c in en_mapa if c}  # los recién puestos aún no tienen código
        enlazados = {d.get("level_sensor_id") for d in self.depositos if d.get("level_sensor_id") in codigos}
        libres = len(en_mapa) - len(enlazados)
        salida = []
        for i, d in enumerate(self.depositos):
            cap = litros_de(d.get("litros"))
            sensor = d.get("level_sensor_id") if d.get("level_sensor_id") in codigos else None
            if sensor:
                txt = f"Nivel: sensor {sensor}"
            elif libres > 0:
                libres -= 1
                txt = "Nivel: se enlaza al guardar con el sensor puesto en el mapa"
            else:
                txt = "Sin sensor de nivel: pon un «Nivel de depósito» en el mapa para saber cuánto queda"
            salida.append({
                "i": i, "name": d.get("name") or "", "litros": d.get("litros") or "",
                "tamano": texto_litros(cap) if cap else "Escribe cuántos litros caben",
                "error": cap is None and bool(str(d.get("litros") or "").strip()),
                "sensor": txt, "con_sensor": bool(sensor),
            })
        return salida

    @rx.var
    def capacidad_total(self) -> str:
        total = sum(litros_de(d.get("litros")) or 0 for d in self.depositos)
        return texto_litros(total) if total else "—"

    @rx.var
    def marco_plantacion(self) -> dict[str, float]:
        return {"entre": self.marco_entre, "calle": self.marco_calle}

    @rx.var
    def densidad(self) -> str:
        return densidad_txt(sum(1 for e in self.elementos if e.get("type") == "tree"), self.creada_area)

    @rx.var
    def desnivel_txt(self) -> str:
        return f"{self.desnivel_m:.1f} m".replace(".", ",")

    @rx.var
    def api_url(self) -> str:
        return api.base_url()

    # ---------------------------------------------------------------- carga
    @rx.event
    async def al_entrar(self):
        """``on_load``: cualquier cuenta con sesión puede dar de alta parcelas. Tras crear una, se empieza de cero."""
        borde = str(self.router.url.query_parameters.get("contorno", "")).strip()
        if borde.isdigit() and int(borde) > 0:
            self.reset()
            return ParcelaNuevaState.cargar_borde(int(borde))
        editar = str(self.router.url.query_parameters.get("editar", "")).strip()
        if editar.isdigit() and int(editar) > 0:
            # «Editar gemelo» desde el panel: si ya se está editando esa parcela, se sigue donde iba
            if not (self.editando and self.creada_id == int(editar) and self.paso != "listo"):
                self.reset()
                return ParcelaNuevaState.cargar_para_editar(int(editar))
            return None
        if self.paso == "listo" or self.editando:
            self.reset()
        self.error = ""
        if self.creada_id and not (self.boundary.get("coordinates") if self.boundary else None):
            return ParcelaNuevaState.recuperar_contorno
        return None

    @rx.event
    async def cargar_grupos(self):
        """``on_load`` (tras ``al_entrar``, que puede reiniciar el estado): los grupos donde puedo crear fincas."""
        token = (await self.get_state(AuthState)).token
        try:
            lista = await api.get("/api/groups", token)
        except api.ApiError:
            lista = []  # sin grupos se puede crear la finca personal igualmente
        self.grupos_opciones = [{"id": "", "nombre": "Personal"}] + [
            {"id": str(g["id"]), "nombre": g.get("name", "")} for g in lista if g.get("puede_crear_fincas")
        ]

    @rx.event
    def elegir_grupo(self, valor: str):
        self.grupo_elegido = valor

    @rx.event
    async def cargar_borde(self, parcela_id: int):
        """«Cambiar el borde» de una parcela ya creada: el paso «contorno» con su contorno puesto en el mapa
        para arrastrar los puntos; «Guardar contorno» lo cambia (``PUT …/boundary``) y sigue a los bancales."""
        token = (await self.get_state(AuthState)).token
        try:
            p = await api.get(f"/api/parcels/{int(parcela_id)}", token)
        except api.ApiError as exc:
            return AuthState.sesion_caducada if exc.caducada else rx.redirect("/parcelas")
        self.contorno_de = int(p["id"])
        self.contorno_de_nombre = str(p.get("name") or "")
        self.lugar = str(p.get("location") or "")
        self.paso, self.error = "contorno", ""
        anillo = ((p.get("boundary") or {}).get("coordinates") or [[]])[0]
        if len(anillo) >= 4:
            self.cambiando_borde = True
            self.forma_mapa = [list(x[:2]) for x in anillo[:-1]]
            self.version_forma += 1
        return None

    @rx.event
    async def cargar_para_editar(self, parcela_id: int):
        """Abre el editor de bancales con la parcela y los muros que ya tiene guardados."""
        token = (await self.get_state(AuthState)).token
        try:
            p, gem, elems, sens, agua, zon = await api.get_many(
                token,
                (f"/api/parcels/{int(parcela_id)}", None),
                (f"/api/parcels/{int(parcela_id)}/gemelo", None),
                (f"/api/parcels/{int(parcela_id)}/elementos", None),
                (f"/api/parcels/{int(parcela_id)}/sensors", None),
                (f"/api/parcels/{int(parcela_id)}/water", None),
                (f"/api/parcels/{int(parcela_id)}/zonas", None),
            )
        except api.ApiError as exc:  # pragma: no cover - get_many no lanza
            p, gem, elems, sens, agua, zon = exc, exc, exc, exc, exc, exc
        if isinstance(p, api.ApiError):
            if p.caducada:
                return AuthState.sesion_caducada
            return rx.redirect("/parcelas")
        if not p.get("boundary"):
            # sin contorno: se dibuja (paso «contorno», sin pedir datos) y se guarda en ella
            self.contorno_de = int(p["id"])
            self.contorno_de_nombre = str(p.get("name") or "")
            self.lugar = str(p.get("location") or "")
            self.paso = "contorno"
            self.error = ""
            return None
        self.editando = True
        self.creada_id = int(p["id"])
        self.creada_nombre = p["name"]
        self.creada_area = float(p.get("area_m2") or 0)
        self.cultivo_parcela = str(p.get("crop") or "")
        self.boundary = p["boundary"]
        self.origen_agua = self.origen_guardado = str(p.get("water_source") or "deposito")
        self.tipo_suelo = self.suelo_guardado = str(p.get("soil_type") or "franco")
        tanques = (agua.get("tanks") or []) if isinstance(agua, dict) else []
        self.depositos = [deposito_de(t) for t in tanques]
        self.depositos_guardados = {str(t["id"]): foto_deposito(t) for t in tanques}
        sensores = sens if isinstance(sens, list) else []
        de_sensores = sensores_como_elementos(sensores)
        self.sensores_guardados = {e["id"]: list(e["geometry"]["coordinates"][:2]) for e in de_sensores}
        zonas = zon if isinstance(zon, list) else []
        self.zonas_guardadas = {str(z["id"]): {"name": z["name"], "crop": z.get("crop")} for z in zonas}
        self.recomendaciones = []
        elementos = zonas_como_elementos(zonas) + (elems if isinstance(elems, list) else []) + de_sensores
        self.elementos = elementos
        self.elementos_entrada = elementos
        self.version_elementos += 1
        self.contorno_valido = True
        muros = muros_guardados(gem) if isinstance(gem, dict) else []
        self.bancales_anillos = anillos_bancales(gem) if isinstance(gem, dict) else []
        self._mandar(muros)
        self.detectado = bool(muros)
        self.guardado = bool(muros)
        self.paso = "bancales"
        return ParcelaNuevaState.ver_capacidades

    @rx.event
    async def recuperar_contorno(self):
        """Vuelve a pedir el contorno de la parcela creada (p. ej. si se perdió al recargar)."""
        token = (await self.get_state(AuthState)).token
        try:
            p = await api.get(f"/api/parcels/{int(self.creada_id)}", token)
        except api.ApiError as exc:
            if exc.caducada:
                return AuthState.sesion_caducada
            return None
        if p.get("boundary"):
            self.boundary = p["boundary"]
            self.contorno_valido = True
        return ParcelaNuevaState.ver_capacidades

    # ---------------------------------------------------------------- editor
    @rx.event
    def poner_contorno(self, datos: dict):
        if self.creada_id:
            # La parcela ya existe y su contorno no cambia desde aquí. Al recargar la página el
            # editor arranca sin dibujo y avisaría con un contorno vacío: no se debe perder.
            return
        self.boundary = datos.get("boundary") or {}
        self.area_m2 = float(datos.get("area_m2") or 0)
        self.perimetro_m = int(datos.get("perimetro_m") or 0)
        self.lado_max_m = int(datos.get("lado_max_m") or 0)
        self.contorno_valido = bool(datos.get("valido")) and bool(self.boundary)
        self.motivo = str(datos.get("motivo") or "")

    @rx.event
    def poner_vista(self, datos: dict):
        self.zoom = float(datos.get("zoom") or 0)
        c = datos.get("centro") or []
        if len(c) == 2:
            self.centro_vista = [float(c[0]), float(c[1])]

    # ---------------------------------------------------------------- modo manual (fase 2)
    @rx.event
    def elegir_modo(self, manual: bool):
        """«Sobre el mapa» o «Manualmente» en el paso «cómo»."""
        self.manual = bool(manual)
        return ParcelaNuevaState.ir("contorno")

    @rx.event
    def elegir_forma(self, forma: str):
        if forma in ("rect", "l"):
            self.forma = forma
            self._dibujar_forma()

    @rx.event
    def poner_medida(self, campo: str, valor: str):
        if campo in self.medidas:
            self.medidas = {**self.medidas, campo: valor[:8]}
            self._dibujar_forma()

    @rx.event
    def colocar_forma(self):
        """«Poner en el mapa» / «Traer al centro»: la forma se coloca en el centro de lo que se ve."""
        if not self.centro_vista:
            self.error_forma = "El mapa aún no ha cargado: espera un momento."
            return
        self.centro_forma = list(self.centro_vista)
        self._dibujar_forma()

    def _dibujar_forma(self):
        if not self.centro_forma:
            return
        try:
            m = {k: float(v.replace(",", ".") or 0) for k, v in self.medidas.items()}
            if max(m["ancho"], m["largo"]) > 5000:
                raise ValueError("más de 5 km de lado: revisa las medidas (van en metros)")
            hueco = (m["hueco_ancho"], m["hueco_largo"]) if self.forma == "l" else (0.0, 0.0)
            lon, lat = self.centro_forma
            p = forma_medidas(lat, lon, m["ancho"], m["largo"], m["giro"], *hueco)
        except ValueError as exc:
            self.error_forma = "Escribe números en metros" if "float" in str(exc) else str(exc).capitalize()
            return
        self.error_forma = ""
        self.forma_mapa = [list(x) for x in p.coordinates[0][:-1]]
        self.version_forma += 1

    # ---------------------------------------------------------------- pasos
    @rx.event
    def ir(self, paso: str):
        """Cambiar de paso. No se salta hacia delante sin lo que pide cada uno."""
        if paso not in PASOS or self.paso == "listo":
            return
        if self.contorno_de and paso != "contorno":
            return  # solo se dibuja el contorno de una parcela que ya existe: no hay datos que pedir
        if paso in ("como", "contorno") and self.falta:
            return  # primero el nombre, el municipio y el cultivo
        if self.creada_id and paso in ("datos", "como", "contorno"):
            return  # la parcela ya existe: su contorno y sus datos no se cambian desde aquí
        if paso in CON_PARCELA and not self.creada_id:
            return  # a estos pasos solo se llega creando la parcela
        if paso == "gemelo" and not self.guardado:
            return  # el 3D es el del gemelo guardado
        self.paso = paso
        self.error = ""

    @rx.event
    def otra(self):
        """«Añadir otra» desde «listo»: todo de cero (el editor borra su dibujo al salir de «listo»)."""
        self.reset()

    # ---------------------------------------------------------------- formulario
    @rx.event
    def poner_nombre(self, valor: str):
        self.nombre = valor[:100]
        self.error_nombre = ""

    @rx.event
    def escribir_lugar(self, valor: str):
        self.lugar = valor[:100]

    @rx.event
    def elegir_cultivo(self, valor: str):
        self.cultivo = valor

    @rx.event
    def poner_cultivo_otro(self, valor: str):
        self.cultivo_otro = valor[:60]

    @rx.event
    async def crear(self):
        if not self.puede_crear:
            return
        self.enviando = True
        self.error = self.error_nombre = ""
        yield
        token = (await self.get_state(AuthState)).token
        body = cuerpo(self.nombre, self.lugar, cultivo_final(self.cultivo, self.cultivo_otro), self.boundary)
        if self.grupo_elegido:
            body["group_id"] = int(self.grupo_elegido)
        try:
            p = await api.send("POST", "/api/parcels", token, body)
        except api.ApiError as exc:
            self.enviando = False
            if exc.caducada:
                yield AuthState.sesion_caducada
            elif exc.status == 409:
                self.error_nombre = exc.detail or "Ya tienes una parcela con ese nombre"
            elif exc.status == 404 and self.grupo_elegido:
                self.error = "Ese grupo no existe o ya no estás en él."
            elif exc.status == 403 and self.grupo_elegido:
                self.error = "Un lector no puede crear fincas en ese grupo."
            elif exc.status == 0:
                self.error = "No se puede conectar con el servidor. Tu dibujo sigue guardado: vuelve a intentarlo."
            else:
                self.error = f"No se ha podido crear la parcela ({exc.detail or exc.status})."
            return
        self.enviando = False
        self.creada_id = int(p["id"])
        self.creada_nombre = p["name"]
        self.creada_area = float(p.get("area_m2") or 0)
        self.cultivo_parcela = str(p.get("crop") or "")
        self.paso = "bancales"
        yield rx.toast.success(f"«{p['name']}» ya está en tus parcelas")
        if self.manual:
            yield ParcelaNuevaState.sin_bancales  # sin foto de referencia: como una parcela llana, bancales a mano
        if self.origen_agua != self.origen_guardado:  # POST /api/parcels no lleva el origen del agua
            try:
                await api.send("PATCH", f"/api/parcels/{self.creada_id}/water-source", token, {"water_source": self.origen_agua})
                self.origen_guardado = self.origen_agua
            except api.ApiError:
                pass  # se reintenta al guardar el gemelo (_guardar_agua compara con origen_guardado)
        if self.tipo_suelo != self.suelo_guardado:  # tampoco lleva el tipo de suelo
            try:
                await api.send("PATCH", f"/api/parcels/{self.creada_id}/soil-type", token, {"soil_type": self.tipo_suelo})
                self.suelo_guardado = self.tipo_suelo
            except api.ApiError:
                pass  # se reintenta al guardar el gemelo
        yield ParcelaNuevaState.ver_capacidades

    @rx.event
    async def guardar_contorno(self):
        """«Guardar contorno» de una parcela que ya existía: se guarda y se abre su editor de bancales."""
        if not self.contorno_de or not self.contorno_valido or self.enviando:
            return
        self.enviando = True
        self.error = ""
        yield
        token = (await self.get_state(AuthState)).token
        pid = self.contorno_de
        try:
            await api.send("PUT", f"/api/parcels/{pid}/boundary", token, {"boundary": self.boundary})
        except api.ApiError as exc:
            self.enviando = False
            if exc.caducada:
                yield AuthState.sesion_caducada
            elif exc.status == 0:
                self.error = "No se puede conectar con el servidor. Tu dibujo sigue guardado: vuelve a intentarlo."
            else:
                self.error = f"No se ha podido guardar el contorno ({exc.detail or exc.status})."
            return
        self.enviando = False
        yield rx.toast.success(f"Contorno de «{self.contorno_de_nombre}» guardado")
        self.contorno_de, self.cambiando_borde = 0, False
        yield ParcelaNuevaState.cargar_para_editar(pid)

    # ---------------------------------------------------------------- bancales
    @rx.event
    async def ver_capacidades(self):
        """¿Hay relieve fino (MDT02) en la zona? Enciende el imán del editor."""
        ring = (self.boundary.get("coordinates") or [[]])[0]
        if not ring:
            return
        lons, lats = [p[0] for p in ring], [p[1] for p in ring]
        token = (await self.get_state(AuthState)).token
        try:
            cap = await api.get("/api/gemelo/capacidades", token, {"s": min(lats), "w": min(lons), "n": max(lats), "e": max(lons)})
        except api.ApiError:
            self.hay_mdt02 = False
            return
        self.hay_mdt02 = bool(cap.get("mdt02"))
        p = cap.get("pendiente_pct")
        self.pendiente_pct = float(p) if p is not None else -1.0

    @rx.event
    def poner_muros(self, datos: dict):
        """El editor avisa de cada cambio: ``{muros: [...], metros: n}``."""
        nuevos = list(datos.get("muros") or [])
        if [m.get("coordinates") for m in nuevos] != [m.get("coordinates") for m in self.muros]:
            self.guardado = False  # los muros ya no son los del gemelo guardado
        self.muros = nuevos
        self.metros_muro = int(datos.get("metros") or 0)

    def _mandar(self, muros: list[dict]) -> None:
        self.muros = muros
        self.muros_entrada = muros
        self.version += 1
        self.guardado = False  # muros nuevos (detección, imán): aún no están en la parcela

    def _fallo(self, exc: api.ApiError, que: str):
        """Traduce un error de la API a un aviso en el panel (o cierra la sesión si caducó)."""
        if exc.caducada:
            return AuthState.sesion_caducada
        if exc.status == 0:
            self.aviso = "No se puede conectar con el servidor."
        elif exc.status in (409, 422, 502, 503) and exc.detail:
            self.aviso = exc.detail
        else:
            self.aviso = f"No se ha podido {que} ({exc.detail or exc.status})."
        return None

    @rx.var
    def llano(self) -> bool:
        return 0 <= self.pendiente_pct < LLANO_PCT

    @rx.event
    def detectar_igualmente(self):
        """«Sí, detectar» en una parcela llana."""
        self.llano_confirmado = True
        self.confirmar_llano = False
        return ParcelaNuevaState.detectar

    @rx.event
    def sin_bancales(self):
        """«No tiene bancales»: se deja la capa de bancales vacía y se sigue con los árboles."""
        self.confirmar_llano = False
        if not self.muros:
            self.capa = "arboles"
        return rx.toast.info("Sin bancales: ahora puedes poner los árboles")

    @rx.event
    async def detectar(self):
        if self.ocupado or not self.boundary:
            return
        if self.llano and not self.llano_confirmado:
            self.confirmar_llano = True  # parcela casi plana: primero «¿seguro que tiene bancales?»
            return
        self.confirmar_llano = False
        self.detectando = True
        self.aviso = ""
        yield
        token = (await self.get_state(AuthState)).token
        try:
            r = await api.send("POST", "/api/gemelo/detectar", token, {"boundary": self.boundary}, timeout=TIMEOUT_DETECCION_S)
        except api.ApiError as exc:
            self.detectando = False
            siguiente = self._fallo(exc, "detectar los bancales")
            if siguiente:
                yield siguiente
            return
        # se conservan los muros dibujados a mano: la detección solo sustituye a la anterior
        manuales = [m for m in self.muros if m.get("origen") == "manual"]
        auto = muros_de_deteccion(r)
        self.muros_auto = [{"coordinates": m["coordinates"], "conf": m.get("conf", 1.0)} for m in auto]
        self.modelo_det = r.get("modelo") or ""
        self._mandar(auto + manuales)
        self.detectando = False
        self.detectado = True
        self.n_auto = len(auto)
        self.detectado_ahora = True
        dudosos = por_revisar(auto)
        if not auto:
            yield rx.toast.info("No he encontrado muros. Si los hay, dibújalos a mano.")
        else:
            yield rx.toast.success(f"{len(auto)} muros encontrados" + (f": revisa los {dudosos} en amarillo" if dudosos else ""))

    @rx.event
    async def iman(self, ids: list):
        """Pega al escalón real los muros ``ids`` (todos si viene vacío)."""
        if self.ocupado or not self.muros or not self.hay_mdt02:
            return
        elegidos = [m for m in self.muros if not ids or m["id"] in ids]
        if not elegidos:
            return
        self.ajustando = True
        self.aviso = ""
        yield
        token = (await self.get_state(AuthState)).token
        body = {"boundary": self.boundary, "muros": [m["coordinates"] for m in elegidos]}
        try:
            r = await api.send("POST", "/api/gemelo/ajustar", token, body, timeout=TIMEOUT_DETECCION_S)
        except api.ApiError as exc:
            self.ajustando = False
            siguiente = self._fallo(exc, "ajustar los muros")
            if siguiente:
                yield siguiente
            return
        self._mandar(aplicar_ajuste(self.muros, [m["id"] for m in elegidos], r))
        self.ajustando = False
        movidos = len(elegidos) - int(r.get("sin_escalon") or 0)
        yield rx.toast.success(f"{movidos} muro{'s' if movidos != 1 else ''} pegado{'s' if movidos != 1 else ''} al relieve")

    @rx.event
    def cambiar_capa(self, capa: str):
        if capa in CAPAS_EDITOR and not self.ocupado:
            self.capa = capa
            self.previa3d = False

    @rx.event
    def poner_elementos(self, datos: dict):
        """El editor de elementos avisa de cada cambio: ``{elementos: [...]}``."""
        nuevos = list(datos.get("elementos") or [])
        if nuevos != self.elementos:
            self.guardado = False
        self.elementos = nuevos

    @rx.event
    def poner_marco_entre(self, valor: str):
        self.marco_entre = metros(valor, self.marco_entre)

    @rx.event
    def poner_marco_calle(self, valor: str):
        self.marco_calle = metros(valor, self.marco_calle)

    @rx.event
    def elegir_cultivo_arboles(self, cultivo: str):
        """Cultivo de los árboles nuevos."""
        self.cultivo_parcela = cultivo

    @rx.event
    def elegir_sensor(self, tipo: str):
        if tipo not in sensores_catalogo.CATALOGO:
            return
        if tipo == "nivel_deposito" and self.origen_agua == "red":
            return  # con agua de red no hay depósito que medir
        self.sensor_tipo = tipo
        if tipo == "nivel_deposito" and not self.depositos:
            self.anadir_deposito()

    # ---------------------------------------------------------------- zonas y recomendación (fase 9c)
    @rx.event
    def elegir_zona_tipo(self, tipo: str):
        if tipo in TIPOS_ZONA:
            self.zona_tipo = tipo
            self.zona_cultivo = cultivo_por_defecto(tipo, self.cultivo_parcela)

    @rx.event
    def elegir_zona_cultivo(self, cultivo: str):
        self.zona_cultivo = str(cultivo)[:40].strip().lower() or cultivo_por_defecto(self.zona_tipo, self.cultivo_parcela)

    @rx.event
    def cambiar_cultivo_zona(self, i: int, cultivo: str):
        """Cambia el cultivo de una zona ya dibujada (también en el mapa)."""
        i = int(i)
        if not (0 <= i < len(self.elementos)) or self.elementos[i].get("type") != "zone":
            return
        lista = list(self.elementos)
        lista[i] = {**lista[i], "crop": str(cultivo)[:40].strip().lower()}
        self.elementos = lista
        self.elementos_entrada = list(lista)
        self.version_elementos += 1
        self.guardado = False

    @rx.event
    async def recomendar_sensores(self):
        """«Recomendar dónde ponerlos»: el algoritmo con el relieve, las zonas, los árboles y lo que ya hay."""
        if self.ocupado or not self.boundary:
            return
        self.recomendando = True
        self.recomendaciones = []
        self.avisos_recomendacion = []
        yield
        token = (await self.get_state(AuthState)).token
        body = cuerpo_recomendar(self.boundary, self.cultivo_parcela, self.elementos, self.zonas_guardadas,
                                 self.depositos_guardados)
        try:
            r = await api.send("POST", "/api/gemelo/sensores-recomendados", token, body, timeout=TIMEOUT_DETECCION_S)
        except api.ApiError as exc:
            self.recomendando = False
            if exc.caducada:
                yield AuthState.sesion_caducada
                return
            yield rx.toast.error(f"No se pudo calcular: {exc}")
            return
        self.recomendando = False
        self.recomendaciones = list(r.get("recomendaciones") or [])
        self.avisos_recomendacion = list(r.get("avisos") or [])

    @rx.event
    def poner_recomendados(self):
        """Añade al mapa los sensores propuestos que faltan (luego se mueven o se quitan y se guarda)."""
        nuevos = sensores_recomendados(self.recomendaciones, self.elementos)
        if not nuevos:
            return
        self.elementos = [*self.elementos, *nuevos]
        self.elementos_entrada = list(self.elementos)
        self.version_elementos += 1
        self.guardado = False
        self.recomendaciones = []
        return rx.toast.success(f"{len(nuevos)} sensores puestos en el mapa: revísalos y guarda")

    @rx.event
    def cerrar_recomendaciones(self):
        self.recomendaciones = []
        self.avisos_recomendacion = []

    # ---------------------------------------------------------------- agua (fase 9b)
    @rx.event
    def elegir_tipo_suelo(self, tipo: str):
        """Arenoso, franco o arcilloso (issue #128). Se guarda con el resto del agua."""
        if tipo not in ("arenoso", "franco", "arcilloso"):
            return
        self.tipo_suelo = tipo
        self.guardado = False

    @rx.event
    def elegir_origen_agua(self, origen: str):
        if origen not in ("deposito", "red"):
            return
        self.origen_agua = origen
        self.guardado = False
        if origen == "red" and self.sensor_tipo == "nivel_deposito":
            self.sensor_tipo = "humedad_suelo"

    @rx.event
    def anadir_deposito(self):
        n = len(self.depositos) + 1
        self.depositos = [*self.depositos, {"id": None, "name": "Depósito" if n == 1 else f"Depósito {n}",
                                            "litros": "", "level_sensor_id": None}]
        self.guardado = False

    @rx.event
    def cambiar_deposito(self, i: int, campo: str, valor: str):
        if campo not in ("name", "litros") or not 0 <= int(i) < len(self.depositos):
            return
        filas = [dict(d) for d in self.depositos]
        filas[int(i)][campo] = str(valor)[:60]
        self.depositos = filas
        self.guardado = False

    @rx.event
    def quitar_deposito(self, i: int):
        self.depositos = [d for j, d in enumerate(self.depositos) if j != int(i)]
        self.guardado = False

    @rx.event
    def rellenar_todos(self):
        """«Rellenar todos los bancales»: lo hace el editor del mapa con el marco de plantación."""
        if not self.ocupado:
            self.rellenar_todo_pedido += 1
            self.guardado = False

    @rx.event(background=True)
    async def detectar_arboles(self):
        """«Detectar árboles en la ortofoto»: un trabajo en segundo plano en el servidor (``job_id``); mientras
        tanto la pantalla sigue viva y enseña el progreso. Copas nuevas, sin repetir las que ya hay."""
        async with self:
            if self.ocupado or not self.boundary:
                return
            self.buscando_arboles = True
            self.aviso, self.paso_arboles = "", "Empezando"
            token = (await self.get_state(AuthState)).token
            body = {"boundary": self.boundary, "separacion_m": max(1.5, min(10.0, round(self.marco_entre * 0.75, 1)))}
        try:
            job = (await api.send("POST", "/api/gemelo/arboles/trabajos", token, body))["job_id"]
            fin = asyncio.get_running_loop().time() + TIMEOUT_DETECCION_S
            while True:
                t = await api.get(f"/api/gemelo/trabajos/{job}", token)
                if t["estado"] != "en_curso" or asyncio.get_running_loop().time() > fin:
                    break
                async with self:
                    self.paso_arboles = f"{t['paso']} ({round(t['progreso'] * 100)} %)"
                await asyncio.sleep(0.5)
        except api.ApiError as exc:
            async with self:
                self.buscando_arboles, self.paso_arboles = False, ""
                siguiente = self._fallo(exc, "buscar los árboles")
            if siguiente:
                yield siguiente
            return
        async with self:
            self.buscando_arboles, self.paso_arboles = False, ""
            if t["estado"] != "listo":
                self.aviso = t.get("error") or "La detección está tardando demasiado: vuelve a intentarlo."
                return
            puntos = [a["coordinates"] for a in (t.get("resultado") or {}).get("arboles") or []]
            self.elementos, n = anadir_arboles(self.elementos, puntos, self.cultivo_parcela)
            self.elementos_entrada = self.elementos
            self.version_elementos += 1
            if n:
                self.guardado = False
        if n:
            yield rx.toast.success(f"{n} árboles encontrados en la ortofoto: revisa y borra los que sobren")
        else:
            yield rx.toast.info("No he encontrado árboles nuevos en la ortofoto")

    @rx.event
    def cultivo_a_todos(self):
        """Todos los árboles ya puestos pasan al cultivo elegido."""
        if self.ocupado or not self.cultivo_parcela:
            return
        self.elementos = con_cultivo(self.elementos, self.cultivo_parcela)
        self.elementos_entrada = self.elementos
        self.version_elementos += 1
        self.guardado = False

    @rx.event
    def alternar_previa3d(self):
        """2D ↔ 3D en el editor: el 3D enseña el terreno guardado con los elementos de ahora."""
        if not self.ocupado:
            self.previa3d = not self.previa3d

    @rx.event
    def dibujar_a_mano(self):
        """«Dibujar a mano»: el editor del mapa pasa a la herramienta Dibujar."""
        if not self.ocupado:
            self.dibujar_pedido += 1

    @rx.event
    def terminar(self):
        if not self.ocupado:
            self.paso = "listo"

    # ---------------------------------------------------------------- gemelo 3D (fase 4)
    async def _guardar(self):
        """``PUT /api/parcels/{id}/terreno`` con los muros del editor y las cotas a mano.

        Devuelve ``(gemelo, None)`` o, si falló, ``(None, error)``."""
        token = (await self.get_state(AuthState)).token
        body = cuerpo_terreno(self.muros, self.alturas)
        try:
            r = await api.send("PUT", f"/api/parcels/{int(self.creada_id)}/terreno", token, body, timeout=TIMEOUT_DETECCION_S)
        except api.ApiError as exc:
            return None, exc
        dentro = dentro_de(self.elementos, self.boundary)
        if len(dentro) < len(self.elementos):
            self.aviso = f"He quitado {len(self.elementos) - len(dentro)} elemento(s) que quedaban fuera de la parcela."
            self.elementos = dentro
        try:
            await api.send(
                "PUT", f"/api/parcels/{int(self.creada_id)}/elementos?tipos={','.join(TIPOS_ELEMENTOS)}",
                token, cuerpo_elementos(self.elementos), timeout=TIMEOUT_DETECCION_S,
            )
        except api.ApiError as exc:
            return None, exc
        err = await self._guardar_zonas(token)
        if err is None:
            err = await self._guardar_sensores(token)
        if err is None:
            err = await self._guardar_agua(token)
        if err is not None:
            return None, err
        self.elementos_entrada = list(self.elementos)
        self.version_elementos += 1
        self.guardado = True
        self.cambios_alturas = 0
        self.n_bancales = len(r.get("bancales") or [])
        self.bancales_anillos = anillos_bancales(r)
        self.desnivel_m = float(r.get("desnivel_m") or 0)
        self.alturas = [{"punto": b["punto"], "cota_m": b["cota_m"]} for b in r.get("bancales") or [] if b.get("manual") and b.get("punto")]
        self.version3d += 1
        # lo guardado es el nuevo punto de partida del editor de muros (si se recarga la página,
        # arranca con esto y no con lo que había al abrirla)
        self.muros_entrada = list(self.muros)
        return r, None

    async def _guardar_sensores(self, token: str):
        """Altas, movimientos y bajas de los sensores puestos en el editor. ``None`` o el error."""
        plan = plan_sensores(self.elementos, self.sensores_guardados)
        elementos = list(self.elementos)
        try:
            for i in plan["nuevos"]:
                e = elementos[i]
                lon, lat = e["geometry"]["coordinates"][:2]
                s = await api.send("POST", f"/api/parcels/{int(self.creada_id)}/sensors", token,
                                   {"type": e.get("subtype") or "humedad_suelo", "latitude": lat, "longitude": lon})
                elementos[i] = {**e, "id": s["id"]}
                self.sensores_guardados[s["id"]] = [lon, lat]
            for codigo, lon, lat in plan["movidos"]:
                await api.send("PATCH", f"/api/sensors/{codigo}", token, {"latitude": lat, "longitude": lon})
                self.sensores_guardados[codigo] = [lon, lat]
            for codigo in plan["quitados"]:
                await api.send("PATCH", f"/api/sensors/{codigo}", token, {"is_active": False})
                self.sensores_guardados.pop(codigo, None)
        except api.ApiError as exc:
            self.elementos = elementos
            return exc
        self.elementos = elementos
        return None

    async def _guardar_zonas(self, token: str):
        """``PUT /api/parcels/{id}/zonas`` y los ids nuevos de vuelta en los polígonos. ``None`` o el error."""
        body = cuerpo_zonas(self.elementos, self.zonas_guardadas, self.cultivo_parcela)
        enviados = {z["id"] for z in body["zonas"] if "id" in z}
        try:
            r = await api.send("PUT", f"/api/parcels/{int(self.creada_id)}/zonas", token, body)
        except api.ApiError as exc:
            return exc
        r = r or []
        nuevas = iter(sorted((z for z in r if z["id"] not in enviados), key=lambda z: z["id"]))
        elementos = []
        for e in self.elementos:
            if e.get("type") == "zone" and e.get("id") is None:
                z = next(nuevas, None)
                e = {**e, "id": z["id"]} if z else e
            elementos.append(e)
        self.elementos = elementos
        self.zonas_guardadas = {str(z["id"]): {"name": z["name"], "crop": z.get("crop")} for z in r}
        return None

    async def _guardar_agua(self, token: str):
        """Origen del agua y depósitos (altas, cambios, enlaces con su sensor y bajas). ``None`` o el error."""
        pid = int(self.creada_id)
        try:
            if self.origen_agua != self.origen_guardado:
                await api.send("PATCH", f"/api/parcels/{pid}/water-source", token, {"water_source": self.origen_agua})
                self.origen_guardado = self.origen_agua
            if self.tipo_suelo != self.suelo_guardado:
                await api.send("PATCH", f"/api/parcels/{pid}/soil-type", token, {"soil_type": self.tipo_suelo})
                self.suelo_guardado = self.tipo_suelo
            if self.origen_agua != "deposito":
                return None  # con agua de red los depósitos que hubiera se quedan como están
            nivel = {e["id"]: list(e["geometry"]["coordinates"][:2]) for e in self.elementos
                     if e.get("type") == "sensor" and e.get("subtype") == "nivel_deposito" and e.get("id")}
            plan = plan_depositos(self.depositos, self.depositos_guardados, nivel)
            filas = [dict(d) for d in self.depositos]
            for i, body in plan["nuevos"]:
                t = await api.send("POST", f"/api/parcels/{pid}/tanks", token, body)
                filas[i] = deposito_de(t)
                self.depositos_guardados[str(t["id"])] = foto_deposito(t)
            for tid, cambio in plan["cambios"]:
                t = await api.send("PATCH", f"/api/tanks/{tid}", token, cambio)
                filas = [deposito_de(t) if d.get("id") == tid else d for d in filas]
                self.depositos_guardados[str(tid)] = foto_deposito(t)
            for tid in plan["quitados"]:
                await api.send("DELETE", f"/api/tanks/{tid}", token)
                self.depositos_guardados.pop(str(tid), None)
            self.depositos = filas
        except api.ApiError as exc:
            return exc
        return None

    @rx.event
    def set_compartir(self, valor: bool):
        self.compartir = bool(valor)

    async def _compartir(self):
        """Manda la corrección para entrenar el detector. Si falla, no molesta: el gemelo ya está guardado."""
        token = (await self.get_state(AuthState)).token
        body = {"consentimiento": True, "modelo": self.modelo_det or None, "muros_auto": self.muros_auto,
                **cuerpo_terreno(self.muros, [])}
        body.pop("alturas", None)
        try:
            await api.send("POST", f"/api/parcels/{int(self.creada_id)}/gemelo/ejemplos", token, body,
                           timeout=TIMEOUT_DETECCION_S)
            self.muros_auto = []  # ya compartida: no se manda dos veces
        except api.ApiError:
            pass

    @rx.event
    async def guardar_y_ver(self):
        """«Guardar y ver en 3D»: guarda los muros en la parcela y abre el visor."""
        if self.ocupado or not self.creada_id:
            return
        if self.guardado and self.version3d:
            self.paso = "gemelo"
            return
        self.guardando = True
        self.aviso = ""
        yield
        r, exc = await self._guardar()
        self.guardando = False
        if r is None:
            siguiente = self._fallo(exc, "guardar los bancales")
            if siguiente:
                yield siguiente
            return
        self.paso = "gemelo"
        if self.compartir and self.muros_auto:
            await self._compartir()
        # el borrador de muros del navegador ya está guardado en la parcela
        yield rx.call_script(f"try{{localStorage.removeItem('demeter_bancales_{int(self.creada_id)}')}}catch(e){{}}")
        yield rx.toast.success(f"Gemelo guardado: {self.n_bancales} bancales")

    @rx.event
    def poner_alturas(self, datos: dict):
        """El visor avisa de las cotas fijadas a mano: ``{alturas: [...], cambios: n}``."""
        self.alturas = list(datos.get("alturas") or [])
        self.cambios_alturas = int(datos.get("cambios") or 0)

    @rx.event
    def poner_resumen(self, datos: dict):
        self.n_bancales = int(datos.get("bancales") or 0)
        self.desnivel_m = float(datos.get("desnivel_m") or 0)

    @rx.event
    async def guardar_alturas(self):
        if self.ocupado or not self.cambios_alturas:
            return
        self.guardando = True
        self.aviso = ""
        yield
        r, exc = await self._guardar()
        self.guardando = False
        if r is None:
            siguiente = self._fallo(exc, "guardar las cotas")
            if siguiente:
                yield siguiente
            return
        yield rx.toast.success("Cotas guardadas")
