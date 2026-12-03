"""Estado de «Editar finca» (``/parcelas/finca?id=ID``): editor de fincas, fases 3 a 6 (#141 a #144).

El 3D de la finca a la izquierda y el catálogo a la derecha. Se elige una tarjeta y se toca el terreno:
un árbol, una zona de cultivo o un depósito se ponen ahí; una tubería o manguera se traza punto a punto
(«Terminar línea» la cierra) y, si empieza cerca de un depósito, se engancha a él. Tocar algo ya puesto
lo elige para moverlo o borrarlo; «Deshacer» vuelve atrás cada cambio. Un solo «Guardar» llama, en orden,
a ``PUT …/elementos``, ``PUT …/zonas``, a los sensores y a los depósitos: si uno falla se dice cuál y qué
quedó guardado, y se puede reintentar sin duplicar nada. Los sensores se crean al guardar, no al ponerlos
(#144): hasta entonces no tienen código.

Reutiliza las funciones puras de :mod:`demeter.state.parcela_nueva` en vez de engordar ese archivo.
Invernaderos, muros y caminos se dibujan con #147.
"""

from __future__ import annotations

import math

import reflex as rx

from demeter.api.gemelo_parcela import MARGEN_GRADOS
from demeter.api.geo import EARTH_RADIUS_M, forma_medidas
from demeter.services.catalogo_finca import ELEMENTOS
from demeter.state import api
from demeter.state.auth import AuthState
from demeter.state.parcela_nueva import (
    ROLES_EDITORES, TIMEOUT_DETECCION_S, TIPOS_ELEMENTOS, TIPOS_ZONA, anadir_arboles, con_cultivo,
    cuerpo_elementos, cuerpo_recomendar, cuerpo_terreno, cuerpo_zonas, cultivo_por_defecto, plan_sensores,
    sensores_como_elementos, sensores_recomendados, zonas_como_elementos,
)
from demeter.state.parcela_vista import nombre_tipo, num, tarjeta
from demeter.state.types import DashboardSummary

# Lo que ya se puede colocar aquí (services/catalogo_finca.py): clave → (nombre, texto)
CATALOGO = {e["clave"]: (e["nombre"], e["descripcion"]) for e in ELEMENTOS if e["activo"]}
LADO_ZONA_M = 20.0  # una zona nueva sale cuadrada; su forma fina se ajusta en el 2D
RADIO_ELEGIR_M = 2.5  # tocar a menos de esto de un árbol o una línea lo elige
RADIO_DEPOSITO_M = 6.0  # tocar a menos de esto de un depósito lo elige
ENGANCHE_M = 8.0  # una tubería que empieza (o acaba) a menos de esto de un depósito se pega a él
CONECTADA_M = 3.0  # extremo a menos de esto de un depósito: conectada
LITROS_DEPOSITO = 20_000.0  # tamaño de un depósito nuevo; se cambia al elegirlo
MAX_HISTORIAL = 30
TIPOS_FINCA = (*TIPOS_ELEMENTOS, "path")  # lo que guarda PUT …/elementos desde aquí (los muros van por /terreno)
LINEAS = {"pipe", "path", "wall"}  # se trazan punto a punto
INVERNADERO = {"ancho": 30.0, "largo": 20.0, "giro": 0.0, "altura": 4.0}  # uno nuevo; se cambia al elegirlo
LIMITES_INVERNADERO = {"ancho": (2.0, 500.0), "largo": (2.0, 500.0), "giro": (-360.0, 360.0), "altura": (1.5, 15.0)}
NOMBRE_INVERNADERO = {"multitunel": "multitúnel", "raspa": "raspa y amagado", "plano": "plano"}

_M_GRADO = math.radians(1) * EARTH_RADIUS_M  # metros por grado (la esfera de geo.offset: medir y dibujar cuadran)


def _metros(a: list[float], b: list[float]) -> float:
    k = math.cos(math.radians(a[1]))
    return math.hypot((a[0] - b[0]) * _M_GRADO * k, (a[1] - b[1]) * _M_GRADO)


def _a_tramo(p: list[float], a: list[float], b: list[float]) -> float:
    """Metros del punto ``p`` al tramo ``a``–``b`` (plano local alrededor de ``p``)."""
    k = math.cos(math.radians(p[1]))
    xy = lambda q: ((q[0] - p[0]) * _M_GRADO * k, (q[1] - p[1]) * _M_GRADO)  # noqa: E731
    (ax, ay), (bx, by) = xy(a), xy(b)
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / (dx * dx + dy * dy)))
    return math.hypot(ax + t * dx, ay + t * dy)


