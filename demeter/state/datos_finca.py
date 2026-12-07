"""Estado de «Datos de la finca», el bloque del panel bajo el gemelo (``/dashboard?parcela=ID``, #122).

Antes era la página ``/insights`` (E7, issue #6 e idea #58). Al abrir el panel pide a la API, a la
vez, todo lo «inteligente» de la parcela:

- ``GET /api/parcels/{id}/irrigation``: el consejo de riego (E5).
- ``GET /api/sensors/{id}/prediction`` de cada sensor activo: la gráfica de 24 h (E4).
- ``GET /api/parcels/{id}/sensor-placement``: cuánto vigilan los sensores de suelo (idea #57).
- ``GET /api/parcels/{id}/transactions``: ingresos y gastos (idea #58).

Cada petición puede fallar por su lado (un sensor sin datos da 404): el bloque pinta lo que haya.
Los textos los prepara ``datos_finca_vista.py``. ``seccion`` es la que enseña el riel lateral. Además deja descargar todas las lecturas de la
parcela (``GET /api/parcels/{id}/export.csv``, E6 issue #8) y apuntar ingresos y gastos (solo
admin y técnico, igual que exige la API).
"""

from __future__ import annotations

from datetime import date
from typing import Any

import reflex as rx

from demeter.state import api
from demeter.state import datos_finca_vista as vista
from demeter.state.auth import AuthState
from demeter.state.clima_panel import elegir_finca

EDITORES = ("admin", "tecnico")
SECCIONES = ("hoy", "sensores", "prediccion", "riego", "economia")  # las del riel, en su orden


