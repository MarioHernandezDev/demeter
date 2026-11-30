"""Estado del panel de una parcela: ``/dashboard?parcela=ID`` (fase 1 del dashboard).

Sin ``?parcela=`` (o con una que no existe) se abre la misma finca que la tarjeta «7 días»
(:func:`demeter.state.clima_panel.elegir_finca`): Finca La Costa o la primera activa.

Qué carga, todo de la API con el token del usuario (``demeter/state/api.py``):

1. ``GET /api/dashboard?parcel_id=`` y ``GET /api/parcels``: cabecera, tarjetas de sensor y el
   selector de parcela.
2. A la vez: ``GET /api/sensors/{id}/prediction`` de cada sensor (tendencia y salida de umbral
   prevista de cada tarjeta) y ``GET /api/sensors/{id}/history`` del sensor elegido (la gráfica).

Los cálculos (textos, barras, filas de la gráfica) están en ``parcela_vista.py``; aquí solo se
pide, se guarda y se reparte. Las respuestas de la API se guardan en variables de backend (las
que empiezan por ``_``), que no viajan al navegador; al navegador va solo lo que se pinta.

Pendiente (fase 2): tiempo real con el bus de eventos, riego, agua, clima y alertas.
"""

from __future__ import annotations

from typing import Any

import reflex as rx

from demeter.state import api
from demeter.state import parcela_vista as vista
from demeter.state.auth import AuthState
from demeter.state.clima_panel import elegir_finca
from demeter.state.types import (
    HISTORY_RANGES,
    DashboardSummary,
    Parcel,
    SensorHistory,
    SensorPrediction,
)

TEXTO_RANGO: dict[str, str] = {"24h": "24 h", "7d": "7 días", "30d": "30 días"}


