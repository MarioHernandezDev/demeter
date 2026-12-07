"""Estado de ``/ajustes`` («Márgenes de los sensores»): ver y cambiar el margen de cada sensor (C5, issue #32).

Todo se hace con la API, que es quien decide (``PATCH /api/sensors/{id}``): aquí solo se la conecta con la
pantalla. Que el lector no vea los botones es comodidad; si lo intentara por otro camino, la API le respondería 403.

Cómo se reparte el trabajo:

- Lo que **no cambia al editar** (sensores, su última lectura, la semana) se guarda en ``sensores`` y ``semana``.
- Lo que **se está escribiendo** vive en ``borradores`` (los textos de los campos de cada sensor). La variable
  calculada ``filas`` junta las tres cosas con :func:`demeter.state.ajustes_vista.fila`: así la barra del margen y la
  frase de «cuántas lecturas habrían quedado fuera» se mueven mientras se escribe, sin pedir nada al servidor.
- Guardar manda **solo el lado que ha cambiado** (``cambios``); un campo vacío manda ``null`` (quita el límite).
- Mientras la página está abierta, una tarea en segundo plano refresca el estado y la última lectura de la finca
  (el margen guardado y los borradores no se tocan).
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import reflex as rx

from demeter.despliegue import pagina

from demeter.state import ajustes_vista as vista
from demeter.state import api
from demeter.state.auth import AuthState

REFRESCO_S = 20  # cada cuánto se vuelve a pedir el estado de los sensores con la página abierta
AVISO_GUARDADO_S = 2.5  # cuánto se ve «Guardado» antes de recogerse
RUTA = "/ajustes"


class AjustesState(rx.State):
    """Estado de la pantalla de márgenes."""

    puede_editar: bool = False  # permiso en la finca elegida (``puede_editar`` de /api/parcels); si no, solo mira
    _editables: list[str] = []  # ids de las fincas donde el usuario puede cambiar márgenes
    cargando: bool = True  # primera carga: esqueletos
    cargando_finca: bool = False  # al cambiar de finca
    error: str = ""

    parcelas: list[dict[str, str]] = []  # solo las fincas activas
    parcela_id: int = 0

    sensores: list[dict[str, Any]] = []  # lo guardado, de la finca elegida (``sensor_base``)
    semana: dict[str, dict[str, Any]] = {}  # sensor → histórico de 7 días reducido (``semana_de``)
    borradores: dict[str, dict[str, str]] = {}  # sensor → textos de los campos que se han tocado
    estados: dict[str, dict[str, str]] = {}  # sensor → {"fase": guardando|guardado|error, "texto": …}

    filtro: str = "todos"  # todos | atencion | ok (#172)
    q: str = ""  # búsqueda por nombre, código o tipo
    _vigilando: bool = False

    # ------------------------------------------------------------------ lo que ve la pantalla
    @rx.var
    def filas(self) -> list[dict[str, Any]]:
        """Una tarjeta por sensor, ya con la barra y los textos calculados."""
        return [
            vista.fila(b, self.semana.get(b["id"]), self.borradores.get(b["id"]), self.estados.get(b["id"]))
            for b in self.sensores
        ]

    @rx.var
    def visibles(self) -> list[dict[str, Any]]:
        """Las tarjetas que dejan pasar el filtro y la búsqueda, con lo que necesita atención arriba."""
        return vista.filtrar(self.filas, self.filtro, self.q)

    @rx.var
    def n_atencion(self) -> int:
        return sum(1 for f in self.filas if vista.necesita_atencion(f))

    @rx.var
    def n_ok(self) -> int:
        return sum(1 for f in self.filas if f["estado"] == "ok")

    @rx.var
    def pendientes(self) -> int:
        """Sensores con cambios sin guardar (para la barra de abajo y el aviso al salir)."""
        return sum(1 for f in self.filas if f["cambiado"])

    @rx.var
    def frase_pendientes(self) -> str:
        return vista.frase_pendientes(self.pendientes)

    @rx.var
    def hay_busqueda(self) -> bool:
        return bool(self.q.strip()) or self.filtro != "todos"

    @rx.var
    def hay_sensores(self) -> bool:
        return bool(self.sensores)

    @rx.var
    def hay_parcelas(self) -> bool:
        return bool(self.parcelas)

    @rx.var
    def nombre_parcela(self) -> str:
        return next((p["nombre"] for p in self.parcelas if p["id"] == str(self.parcela_id)), "")

    @rx.var
    def resumen(self) -> str:
        """«5 sensores · 1 fuera de margen» bajo el selector de finca."""
        n = len(self.sensores)
        if not n:
            return ""
        fuera = sum(1 for s in self.sensores if s["estado"] == "fuera")
        texto = f"{n} sensor" + ("" if n == 1 else "es")
        return texto + (f" · {fuera} fuera de margen" if fuera else "")

    # ------------------------------------------------------------------ carga
    @rx.event
    async def cargar(self):
        """``on_load``: las fincas activas y los sensores de la primera (o la de ``?parcela=``)."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:  # require_login ya redirige; aquí solo no se pide nada
            return
        self.error = ""
        self.cargando = not self.parcelas
        yield
        try:
            lista = await api.get("/api/parcels", auth.token)
        except api.ApiError as e:
            self.cargando = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = _error_de_carga(e)
            return
        self.parcelas = [
            {"id": str(p["id"]), "nombre": p.get("name", ""), "lugar": p.get("location", "")}
            for p in lista
            if p.get("is_active", True)
        ]
        self._editables = [str(p["id"]) for p in lista if p.get("puede_editar")]
        pedida = self.router.url.query_parameters.get("parcela", "")
        ids = [p["id"] for p in self.parcelas]
        actual = str(self.parcela_id)
        elegida = pedida if pedida in ids else actual if actual in ids else (ids[0] if ids else "")
        self.parcela_id = int(elegida) if elegida else 0
        self._poner_permiso()
        if not elegida:
            self.sensores, self.semana = [], {}
            self.cargando = False
            return
        sesion = await self._cargar_finca(auth, int(elegida))
        self.cargando = False
        if sesion is not None:
            yield sesion
            return
        yield AjustesState.vigilar

    @rx.event
    async def reintentar(self):
        """«Reintentar» del aviso de error."""
        self.cargando = True
        yield AjustesState.cargar

    @rx.event
    async def elegir_parcela(self, valor: str):
        """Otro botón del selector de finca."""
        if not valor.isdigit() or int(valor) == self.parcela_id:
            return
        auth = await self.get_state(AuthState)
        self.parcela_id = int(valor)
        self._poner_permiso()
        self.cargando_finca = True
        yield
        sesion = await self._cargar_finca(auth, int(valor))
        self.cargando_finca = False
        if sesion is not None:
            yield sesion

    def _poner_permiso(self) -> None:
        self.puede_editar = str(self.parcela_id) in self._editables

    async def _cargar_finca(self, auth: AuthState, pid: int):
        """Sensores, última lectura y semana de una finca. Devuelve el evento de «sesión caducada» si hace falta."""
        try:
            panel = await api.get("/api/dashboard", auth.token, {"parcel_id": pid})
        except api.ApiError as e:
            if e.caducada:
                return AuthState.sesion_caducada
            self.error = _error_de_carga(e)
            return None
        ahora = datetime.now(timezone.utc)
        base = vista.ordenar([vista.sensor_base(s, ahora) for s in panel.get("sensors") or []])
        # El histórico de cada sensor, todo a la vez; si uno falla, ese sensor sale sin barra de semana.
        historias = await api.get_many(
            auth.token, *[(f"/api/sensors/{b['id']}/history", {"range": "7d"}) for b in base]
        )
        if pid != self.parcela_id:  # mientras tanto se eligió otra finca: esta respuesta ya no vale
            return None
        self.semana = {
            b["id"]: vista.semana_de(h if isinstance(h, dict) else None) for b, h in zip(base, historias)
        }
        self.sensores = base
        self.error = ""
        return None

    # ------------------------------------------------------------------ vigilancia
    @rx.event(background=True)
    async def vigilar(self):
        """Refresca el estado y la última lectura de la finca mientras la pestaña tenga esta página."""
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
                    auth = await self.get_state(AuthState)
                    token, pid = auth.token, self.parcela_id
                if not token or not pid:
                    continue
                try:
                    panel = await api.get("/api/dashboard", token, {"parcel_id": pid})
                except api.ApiError:
                    continue  # un fallo puntual no borra lo que ya se veía
                async with self:
                    if pid == self.parcela_id:
                        self._poner_estado(panel)
        finally:
            async with self:
                self._vigilando = False

    def _poner_estado(self, panel: dict) -> None:
        """Pone el estado y la última lectura nuevos sin tocar los borradores ni la semana."""
        ahora = datetime.now(timezone.utc)
        nuevos = {s["sensor"]["id"]: vista.sensor_base(s, ahora) for s in panel.get("sensors") or []}
        self.sensores = [nuevos.get(s["id"], s) for s in self.sensores]

    # ------------------------------------------------------------------ editar
    @rx.event
    def poner_campo(self, sensor_id: str, lado: str, valor: str):
        """Cada pulsación en «Nombre», «Mínimo» o «Máximo» (``lado`` es ``nombre``, ``min`` o ``max``)."""
        if not self.puede_editar or lado not in ("nombre", "min", "max"):
            return
        base = next((s for s in self.sensores if s["id"] == sensor_id), None)
        if base is None:
            return
        actual = self.borradores.get(sensor_id) or {
            "min": vista.numero_txt(base["bajo"]), "max": vista.numero_txt(base["alto"])
        }
        if lado == "nombre":
            valor = valor[:vista.NOMBRE_MAX]
        self.borradores = {**self.borradores, sensor_id: {**actual, lado: valor}}
        self._limpiar_estado(sensor_id)

    @rx.event
    def poner_filtro(self, valor: str):
        if valor in vista.FILTROS:
            self.filtro = valor

    @rx.event
    def poner_q(self, valor: str):
        self.q = valor[:60]

    @rx.event
    def limpiar_busqueda(self):
        self.filtro, self.q = "todos", ""

    @rx.event
    def usar_recomendado(self, sensor_id: str):
        """«Usar recomendado»: rellena los dos campos con el margen recomendado del tipo (falta pulsar Guardar)."""
        if not self.puede_editar:
            return
        base = next((s for s in self.sensores if s["id"] == sensor_id), None)
        rec = vista.RECOMENDADO.get(base["tipo_id"]) if base else None
        if rec is None:
            return
        self.borradores = {**self.borradores, sensor_id: {"min": vista.numero_txt(rec[0]), "max": vista.numero_txt(rec[1])}}
        self._limpiar_estado(sensor_id)

    @rx.event
    def descartar_todo(self):
        """«Descartar»: todos los campos vuelven a lo guardado."""
        self.borradores = {}
        self.estados = {k: v for k, v in self.estados.items() if v.get("fase") == "guardado"}

    @rx.event
    def guardar_todo(self):
        """«Guardar todo»: guarda, uno a uno, los sensores con cambios válidos."""
        return [AjustesState.guardar(f["id"]) for f in self.filas if f["puede_guardar"]]

    @rx.event
    def restablecer(self, sensor_id: str):
        """«Restablecer»: los campos vuelven a lo guardado."""
        self.borradores = {k: v for k, v in self.borradores.items() if k != sensor_id}
        self._limpiar_estado(sensor_id)

    def _limpiar_estado(self, sensor_id: str) -> None:
        if sensor_id in self.estados:
            self.estados = {k: v for k, v in self.estados.items() if k != sensor_id}

    @rx.event
    async def guardar(self, sensor_id: str):
        """«Guardar»: ``PATCH /api/sensors/{id}`` con solo lo que ha cambiado (un lado del margen, el nombre)."""
        auth = await self.get_state(AuthState)
        base = next((s for s in self.sensores if s["id"] == sensor_id), None)
        if base is None or self.estados.get(sensor_id, {}).get("fase") == "guardando":
            return
        if not self.puede_editar:
            self._poner_fase(sensor_id, "error", vista.mensaje_error(403))
            return
        borrador = self.borradores.get(sensor_id, {})
        margen = vista.validar(
            borrador.get("min", vista.numero_txt(base["bajo"])), borrador.get("max", vista.numero_txt(base["alto"]))
        )
        cuerpo = vista.cambios(margen, base["bajo"], base["alto"]) if margen.valido else {}
        nombre = borrador.get("nombre", base.get("desc", "")).strip()
        if margen.valido and nombre != base.get("desc", ""):
            cuerpo["description"] = nombre  # vacío = quitar el nombre (vuelve a verse el del tipo)
        if not cuerpo:
            return
        self._poner_fase(sensor_id, "guardando", "")
        yield
        try:
            nuevo = await api.send("PATCH", f"/api/sensors/{sensor_id}", auth.token, json=cuerpo)
        except api.ApiError as e:
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self._poner_fase(sensor_id, "error", vista.mensaje_error(e.status, e.detail))
            return
        # La API devuelve el sensor ya cambiado: eso es lo guardado ahora.
        self.sensores = [
            {**s, "bajo": nuevo.get("threshold_low"), "alto": nuevo.get("threshold_high"),
             **vista.nombre_y_tipo((nuevo.get("description") or "").strip(), s["tipo_id"])}
            if s["id"] == sensor_id else s
            for s in self.sensores
        ]
        self.borradores = {k: v for k, v in self.borradores.items() if k != sensor_id}
        self._poner_fase(sensor_id, "guardado", "Guardado")
        yield AjustesState.recoger_guardado(sensor_id)

    def _poner_fase(self, sensor_id: str, fase: str, texto: str) -> None:
        self.estados = {**self.estados, sensor_id: {"fase": fase, "texto": texto}}

    @rx.event(background=True)
    async def recoger_guardado(self, sensor_id: str):
        """Quita el «Guardado» a los pocos segundos (si no se ha vuelto a tocar el sensor)."""
        await asyncio.sleep(AVISO_GUARDADO_S)
        async with self:
            if self.estados.get(sensor_id, {}).get("fase") == "guardado":
                self._limpiar_estado(sensor_id)


def _error_de_carga(e: api.ApiError) -> str:
    if e.status == 0:
        return "No se puede conectar con el servidor."
    if e.status == 503:
        return "La base de datos no está preparada: ejecuta «reflex db migrate» y el seed."
    return "El servidor no ha podido dar los sensores."
