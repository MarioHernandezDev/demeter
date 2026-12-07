"""``/parcelas/cultivos``: catálogo de cultivos con sus márgenes de aviso (#174) y lo plantado en una finca (#175).

Toda la lógica de datos está en funciones pequeñas y puras (se prueban sin servidor); ``CultivosState`` solo
las conecta con la API (``/api/crops``, ``/api/parcels/{id}/plantings``…). Con ``?finca=ID`` sale además la
sección de plantar; con ``?cultivo=ID`` se abre esa ficha.
"""

from __future__ import annotations

import unicodedata
from datetime import date

import reflex as rx

from demeter.models.sensores import UNIDAD_POR_TIPO
from demeter.services import fichas_cultivo as fc
from demeter.state import api
from demeter.state.auth import AuthState
from demeter.state.cuenta import mensaje_error
from demeter.state.parcelas_vista import NOMBRES_TIPO

SIN_LIMITE = "sin límite"
TODA_LA_FINCA = "Toda la finca"
MSG_FINCA = "Esa finca no existe o no tienes acceso"
MSG_YA_PLANTADO = "Ese cultivo ya está plantado en ese sitio"


# ---------------------------------------------------------------- lógica pura

def normalizar(texto: str) -> str:
    """Minúsculas y sin acentos, para buscar «limon» y encontrar «Limón»."""
    base = unicodedata.normalize("NFD", texto or "")
    return "".join(c for c in base if not unicodedata.combining(c)).lower().strip()


def filtrar(cultivos: list[dict[str, str]], q: str) -> list[dict[str, str]]:
    """Los cultivos cuyo nombre (o nombre científico) contiene lo escrito."""
    q = normalizar(q)
    return [c for c in cultivos if not q or q in normalizar(c["name"]) or q in normalizar(c["scientific_name"])]


def filtrar_catalogo(cultivos: list[dict[str, str]], q: str = "", categoria: str = "", epoca: str = "") -> list[dict[str, str]]:
    """Búsqueda por texto, por categoría (``""`` = todas) y por época: ``siembra`` o ``cosecha`` este mes."""
    salida = filtrar(cultivos, q)
    if categoria:
        salida = [c for c in salida if c.get("cat") == categoria]
    if epoca in ("siembra", "cosecha"):
        salida = [c for c in salida if c.get(epoca + "_ahora") == "1"]
    return salida


def datos_de_lista(c: dict, mes: int) -> dict[str, str]:
    """Una tarjeta del catálogo: lo de la API más el icono, la categoría y si toca sembrar o cosechar este mes."""
    f = fc.ficha(c["name"])
    return {
        "id": str(c["id"]), "name": c["name"], "scientific_name": c.get("scientific_name") or "",
        "icono": f.icono if f else "🌱",
        "cat": f.categoria if f else "",
        "cat_nombre": fc.CATEGORIAS[f.categoria][1] if f else "",
        "siembra_ahora": "1" if f and mes in f.siembra else "",
        "cosecha_ahora": "1" if f and mes in f.cosecha else "",
    }


def categorias_con_cuenta(cultivos: list[dict[str, str]]) -> list[dict[str, str]]:
    """Las pestañas de categoría, en su orden, con cuántos cultivos tiene cada una (las vacías no salen)."""
    cuenta: dict[str, int] = {}
    for c in cultivos:
        cuenta[c.get("cat", "")] = cuenta.get(c.get("cat", ""), 0) + 1
    return [{"key": k, "icono": i, "nombre": n, "n": str(cuenta[k])} for k, (i, n) in fc.CATEGORIAS.items() if k in cuenta]


def calendario(f: fc.Ficha | None, mes: int) -> list[dict[str, str]]:
    """Los 12 meses con lo que toca en cada uno (``siembra``, ``cosecha``, ``ambos`` o vacío) y cuál es el actual."""
    filas = []
    for n, nombre in enumerate(fc.MESES, start=1):
        siembra, cosecha = bool(f and n in f.siembra), bool(f and n in f.cosecha)
        filas.append({
            "mes": nombre, "estado": "ambos" if siembra and cosecha else "siembra" if siembra else "cosecha" if cosecha else "",
            "actual": "1" if n == mes else "",
        })
    return filas


def ficha_ampliada(nombre: str, kc: float | None, mes: int) -> dict:
    """Todo lo que la pantalla añade a la ficha de un cultivo: categoría, calendario, plagas, compañeros y agua."""
    f = fc.ficha(nombre)
    agua = fc.agua_orientativa(kc)
    cat = fc.CATEGORIAS[f.categoria] if f else ("🌱", "")
    return {
        "icono": f.icono if f else "🌱",
        "cat_nombre": f"{cat[0]} {cat[1]}".strip() if f else "",
        "calendario": calendario(f, mes),
        "enfermedades": [
            {"icono": e.icono, "nombre": e.nombre, "tipo": e.tipo, "favorece": e.favorece, "consejo": e.consejo}
            for e in (fc.ENFERMEDADES[k] for k in (f.enfermedades if f else ()))
        ],
        "companeros": list(f.companeros) if f else [],
        "evitar": list(f.evitar) if f else [],
        "agua": {k: f"{v:.1f}".replace(".", ",") for k, v in agua.items()} if agua else {},
    }


