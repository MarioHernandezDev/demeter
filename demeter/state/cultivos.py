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
        return filtrar(self.cultivos, self.q)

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
            self.cultivos = [{"id": str(c["id"]), "name": c["name"], "scientific_name": c.get("scientific_name") or ""}
                             for c in lista]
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
                return
            raise
        self.elegido = id_
        self.ficha = {
            "name": c["name"], "scientific_name": c.get("scientific_name") or "",
            "kc": "" if c.get("kc") is None else f"{c['kc']:g}".replace(".", ","),
            "description": c.get("description") or "",
        }
        self.margenes = filas_margenes(c.get("ranges", []))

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
