"""Estado de la pantalla ``/parcelas`` (C4, issue #31).

Pide a la API las parcelas y, de cada una, su detalle (contorno), su resumen del dashboard
(sensores, alertas, clima) y su consejo de riego, todo a la vez. Con eso
:mod:`demeter.state.parcelas_vista` arma las tarjetas.

Mientras la página está abierta, una tarea en segundo plano vuelve a pedir los datos cada
``REFRESCO_S`` segundos: así las tarjetas y el mapa cambian solos cuando llega una lectura o
salta una alerta («En vivo»). Al salir de la página la tarea se para sola.

TODO(C4 · siguiente paso): escuchar el WebSocket ``/api/ws/dashboard`` en vez de preguntar
cada pocos segundos, cuando haya una forma cómoda de abrir uno por parcela desde el servidor.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import httpx
import reflex as rx

from demeter.state import parcelas_vista as vista
from demeter.state.auth import AuthState

REFRESCO_S = 10  # cada cuánto se vuelven a pedir los datos con la página abierta
TIMEOUT_S = 8

CAPAS = ("estado", "humedad", "depositos", "sin_senal")
FONDOS = ("mapa", "satelite")
FILTROS = ("todas", "avisos", "margen")
VISTAS = ("mapa", "lista")


async def _get(client: httpx.AsyncClient, url: str, headers: dict, **params) -> httpx.Response | None:
    """GET que no rompe la página: si la API no responde, devuelve ``None``."""
    try:
        return await client.get(url, headers=headers, params=params or None)
    except httpx.HTTPError:
        return None


async def cargar_fincas(base: str, headers: dict, con_bajas: bool = False) -> tuple[list[dict], str]:
    """Pide todo lo que necesita la pantalla y devuelve ``(fincas, error)``.

    ``error`` es un texto para el usuario, vacío si todo fue bien. Una parcela cuyo dashboard
    falla sale igualmente, con sus sensores «esperando datos».
    """
    async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
        r = await _get(client, f"{base}/api/parcels", headers, **({"include_inactive": "true"} if con_bajas else {}))
        if r is None:
            return [], "No se puede conectar con el servidor. Se reintentará en unos segundos."
        if r.status_code == 401:
            return [], "La sesión ha caducado. Vuelve a entrar."
        if r.status_code == 503:
            return [], "La base de datos no está preparada: ejecuta «reflex db migrate» y el seed."
        if r.status_code != 200:
            return [], "El servidor no ha podido dar la lista de parcelas."
        parcelas = r.json()

        async def una(p: dict) -> dict:
            pid = p["id"]
            det, dash, rie = await asyncio.gather(
                _get(client, f"{base}/api/parcels/{pid}", headers),
                _get(client, f"{base}/api/dashboard", headers, parcel_id=pid),
                _get(client, f"{base}/api/parcels/{pid}/irrigation", headers),
            )
            ok = lambda resp: resp.json() if resp is not None and resp.status_code == 200 else None  # noqa: E731
            return vista.finca(p, ok(det), ok(dash), ok(rie), datetime.now(timezone.utc))

        fincas = await asyncio.gather(*(una(p) for p in parcelas))
    return vista.ordenar(list(fincas)), ""


class ParcelasState(rx.State):
    """Lo que enseña ``/parcelas``: tarjetas, filtros y opciones del mapa."""

    fincas: list[dict] = []
    cargando: bool = True
    error: str = ""
    actualizado: str = ""  # hora local de la última carga, «12:41:07»

    # Filtros de la lista (también deciden qué fincas salen en el mapa).
    filtro: str = "todas"
    cultivo: str = ""
    busqueda: str = ""
    ver_bajas: bool = False

    # Mapa.
    capa: str = "estado"
    fondo: str = "mapa"
    tresd: bool = False  # relieve en 3D con la cámara inclinada
    seleccionada: int = 0  # id de la finca con la tarjeta grande en el mapa (0 = la más urgente)
    vista: str = "mapa"  # en el móvil se ve el mapa o la lista, no los dos a la vez

    _vigilando: bool = False

    # ---------------------------------------------------------------- vistas
    @rx.var
    def visibles(self) -> list[dict]:
        return vista.filtrar(self.fincas, self.filtro, self.cultivo, self.busqueda)

    @rx.var
    def cifras(self) -> dict[str, int]:
        return vista.resumen([f for f in self.fincas if f["activa"]])

    @rx.var
    def cultivos(self) -> list[str]:
        return sorted({f["cultivo"] for f in self.fincas if f["cultivo"]})

    @rx.var
    def destacada(self) -> int:
        """La finca de la tarjeta grande: la elegida o, si no, la más urgente que se ve."""
        ids = [f["id"] for f in self.visibles]
        if self.seleccionada in ids:
            return self.seleccionada
        return ids[0] if ids else 0

    @rx.var
    def hay_fincas(self) -> bool:
        return bool(self.fincas)

    @rx.var
    def texto_en_vivo(self) -> str:
        return f"En vivo · {self.actualizado}" if self.actualizado else "Conectando…"

    # ---------------------------------------------------------------- carga
    async def _recargar(self) -> None:
        auth = await self.get_state(AuthState)
        base = rx.config.get_config().api_url
        fincas, error = await cargar_fincas(base, auth.headers, self.ver_bajas and auth.is_admin)
        self.error = error
        if not error or not self.fincas:  # un fallo puntual no borra lo que ya se veía
            self.fincas = fincas
        self.cargando = False
        if not error:
            self.actualizado = datetime.now(vista.ZONA).strftime("%H:%M:%S")

    @rx.event
    async def al_entrar(self):
        """``on_load`` de la página: carga y arranca la vigilancia."""
        self.cargando = not self.fincas
        yield
        await self._recargar()
        yield ParcelasState.vigilar

    @rx.event(background=True)
    async def vigilar(self):
        """Refresca los datos mientras la pestaña tenga esta página abierta."""
        async with self:
            if self._vigilando:
                return
            self._vigilando = True
        try:
            while True:
                await asyncio.sleep(REFRESCO_S)
                async with self:
                    if self.router.url.path.rstrip("/") != "/parcelas":
                        return
                    await self._recargar()
        finally:
            async with self:
                self._vigilando = False

    # ---------------------------------------------------------------- controles
    @rx.event
    def poner_filtro(self, valor: str):
        self.filtro = valor if valor in FILTROS else "todas"

    @rx.event
    def poner_cultivo(self, valor: str):
        self.cultivo = "" if valor in ("", "todos") else valor

    @rx.event
    def poner_busqueda(self, valor: str):
        self.busqueda = valor

    @rx.event
    async def cambiar_bajas(self, valor: bool):
        self.ver_bajas = bool(valor)
        await self._recargar()

    @rx.event
    def poner_capa(self, valor: str):
        self.capa = valor if valor in CAPAS else "estado"

    @rx.event
    def poner_fondo(self, valor: str):
        self.fondo = valor if valor in FONDOS else "mapa"

    @rx.event
    def cambiar_3d(self):
        self.tresd = not self.tresd

    @rx.event
    def seleccionar(self, finca_id: int):
        self.seleccionada = int(finca_id or 0)

    @rx.event
    def ver_en_mapa(self, finca_id: int):
        """Botón de una tarjeta: la destaca en el mapa y, en el móvil, cambia a la vista de mapa."""
        self.seleccionada = int(finca_id or 0)
        self.vista = "mapa"

    @rx.event
    def poner_vista(self, valor: str):
        self.vista = valor if valor in VISTAS else "mapa"
