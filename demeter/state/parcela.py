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

4. El centro de mando (rediseño del panel): el gemelo 3D si la parcela lo tiene guardado
   (``GET /api/parcels/{id}/gemelo`` con bancales) o, si no, su plano 2D con el contorno de
   ``GET /api/parcels/{id}``; los sensores flotan encima. Abajo, la tarjeta de riego: el consejo,
   una barra de minutos que simula (``POST …/irrigation/simulate``) y «Programar riego»
   (``POST …/irrigations``, solo admin y técnico). Los cálculos van en ``panel_vista.py``.
"""

from __future__ import annotations

import asyncio
import dataclasses
import time
from datetime import date, datetime, timezone
from typing import Any

import reflex as rx

from demeter.despliegue import pagina

from demeter.services import eventos
from demeter.state import api
from demeter.state import panel_vista as cm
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


def _instante(iso: str) -> datetime:
    """La hora de una lectura de la API («…Z» o «+00:00»), para comparar cuál es más nueva."""
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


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
    tareas: list[dict[str, Any]] = []  # una por alerta activa («hecha» = alerta leída) y las propias de hoy
    proximas: list[dict[str, Any]] = []  # tareas propias de otros días, pendientes
    puede_marcar: bool = False  # admin y técnico; el lector solo mira
    marcando: int = 0  # id de la alerta (o de la tarea propia, en negativo) que se está marcando
    anadiendo_tarea: bool = False  # el formulario «+ Añadir»
    guardando_tarea: bool = False
    hoy_iso: str = ""  # día de hoy en la finca: el que propone el formulario

    # Eliminar la parcela (DELETE /api/parcels/{id}): diálogo de confirmación
    borrar_abierto: bool = False
    borrar_previa: dict[str, int] = {}  # lo que se perdería (sensores, lecturas, riegos…)
    borrar_nombre: str = ""  # el nombre de la parcela, que hay que escribir para confirmar
    borrar_escrito: str = ""
    borrando: bool = False
    borrar_error: str = ""

    # ---- agua (módulo 6a)
    agua_hay: bool = False
    agua_total: str = ""
    agua_pct: str = ""
    agua_autonomia: str = ""
    depositos: list[dict[str, str]] = []
    reparto: list[dict[str, str]] = []

    # ---- en directo
    en_vivo: bool = False

    # ---- centro de mando: gemelo 3D o plano 2D
    gemelo_modo: str = ""  # "3d" | "2d" | "nada" ("" mientras se mira)
    gemelo_bancales: int = 0
    capa: str = "color"  # "color" (color real), "colores" (suelo verde liso) o "bn" (blanco y negro): 3D y plano 2D
    capas_abiertas: bool = False  # el menú del botón de capas
    pines: list[dict[str, Any]] = []  # [{id, nombre, valor, clase, lon, lat}] sobre el gemelo
    plano_contorno: str = ""  # puntos del <polygon> en la caja de panel_vista (ANCHO × ALTO)
    plano_muros: list[str] = []
    plano_pines: list[dict[str, Any]] = []  # como ``pines`` + left/top en %
    plano_escala_px: float = 0
    plano_escala_txt: str = ""

    # ---- tarjeta de riego
    riego_hay: bool = False
    riego_accion: str = ""
    riego_kick: str = "Riego"
    riego_frase: str = ""
    riego_minutos: int = cm.MINUTOS_POR_DEFECTO
    riego_caudal: float = 0.0  # L/min del consejo (0 = sin dato)
    riego_zona_id: int = 0
    riego_inicio: str = ""
    riego_suelo: str = ""
    riego_lluvia: str = ""
    riego_deposito: str = ""
    riego_suficiente: bool = True
    riego_despues: str = ""  # humedad estimada tras regar (simulación); "" sin simular
    riego_sim_litros: str = ""
    riego_por_arbol: str = ""  # «unos 40 L por árbol» de la simulación; vacío sin árboles dibujados
    riego_sim_aviso: str = ""
    riego_simulando: bool = False
    programando: bool = False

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
    _propias: list[dict[str, Any]] = []  # GET /api/parcels/{id}/tasks
    _boundary: dict[str, Any] | None = None
    _muros: list[dict[str, Any]] = []
    _riego_tocado: bool = False  # el usuario movió la barra: el refresco no la devuelve a su sitio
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

    @rx.var
    def tareas_pendientes(self) -> int:
        return sum(1 for t in self.tareas if not t.get("hecha"))

    @rx.var
    def api_url(self) -> str:
        return api.base_url()

    @rx.var
    def sel(self) -> vista.TarjetaSensor:
        """La tarjeta del sensor elegido (la lectura grande del centro de mando)."""
        for t in self.tarjetas:
            if t.id == self.sensor_sel:
                return t
        return vista.TarjetaSensor(id="", nombre="", descripcion="", valor="—", unidad="", estado="",
                                   etiqueta="", clase="wait", hora="", margen="")

    @rx.var
    def esperando(self) -> bool:
        """Ningún sensor ha mandado nada aún: un solo «Esperando datos» en vez de uno por tarjeta (#229)."""
        return bool(self.tarjetas) and all(t.estado == "sin_datos" for t in self.tarjetas)

    @rx.var
    def tipos_capa(self) -> list[dict[str, str]]:
        """Botones de «Capa»: un tipo de sensor por botón (el primero de cada tipo)."""
        vistos, out = set(), []
        for t in self.tarjetas:
            if t.nombre not in vistos:
                vistos.add(t.nombre)
                out.append({"id": t.id, "nombre": t.nombre})
        return out

    @rx.var
    def riego_litros(self) -> str:
        """Litros de los minutos elegidos: la simulación si la hay; si no, minutos × caudal del consejo."""
        if self.riego_sim_litros:
            return self.riego_sim_litros
        return vista.num(self.riego_minutos * self.riego_caudal) if self.riego_caudal else ""

    @rx.var
    def riego_relleno(self) -> str:
        """Hasta dónde va pintada la barra de minutos (``--f`` de ``.irr__range``)."""
        return f"{self.riego_minutos / cm.MINUTOS_MAX * 100:.0f}%"

    # ------------------------------------------------------------ eventos
    @rx.event
    async def cargar(self):
        """``on_load`` de la página: todo lo de la parcela de la URL."""
        token = (await self.get_state(AuthState)).token
        if not token:
            return  # require_login ya manda al login
        if not self.router.url.query_parameters.get("parcela"):
            yield rx.redirect("/parcelas")  # al panel solo se entra eligiendo una parcela
            return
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
        detalle, gemelo = await api.get_many(token, (f"/api/parcels/{pid}", None), (f"/api/parcels/{pid}/gemelo", None))
        self._poner_gemelo(detalle, gemelo)
        yield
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

    # ---------------------------------------------------------------- eliminar la parcela
    @rx.var
    def borrar_coincide(self) -> bool:
        return bool(self.borrar_nombre) and self.borrar_escrito.strip().casefold() == self.borrar_nombre.strip().casefold()

    @rx.var
    def borrar_resumen(self) -> list[str]:
        """Lo que se pierde, en frases cortas (solo lo que hay)."""
        p = self.borrar_previa
        partes = [
            (p.get("sensors", 0), "sensor", "sensores"), (p.get("readings", 0), "lectura", "lecturas"),
            (p.get("alerts", 0), "alerta", "alertas"), (p.get("irrigations", 0), "riego", "riegos"),
            (p.get("elements", 0), "elemento del gemelo (muros, bancales, árboles…)", "elementos del gemelo (muros, bancales, árboles…)"),
            (p.get("zones", 0), "zona", "zonas"), (p.get("tanks", 0), "depósito", "depósitos"),
            (p.get("transactions", 0), "movimiento de costes", "movimientos de costes"),
        ]
        return [f"{n:,}".replace(",", ".") + " " + (uno if n == 1 else varios) for n, uno, varios in partes if n]

    @rx.event
    async def abrir_borrar(self):
        """Abre la confirmación con lo que se va a perder (403 si no es suya ni es admin)."""
        if not self.pid:
            return
        self.borrar_abierto = True
        self.borrar_escrito = ""
        self.borrar_error = ""
        self.borrar_previa = {}
        yield
        token = (await self.get_state(AuthState)).token
        try:
            r = await api.get(f"/api/parcels/{int(self.pid)}/delete-preview", token)
        except api.ApiError as exc:
            if exc.caducada:
                yield AuthState.sesion_caducada
                return
            self.borrar_error = exc.detail or "No se puede eliminar esta parcela."
            return
        self.borrar_nombre = str(r.get("name") or "")
        self.borrar_previa = {k: int(v) for k, v in r.items() if isinstance(v, int) and k != "parcel_id"}

    @rx.event
    def cerrar_borrar(self):
        if not self.borrando:
            self.borrar_abierto = False

    @rx.event
    def escribir_borrar(self, valor: str):
        self.borrar_escrito = valor[:100]
        self.borrar_error = ""

    @rx.event
    async def borrar_parcela(self):
        if self.borrando or not self.borrar_coincide or not self.pid:
            return
        self.borrando = True
        self.borrar_error = ""
        yield
        token = (await self.get_state(AuthState)).token
        nombre = self.borrar_nombre
        try:
            await api.send("DELETE", f"/api/parcels/{int(self.pid)}", token, {"confirm": self.borrar_escrito})
        except api.ApiError as exc:
            self.borrando = False
            if exc.caducada:
                yield AuthState.sesion_caducada
                return
            self.borrar_error = exc.detail or "No se ha podido eliminar la parcela."
            return
        self.borrando = False
        self.borrar_abierto = False
        self.pid = 0
        yield rx.toast.success(f"«{nombre}» se ha eliminado")
        yield rx.redirect("/parcelas")

    @rx.event
    async def marcar_tarea(self, alerta_id: int, hecha: bool, propia_id: int = 0):
        """Tachar (o destachar) una tarea: marca su alerta como leída, como «Hoy toca» de Parcelas.
        Una tarea propia (``propia_id``) se tacha en ``PATCH /api/tasks/{id}``."""
        if not self.puede_marcar or self.marcando:
            return
        if propia_id:
            async for paso in self._marcar_propia(int(propia_id), bool(hecha)):
                yield paso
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

    async def _marcar_propia(self, tid: int, hecha: bool):
        self.marcando = -tid
        yield
        token = (await self.get_state(AuthState)).token
        try:
            await api.send("PATCH", f"/api/tasks/{tid}", token, {"done": hecha})
        except api.ApiError as exc:
            self.marcando = 0
            yield AuthState.sesion_caducada if exc.caducada else rx.toast("No se ha podido marcar la tarea.")
            return
        for t in self._propias:
            if int(t.get("id", 0)) == tid:
                t["done"] = hecha
        self._pintar_atencion()
        self.marcando = 0

    @rx.event
    def alternar_nueva_tarea(self):
        self.anadiendo_tarea = not self.anadiendo_tarea

    @rx.event
    async def nueva_tarea(self, form: dict[str, Any]):
        """«+ Añadir»: apunta una tarea propia para el día elegido (``POST /api/parcels/{id}/tasks``)."""
        titulo = str(form.get("title") or "").strip()
        dia = str(form.get("due_on") or "") or self.hoy_iso
        if not titulo or not self.puede_marcar or self.guardando_tarea:
            return
        self.guardando_tarea = True
        yield
        token = (await self.get_state(AuthState)).token
        try:
            nueva = await api.send("POST", f"/api/parcels/{self.pid}/tasks", token, {"title": titulo, "due_on": dia})
        except api.ApiError as exc:
            self.guardando_tarea = False
            yield AuthState.sesion_caducada if exc.caducada else rx.toast(exc.detail or "No se ha podido guardar la tarea.")
            return
        self._propias.append(nueva)
        self._pintar_atencion()
        self.guardando_tarea = False
        self.anadiendo_tarea = False
        cuando = "hoy" if dia == self.hoy_iso else vista.dia_corto(date.fromisoformat(dia), vista.hoy_finca())
        yield rx.toast(f"Tarea apuntada para {cuando}.")

    @rx.event
    async def borrar_tarea(self, tid: int):
        if not self.puede_marcar:
            return
        token = (await self.get_state(AuthState)).token
        try:
            await api.send("DELETE", f"/api/tasks/{int(tid)}", token)
        except api.ApiError as exc:
            yield AuthState.sesion_caducada if exc.caducada else rx.toast("No se ha podido borrar la tarea.")
            return
        self._propias = [t for t in self._propias if int(t.get("id", 0)) != int(tid)]
        self._pintar_atencion()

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
                if evento and evento.get("type") == "deleted":
                    async with self:
                        if self._vigia != mia:
                            return
                    yield [rx.redirect("/parcelas"), rx.toast.warning("Alguien ha eliminado esta parcela.")]
                    return
                es_lectura = bool(evento) and evento.get("type") == "reading"
                async with self:
                    if self._vigia != mia or pagina(self.router.url.path) != "/dashboard":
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
    def poner_capa(self, capa: str):
        if capa in ("color", "colores", "bn"):
            self.capa = capa
        self.capas_abiertas = False

    @rx.event
    def alternar_capas(self):
        self.capas_abiertas = not self.capas_abiertas

    @rx.event
    def mover_minutos(self, valor: str):
        """La barra de minutos de riego (los litros se recalculan al momento)."""
        try:
            self.riego_minutos = max(5, min(cm.MINUTOS_MAX, int(float(valor))))
        except ValueError:
            return
        self._riego_tocado = True
        self.riego_sim_litros = self.riego_por_arbol = ""
        self.riego_despues = ""

    @rx.event
    async def simular_riego(self):
        """Al soltar la barra: «si riego X min, ¿qué humedad tendré?» (estimación de la API)."""
        if self.pid <= 0 or self.riego_simulando:
            return
        self.riego_simulando = True
        yield
        token = (await self.get_state(AuthState)).token
        cuerpo: dict[str, Any] = {"minutes": self.riego_minutos}
        if self.riego_zona_id:
            cuerpo["zone_id"] = self.riego_zona_id
        try:
            r = await api.send("POST", f"/api/parcels/{self.pid}/irrigation/simulate", token, cuerpo)
        except api.ApiError as exc:
            self.riego_simulando = False
            if exc.caducada:
                yield AuthState.sesion_caducada
                return
            self.riego_sim_aviso = (
                str(exc.args[0]).split(": ", 1)[-1] if exc.status == 422 else "No se ha podido simular el riego."
            )
            return
        self.riego_simulando = False
        self.riego_sim_aviso = "; ".join(r.get("warnings") or [])
        self.riego_sim_litros = vista.num(r.get("liters"))
        self.riego_por_arbol = vista.num(r["liters_per_tree"]) if r.get("liters_per_tree") is not None else ""
        despues = r.get("moisture_after_pct")
        self.riego_despues = "" if despues is None else f"{vista.num(despues)} %"
        if r.get("moisture_before_pct") is not None:
            self.riego_suelo = f"{vista.num(r['moisture_before_pct'])} %"

    @rx.event
    async def programar_riego(self):
        """«Programar riego»: los minutos de la barra, a la hora que aconseja la API (o ya)."""
        if not self.puede_marcar or self.programando or self.pid <= 0:
            return
        self.programando = True
        yield
        token = (await self.get_state(AuthState)).token
        ahora = datetime.now(timezone.utc)
        inicio = vista.local(self.riego_inicio)
        cuando_ = inicio if inicio is not None and inicio > ahora else ahora
        cuerpo: dict[str, Any] = {"start_at": cuando_.astimezone(timezone.utc).isoformat(), "minutes": self.riego_minutos}
        if self.riego_zona_id:
            cuerpo["zone_id"] = self.riego_zona_id
        try:
            await api.send("POST", f"/api/parcels/{self.pid}/irrigations", token, cuerpo)
        except api.ApiError as exc:
            self.programando = False
            if exc.caducada:
                yield AuthState.sesion_caducada
                return
            detalle = exc.args[0].split(": ", 1)[-1] if exc.status in (404, 409, 422) else ""
            yield rx.toast(f"No se ha podido programar el riego. {detalle}".strip())
            return
        self.programando = False
        yield rx.toast(f"Riego programado: {self.riego_minutos} min a las {cuando_.astimezone(vista.ZONA):%H:%M}.")
        extras = await self._pedir_extras(token)
        self._poner_extras(extras)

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
            api.get(f"/api/parcels/{pid}/tasks", token, {"desde": vista.hoy_finca().isoformat()}),
            return_exceptions=True,
        )

    def _poner_extras(self, extras: list[Any]) -> int | None:
        """Guarda y pinta riego, agua y programados. Devuelve las alertas sin leer (o ``None``)."""
        riego, agua, programados, sin_leer, propias = extras
        self._propias = propias if isinstance(propias, list) else []
        self._riego = riego if isinstance(riego, dict) else None
        self._agua = agua if isinstance(agua, dict) else None
        self._programados = programados if isinstance(programados, list) else []
        self._pintar_atencion()
        self._pintar_agua()
        self._pintar_riego()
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
        actual = next((s.last for s in self._dashboard.sensors if s.sensor.id == lectura.sensor_id), None)
        if actual is not None and _instante(lectura.timestamp) <= _instante(actual.timestamp):
            # Llega tarde (la API publica desde varios hilos, y el refresco completo puede ir por delante):
            # pintarla devolvería la tarjeta a un valor viejo.
            return False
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
        hoy = vista.hoy_finca()
        self.hoy_iso = hoy.isoformat()
        de_hoy, self.proximas = vista.tareas_propias(self._propias, hoy)
        alertas = [{**t, "propia_id": 0} for t in pv.tareas(self.nombre, self.pid, self._dash_raw, self._riego)]
        self.tareas = pv.ordenar_tareas(alertas + de_hoy)

    def _poner_gemelo(self, detalle: Any, gemelo: Any) -> None:
        """Contorno y gemelo guardado → qué se ve en el centro: 3D, plano 2D o nada."""
        self._boundary = detalle.get("boundary") if isinstance(detalle, dict) else None
        g = gemelo if isinstance(gemelo, dict) else {}
        self._muros = list(g.get("muros") or [])
        self.gemelo_bancales = len(g.get("bancales") or [])
        if self.gemelo_bancales and self._boundary:
            self.gemelo_modo = "3d"
        elif self._boundary:
            self.gemelo_modo = "2d"
        else:
            self.gemelo_modo = "nada"
        self._pintar_pines()

    def _pintar_pines(self) -> None:
        self.pines = cm.pines(self._dash_raw.get("sensors") or [], self.tarjetas)
        pl = cm.plano(self._boundary, self._muros, self.pines)
        self.plano_contorno, self.plano_muros, self.plano_pines = pl["contorno"], pl["muros"], pl["pines"]
        self.plano_escala_px, self.plano_escala_txt = pl["escala_px"], pl["escala_txt"]

    def _pintar_riego(self) -> None:
        zona = str(self.router.url.query_parameters.get("zona", ""))
        r = cm.riego(self._riego, zona=int(zona) if zona.isdigit() else 0)  # ?zona=: desde «Editar finca»
        self.riego_hay, self.riego_accion, self.riego_kick = r["hay"], r["accion"], r["kick"]
        self.riego_frase, self.riego_caudal = r["frase"], r["caudal"]
        self.riego_zona_id, self.riego_inicio = r["zona_id"], r["inicio"]
        self.riego_suelo, self.riego_lluvia, self.riego_deposito = r["suelo"], r["lluvia"], r["deposito"]
        self.riego_suficiente = r["suficiente"]
        if not self._riego_tocado:
            self.riego_minutos = r["minutos"]

    def _pintar_agua(self) -> None:
        v = vista.vista_agua(self._agua, self._riego, self._dashboard.sensors if self._dashboard else [])
        self.agua_hay, self.agua_total, self.agua_pct = v["hay"], v["total"], v["pct"]
        self.agua_autonomia, self.depositos, self.reparto = v["autonomia"], v["depositos"], v["reparto"]

    def _reiniciar(self, pid: int) -> None:
        self.pid = pid
        self.cargando = True
        self.error = ""
        self.capas_abiertas = False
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
        self._propias = []
        self.tareas = []
        self.proximas = []
        self.anadiendo_tarea = False
        self.avisos = []
        self.atencion_titulo = self.atencion_texto = ""
        self.agua_hay = False
        self.gemelo_modo = ""
        self.gemelo_bancales = 0
        self.pines, self.plano_pines, self.plano_muros = [], [], []
        self.plano_contorno = ""
        self._boundary, self._muros = None, []
        self._riego_tocado = False
        self.riego_hay = False
        self.riego_despues = self.riego_sim_litros = self.riego_sim_aviso = self.riego_por_arbol = ""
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
        self._pintar_pines()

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