def _dentro(p: list[float], anillo: list[list[float]]) -> bool:
    """¿Está el punto ``[lon, lat]`` dentro del anillo? (rayo hacia el este)."""
    x, y = p
    dentro = False
    for (x1, y1), (x2, y2) in zip(anillo, anillo[1:] + anillo[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            dentro = not dentro
    return dentro


def _puntos(e: dict) -> list[list[float]]:
    g = e.get("geometry") or {}
    return {"Point": lambda c: [c[:2]], "LineString": lambda c: [p[:2] for p in c],
            "Polygon": lambda c: [p[:2] for p in c[0][:-1]]}.get(g.get("type"), lambda c: [])(g.get("coordinates") or [])


def posicion(e: dict) -> list[float]:
    """``[lon, lat]`` de un elemento: el punto, o la media de sus vértices (línea o polígono)."""
    pts = _puntos(e)
    return [sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)] if pts else []


def fuera_del_borde(elementos: list[dict], boundary: dict) -> int:
    """Cuántos elementos (tras cambiar el borde) la API no guardaría (422): con la misma regla que ella, algún
    punto fuera de la caja de la parcela con su margen (MARGEN_GRADOS). Los muros van por /terreno y no cuentan."""
    anillo = [p[:2] for p in ((boundary or {}).get("coordinates") or [[]])[0][:-1]]
    if len(anillo) < 3:
        return 0
    m = MARGEN_GRADOS
    x0, x1 = min(p[0] for p in anillo) - m, max(p[0] for p in anillo) + m
    y0, y1 = min(p[1] for p in anillo) - m, max(p[1] for p in anillo) + m
    fuera = lambda p: not (x0 <= p[0] <= x1 and y0 <= p[1] <= y1)  # noqa: E731
    return sum(1 for e in elementos if e.get("type") != "wall" and any(fuera(p) for p in _puntos(e)))


def largo_m(e: dict) -> float:
    pts = _puntos(e)
    return sum(_metros(a, b) for a, b in zip(pts, pts[1:]))


def elemento_en(elementos: list[dict], lon: float, lat: float) -> int:
    """Índice de lo que hay donde se ha tocado, de lo más pequeño a lo más grande: un depósito (a menos de
    6 m), el árbol más cercano o la línea más cercana (a menos de 2,5 m) o la zona que contiene el punto.
    −1 si no hay nada."""
    p = [lon, lat]
    for i, e in enumerate(elementos):
        if e.get("type") == "tank" and _puntos(e) and _metros(_puntos(e)[0], p) <= RADIO_DEPOSITO_M:
            return i
    mejor, dist = -1, RADIO_ELEGIR_M
    for i, e in enumerate(elementos):
        pts = _puntos(e)
        if e.get("type") in ("tree", "sensor") and pts:
            d = _metros(pts[0], p)
        elif e.get("type") in LINEAS and len(pts) >= 2:
            d = min(_a_tramo(p, a, b) for a, b in zip(pts, pts[1:]))
        else:
            continue
        if d <= dist:
            mejor, dist = i, d
    if mejor >= 0:
        return mejor
    for tipo in ("greenhouse", "zone"):  # un invernadero suele ir dentro de una zona: primero él
        for i, e in enumerate(elementos):
            g = e.get("geometry") or {}
            if e.get("type") == tipo and g.get("type") == "Polygon" and _dentro(p, g["coordinates"][0][:-1]):
                return i
    return -1


def movido(e: dict, lon: float, lat: float) -> dict:
    """El elemento llevado a ``[lon, lat]``: un punto va ahí; una línea o un polígono se trasladan enteros."""
    g = e.get("geometry") or {}
    if g.get("type") == "Point":
        return {**e, "geometry": {"type": "Point", "coordinates": [lon, lat]}}
    cx, cy = posicion(e) or [lon, lat]
    dx, dy = lon - cx, lat - cy
    mover = lambda q: [round(q[0] + dx, 7), round(q[1] + dy, 7)]  # noqa: E731
    if g.get("type") == "LineString":
        return {**e, "geometry": {"type": "LineString", "coordinates": [mover(q) for q in g["coordinates"]]}}
    if g.get("type") == "Polygon":
        return {**e, "geometry": {"type": "Polygon", "coordinates": [[mover(q) for q in a] for a in g["coordinates"]]}}
    return e


def enganchar(p: list[float], elementos: list[dict]) -> list[float]:
    """``p`` o, si hay un depósito a menos de 8 m, el centro de ese depósito."""
    cerca = [(_metros(_puntos(e)[0], p), _puntos(e)[0]) for e in elementos if e.get("type") == "tank" and _puntos(e)]
    d, q = min(cerca, default=(math.inf, p))
    return list(q) if d <= ENGANCHE_M else p


def conexion(e: dict, elementos: list[dict]) -> str:
    """El nombre del depósito al que llega la tubería por uno de sus extremos ("" si no llega a ninguno)."""
    pts = _puntos(e)
    if e.get("type") != "pipe" or not pts:
        return ""
    for t in elementos:
        if t.get("type") == "tank" and _puntos(t):
            if min(_metros(pts[0], _puntos(t)[0]), _metros(pts[-1], _puntos(t)[0])) <= CONECTADA_M:
                return str(t.get("name") or "Depósito")
    return ""


def medidas_de(e: dict) -> dict[str, float]:
    """Ancho, largo y giro (grados, horario) de un invernadero rectangular de ``forma_medidas`` y su altura.
    De uno con otra forma (o sin forma) salen las medidas por defecto."""
    pts = _puntos(e)
    altura = float(e.get("height_m") or INVERNADERO["altura"])
    if len(pts) != 4:
        return {**INVERNADERO, "altura": altura}
    k = math.cos(math.radians(pts[0][1]))
    este, norte = (pts[1][0] - pts[0][0]) * _M_GRADO * k, (pts[1][1] - pts[0][1]) * _M_GRADO
    giro = round(math.degrees(math.atan2(-norte, este)), 1) + 0.0  # + 0.0: sin «-0»
    return {"ancho": round(_metros(pts[0], pts[1]), 1), "largo": round(_metros(pts[1], pts[2]), 1), "giro": giro,
            "altura": altura}


def invernadero_con(e: dict, campo: str, valor: float) -> dict:
    """El invernadero con una medida cambiada: rehace el rectángulo en el mismo centro (o cambia su altura)."""
    m = {**medidas_de(e), campo: valor}
    lon, lat = posicion(e)
    poligono = forma_medidas(lat, lon, m["ancho"], m["largo"], m["giro"]).model_dump()
    return {**e, "geometry": poligono, "height_m": m["altura"]}


def muros_clave(elementos: list[dict]) -> str:
    """Los muros tal cual (sitio y origen): si cambia, al guardar se rehacen los bancales (``PUT …/terreno``)."""
    return repr([(e.get("subtype"), e["geometry"]["coordinates"]) for e in elementos if e.get("type") == "wall"])


def _cruzan(a, b, c, d) -> bool:
    """¿Se cortan los tramos a–b y c–d? (en grados: de sobra para saber si se cortan)."""
    o = lambda p, q, r: (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])  # noqa: E731
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0


