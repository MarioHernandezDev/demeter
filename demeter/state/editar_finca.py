"""Estado de «Editar finca» (``/parcelas/finca?id=ID``): editor de fincas, fase 3 (#141).

El 3D de la finca a la izquierda y el catálogo a la derecha. Se elige una tarjeta (un árbol de un
cultivo o una zona de cultivo) y se toca el terreno del 3D; tocar algo ya puesto lo elige para
moverlo o borrarlo. Un solo «Guardar» que llama, en orden, a ``PUT …/elementos`` y ``PUT …/zonas``:
si uno falla se dice cuál y qué quedó guardado, y se puede reintentar (los dos sustituyen, así que
repetirlos no duplica nada).

Reutiliza las funciones puras de :mod:`demeter.state.parcela_nueva` en vez de engordar ese archivo.
Invernaderos, muros y caminos llegan con #147; sensores y agua, con la fase 6.
"""

from __future__ import annotations

import math

import reflex as rx

from demeter.api.geo import forma_medidas
from demeter.services.catalogo_finca import ELEMENTOS
from demeter.state import api
from demeter.state.auth import AuthState
from demeter.state.parcela_nueva import (
    ROLES_EDITORES, TIMEOUT_DETECCION_S, TIPOS_ELEMENTOS, TIPOS_ZONA, anadir_arboles, con_cultivo,
    cuerpo_elementos, cuerpo_zonas, cultivo_por_defecto, zonas_como_elementos,
)

# Lo que ya se puede colocar aquí (services/catalogo_finca.py): clave «tree:<cultivo>» o «zone:<tipo>» → (nombre, texto)
CATALOGO = {e["clave"]: (e["nombre"], e["descripcion"]) for e in ELEMENTOS if e["activo"]}
LADO_ZONA_M = 20.0  # una zona nueva sale cuadrada; su forma fina se ajusta en el 2D
RADIO_ELEGIR_M = 2.5  # tocar a menos de esto de un árbol lo elige

_M_LAT = 110_574.0  # metros por grado de latitud


def _metros(a: list[float], b: list[float]) -> float:
    k = math.cos(math.radians(a[1]))
    return math.hypot((a[0] - b[0]) * 111_320 * k, (a[1] - b[1]) * _M_LAT)


