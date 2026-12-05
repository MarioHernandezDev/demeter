"""Estado de ``/grupos``: mis grupos y crear uno (la API decide quién puede qué; aquí solo se conecta con la pantalla)."""

from __future__ import annotations

import reflex as rx

from demeter.state import api
from demeter.state.auth import AuthState
from demeter.state.cuenta import mensaje_error

ROL_ETIQUETA = {"admin": "Admin", "tecnico": "Técnico", "lector": "Lector"}
MSG_NOMBRE = "Pon un nombre de 1 a 100 caracteres"


class GruposState(rx.State):
    """Estado de la pantalla de grupos."""

    grupos: list[dict[str, str]] = []  # id, nombre y rol (ya con su etiqueta)
    cargando: bool = True
    ocupado: bool = False
    error: str = ""

    @rx.event
    async def cargar(self):
        """``on_load``: mis grupos."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:  # require_login ya redirige; aquí solo no se pide nada
            return
        self.error = ""
        self.cargando = not self.grupos
        yield
        sesion = await self._recargar(auth)
        self.cargando = False
        if sesion is not None:
            yield sesion

    async def _recargar(self, auth: AuthState):
        """Vuelve a pedir la lista. Devuelve el evento de «sesión caducada» si hace falta."""
        try:
            lista = await api.get("/api/groups", auth.token)
        except api.ApiError as e:
            if e.caducada:
                return AuthState.sesion_caducada
            self.error = mensaje_error(e)
            return None
        self.grupos = [
            {"id": str(g["id"]), "nombre": g.get("name", ""), "rol": ROL_ETIQUETA.get(g.get("mi_rol", ""), "")}
            for g in lista
        ]
        return None

    @rx.event
    async def crear(self, form: dict):
        """Formulario «Crear grupo» (campo ``nombre``). Al crearlo se recarga la lista y se abre el nuevo."""
        nombre = (form.get("nombre") or "").strip()
        self.error = ""
        if not 1 <= len(nombre) <= 100:
            self.error = MSG_NOMBRE
            return
        auth = await self.get_state(AuthState)
        self.ocupado = True
        yield
        try:
            nuevo = await api.send("POST", "/api/groups", auth.token, json={"name": nombre})
        except api.ApiError as e:
            self.ocupado = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = mensaje_error(e, {422: MSG_NOMBRE})
            return
        sesion = await self._recargar(auth)
        self.ocupado = False
        if sesion is not None:
            yield sesion
            return
        yield rx.redirect(f"/grupos?grupo={nuevo['id']}")