def pisa(e: dict, elementos: list[dict]) -> dict[str, int]:
    """Árboles que pisa una construcción (dentro del invernadero o a menos de 1,5 m del camino o el muro) y
    muros de bancal que cruza (un invernadero o un camino encima de un escalón)."""
    pts = _puntos(e)
    if e.get("type") == "greenhouse":
        anillo = pts
        lados = list(zip(pts, pts[1:] + pts[:1]))
        bajo = lambda q: _dentro(q, anillo)  # noqa: E731
    else:
        lados = list(zip(pts, pts[1:]))
        bajo = lambda q: any(_a_tramo(q, a, b) <= 1.5 for a, b in lados)  # noqa: E731
    arboles = sum(1 for t in elementos if t.get("type") == "tree" and _puntos(t) and bajo(_puntos(t)[0]))
    muros = 0
    if e.get("type") != "wall":
        for m in elementos:
            if m.get("type") == "wall" and m is not e:
                mp = _puntos(m)
                if any(_cruzan(a, b, c, d) for a, b in lados for c, d in zip(mp, mp[1:])):
                    muros += 1
    return {"arboles": arboles, "muros": muros}


def avisos_pisa(elementos: list[dict]) -> list[str]:
    """Una frase por construcción que pisa árboles o cruza muros de bancal."""
    nombres = {"greenhouse": "Un invernadero", "path": "Un camino", "wall": "Un muro"}
    out = []
    for e in elementos:
        if e.get("type") not in nombres:
            continue
        p = pisa(e, elementos)
        partes = ([f"pisa {p['arboles']} árbol" + ("es" if p["arboles"] != 1 else "")] if p["arboles"] else []) + (
            [f"cruza {p['muros']} muro" + ("s" if p["muros"] != 1 else "") + " de bancal"] if p["muros"] else [])
        if partes:
            out.append(f"{nombres[e['type']]} {' y '.join(partes)}")
    return out


def nuevo(clave: str, lon: float, lat: float, cultivo_finca: str, elementos: list[dict] = ()) -> dict | None:
    """El elemento de una tarjeta del catálogo puesto en ``[lon, lat]`` (``None`` si la clave no existe o es
    una línea, que se traza con :meth:`EditarFincaState.suelo`)."""
    if clave not in CATALOGO:
        return None
    tipo, _, sub = clave.partition(":")
    punto = {"type": "Point", "coordinates": [lon, lat]}
    if tipo == "tree":
        return {"type": "tree", "subtype": sub, "height_m": None, "geometry": punto}
    if tipo == "greenhouse":
        m = INVERNADERO
        poligono = forma_medidas(lat, lon, m["ancho"], m["largo"], m["giro"]).model_dump()
        return {"type": "greenhouse", "subtype": sub, "height_m": m["altura"], "geometry": poligono}
    if tipo == "sensor":
        return {"type": "sensor", "subtype": sub, "id": None, "height_m": None, "geometry": punto}  # sin código hasta Guardar
    if tipo == "tank":
        n = sum(1 for e in elementos if e.get("type") == "tank") + 1
        return {"type": "tank", "id": None, "name": f"Depósito {n}", "capacity_l": LITROS_DEPOSITO, "geometry": punto}
    if tipo == "zone":
        poligono = forma_medidas(lat, lon, LADO_ZONA_M, LADO_ZONA_M).model_dump()
        return {"type": "zone", "subtype": sub, "id": None, "height_m": None, "geometry": poligono,
                "crop": cultivo_por_defecto(sub, cultivo_finca)}
    return None


def deposito_como_elemento(t: dict) -> dict | None:
    """Un depósito de ``GET …/water`` como elemento del 3D (sin sitio en el mapa no se puede pintar)."""
    if t.get("latitude") is None or t.get("longitude") is None:
        return None
    return {"type": "tank", "id": t["id"], "name": t.get("name") or "Depósito", "capacity_l": float(t["capacity_l"]),
            "geometry": {"type": "Point", "coordinates": [t["longitude"], t["latitude"]]}}


def muros_como_elementos(gemelo: dict) -> list[dict]:
    """Los muros del gemelo guardado (``GET …/gemelo``) como elementos del editor (``subtype`` = su origen)."""
    return [{"type": "wall", "subtype": m.get("origen") or "manual", "height_m": m.get("altura_m"),
             "geometry": {"type": "LineString", "coordinates": m["coordinates"]}}
            for m in gemelo.get("muros") or [] if len(m.get("coordinates") or []) >= 2]


def plan_depositos(elementos: list[dict], guardados: dict[str, dict]) -> dict:
    """Qué hacer en la API con los depósitos: ``nuevos`` (cuerpos del POST, con su índice), ``cambios``
    (id, campos del PATCH) y ``quitados`` (ids)."""
    nuevos, cambios, vistos = [], [], set()
    for i, e in enumerate(elementos):
        if e.get("type") != "tank" or not _puntos(e):
            continue
        lon, lat = _puntos(e)[0]
        body = {"name": e.get("name") or "Depósito", "capacity_l": float(e.get("capacity_l") or LITROS_DEPOSITO),
                "latitude": lat, "longitude": lon}
        if e.get("id") is None:
            nuevos.append((i, body))
            continue
        vistos.add(str(e["id"]))
        antes = guardados.get(str(e["id"])) or {}
        cambio = {k: v for k, v in body.items() if antes.get(k) != v}
        if cambio:
            cambios.append((e["id"], cambio))
    return {"nuevos": nuevos, "cambios": cambios, "quitados": [int(k) for k in guardados if k not in vistos]}


def texto_fallo(paso: str, detalle: str, hechos: list[str]) -> str:
    """Qué paso del guardado falló y qué quedó guardado antes."""
    antes = f"Ya quedó guardado: {', '.join(hechos)}." if hechos else "No se ha guardado nada todavía."
    return f"No se han podido guardar {paso} ({detalle}). {antes}"


def _foto(t: dict) -> dict:
    return {k: t.get(k) for k in ("name", "capacity_l", "latitude", "longitude", "level_sensor_id")}