def texto_limite(valor: float | None, sensor_type: str) -> str:
    """«18 ºC»; un lado ``None`` es «sin límite»."""
    if valor is None:
        return SIN_LIMITE
    unidad = UNIDAD_POR_TIPO.get(sensor_type, "")
    return (f"{valor:g}".replace(".", ",") + (f" {unidad}" if unidad else ""))


def filas_margenes(rangos: list[dict]) -> list[dict[str, str]]:
    """Las filas de la tabla «Márgenes de aviso»: Sensor · Desde · Hasta."""
    return [
        {
            "sensor": NOMBRES_TIPO.get(r["sensor_type"], r["sensor_type"].replace("_", " ").capitalize()),
            "desde": texto_limite(r.get("min_value"), r["sensor_type"]),
            "hasta": texto_limite(r.get("max_value"), r["sensor_type"]),
        }
        for r in rangos
    ]


def fecha_txt(iso: str | None) -> str:
    """«2026-03-05» → «05/03/2026»."""
    try:
        return date.fromisoformat((iso or "")[:10]).strftime("%d/%m/%Y")
    except ValueError:
        return iso or ""


def nombre_sitio(plantacion: dict) -> str:
    """Dónde está plantado: la zona (``zone_name`` de la API) o «Toda la finca» si viene vacío."""
    return plantacion.get("zone_name") or TODA_LA_FINCA


def fila_plantacion(p: dict) -> dict[str, str]:
    return {
        "id": str(p["id"]),
        "cultivo": p.get("crop_name", ""),
        "sitio": nombre_sitio(p),
        "desde": fecha_txt(p.get("planted_at")),
    }


def error_plantar(e: api.ApiError) -> str:
    if e.status == 404:
        return "No se encuentra el cultivo, la finca o la zona."
    if e.status == 409:
        return e.detail or MSG_YA_PLANTADO
    return mensaje_error(e)


def error_terminar(e: api.ApiError) -> str:
    return mensaje_error(e, {
        404: "Esa plantación ya no existe.",
        409: e.detail or "Esa plantación ya estaba terminada.",
        422: "La fecha no puede ser anterior a la de la siembra.",
    })


# ---------------------------------------------------------------- estado