class ParcelaState(rx.State):
    """Panel de una parcela."""

    # ---- carga
    cargando: bool = True
    error: str = ""  # texto para el usuario; vacío si todo fue bien
    no_encontrada: bool = False

    # ---- cabecera (módulo 1)
    pid: int = 0  # la parcela que se ve (``?parcela=`` o la de por defecto)
    nombre: str = ""
    lugar: str = ""  # «Almuñécar · aguacate»
    estado: str = "sin_datos"  # clave de vista.ESTADOS_PARCELA
    estado_texto: str = ""
    estado_clase: str = "wait"
    resumen: str = ""
    actualizado: str = ""
    otras_parcelas: list[dict[str, str]] = []  # [{"id": "2", "nombre": "Huerta del Río"}]

    # ---- tarjetas de sensor (módulo 3)
    tarjetas: list[vista.TarjetaSensor] = []

    # ---- gráfica del sensor elegido (módulo 4)
    sensor_sel: str = ""
    rango: str = "24h"
    cargando_grafica: bool = False
    titulo_grafica: str = ""
    unidad_sel: str = ""
    margen_sel: str = ""
    franja_y1: str = ""  # límites de la franja del margen en la gráfica ("" = sin franja)
    franja_y2: str = ""
    grafica: list[dict[str, Any]] = []
    hay_prevision: bool = False
    stats: list[dict[str, str]] = []
    filas: list[dict[str, str]] = []
    aviso_grafica: str = ""

    # ---- respuestas de la API (solo en el servidor)
    _dashboard: DashboardSummary | None = None
    _predicciones: dict[str, SensorPrediction] = {}
    _historia: SensorHistory | None = None

    # ------------------------------------------------------------ variables derivadas
    @rx.var
    def rangos(self) -> list[dict[str, str]]:
        """Botones de rango: ``[{"id": "24h", "texto": "24 h"}, …]``."""
        return [{"id": r, "texto": TEXTO_RANGO[r]} for r in HISTORY_RANGES]

    @rx.var
    def hay_sensores(self) -> bool:
        return bool(self.tarjetas)

    # ------------------------------------------------------------ eventos
    @rx.event
    async def cargar(self):
        """``on_load`` de la página: todo lo de la parcela de la URL."""
        token = (await self.get_state(AuthState)).token
        if not token:
            return  # require_login ya manda al login
        self._reiniciar(0)
        yield

        # Primero la lista: decide qué finca se abre y llena el selector.
        try:
            parcelas = await api.get("/api/parcels", token)
        except api.ApiError as exc:
            yield self._fallo(exc)
            return
        finca = elegir_finca(parcelas, self.router.url.query_parameters.get("parcela", ""))
        if finca is None:
            self.cargando = False
            self.error = "Todavía no tienes ninguna parcela."
            return
        pid = self.pid = int(finca["id"])
        try:
            dash = await api.get("/api/dashboard", token, {"parcel_id": pid})
        except api.ApiError as exc:
            dash = exc
        if isinstance(dash, Exception):
            yield self._fallo(dash)
            return
        self._dashboard = DashboardSummary.from_api(dash)
        self._pintar_cabecera(parcelas)
        pedido = self.router.url.query_parameters.get("sensor", "")
        self.sensor_sel = vista.sensor_por_defecto(self._dashboard.sensors, pedido)
        self._pintar_tarjetas()
        self._pintar_grafica_cabecera()  # el título de la gráfica ya, sin esperar al histórico
        self.cargando = False
        self.cargando_grafica = True
        yield

        # Predicciones de todas las tarjetas e histórico del sensor elegido, a la vez.
        ids = [s.sensor.id for s in self._dashboard.sensors]
        respuestas = await api.get_many(
            token,
            *[(f"/api/sensors/{i}/prediction", None) for i in ids],
            *([(f"/api/sensors/{self.sensor_sel}/history", {"range": self.rango})] if self.sensor_sel else []),
        )
        self._predicciones = {
            i: SensorPrediction.from_api(r) for i, r in zip(ids, respuestas) if not isinstance(r, Exception)
        }
        caducada = any(isinstance(r, api.ApiError) and r.caducada for r in respuestas)
        if caducada:
            yield AuthState.sesion_caducada
            return
        self._pintar_tarjetas()
        if self.sensor_sel:
            hist = respuestas[-1]
            self._historia = None if isinstance(hist, Exception) else SensorHistory.from_api(hist)
            self.aviso_grafica = "No se pudo cargar el histórico." if isinstance(hist, Exception) else ""
        self._pintar_grafica()

    @rx.event
    async def elegir_sensor(self, sensor_id: str):
        """Pulsar una tarjeta: su gráfica abajo y ``?sensor=`` en la URL (para compartirla)."""
        if sensor_id == self.sensor_sel and self._historia is not None:
            return
        self.sensor_sel = sensor_id
        yield rx.call_script(f"history.replaceState(null, '', '?parcela={self.pid}&sensor={sensor_id}')")
        async for paso in self._cargar_historia():
            yield paso

    @rx.event
    async def elegir_rango(self, rango: str):
        if rango not in HISTORY_RANGES or rango == self.rango:
            return
        self.rango = rango
        async for paso in self._cargar_historia():
            yield paso

    @rx.event
    def ir_al_panel(self):
        """``/parcelas/[parcela_id]`` → ``/dashboard?parcela=…`` (conserva ``?sensor=``)."""
        pid = self.router.page.params.get("parcela_id", "")
        sensor = self.router.url.query_parameters.get("sensor", "")
        destino = f"/dashboard?parcela={pid}" + (f"&sensor={sensor}" if sensor else "")
        return rx.redirect(destino)

    @rx.event
    def cambiar_parcela(self, parcela_id: str):
        return rx.redirect(f"/dashboard?parcela={parcela_id}")

    @rx.event
    def exportar_csv(self):
        """Descarga el histórico del rango que se ve (hora local)."""
        if self._historia is None or not self._historia.points:
            return rx.toast("No hay lecturas que exportar en este rango")
        return rx.download(
            data=vista.csv_historico(self._historia),
            filename=f"{self.sensor_sel}_{self.rango}.csv",
        )

    # ------------------------------------------------------------ internos
    async def _cargar_historia(self):
        self.cargando_grafica = True
        self._pintar_grafica_cabecera()
        yield
        token = (await self.get_state(AuthState)).token
        try:
            datos = await api.get(f"/api/sensors/{self.sensor_sel}/history", token, {"range": self.rango})
        except api.ApiError as exc:
            if exc.caducada:
                yield AuthState.sesion_caducada
                return
            self._historia = None
            self.aviso_grafica = "No se pudo cargar el histórico."
        else:
            self._historia = SensorHistory.from_api(datos)
            self.aviso_grafica = ""
        self._pintar_grafica()

    def _reiniciar(self, pid: int) -> None:
        self.pid = pid
        self.cargando = True
        self.error = ""
        self.no_encontrada = False
        self.tarjetas = []
        self.titulo_grafica = ""
        self.margen_sel = ""
        self.grafica = []
        self.stats = []
        self.filas = []
        self.rango = "24h"
        self._dashboard = None
        self._predicciones = {}
        self._historia = None

    def _fallo(self, exc: Exception):
        """Pinta el error de carga. Con la sesión caducada devuelve el evento que la cierra."""
        self.cargando = False
        if isinstance(exc, api.ApiError) and exc.caducada:
            return AuthState.sesion_caducada
        if isinstance(exc, api.ApiError) and exc.no_encontrado:
            self.no_encontrada = True
            self.error = "Esta parcela no existe o no tienes acceso a ella."
        elif isinstance(exc, api.ApiError) and exc.status == 0:
            self.error = "No se puede conectar con el servidor. Inténtalo de nuevo en un momento."
        else:
            self.error = "No se pudo cargar la parcela."
        return None

    def _pintar_cabecera(self, parcelas: list[dict[str, Any]]) -> None:
        d = self._dashboard
        assert d is not None
        p: Parcel = d.parcel
        self.nombre = p.name
        self.lugar = " · ".join(x for x in (p.location, p.crop or "") if x)
        estados = [s.status for s in d.sensors]
        self.estado = vista.estado_parcela(estados)
        info = vista.ESTADOS_PARCELA[self.estado]
        self.estado_texto, self.estado_clase = info["etiqueta"], info["clase"]
        self.resumen = vista.resumen_sensores(d.sensors)
        self.actualizado = vista.fecha_corta(d.updated_at)
        self.otras_parcelas = [
            {"id": str(x["id"]), "nombre": x["name"]} for x in parcelas if x.get("id") is not None
        ]

    def _pintar_tarjetas(self) -> None:
        d = self._dashboard
        self.tarjetas = [vista.tarjeta(s, self._predicciones.get(s.sensor.id)) for s in d.sensors] if d else []

    def _sensor_sel(self):
        if self._dashboard is None:
            return None
        return next((x.sensor for x in self._dashboard.sensors if x.sensor.id == self.sensor_sel), None)

    def _pintar_grafica_cabecera(self) -> None:
        s = self._sensor_sel()
        if s is None:
            return
        self.titulo_grafica = f"{vista.nombre_tipo(s.type)} · {s.id}"
        self.unidad_sel = s.unit
        self.margen_sel = vista.margen(s.threshold_low, s.threshold_high, s.unit, s.type)

    def _pintar_grafica(self) -> None:
        self._pintar_grafica_cabecera()
        pred = self._predicciones.get(self.sensor_sel)
        self.grafica = vista.serie_grafica(self._historia, pred)
        s = self._sensor_sel()
        self.franja_y1, self.franja_y2 = (
            vista.franja_margen(self.grafica, s.threshold_low, s.threshold_high) if s else ("", "")
        )
        self.hay_prevision = pred is not None and bool(pred.points) and bool(self.grafica)
        self.stats = vista.estadisticas(self._historia)
        self.filas = vista.filas_tabla(self._historia)
        if self._historia is not None and not self._historia.points and not self.aviso_grafica:
            self.aviso_grafica = f"Este sensor no tiene lecturas en el rango elegido ({TEXTO_RANGO[self.rango]})."
        self.cargando_grafica = False