def sensores_vivos(dash: dict) -> dict[str, dict]:
    """Código → lo que dice el panel de cada sensor (``GET /api/dashboard``): valor, estado y umbrales."""
    try:
        d = DashboardSummary.from_api(dash)
    except (KeyError, TypeError, ValueError):
        return {}
    out = {}
    for snap in d.sensors:
        t, sen = tarjeta(snap), snap.sensor
        out[sen.id] = {"nombre": t.nombre, "valor": t.valor if t.valor == "—" else f"{t.valor} {t.unidad}".strip(),
                       "clase": t.clase, "etiqueta": t.etiqueta,
                       "bajo": "" if sen.threshold_low is None else num(sen.threshold_low, 1),
                       "alto": "" if sen.threshold_high is None else num(sen.threshold_high, 1)}
    return out


def etiquetas(elementos: list[dict], vivos: dict[str, dict]) -> list[dict]:
    """Las etiquetas que flotan en el 3D sobre cada sensor (como las del panel); uno sin guardar lo dice."""
    out = []
    for i, e in enumerate(elementos):
        if e.get("type") != "sensor":
            continue
        lon, lat = e["geometry"]["coordinates"][:2]
        v = vivos.get(e.get("id") or "")
        if v:
            out.append({"id": e["id"], "nombre": v["nombre"], "valor": v["valor"], "clase": v["clase"], "lon": lon, "lat": lat})
        else:
            out.append({"id": e.get("id") or f"nuevo-{i}", "nombre": nombre_tipo(e.get("subtype") or ""),
                        "valor": "Sin guardar" if not e.get("id") else "—", "clase": "wait", "lon": lon, "lat": lat})
    return out


def ejemplo_ingesta(api_url: str, codigo: str) -> str:
    """Cómo manda un dato la placa del sensor. La clave de ingesta no se enseña: la da quien lleva el servidor."""
    return (f"curl -X POST {api_url.rstrip('/')}/api/sensors/{codigo}/data \\\n"
            '  -H "X-API-Key: TU_CLAVE_DE_INGESTA" -H "Content-Type: application/json" \\\n'
            """  -d '{"value": 21.5}'""")


def umbral(texto: str) -> float | None:
    """``"18,5"`` → 18.5; vacío → ``None`` (sin umbral). ``ValueError`` si no es un número."""
    t = str(texto or "").strip().replace(",", ".")
    return float(t) if t else None


