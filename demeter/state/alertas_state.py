"""Estado de ``/alertas`` (issue #172): las alertas reales de todas tus fincas.

Al abrir la página se piden, a la vez, las fincas, los sensores de cada una y las alertas
(``GET /api/alerts``). Los textos los prepara ``alertas_vista.py``. Con la página abierta se
vuelve a mirar cada ``REFRESCO_S`` segundos, así una alerta nueva aparece sola.

- **Marcar como vista** (``PATCH /api/alerts/{id}``) y **Marcar todas como vistas**
  (``POST /api/alerts/ack-all`` por cada finca con alguna sin ver): solo técnico y admin, como
  exige la API. Al lector se le explica con una nota en vez de enseñarle botones que fallarían.
- Los filtros (estado, finca y tipo) se aplican aquí, sin volver a pedir nada. ``?finca=ID`` en
  la dirección abre la página ya filtrada (lo usa el aviso de Demetreo).
- Tras marcar, el contador rojo de la barra (``UIState``) se actualiza al momento.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import reflex as rx

from demeter.despliegue import pagina

from demeter.state import alertas_vista as vista
from demeter.state import api
from demeter.state.auth import AuthState
from demeter.state.ui import UIState

RUTA = "/alertas"
REFRESCO_S = 30
LIMITE = 200  # alertas que se piden (las más recientes primero)


class AlertasState(rx.State):
    """Estado de la página de alertas."""

    cargando: bool = True
    error: str = ""
    anuncio: str = ""  # lo que se le dice al lector de pantalla tras una acción
    ocupado: bool = False

    estado: str = "sin_ver"  # sin_ver | activas | resueltas | todas
    finca: str = ""  # id de la finca o "" para todas
    tipo: str = "todos"
    abierta: str = ""  # alerta con «¿Qué hago?» desplegado

    fincas: list[dict[str, str]] = []
    filas: list[dict[str, Any]] = []  # cada alerta ya escrita para la pantalla (la rehace _poner_filas)
    _alertas: list[dict[str, Any]] = []  # tal cual de la API
    _sensores: dict[str, dict[str, Any]] = {}
    _fincas_por_id: dict[str, dict[str, Any]] = {}
    _finca_de_sensor: dict[str, str] = {}
    editables: list[str] = []  # ids de las fincas donde el usuario puede marcar (su puede_editar)
    _vigilando: bool = False

    # ------------------------------------------------------------------ lo que ve la pantalla
    def _poner_filas(self) -> None:
        """Rehace ``filas`` con las alertas, los sensores y las fincas que hay ahora. Las variables calculadas
        leen ``filas`` (una variable normal) para que Reflex sepa cuándo recalcularlas."""
        ahora = datetime.now(timezone.utc)
        self.filas = [
            vista.fila(a, self._sensores.get(a.get("sensor_id", "")),
                       self._fincas_por_id.get(self._finca_de_sensor.get(a.get("sensor_id", ""), "")), ahora)
            for a in self._alertas
        ]

    @rx.var
    def puede_marcar(self) -> bool:
        """¿Puede marcar en lo que se ve? En la finca filtrada, o en alguna si se ven todas."""
        return self.finca in self.editables if self.finca else bool(self.editables)

    @rx.var
    def cuentas(self) -> dict[str, int]:
        filas = self.filas
        if self.finca:
            filas = [f for f in filas if f["finca_id"] == self.finca]
        return vista.contar(filas, datetime.now(timezone.utc))

    @rx.var
    def resumen(self) -> str:
        return vista.frase_resumen(self.cuentas)

    @rx.var
    def grupos(self) -> list[dict[str, Any]]:
        filas = vista.filtrar(self.filas, self.estado, self.finca, self.tipo)
        return vista.agrupar(filas, datetime.now(timezone.utc))

    @rx.var
    def hay_grupos(self) -> bool:
        return bool(self.grupos)

    @rx.var
    def vacio_titulo(self) -> str:
        return vista.vacio(self.estado, bool(self.filas))[0]

    @rx.var
    def vacio_texto(self) -> str:
        return vista.vacio(self.estado, bool(self.filas))[1]

    @rx.var
    def hay_filtros(self) -> bool:
        return bool(self.finca) or self.tipo != "todos"

    # ------------------------------------------------------------------ carga
    @rx.event
    async def cargar(self):
        """``on_load``: fincas, sensores y alertas. ``?finca=ID`` filtra al entrar."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return
        pedida = self.router.url.query_parameters.get("finca", "")
        if pedida.isdigit():
            self.finca, self.estado = pedida, "todas"
        self.cargando = not self.filas
        self.error = ""
        yield
        sesion = await self._recargar(auth.token)
        self.cargando = False
        if sesion is not None:
            yield sesion
            return
        yield UIState.poner_alertas(self._sin_ver_total())
        yield AlertasState.vigilar

    async def _recargar(self, token: str):
        try:
            fincas = await api.get("/api/parcels", token)
        except api.ApiError as e:
            return self._fallo(e)
        activas = [p for p in fincas if p.get("is_active", True)]
        respuestas = await api.get_many(
            token,
            ("/api/alerts", {"limit": LIMITE}),
            *[(f"/api/parcels/{p['id']}/sensors", None) for p in activas],
        )
        alertas, *sensores = respuestas
        if isinstance(alertas, api.ApiError):
            return self._fallo(alertas)
        self.fincas = [{"id": str(p["id"]), "nombre": p.get("name", "")} for p in activas]
        self._fincas_por_id = {str(p["id"]): p for p in activas}
        self.editables = [str(p["id"]) for p in activas if p.get("puede_editar")]
        self._sensores, self._finca_de_sensor = {}, {}
        for p, lista in zip(activas, sensores):
            for x in lista if isinstance(lista, list) else []:
                self._sensores[x["id"]] = x
                self._finca_de_sensor[x["id"]] = str(p["id"])
        self._alertas = alertas
        self._poner_filas()
        self.error = ""
        return None

    def _fallo(self, e: api.ApiError):
        if e.caducada:
            return AuthState.sesion_caducada
        self.error = "No se puede conectar con el servidor." if e.status == 0 else "No se pudieron cargar las alertas."
        return None

    def _sin_ver_total(self) -> int:
        return sum(1 for a in self._alertas if not a.get("acknowledged"))

    @rx.event
    async def reintentar(self):
        self.cargando = True
        yield AlertasState.cargar

    @rx.event(background=True)
    async def vigilar(self):
        """Vuelve a pedir las alertas mientras la página esté abierta."""
        async with self:
            if self._vigilando:
                return
            self._vigilando = True
        try:
            while True:
                await asyncio.sleep(REFRESCO_S)
                async with self:
                    if pagina(self.router.url.path) != RUTA:
                        return
                    token = (await self.get_state(AuthState)).token
                if not token:
                    continue
                try:
                    alertas = await api.get("/api/alerts", token, {"limit": LIMITE})
                except api.ApiError:
                    continue
                async with self:
                    nuevas = len({a["id"] for a in alertas} - {a["id"] for a in self._alertas})
                    self._alertas = alertas
                    self._poner_filas()
                    if nuevas:
                        self.anuncio = f"{nuevas} alerta{'s' if nuevas != 1 else ''} nueva{'s' if nuevas != 1 else ''}."
        finally:
            async with self:
                self._vigilando = False

    # ------------------------------------------------------------------ filtros
    @rx.event
    def poner_estado(self, valor: str):
        if valor in vista.ESTADOS:
            self.estado = valor

    @rx.event
    def poner_finca(self, valor: str):
        self.finca = valor if valor in {f["id"] for f in self.fincas} else ""

    @rx.event
    def poner_tipo(self, valor: str):
        self.tipo = valor if valor in vista.TIPOS else "todos"

    @rx.event
    def quitar_filtros(self):
        self.finca, self.tipo = "", "todos"

    @rx.event
    def alternar_consejo(self, alerta_id: str):
        self.abierta = "" if self.abierta == alerta_id else alerta_id

    # ------------------------------------------------------------------ marcar como vista
    @rx.event
    async def marcar(self, alerta_id: str, vista_: bool):
        """«Marcar como vista» (o «Marcar como no vista»)."""
        sensor = next((a.get("sensor_id", "") for a in self._alertas if str(a["id"]) == alerta_id), "")
        if self._finca_de_sensor.get(sensor) not in self.editables or self.ocupado:
            return
        token = (await self.get_state(AuthState)).token
        self.ocupado = True
        yield
        try:
            nueva = await api.send("PATCH", f"/api/alerts/{alerta_id}", token, {"acknowledged": vista_})
        except api.ApiError as e:
            self.ocupado = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.anuncio = "No se pudo marcar la alerta. Prueba otra vez."
            return
        self._alertas = [nueva if str(a["id"]) == alerta_id else a for a in self._alertas]
        self._poner_filas()
        self.ocupado = False
        self.anuncio = "Alerta marcada como vista." if vista_ else "Alerta marcada como no vista."
        yield UIState.poner_alertas(self._sin_ver_total())

    @rx.event
    async def marcar_todas(self):
        """«Marcar todas como vistas»: las sin ver de la finca filtrada, o de todas las fincas."""
        if not self.puede_marcar or self.ocupado:
            return
        token = (await self.get_state(AuthState)).token
        ids = [self.finca] if self.finca else sorted({
            self._finca_de_sensor.get(a.get("sensor_id", ""), "") for a in self._alertas if not a.get("acknowledged")
        } & set(self.editables))  # solo las fincas donde se puede editar
        if not ids:
            return
        self.ocupado = True
        yield
        total = 0
        for pid in ids:
            try:
                r = await api.send("POST", f"/api/alerts/ack-all?parcel_id={pid}", token)
                total += int((r or {}).get("updated", 0))
            except api.ApiError as e:
                if e.caducada:
                    self.ocupado = False
                    yield AuthState.sesion_caducada
                    return
        await self._recargar(token)
        self.ocupado = False
        self.anuncio = f"{total} alerta{'s' if total != 1 else ''} marcada{'s' if total != 1 else ''} como vista{'s' if total != 1 else ''}."
        yield UIState.poner_alertas(self._sin_ver_total())
