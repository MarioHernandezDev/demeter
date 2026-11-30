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

3. También a la vez: consejo de riego, agua, riegos programados y alertas sin leer (contador de la
   barra). Con eso se pintan «lo que pide atención», las tareas y el agua.

En directo (:meth:`ParcelaState.vigilar`): mientras la página está abierta, una tarea en segundo
plano escucha el bus de eventos de la parcela (``demeter/services/eventos.py``, el mismo que alimenta
el WebSocket ``/api/ws/parcels/{id}``): cada lectura nueva actualiza su tarjeta al momento, y una
alerta o un riego programado vuelven a pedir el resumen. Cada ``REFRESCO_S`` se pide todo de nuevo
(para ver los sensores que se quedan sin señal). Al salir de la página o cambiar de parcela, se para.

Las pantallas del simulador y del riego programado son de la rama de Parcelas; aquí solo se avisa
de los riegos que tocan.
"""

from __future__ import annotations

import asyncio
import dataclasses
import time
from datetime import datetime, timezone
from typing import Any

import reflex as rx

from demeter.services import eventos
from demeter.state import api
from demeter.state import parcelas_vista as pv
from demeter.state import parcela_vista as vista
from demeter.state.auth import AuthState
from demeter.state.clima_panel import elegir_finca
from demeter.state.ui import UIState
from demeter.state.types import (
    HISTORY_RANGES,
    DashboardSummary,
    Parcel,
    Reading,
    SensorHistory,
    SensorPrediction,
)

TEXTO_RANGO: dict[str, str] = {"24h": "24 h", "7d": "7 días", "30d": "30 días"}
REFRESCO_S = 60  # sin eventos, cada cuánto se vuelve a pedir todo
REFRESCO_GRAFICA_S = 60  # una lectura del sensor elegido vuelve a pedir su histórico como mucho así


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

    # ---- lo que pide atención (módulo 2) y tareas de hoy (módulo 7)
    atencion_titulo: str = ""
    atencion_texto: str = ""
    atencion_tono: str = "sin_datos"  # alerta | sin_senal | ok | sin_datos (parcelas_vista.accion)
    avisos: list[dict[str, str]] = []  # riegos que tocan, previsiones, lluvia
    tareas: list[dict[str, Any]] = []  # una por alerta activa; «hecha» = alerta leída
    puede_marcar: bool = False  # admin y técnico; el lector solo mira
    marcando: int = 0  # id de la alerta que se está marcando

    # ---- agua (módulo 6a)
    agua_hay: bool = False
    agua_total: str = ""
    agua_pct: str = ""
    agua_autonomia: str = ""
    depositos: list[dict[str, str]] = []
    reparto: list[dict[str, str]] = []

    # ---- en directo
    en_vivo: bool = False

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
    _dash_raw: dict[str, Any] = {}
    _parcelas: list[dict[str, Any]] = []
    _riego: dict[str, Any] | None = None
    _agua: dict[str, Any] | None = None
    _programados: list[dict[str, Any]] = []
    _vigia: int = 0  # sube en cada carga: la tarea de «en directo» anterior ve que ya no es la suya
    _grafica_pedida: float = 0.0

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
        self._parcelas = parcelas
        self._poner_dashboard(dash)
        self.puede_marcar = (await self.get_state(AuthState)).role in ("admin", "tecnico")
        pedido = self.router.url.query_parameters.get("sensor", "")
        self.sensor_sel = vista.sensor_por_defecto(self._dashboard.sensors, pedido)
        self._pintar_tarjetas()
        self._pintar_grafica_cabecera()  # el título de la gráfica ya, sin esperar al histórico
        self.cargando = False
        self.cargando_grafica = True
        yield

        # Predicciones de todas las tarjetas e histórico del sensor elegido; después riego, agua,
        # riegos programados y alertas sin leer.
        ids = [s.sensor.id for s in self._dashboard.sensors]
        extras = await self._pedir_extras(token)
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
        self._grafica_pedida = time.monotonic()
        sin_leer = self._poner_extras(extras)
        if sin_leer is not None:
            yield UIState.poner_alertas(sin_leer)
        self._vigia += 1
        self.en_vivo = True
        yield ParcelaState.vigilar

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
    async def marcar_tarea(self, alerta_id: int, hecha: bool):
        """Tachar (o destachar) una tarea: marca su alerta como leída, como «Hoy toca» de Parcelas."""
        if not self.puede_marcar or self.marcando:
            return
        self.marcando = int(alerta_id)
        yield
        token = (await self.get_state(AuthState)).token
        try:
            await api.send("PATCH", f"/api/alerts/{int(alerta_id)}", token, {"acknowledged": bool(hecha)})
        except api.ApiError as exc:
            self.marcando = 0
            if exc.caducada:
                yield AuthState.sesion_caducada
            else:
                yield rx.toast("No se ha podido marcar la tarea. Vuelve a intentarlo.")
            return
        for a in self._dash_raw.get("alerts") or []:
            if int(a.get("id", 0)) == int(alerta_id):
                a["acknowledged"] = bool(hecha)
        self._pintar_atencion()
        self.marcando = 0
        try:
            n = await api.contar("/api/alerts", token, {"unread_only": "true"})
            yield UIState.poner_alertas(n)
        except api.ApiError:
            pass

    @rx.event(background=True)
    async def vigilar(self):
        """En directo: escucha el bus de eventos de la parcela mientras la página esté abierta."""
        async with self:
            mia, pid = self._vigia, self.pid
        if pid <= 0:
            return
        sub = eventos.subscribe(pid)
        try:
            while True:
                try:
                    evento = await asyncio.wait_for(sub.queue.get(), timeout=REFRESCO_S)
                except asyncio.TimeoutError:
                    evento = None
                es_lectura = bool(evento) and evento.get("type") == "reading"
                async with self:
                    if self._vigia != mia or self.router.url.path.rstrip("/") != "/dashboard":
                        return
                    token = (await self.get_state(AuthState)).token
                    pedir_grafica = self._aplicar_lectura(evento.get("data") or {}) if es_lectura else False
                if es_lectura:
                    if pedir_grafica:
                        await self._refrescar_grafica(mia, token)
                    continue
                # Alerta, riego programado o el refresco periódico: se pide todo otra vez.
                try:
                    dash = await api.get("/api/dashboard", token, {"parcel_id": pid})
                except api.ApiError as exc:
                    if exc.caducada:
                        return
                    continue
                extras = await self._pedir_extras(token)
                async with self:
                    if self._vigia != mia:
                        return
                    self._poner_dashboard(dash)
                    sin_leer = self._poner_extras(extras)
                    if sin_leer is not None:
                        # Desde una tarea en segundo plano se cambia el otro estado directamente.
                        (await self.get_state(UIState)).alertas_sin_leer = sin_leer
        finally:
            eventos.unsubscribe(sub)
            async with self:
                if self._vigia == mia:
                    self.en_vivo = False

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

    async def _pedir_extras(self, token: str) -> list[Any]:
        """Riego, agua, riegos programados y alertas sin leer (de todas las parcelas), a la vez.
        Cada uno puede volver como :class:`api.ApiError`: el panel pinta lo que haya."""
        pid = self.pid
        return await asyncio.gather(
            api.get(f"/api/parcels/{pid}/irrigation", token),
            api.get(f"/api/parcels/{pid}/water", token),
            api.get(f"/api/parcels/{pid}/irrigations", token, {"status": "programado", "limit": 20}),
            api.contar("/api/alerts", token, {"unread_only": "true"}),
            return_exceptions=True,
        )

    def _poner_extras(self, extras: list[Any]) -> int | None:
        """Guarda y pinta riego, agua y programados. Devuelve las alertas sin leer (o ``None``)."""
        riego, agua, programados, sin_leer = extras
        self._riego = riego if isinstance(riego, dict) else None
        self._agua = agua if isinstance(agua, dict) else None
        self._programados = programados if isinstance(programados, list) else []
        self._pintar_atencion()
        self._pintar_agua()
        return sin_leer if isinstance(sin_leer, int) else None

    def _poner_dashboard(self, dash: dict[str, Any]) -> None:
        """Guarda el resumen de la API y repinta lo que sale de él."""
        self._dash_raw = dash
        self._dashboard = DashboardSummary.from_api(dash)
        self._pintar_cabecera(self._parcelas)
        self._pintar_tarjetas()

    def _aplicar_lectura(self, dato: dict[str, Any]) -> bool:
        """Una lectura del bus: actualiza su tarjeta y el resumen. Devuelve si toca volver a pedir
        el histórico de la gráfica (es del sensor elegido y hace rato que no se pide)."""
        if self._dashboard is None or not dato.get("sensor_id"):
            return False
        lectura = Reading.from_api(dato)
        snaps = []
        for s in self._dashboard.sensors:
            if s.sensor.id == lectura.sensor_id:
                s = dataclasses.replace(
                    s, last=lectura, status=s.sensor.status_for(lectura.value), recent=[*s.recent, lectura.value][-20:]
                )
                for crudo in self._dash_raw.get("sensors") or []:  # lo que lee «lo que pide atención»
                    if (crudo.get("sensor") or {}).get("id") == lectura.sensor_id:
                        crudo["last"], crudo["status"] = dato, s.status
            snaps.append(s)
        self._dashboard = dataclasses.replace(self._dashboard, sensors=snaps, updated_at=lectura.timestamp)
        self._pintar_cabecera(self._parcelas)
        self._pintar_tarjetas()
        self._pintar_atencion()
        return lectura.sensor_id == self.sensor_sel and time.monotonic() - self._grafica_pedida > REFRESCO_GRAFICA_S

    async def _refrescar_grafica(self, mia: int, token: str) -> None:
        async with self:
            sensor, rango = self.sensor_sel, self.rango
            self._grafica_pedida = time.monotonic()
        try:
            datos = await api.get(f"/api/sensors/{sensor}/history", token, {"range": rango})
        except api.ApiError:
            return
        async with self:
            if self._vigia == mia and sensor == self.sensor_sel and rango == self.rango:
                self._historia = SensorHistory.from_api(datos)
                self._pintar_grafica()

    def _pintar_atencion(self) -> None:
        ahora = datetime.now(timezone.utc)
        principal = pv.accion(self._dash_raw.get("sensors") or [], self._riego, ahora)
        self.atencion_titulo, self.atencion_texto = principal["titulo"], principal["texto"]
        self.atencion_tono = principal["tono"]
        snaps = self._dashboard.sensors if self._dashboard else []
        lluvia = pv.lluvia(self._dash_raw.get("weather"), ahora)
        self.avisos = vista.avisos(snaps, self._predicciones, self._programados, self._riego, lluvia, ahora)
        self.tareas = pv.ordenar_tareas(pv.tareas(self.nombre, self.pid, self._dash_raw, self._riego))

    def _pintar_agua(self) -> None:
        v = vista.vista_agua(self._agua, self._riego, self._dashboard.sensors if self._dashboard else [])
        self.agua_hay, self.agua_total, self.agua_pct = v["hay"], v["total"], v["pct"]
        self.agua_autonomia, self.depositos, self.reparto = v["autonomia"], v["depositos"], v["reparto"]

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
        self._dash_raw = {}
        self._riego = self._agua = None
        self._programados = []
        self.tareas = []
        self.avisos = []
        self.atencion_titulo = self.atencion_texto = ""
        self.agua_hay = False
        self._vigia += 1  # la tarea de «en directo» anterior se para
        self.en_vivo = False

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