class EditarFincaState(rx.State):
    """«Editar finca»: colocar, mover y borrar árboles, zonas, tuberías, depósitos y sensores sobre el 3D."""

    pid: int = 0
    nombre: str = ""
    cultivo: str = ""
    elementos: list[dict] = []
    zonas_guardadas: dict[str, dict] = {}
    depositos_guardados: dict[str, dict] = {}  # id → lo que hay en la API (name, capacity_l, latitude, longitude)
    sensores_guardados: dict[str, list[float]] = {}  # código → [lon, lat] de los que ya están en la API
    vivos: dict[str, dict] = {}  # código → valor, estado y umbrales del panel (sensores_vivos)
    recien: list[str] = []  # códigos creados en el último Guardar: la tarjeta de cómo conectarlos
    boundary: dict = {}
    recomendando: bool = False
    muros_antes: str = ""  # muros_clave de lo cargado: si cambia, Guardar rehace los bancales
    alturas: list[dict] = []  # cotas de bancal puestas a mano (las cuenta el 3D): no se pierden al rehacerlos
    cajon: bool = False  # móvil: el catálogo abierto (cajón inferior alto)
    tarjeta: str = ""  # la del catálogo elegida: tocar el terreno pone una
    elegido: int = -1  # el elemento elegido en el 3D
    moviendo: bool = False  # el siguiente toque lleva el elegido allí
    trazando: int = -1  # la tubería que se está trazando (cada toque le añade un punto)
    primer_punto: list[float] = []  # el primer toque de una línea, hasta que llega el segundo
    historial: list[list[dict]] = []  # lo que había antes de cada cambio, para «Deshacer»
    cambios: bool = False
    guardando: bool = False
    fallo: str = ""
    version3d: int = 0

    @rx.var
    def catalogo(self) -> list[dict[str, str]]:
        """Todas las tarjetas; las que aún no se colocan aquí van con la fase que las trae."""
        return [{"clave": e["clave"], "titulo": e["nombre"], "texto": e["descripcion"], "grupo": e["categoria"],
                 "icono": e["icono"], "activo": "si" if e["activo"] else "", "fase": e["fase"]} for e in ELEMENTOS]

    @rx.var
    def cultivo_tarjeta(self) -> str:
        """El cultivo de la tarjeta de árbol elegida (para «Pasar todos los árboles a…»)."""
        return self.tarjeta.split(":", 1)[1] if self.tarjeta.startswith("tree:") else ""

    @rx.var
    def es_linea(self) -> bool:
        return self.tarjeta.partition(":")[0] in LINEAS

    @rx.var
    def marca(self) -> list[float]:
        if self.primer_punto:
            return self.primer_punto
        return posicion(self.elementos[self.elegido]) if 0 <= self.elegido < len(self.elementos) else []

    def _el(self) -> dict:
        return self.elementos[self.elegido] if 0 <= self.elegido < len(self.elementos) else {}

    @rx.var
    def elegido_tipo(self) -> str:
        return str(self._el().get("type") or "")

    @rx.var
    def elegido_txt(self) -> str:
        e = self._el()
        tipo = e.get("type")
        if tipo == "tree":
            return f"Árbol · {e.get('subtype') or 'sin cultivo'}"
        if tipo == "zone":
            return f"Zona · {TIPOS_ZONA.get(e.get('subtype') or '', ('Zona',))[0]} ({e.get('crop') or '—'})"
        if tipo == "pipe":
            que = "Tubería principal" if e.get("subtype") == "principal" else "Manguera lateral"
            con = conexion(e, self.elementos)
            return f"{que} · {round(largo_m(e))} m · " + (f"conectada a {con}" if con else "sin conectar a un depósito")
        if tipo == "greenhouse":
            m = medidas_de(e)
            nombre = NOMBRE_INVERNADERO.get(e.get("subtype") or "", e.get("subtype") or "")
            return f"Invernadero {nombre} · {round(m['ancho'] * m['largo']):,} m² · {m['altura']:g} m de alto".replace(",", ".")
        if tipo in ("path", "wall"):
            return f"{'Camino' if tipo == 'path' else 'Muro'} · {round(largo_m(e))} m"
        if tipo == "sensor":
            v = self.vivos.get(e.get("id") or "")
            estado = f" · {v['etiqueta']} ({v['valor']})" if v else ""
            return f"Sensor · {nombre_tipo(e.get('subtype') or '')} · {e.get('id') or 'sin guardar'}{estado}"
        if tipo == "tank":
            return f"{e.get('name') or 'Depósito'} · {int(e.get('capacity_l') or 0):,} L".replace(",", ".")
        if tipo:
            return tipo.capitalize()
        return ""

    @rx.var
    def litros_elegido(self) -> str:
        return str(int(self._el().get("capacity_l") or 0)) if self._el().get("type") == "tank" else ""

    @rx.var
    def riego_href(self) -> str:
        """«Programar riego» de la zona elegida, ya guardada: el flujo del panel con esa zona."""
        e = self._el()
        if e.get("type") != "zone" or e.get("id") is None:
            return ""
        return f"/dashboard?parcela={self.pid}&zona={e['id']}"

    @rx.var
    def pines(self) -> list[dict]:
        return etiquetas(self.elementos, self.vivos)

    @rx.var
    def elegido_codigo(self) -> str:
        """El código del sensor elegido, si ya está guardado ("" si no es un sensor o aún no tiene)."""
        e = self._el()
        return str(e.get("id") or "") if e.get("type") == "sensor" else ""

    @rx.var
    def umbral_bajo(self) -> str:
        return (self.vivos.get(self.elegido_codigo) or {}).get("bajo", "")

    @rx.var
    def umbral_alto(self) -> str:
        return (self.vivos.get(self.elegido_codigo) or {}).get("alto", "")

    @rx.var
    def ejemplo(self) -> str:
        """Cómo conectar el sensor elegido o, tras guardar, el primero de los nuevos."""
        codigo = self.elegido_codigo or (self.recien[0] if self.recien else "")
        return ejemplo_ingesta(api.base_url(), codigo) if codigo else ""

    @rx.var
    def recien_txt(self) -> str:
        return ", ".join(self.recien)

    @rx.var
    def panel_href(self) -> str:
        """«Ver en el panel»: el panel de la finca con el sensor elegido, si hay uno guardado."""
        return f"/dashboard?parcela={self.pid}" + (f"&sensor={self.elegido_codigo}" if self.elegido_codigo else "")

    @rx.var
    def medidas(self) -> dict[str, str]:
        """Medidas del invernadero elegido, para sus casillas."""
        e = self._el()
        if e.get("type") != "greenhouse":
            return {}
        return {k: f"{v:g}" for k, v in medidas_de(e).items()} | {"tipo": str(e.get("subtype") or "multitunel")}

    @rx.var
    def avisos(self) -> list[str]:
        return avisos_pisa(self.elementos)

    @rx.var
    def fuera(self) -> int:
        return fuera_del_borde(self.elementos, self.boundary)

    @rx.var
    def n_sensores(self) -> int:
        return sum(1 for e in self.elementos if e.get("type") == "sensor")

    @rx.var
    def n_arboles(self) -> int:
        return sum(1 for e in self.elementos if e.get("type") == "tree")

    @rx.var
    def n_zonas(self) -> int:
        return sum(1 for e in self.elementos if e.get("type") == "zone")

    @rx.var
    def n_tuberias(self) -> int:
        return sum(1 for e in self.elementos if e.get("type") == "pipe")

    @rx.var
    def api_url(self) -> str:
        return api.base_url()

    @rx.var
    def ayuda(self) -> str:
        if self.moviendo:
            return "Toca en el 3D dónde quieres llevarlo"
        if self.es_linea:
            if self.trazando >= 0 or self.primer_punto:
                return "Toca donde sigue la línea; «Terminar línea» la cierra"
            return ("Toca donde empieza (cerca de un depósito se engancha a él)" if self.tarjeta.startswith("pipe:")
                    else "Toca donde empieza y sigue tocando cada quiebro")
        if self.tarjeta:
            return f"Toca el terreno para poner: {CATALOGO[self.tarjeta][0]}"
        return "Elige algo del catálogo o toca lo que ya hay para moverlo o borrarlo"

    # ---------------------------------------------------------------- carga
    @rx.event
    async def al_entrar(self):
        auth = await self.get_state(AuthState)
        if auth.is_authenticated and auth.role not in ROLES_EDITORES:
            return rx.redirect("/parcelas")
        pid = str(self.router.url.query_parameters.get("id", "")).strip()
        if not pid.isdigit():
            return rx.redirect("/parcelas")
        self.reset()
        self.pid = int(pid)
        p, elems, zon, agua, sens, dash, gem = await api.get_many(
            auth.token, (f"/api/parcels/{self.pid}", None),
            (f"/api/parcels/{self.pid}/elementos", {"tipos": ",".join(TIPOS_FINCA)}),
            (f"/api/parcels/{self.pid}/zonas", None), (f"/api/parcels/{self.pid}/water", None),
            (f"/api/parcels/{self.pid}/sensors", None), ("/api/dashboard", {"parcel_id": self.pid}),
            (f"/api/parcels/{self.pid}/gemelo", None),
        )
        if isinstance(p, api.ApiError):
            return AuthState.sesion_caducada if p.caducada else rx.redirect("/parcelas")
        if not p.get("boundary"):
            return rx.redirect(f"/parcelas/nueva?editar={self.pid}")  # sin contorno no hay 3D: primero el borde
        self.nombre = str(p.get("name") or "")
        self.cultivo = str(p.get("crop") or "")
        self.boundary = p["boundary"]
        sensores = sensores_como_elementos(sens if isinstance(sens, list) else [])
        self.sensores_guardados = {e["id"]: list(e["geometry"]["coordinates"][:2]) for e in sensores}
        self.vivos = sensores_vivos(dash) if isinstance(dash, dict) else {}
        zonas = zon if isinstance(zon, list) else []
        self.zonas_guardadas = {str(z["id"]): {"name": z["name"], "crop": z.get("crop")} for z in zonas}
        tanques = [t for t in (agua.get("tanks") or [] if isinstance(agua, dict) else []) if deposito_como_elemento(t)]
        self.depositos_guardados = {str(t["id"]): _foto(t) for t in tanques}
        self.elementos = (zonas_como_elementos(zonas) + (elems if isinstance(elems, list) else [])
                          + [deposito_como_elemento(t) for t in tanques] + sensores
                          + muros_como_elementos(gem if isinstance(gem, dict) else {}))
        self.muros_antes = muros_clave(self.elementos)
        return None

    # ---------------------------------------------------------------- cambios (con «Deshacer»)
    def _cambiar(self, elementos: list[dict]):
        self.historial = [*self.historial[-(MAX_HISTORIAL - 1):], self.elementos]
        self.elementos = elementos
        self.cambios = True

    def _terminar_linea(self):
        self.trazando, self.primer_punto = -1, []

    @rx.event
    def deshacer(self):
        if not self.historial:
            return
        self.elementos = self.historial[-1]
        self.historial = self.historial[:-1]
        self.elegido, self.moviendo, self.cambios = -1, False, True
        self._terminar_linea()

    # ---------------------------------------------------------------- colocar, elegir, mover, borrar
    @rx.event
    def elegir_tarjeta(self, clave: str):
        self.tarjeta = "" if clave == self.tarjeta or clave not in CATALOGO else clave
        self.cajon = False  # en el móvil el cajón baja para dejar tocar el 3D
        self.elegido, self.moviendo = -1, False
        self._terminar_linea()

    @rx.event
    def alternar_cajon(self):
        self.cajon = not self.cajon

    @rx.event
    def terminar_linea(self):
        self._terminar_linea()

    @rx.event
    def suelo(self, datos: dict):
        """Toque en el terreno del 3D."""
        try:
            lon, lat = float(datos["lon"]), float(datos["lat"])
        except (KeyError, TypeError, ValueError):
            return None
        if self.moviendo and 0 <= self.elegido < len(self.elementos):
            self._cambiar([movido(e, lon, lat) if i == self.elegido else e for i, e in enumerate(self.elementos)])
            self.moviendo = False
            return None
        if self.es_linea:
            tipo, _, sub = self.tarjeta.partition(":")
            p = enganchar([lon, lat], self.elementos) if tipo == "pipe" else [lon, lat]
            if 0 <= self.trazando < len(self.elementos):
                e = self.elementos[self.trazando]
                linea = {**e, "geometry": {"type": "LineString", "coordinates": [*e["geometry"]["coordinates"], p]}}
                self._cambiar([linea if i == self.trazando else x for i, x in enumerate(self.elementos)])
            elif not self.primer_punto:
                self.primer_punto = p
            elif _metros(self.primer_punto, p) >= 0.5:
                linea = {"type": tipo, "subtype": sub or ("manual" if tipo == "wall" else None), "height_m": None,
                         "geometry": {"type": "LineString", "coordinates": [self.primer_punto, p]}}
                self._cambiar([*self.elementos, linea])
                self.trazando, self.primer_punto = len(self.elementos) - 1, []
            return None
        if self.tarjeta:
            e = nuevo(self.tarjeta, lon, lat, self.cultivo, self.elementos)
            if e and e["type"] == "tree":
                lista, n = anadir_arboles(self.elementos, [[lon, lat]], e["subtype"])
                if not n:
                    return rx.toast.info("Ya hay un árbol ahí al lado")
                self._cambiar(lista)
            elif e:
                self._cambiar([*self.elementos, e])
            return None
        self.elegido = elemento_en(self.elementos, lon, lat)
        return None

    @rx.event
    def cultivo_a_todos(self):
        """Todos los árboles pasan al cultivo de la tarjeta elegida (``con_cultivo``)."""
        c = self.cultivo_tarjeta
        if c and self.n_arboles:
            self._cambiar(con_cultivo(self.elementos, c))
            return rx.toast.success(f"Todos los árboles son ahora {c}")
        return None

    @rx.event
    def poner_litros(self, valor: str):
        """Tamaño del depósito elegido (litros)."""
        try:
            litros = float(valor.replace(".", "").replace(",", ".") or 0)
        except ValueError:
            return
        if self.elegido_tipo == "tank" and 0 < litros <= 100_000_000:
            self._cambiar([{**e, "capacity_l": litros} if i == self.elegido else e for i, e in enumerate(self.elementos)])

    @rx.event
    def poner_invernadero(self, campo: str, valor: str):
        """Ancho, largo, giro o altura del invernadero elegido (casillas, al salir de ellas)."""
        if self.elegido_tipo != "greenhouse" or campo not in LIMITES_INVERNADERO:
            return
        try:
            v = float(str(valor).replace(",", ".").strip())
        except ValueError:
            return
        lo, hi = LIMITES_INVERNADERO[campo]
        if not lo <= v <= hi or abs(v - medidas_de(self._el())[campo]) < 1e-6:
            return
        self._cambiar([invernadero_con(e, campo, v) if i == self.elegido else e for i, e in enumerate(self.elementos)])

    @rx.event
    def tipo_invernadero(self, tipo: str):
        if self.elegido_tipo == "greenhouse" and tipo in NOMBRE_INVERNADERO and tipo != self._el().get("subtype"):
            self._cambiar([{**e, "subtype": tipo} if i == self.elegido else e for i, e in enumerate(self.elementos)])

    @rx.event
    def poner_alturas(self, datos: dict):
        """El 3D cuenta las cotas de bancal puestas a mano: se mandan otra vez si hay que rehacer los bancales."""
        self.alturas = list((datos or {}).get("alturas") or [])

    @rx.event
    def mover(self):
        if self.elegido >= 0:
            self.moviendo = not self.moviendo

    @rx.event
    def borrar(self):
        if 0 <= self.elegido < len(self.elementos):
            self._cambiar([e for i, e in enumerate(self.elementos) if i != self.elegido])
            self.elegido, self.moviendo = -1, False

    @rx.event
    def elegir_sensor(self, codigo: str):
        """Tocar la etiqueta de un sensor en el 3D lo elige (``nuevo-N``: el elemento N, aún sin código)."""
        ids = [e.get("id") if e.get("type") == "sensor" else None for e in self.elementos]
        if codigo.startswith("nuevo-") and codigo[6:].isdigit():
            i = int(codigo[6:])
        else:
            i = ids.index(codigo) if codigo in ids else -1
        if 0 <= i < len(self.elementos) and self.elementos[i].get("type") == "sensor":
            self.elegido, self.moviendo, self.tarjeta = i, False, ""
            self._terminar_linea()

    @rx.event
    async def guardar_umbrales(self, form: dict):
        """Umbrales del sensor elegido (ya guardado) con el ``PATCH`` de siempre; vacío quita el umbral."""
        codigo = self.elegido_codigo
        if not codigo:
            return
        try:
            bajo, alto = umbral(form.get("bajo")), umbral(form.get("alto"))
        except ValueError:
            yield rx.toast.error("Escribe los umbrales como números, por ejemplo 18,5")
            return
        if bajo is not None and alto is not None and bajo >= alto:
            yield rx.toast.error("El umbral bajo tiene que ser menor que el alto")
            return
        token = (await self.get_state(AuthState)).token
        try:
            await api.send("PATCH", f"/api/sensors/{codigo}", token, {"threshold_low": bajo, "threshold_high": alto})
        except api.ApiError as exc:
            yield AuthState.sesion_caducada if exc.caducada else rx.toast.error(f"No se han guardado los umbrales: {exc}")
            return
        await self._refrescar_vivos(token)
        yield rx.toast.success(f"Umbrales de {codigo} guardados")

    @rx.event
    async def recomendar(self):
        """«Recomendar dónde ponerlos»: el algoritmo del gemelo propone sitios; los que faltan se ponen en el
        3D sin guardar (se revisan, se mueven o se quitan, y luego Guardar)."""
        if self.recomendando or not self.boundary:
            return
        self.recomendando = True
        yield
        token = (await self.get_state(AuthState)).token
        body = cuerpo_recomendar(self.boundary, self.cultivo, self.elementos, self.zonas_guardadas,
                                 self.depositos_guardados)
        try:
            r = await api.send("POST", "/api/gemelo/sensores-recomendados", token, body, timeout=TIMEOUT_DETECCION_S)
        except api.ApiError as exc:
            self.recomendando = False
            yield AuthState.sesion_caducada if exc.caducada else rx.toast.error(f"No se pudo calcular: {exc}")
            return
        self.recomendando = False
        nuevos = sensores_recomendados(list(r.get("recomendaciones") or []), self.elementos)
        avisos = " ".join(r.get("avisos") or [])
        if not nuevos:
            yield rx.toast.info(("Ya tienes los sensores que hacen falta. " + avisos).strip())
            return
        self._cambiar([*self.elementos, *nuevos])
        yield rx.toast.success(f"{len(nuevos)} sensores propuestos en el 3D: revísalos y pulsa Guardar. {avisos}".strip())

    @rx.event
    def cerrar_recien(self):
        self.recien = []

    @rx.event
    def soltar(self):
        self.elegido, self.moviendo, self.tarjeta = -1, False, ""
        self._terminar_linea()

    # ---------------------------------------------------------------- guardar
    @rx.event
    async def guardar(self):
        """Muros (si cambiaron), elementos, zonas, sensores y depósitos, en ese orden. Se para en el primer fallo y
        dice qué quedó guardado."""
        if self.guardando:
            return
        self.guardando, self.fallo = True, ""
        self._terminar_linea()
        yield
        token = (await self.get_state(AuthState)).token
        hechos: list[str] = []
        muros = muros_clave(self.elementos) != self.muros_antes
        pasos = (("los muros y los bancales",) if muros else ()) + (
            "los árboles, las tuberías y las construcciones", "las zonas", "los sensores", "los depósitos")
        try:
            if muros:  # los bancales salen de los muros: se rehacen con el relieve (tarda la primera vez)
                lista = [{"coordinates": e["geometry"]["coordinates"], "origen": e.get("subtype")}
                         for e in self.elementos if e.get("type") == "wall"]
                await api.send("PUT", f"/api/parcels/{self.pid}/terreno", token, cuerpo_terreno(lista, self.alturas),
                               timeout=TIMEOUT_DETECCION_S)
                self.muros_antes = muros_clave(self.elementos)
                hechos.append(pasos[0])
            await api.send("PUT", f"/api/parcels/{self.pid}/elementos?tipos={','.join(TIPOS_FINCA)}", token,
                           cuerpo_elementos(self.elementos, TIPOS_FINCA), timeout=TIMEOUT_DETECCION_S)
            hechos.append(pasos[len(hechos)])
            r = await api.send("PUT", f"/api/parcels/{self.pid}/zonas", token,
                               cuerpo_zonas(self.elementos, self.zonas_guardadas, self.cultivo))
            zonas = r or []
            self.zonas_guardadas = {str(z["id"]): {"name": z["name"], "crop": z.get("crop")} for z in zonas}
            # las zonas vuelven con su id: se cambian las del editor por las guardadas
            self.elementos = zonas_como_elementos(zonas) + [e for e in self.elementos if e.get("type") != "zone"]
            hechos.append(pasos[len(hechos)])
            await self._guardar_sensores(token)
            hechos.append(pasos[len(hechos)])
            await self._guardar_depositos(token)
        except api.ApiError as exc:
            self.guardando = False
            if exc.caducada:
                yield AuthState.sesion_caducada
                return
            detalle = "sin conexión con el servidor" if exc.status == 0 else (exc.detail or str(exc.status))
            self.fallo = texto_fallo(pasos[len(hechos)], detalle, hechos)
            return
        self.elegido, self.moviendo, self.historial = -1, False, []
        self.guardando, self.cambios = False, False
        self.version3d += 1
        await self._refrescar_vivos(token)
        yield rx.toast.success(f"«{self.nombre}» guardada")

    async def _guardar_depositos(self, token: str):
        """Altas, cambios y bajas de los depósitos. Cada uno queda apuntado en cuanto se guarda, así un
        reintento no repite lo ya hecho."""
        plan = plan_depositos(self.elementos, self.depositos_guardados)
        for i, body in plan["nuevos"]:
            t = await api.send("POST", f"/api/parcels/{self.pid}/tanks", token, body)
            self.elementos = [{**e, "id": t["id"]} if j == i else e for j, e in enumerate(self.elementos)]
            self.depositos_guardados = {**self.depositos_guardados, str(t["id"]): _foto(t)}
        for tid, cambio in plan["cambios"]:
            t = await api.send("PATCH", f"/api/tanks/{tid}", token, cambio)
            self.depositos_guardados = {**self.depositos_guardados, str(tid): _foto(t)}
        for tid in plan["quitados"]:
            await api.send("DELETE", f"/api/tanks/{tid}", token)
            self.depositos_guardados = {k: v for k, v in self.depositos_guardados.items() if k != str(tid)}

    async def _guardar_sensores(self, token: str):
        """Altas, movimientos y bajas de los sensores (``plan_sensores``). Cada uno queda apuntado en cuanto
        se guarda; los creados van a ``recien`` para la tarjeta con su código y cómo conectarlos."""
        plan = plan_sensores(self.elementos, self.sensores_guardados)
        for i in plan["nuevos"]:
            e = self.elementos[i]
            lon, lat = e["geometry"]["coordinates"][:2]
            s = await api.send("POST", f"/api/parcels/{self.pid}/sensors", token,
                               {"type": e.get("subtype") or "humedad_suelo", "latitude": lat, "longitude": lon})
            self.elementos = [{**x, "id": s["id"]} if j == i else x for j, x in enumerate(self.elementos)]
            self.sensores_guardados = {**self.sensores_guardados, s["id"]: [lon, lat]}
            self.recien = [*self.recien, s["id"]]
        for codigo, lon, lat in plan["movidos"]:
            await api.send("PATCH", f"/api/sensors/{codigo}", token, {"latitude": lat, "longitude": lon})
            self.sensores_guardados = {**self.sensores_guardados, codigo: [lon, lat]}
        for codigo in plan["quitados"]:  # baja: conserva sus lecturas
            await api.send("PATCH", f"/api/sensors/{codigo}", token, {"is_active": False})
            self.sensores_guardados = {k: v for k, v in self.sensores_guardados.items() if k != codigo}

    async def _refrescar_vivos(self, token: str):
        try:
            self.vivos = sensores_vivos(await api.get("/api/dashboard", token, {"parcel_id": self.pid}))
        except api.ApiError:
            pass  # sin el panel solo faltan los valores de las etiquetas