class DatosFincaState(rx.State):
    """Estado del bloque «Datos de la finca» del panel."""

    cargando: bool = True
    error: str = ""
    aviso: str = ""
    pid: int = 0
    seccion: str = "hoy"

    riego: dict[str, Any] = {}
    graficas: list[dict[str, Any]] = []
    resumen: list[dict[str, str]] = []  # #177: mín/media/máx de 24 h por tipo de sensor
    cobertura: dict[str, Any] = {}
    agua_estimada: dict[str, Any] = {}
    consejos: list[dict[str, str]] = []

    periodo: str = "todo"
    economia: dict[str, Any] = {}
    puede_apuntar: bool = False
    apuntando: bool = False  # formulario «Apuntar movimiento» abierto
    ocupado: bool = False

    _movimientos: list[dict[str, Any]] = []
    _riego_api: dict[str, Any] | None = None
    _plan_api: dict[str, Any] | None = None

    @rx.var
    def indice(self) -> int:
        """Posición de la sección activa en el riel (mueve la pastilla con ``--i``)."""
        return SECCIONES.index(self.seccion) if self.seccion in SECCIONES else 0

    # ------------------------------------------------------------------ cargar

    @rx.event
    async def cargar(self):
        """``on_load`` de ``/dashboard``: la misma parcela que ``ParcelaState`` y todo lo suyo."""
        auth = await self.get_state(AuthState)
        if not auth.token:
            return  # require_login ya manda al login
        self.cargando, self.error, self.aviso = True, "", ""
        yield
        try:
            parcelas = await api.get("/api/parcels", auth.token)
        except api.ApiError as exc:
            yield self._fallo(exc)
            return
        finca = elegir_finca(parcelas, self.router.url.query_parameters.get("parcela", ""))
        if finca is None:
            self.cargando = False
            self.error = "Todavía no tienes ninguna parcela."
            return
        self.pid = int(finca["id"])
        if self.router.url.query_parameters.get("sensor"):
            self.seccion = "sensores"  # «&sensor=h001» abre ese sensor en la gráfica: que se vea
        self.puede_apuntar = auth.role in EDITORES
        sesion = await self._pedir_todo(auth.token)
        self.cargando = False
        if sesion is not None:
            yield sesion

    async def _pedir_todo(self, token: str):
        pid = self.pid
        try:
            sensores = await api.get(f"/api/parcels/{pid}/sensors", token)
        except api.ApiError as exc:
            return self._fallo(exc)
        activos = [x for x in sensores if x.get("is_active", True) and x.get("type") != "nivel_deposito"]
        resultados = await api.get_many(
            token,
            (f"/api/parcels/{pid}/irrigation", None),
            (f"/api/parcels/{pid}/sensor-placement", None),
            (f"/api/parcels/{pid}/transactions", None),
            *[(f"/api/sensors/{x['id']}/prediction", None) for x in activos],
            *[(f"/api/sensors/{x['id']}/history", {"range": "24h"}) for x in activos],
        )
        if any(isinstance(r, api.ApiError) and r.caducada for r in resultados):
            return AuthState.sesion_caducada
        riego, cobertura, movimientos, *resto = (None if isinstance(r, Exception) else r for r in resultados)
        preds, historias = resto[:len(activos)], resto[len(activos):]
        self.resumen = vista.resumen_24h(activos, historias)
        self.riego = vista.vista_riego(riego)
        self.cobertura = vista.vista_cobertura(cobertura)
        self.graficas = [vista.grafica_prediccion(p or {}, x) for x, p in zip(activos, preds)]
        self._movimientos = movimientos or []
        self._riego_api, self._plan_api = riego, cobertura
        self.agua_estimada = vista.vista_agua_estimada(riego)
        self._pintar_economia()
        return None

    def _pintar_economia(self):
        self.economia = vista.vista_economia(self._movimientos, self.periodo)
        self.consejos = vista.recomendaciones(self._riego_api, self._plan_api, self._movimientos)

    def _fallo(self, exc: api.ApiError):
        self.cargando = False
        if exc.caducada:
            return AuthState.sesion_caducada
        self.error = "No se pudo conectar con el servidor." if exc.status == 0 else (exc.detail or "Algo ha fallado.")
        return None

    # ------------------------------------------------------------------ interacción

    @rx.event
    def elegir_seccion(self, seccion: str):
        if seccion in SECCIONES:
            self.seccion = seccion

    @rx.event
    def set_periodo(self, periodo: str):
        if periodo in vista.PERIODOS:
            self.periodo = periodo
            self._pintar_economia()

    @rx.event
    def alternar_apuntar(self):
        self.apuntando = not self.apuntando
        self.aviso = self.error = ""

    @rx.event
    async def descargar(self, formato: str):
        """Descarga todas las lecturas de la última semana de la parcela (``csv`` o ``excel``)."""
        token = (await self.get_state(AuthState)).token
        try:
            texto = await api.get_text(f"/api/parcels/{self.pid}/export.csv", token, {"format": formato})
        except api.ApiError as exc:
            if exc.caducada:
                return AuthState.sesion_caducada
            return rx.toast("No se pudieron descargar las lecturas")
        sufijo = "_excel" if formato == "excel" else ""
        return rx.download(data=texto, filename=f"lecturas_parcela{self.pid}{sufijo}.csv")

    @rx.event
    async def apuntar(self, form: dict[str, Any]):
        """Guarda un ingreso o un gasto (``POST /api/parcels/{id}/transactions``)."""
        self.error = self.aviso = ""
        try:
            importe = float(str(form.get("amount", "")).replace(",", "."))
        except ValueError:
            importe = 0
        if importe <= 0:
            self.error = "Escribe un importe mayor que 0."
            return
        cuerpo = {
            "kind": "income" if form.get("kind") == "income" else "expense",
            "category": form.get("category") or "otros",
            "amount": round(importe, 2),
            "occurred_on": form.get("occurred_on") or date.today().isoformat(),
            "description": (form.get("description") or "").strip() or None,
        }
        token = (await self.get_state(AuthState)).token
        self.ocupado = True
        yield
        try:
            nuevo = await api.send("POST", f"/api/parcels/{self.pid}/transactions", token, cuerpo)
        except api.ApiError as exc:
            self.ocupado = False
            if exc.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = "Solo un técnico o un administrador puede apuntar movimientos." if exc.status == 403 \
                else (exc.detail or "No se pudo guardar.")
            return
        self.ocupado = False
        self._movimientos = [*self._movimientos, nuevo]
        self._pintar_economia()
        self.apuntando = False
        self.aviso = "Movimiento apuntado."