def _dentro(p: list[float], anillo: list[list[float]]) -> bool:
    """¿Está el punto ``[lon, lat]`` dentro del anillo? (rayo hacia el este)."""
    x, y = p
    dentro = False
    for (x1, y1), (x2, y2) in zip(anillo, anillo[1:] + anillo[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            dentro = not dentro
    return dentro


def posicion(e: dict) -> list[float]:
    """``[lon, lat]`` de un elemento: el punto, o la media de las esquinas de un polígono."""
    g = e.get("geometry") or {}
    if g.get("type") == "Point":
        return list(g["coordinates"][:2])
    if g.get("type") == "Polygon":
        anillo = g["coordinates"][0][:-1]
        return [sum(p[0] for p in anillo) / len(anillo), sum(p[1] for p in anillo) / len(anillo)]
    return []


def elemento_en(elementos: list[dict], lon: float, lat: float) -> int:
    """Índice de lo que hay donde se ha tocado: el árbol más cercano (a menos de 2,5 m) o la zona que
    contiene el punto. −1 si no hay nada."""
    p = [lon, lat]
    mejor, dist = -1, RADIO_ELEGIR_M
    for i, e in enumerate(elementos):
        if e.get("type") == "tree" and (e.get("geometry") or {}).get("type") == "Point":
            d = _metros(e["geometry"]["coordinates"][:2], p)
            if d <= dist:
                mejor, dist = i, d
    if mejor >= 0:
        return mejor
    for i, e in enumerate(elementos):
        g = e.get("geometry") or {}
        if e.get("type") == "zone" and g.get("type") == "Polygon" and _dentro(p, g["coordinates"][0][:-1]):
            return i
    return -1


def movido(e: dict, lon: float, lat: float) -> dict:
    """El elemento llevado a ``[lon, lat]``: un punto va ahí; un polígono se traslada entero."""
    g = e.get("geometry") or {}
    if g.get("type") == "Point":
        return {**e, "geometry": {"type": "Point", "coordinates": [lon, lat]}}
    if g.get("type") == "Polygon":
        cx, cy = posicion(e)
        dx, dy = lon - cx, lat - cy
        anillos = [[[round(x + dx, 7), round(y + dy, 7)] for x, y in a] for a in g["coordinates"]]
        return {**e, "geometry": {"type": "Polygon", "coordinates": anillos}}
    return e


def nuevo(clave: str, lon: float, lat: float, cultivo_finca: str) -> dict | None:
    """El elemento de una tarjeta del catálogo puesto en ``[lon, lat]`` (``None`` si la clave no existe)."""
    if clave not in CATALOGO:
        return None
    tipo, sub = clave.split(":", 1)
    if tipo == "tree":
        return {"type": "tree", "subtype": sub, "height_m": None, "geometry": {"type": "Point", "coordinates": [lon, lat]}}
    poligono = forma_medidas(lat, lon, LADO_ZONA_M, LADO_ZONA_M).model_dump()
    return {"type": "zone", "subtype": sub, "id": None, "height_m": None, "geometry": poligono,
            "crop": cultivo_por_defecto(sub, cultivo_finca)}


def texto_fallo(paso: str, detalle: str, hechos: list[str]) -> str:
    """Qué paso del guardado falló y qué quedó guardado antes."""
    antes = f"Ya quedó guardado: {', '.join(hechos)}." if hechos else "No se ha guardado nada todavía."
    return f"No se han podido guardar {paso} ({detalle}). {antes}"


class EditarFincaState(rx.State):
    """«Editar finca»: colocar, mover y borrar árboles y zonas sobre el 3D."""

    pid: int = 0
    nombre: str = ""
    cultivo: str = ""
    elementos: list[dict] = []
    zonas_guardadas: dict[str, dict] = {}
    tarjeta: str = ""  # la del catálogo elegida: tocar el terreno pone una
    elegido: int = -1  # el elemento elegido en el 3D
    moviendo: bool = False  # el siguiente toque lleva el elegido allí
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
    def marca(self) -> list[float]:
        return posicion(self.elementos[self.elegido]) if 0 <= self.elegido < len(self.elementos) else []

    @rx.var
    def elegido_txt(self) -> str:
        if not 0 <= self.elegido < len(self.elementos):
            return ""
        e = self.elementos[self.elegido]
        if e.get("type") == "tree":
            return f"Árbol · {e.get('subtype') or 'sin cultivo'}"
        return f"Zona · {TIPOS_ZONA.get(e.get('subtype') or '', ('Zona',))[0]} ({e.get('crop') or '—'})"

    @rx.var
    def n_arboles(self) -> int:
        return sum(1 for e in self.elementos if e.get("type") == "tree")

    @rx.var
    def n_zonas(self) -> int:
        return sum(1 for e in self.elementos if e.get("type") == "zone")

    @rx.var
    def api_url(self) -> str:
        return api.base_url()

    @rx.var
    def ayuda(self) -> str:
        if self.moviendo:
            return "Toca en el 3D dónde quieres llevarlo"
        if self.tarjeta:
            return f"Toca el terreno para poner: {CATALOGO[self.tarjeta][0]}"
        return "Elige algo del catálogo o toca un árbol o una zona para moverlo o borrarlo"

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
        p, elems, zon = await api.get_many(
            auth.token, (f"/api/parcels/{self.pid}", None), (f"/api/parcels/{self.pid}/elementos", None),
            (f"/api/parcels/{self.pid}/zonas", None),
        )
        if isinstance(p, api.ApiError):
            return AuthState.sesion_caducada if p.caducada else rx.redirect("/parcelas")
        if not p.get("boundary"):
            return rx.redirect(f"/parcelas/nueva?editar={self.pid}")  # sin contorno no hay 3D: primero el borde
        self.nombre = str(p.get("name") or "")
        self.cultivo = str(p.get("crop") or "")
        zonas = zon if isinstance(zon, list) else []
        self.zonas_guardadas = {str(z["id"]): {"name": z["name"], "crop": z.get("crop")} for z in zonas}
        self.elementos = zonas_como_elementos(zonas) + (elems if isinstance(elems, list) else [])
        return None

    # ---------------------------------------------------------------- colocar, elegir, mover, borrar
    @rx.event
    def elegir_tarjeta(self, clave: str):
        self.tarjeta = "" if clave == self.tarjeta or clave not in CATALOGO else clave
        self.elegido, self.moviendo = -1, False

    @rx.event
    def suelo(self, datos: dict):
        """Toque en el terreno del 3D."""
        try:
            lon, lat = float(datos["lon"]), float(datos["lat"])
        except (KeyError, TypeError, ValueError):
            return None
        if self.moviendo and 0 <= self.elegido < len(self.elementos):
            self.elementos = [movido(e, lon, lat) if i == self.elegido else e for i, e in enumerate(self.elementos)]
            self.moviendo, self.cambios = False, True
            return None
        if self.tarjeta:
            e = nuevo(self.tarjeta, lon, lat, self.cultivo)
            if e and e["type"] == "tree":
                lista, n = anadir_arboles(self.elementos, [[lon, lat]], e["subtype"])
                if not n:
                    return rx.toast.info("Ya hay un árbol ahí al lado")
                self.elementos = lista
            elif e:
                self.elementos = [*self.elementos, e]
            self.cambios = True
            return None
        self.elegido = elemento_en(self.elementos, lon, lat)
        return None

    @rx.event
    def cultivo_a_todos(self):
        """Todos los árboles pasan al cultivo de la tarjeta elegida (``con_cultivo``)."""
        c = self.cultivo_tarjeta
        if c and self.n_arboles:
            self.elementos = con_cultivo(self.elementos, c)
            self.cambios = True
            return rx.toast.success(f"Todos los árboles son ahora {c}")
        return None

    @rx.event
    def mover(self):
        if self.elegido >= 0:
            self.moviendo = not self.moviendo

    @rx.event
    def borrar(self):
        if 0 <= self.elegido < len(self.elementos):
            self.elementos = [e for i, e in enumerate(self.elementos) if i != self.elegido]
            self.elegido, self.moviendo, self.cambios = -1, False, True

    @rx.event
    def soltar(self):
        self.elegido, self.moviendo, self.tarjeta = -1, False, ""

    # ---------------------------------------------------------------- guardar
    @rx.event
    async def guardar(self):
        """Elementos y zonas, en ese orden. Se para en el primer fallo y dice qué quedó guardado."""
        if self.guardando:
            return
        self.guardando, self.fallo = True, ""
        yield
        token = (await self.get_state(AuthState)).token
        hechos: list[str] = []
        try:
            await api.send("PUT", f"/api/parcels/{self.pid}/elementos?tipos={','.join(TIPOS_ELEMENTOS)}", token,
                           cuerpo_elementos(self.elementos), timeout=TIMEOUT_DETECCION_S)
            hechos.append("los árboles")
            r = await api.send("PUT", f"/api/parcels/{self.pid}/zonas", token,
                               cuerpo_zonas(self.elementos, self.zonas_guardadas, self.cultivo))
        except api.ApiError as exc:
            self.guardando = False
            if exc.caducada:
                yield AuthState.sesion_caducada
                return
            detalle = "sin conexión con el servidor" if exc.status == 0 else (exc.detail or str(exc.status))
            self.fallo = texto_fallo("las zonas" if hechos else "los árboles", detalle, hechos)
            return
        zonas = r or []
        self.zonas_guardadas = {str(z["id"]): {"name": z["name"], "crop": z.get("crop")} for z in zonas}
        # las zonas vuelven con su id: se cambian las del editor por las guardadas
        self.elementos = zonas_como_elementos(zonas) + [e for e in self.elementos if e.get("type") != "zone"]
        self.elegido, self.moviendo = -1, False
        self.guardando, self.cambios = False, False
        self.version3d += 1
        yield rx.toast.success(f"«{self.nombre}» guardada")