# ---------------------------------------------------------------- guía (fase 7, #145)
# La guía de Demetreo de /parcelas (mismo bocadillo y misma mascota) explicando esta pantalla.
GUIA_FINCA: list[dict[str, str]] = [
    {"titulo": "Hola, soy Demetreo", "animo": "ok",
     "texto": "Esta es tu finca en 3D, con su relieve. Arrástrala para girarla y usa la rueda (o pellizca) para acercarte."},
    {"titulo": "Poner cosas", "animo": "ok",
     "texto": "Elige una tarjeta del catálogo (un árbol, una zona, un depósito, un sensor…) y toca el terreno donde va."},
    {"titulo": "Mover y borrar", "animo": "ok",
     "texto": "Toca algo que ya está puesto para elegirlo: luego «Mover», «Borrar» o «Soltar». «Deshacer» vuelve atrás."},
    {"titulo": "El riego", "animo": "ok",
     "texto": "Las tuberías y mangueras se trazan tocando punto a punto y se cierran con «Terminar línea». "
              "Si empiezan cerca de un depósito, se enganchan a él."},
    {"titulo": "Los sensores", "animo": "ok",
     "texto": "Pon los sensores donde estarán en el campo, o pulsa «Recomendar dónde ponerlos». Al guardar reciben "
              "su código y verás cómo conectarlos; después muestran su valor encima."},
    {"titulo": "Guardar", "animo": "alerta",
     "texto": "Nada se guarda hasta pulsar «Guardar». «Cambiar el borde» mueve la linde de la finca y «Ajustar en 2D» "
              "afina en el mapa. Esta guía sale otra vez con el botón «?» de arriba."},
]