class CultivosState(rx.State):
    cultivos: list[dict[str, str]] = []
    q: str = ""
    categoria: str = ""  # "" = todas
    epoca: str = ""  # "", "siembra" o "cosecha" (este mes)
    mes_actual: int = 1
    calendario: list[dict[str, str]] = []
    enfermedades: list[dict[str, str]] = []
    companeros: list[str] = []
    evitar: list[str] = []
    agua: dict[str, str] = {}
    elegido: str = ""  # id del cultivo cuya ficha se ve
    ficha: dict[str, str] = {}
    margenes: list[dict[str, str]] = []
    cargando: bool = False

    # finca (solo con ?finca=ID)
    finca: str = ""
    finca_nombre: str = ""
    finca_ok: bool = True
    plantaciones: list[dict[str, str]] = []
    zonas: list[dict[str, str]] = []
    puede: bool = False  # el usuario puede editar ESTA finca (``puede_editar`` de la parcela, no su rol de cuenta)
    fecha: str = ""
    zona: str = ""  # "" = toda la finca
    terminando: str = ""  # id de la plantación a la que se pide la fecha de fin
    fecha_fin: str = ""
    ocupado: bool = False
    error: str = ""
    aviso: str = ""

    @rx.var
    def visibles(self) -> list[dict[str, str]]:
        return filtrar_catalogo(self.cultivos, self.q, self.categoria, self.epoca)

    @rx.var
    def categorias(self) -> list[dict[str, str]]:
        return categorias_con_cuenta(self.cultivos)

    @rx.var
    def total(self) -> int:
        return len(self.cultivos)

    @rx.var
    def n_siembra(self) -> int:
        return sum(1 for c in self.cultivos if c.get("siembra_ahora") == "1")

    @rx.var
    def n_cosecha(self) -> int:
        return sum(1 for c in self.cultivos if c.get("cosecha_ahora") == "1")

    @rx.var
    def nombre_mes(self) -> str:
        return ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
                "noviembre", "diciembre")[self.mes_actual - 1]

    @rx.event
    def set_categoria(self, clave: str):
        self.categoria = "" if self.categoria == clave else clave

    @rx.event
    def set_epoca(self, valor: str):
        self.epoca = "" if self.epoca == valor else valor

    @rx.event
    def limpiar_filtros(self):
        self.q, self.categoria, self.epoca = "", "", ""

    @rx.event
    def set_q(self, valor: str):
        self.q = valor

    @rx.event
    def set_zona(self, valor: str):
        self.zona = valor

    @rx.event
    def set_fecha(self, valor: str):
        self.fecha = valor

    @rx.event
    def set_fecha_fin(self, valor: str):
        self.fecha_fin = valor

    @rx.event
    def pedir_fin(self, id_: str):
        """Abre (o cierra) la fecha de fin de una plantación; por defecto, hoy."""
        self.terminando = "" if self.terminando == id_ else id_
        self.fecha_fin = date.today().isoformat()

    @rx.event
    def cancelar_fin(self):
        self.terminando = ""

    @rx.event
    async def cargar(self):
        """``on_load``: el catálogo y, con ``?finca=ID``, lo plantado en esa finca."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return
        consulta = self.router.url.query_parameters
        self.puede = False  # lo decide la finca al cargarla (``_recargar_finca``)
        self.error = self.aviso = ""
        self.terminando = ""
        self.fecha = date.today().isoformat()
        self.finca = consulta.get("finca", "") if consulta.get("finca", "").isdigit() else ""
        self.cargando = True
        yield
        try:
            lista = await api.get("/api/crops", auth.token)
            self.mes_actual = date.today().month
            self.cultivos = [datos_de_lista(c, self.mes_actual) for c in lista]
            pedido = consulta.get("cultivo", "")
            if pedido.isdigit():
                await self._abrir(auth.token, pedido)
            if self.finca:
                await self._recargar_finca(auth.token)
        except api.ApiError as e:
            self.cargando = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = mensaje_error(e)
            return
        self.cargando = False

    async def _abrir(self, token: str, id_: str):
        try:
            c = await api.get(f"/api/crops/{id_}", token)
        except api.ApiError as e:
            if e.no_encontrado:
                self.elegido, self.ficha, self.margenes = "", {}, []
                self.calendario, self.enfermedades, self.companeros, self.evitar, self.agua = [], [], [], [], {}
                return
            raise
        self.elegido = id_
        self.ficha = {
            "name": c["name"], "scientific_name": c.get("scientific_name") or "",
            "kc": "" if c.get("kc") is None else f"{c['kc']:g}".replace(".", ","),
            "description": c.get("description") or "",
        }
        self.margenes = filas_margenes(c.get("ranges", []))
        extra = ficha_ampliada(c["name"], c.get("kc"), self.mes_actual)
        self.ficha["icono"], self.ficha["cat_nombre"] = extra["icono"], extra["cat_nombre"]
        self.calendario, self.enfermedades = extra["calendario"], extra["enfermedades"]
        self.companeros, self.evitar, self.agua = extra["companeros"], extra["evitar"], extra["agua"]

    async def _recargar_finca(self, token: str):
        try:
            finca = await api.get(f"/api/parcels/{self.finca}", token)
        except api.ApiError as e:
            if e.status in (403, 404):
                self.finca_ok, self.puede = False, False
                return
            raise
        self.finca_ok = True
        self.puede = bool(finca.get("puede_editar"))
        self.finca_nombre = finca.get("name", "")
        zonas, plantadas = await api.get_many(
            token, (f"/api/parcels/{self.finca}/zonas", None), (f"/api/parcels/{self.finca}/plantings", None))
        for r in (zonas, plantadas):
            if isinstance(r, api.ApiError):
                raise r
        self.zonas = [{"id": str(z["id"]), "name": z.get("name") or f"Zona {z['id']}"} for z in zonas]
        self.plantaciones = [fila_plantacion(p) for p in plantadas]

    @rx.event
    async def elegir(self, id_: str):
        auth = await self.get_state(AuthState)
        self.error = self.aviso = ""
        try:
            await self._abrir(auth.token, id_)
        except api.ApiError as e:
            if e.caducada:
                return AuthState.sesion_caducada
            self.error = mensaje_error(e)

    async def _accion(self, ruta: str, cuerpo: dict, hecho: str, traducir):
        """Una escritura, recargar lo plantado y dejar ``aviso`` o ``error``."""
        auth = await self.get_state(AuthState)
        self.error = self.aviso = ""
        self.ocupado = True
        yield
        try:
            await api.send("POST", ruta, auth.token, cuerpo)
            await self._recargar_finca(auth.token)
            self.aviso = hecho
            self.terminando = ""
        except api.ApiError as e:
            if e.caducada:
                yield AuthState.sesion_caducada
            else:
                self.error = traducir(e)
        self.ocupado = False

    @rx.event
    async def plantar(self):
        if not self.puede or not self.elegido:
            return
        cuerpo = {"crop_id": int(self.elegido), "planted_at": self.fecha or date.today().isoformat()}
        if self.zona:
            cuerpo["zone_id"] = int(self.zona)
        async for ev in self._accion(f"/api/parcels/{self.finca}/plantings", cuerpo, "Plantado.", error_plantar):
            yield ev

    @rx.event
    async def terminar(self):
        if not self.puede or not self.terminando:
            return
        cuerpo = {"ended_at": self.fecha_fin or date.today().isoformat()}
        async for ev in self._accion(f"/api/plantings/{self.terminando}/end", cuerpo, "Plantación terminada.",
                                     error_terminar):
            yield ev
