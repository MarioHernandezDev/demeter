"""Estado de la página de Insights (``/insights?parcela=ID``, E7 issue #6 e idea #58).

Al abrirse pide a la API, a la vez, todo lo «inteligente» de una parcela:

- ``GET /api/parcels/{id}/irrigation``: el consejo de riego (E5).
- ``GET /api/sensors/{id}/prediction`` de cada sensor activo: la gráfica de 24 h (E4).
- ``GET /api/parcels/{id}/sensor-placement``: cuánto vigilan los sensores de suelo (idea #57).
- ``GET /api/parcels/{id}/transactions``: ingresos y gastos (idea #58).

Cada petición puede fallar por su lado (un sensor sin datos da 404): la página pinta lo que haya.
Los textos los prepara ``insights_vista.py``. Además deja descargar todas las lecturas de la
parcela (``GET /api/parcels/{id}/export.csv``, E6 issue #8) y apuntar ingresos y gastos (solo
admin y técnico, igual que exige la API).
"""

from __future__ import annotations

from datetime import date
from typing import Any

import reflex as rx

from demeter.state import api
from demeter.state import insights_vista as vista
from demeter.state.auth import AuthState
from demeter.state.clima_panel import elegir_finca

EDITORES = ("admin", "tecnico")


class InsightsState(rx.State):
    """Estado de ``/insights``."""

    cargando: bool = True
    error: str = ""
    aviso: str = ""
    pid: int = 0
    finca: str = ""
    lugar: str = ""
    parcelas: list[dict[str, str]] = []  # para el selector: {"id", "nombre"}

    riego: dict[str, Any] = {}
    graficas: list[dict[str, Any]] = []
    cobertura: dict[str, Any] = {}

    periodo: str = "todo"
    economia: dict[str, Any] = {}
    puede_apuntar: bool = False
    apuntando: bool = False  # formulario «Apuntar movimiento» abierto
    ocupado: bool = False

    _movimientos: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ cargar

    @rx.event
    async def cargar(self):
        """``on_load``: la parcela de ``?parcela=`` (o la de siempre) y todo lo suyo."""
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
        self.parcelas = [{"id": str(p["id"]), "nombre": p.get("name", "")} for p in parcelas]
        self.pid = int(finca["id"])
        self.finca, self.lugar = finca.get("name", ""), finca.get("location", "")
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
        )
        if any(isinstance(r, api.ApiError) and r.caducada for r in resultados):
            return AuthState.sesion_caducada
        riego, cobertura, movimientos, *preds = (None if isinstance(r, Exception) else r for r in resultados)
        self.riego = vista.vista_riego(riego)
        self.cobertura = vista.vista_cobertura(cobertura)
        self.graficas = [vista.grafica_prediccion(p or {}, x) for x, p in zip(activos, preds)]
        self._movimientos = movimientos or []
        self._pintar_economia()
        return None

    def _pintar_economia(self):
        self.economia = vista.vista_economia(self._movimientos, self.periodo)

    def _fallo(self, exc: api.ApiError):
        self.cargando = False
        if exc.caducada:
            return AuthState.sesion_caducada
        self.error = "No se pudo conectar con el servidor." if exc.status == 0 else (exc.detail or "Algo ha fallado.")
        return None

    # ------------------------------------------------------------------ interacción

    @rx.event
    def cambiar_parcela(self, pid: str):
        return rx.redirect(f"/insights?parcela={pid}")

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