class GuiaFincaState(rx.State):
    """La guía de «Editar finca»: sale sola la primera vez (se recuerda en el navegador) y se repite con el botón «?»."""

    paso: int = -1  # −1: cerrada
    vista: str = rx.LocalStorage("", name="demeter_guia_finca")

    @rx.var
    def actual(self) -> dict[str, str]:
        n = len(GUIA_FINCA)
        g = GUIA_FINCA[self.paso] if 0 <= self.paso < n else {"titulo": "", "texto": "", "animo": "ok"}
        return {**g, "etiqueta": f"Guía · {self.paso + 1} de {n}", "ultimo": "si" if self.paso == n - 1 else ""}

    @rx.var
    def puntos(self) -> list[str]:
        return ["is-activo" if i == self.paso else "" for i in range(len(GUIA_FINCA))]

    @rx.event
    def al_entrar(self):
        self.paso = 0 if not self.vista else -1

    @rx.event
    def empezar(self):
        self.paso = 0

    @rx.event
    def siguiente(self):
        if self.paso >= len(GUIA_FINCA) - 1:
            self.terminar()
        else:
            self.paso += 1

    @rx.event
    def anterior(self):
        self.paso = max(0, self.paso - 1)

    @rx.event
    def terminar(self):
        self.paso, self.vista = -1, "1"
