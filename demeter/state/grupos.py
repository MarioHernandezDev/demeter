"""Estado de ``/grupos``: mis grupos y crear uno (la API decide quién puede qué; aquí solo se conecta con la pantalla)."""

from __future__ import annotations

import reflex as rx

from demeter.state import api
from demeter.state.auth import AuthState
from demeter.state.cuenta import mensaje_error

ROL_ETIQUETA = {"admin": "Admin", "tecnico": "Técnico", "lector": "Lector"}
MSG_NOMBRE = "Pon un nombre de 1 a 100 caracteres"
MSG_GRUPO_404 = "Ese grupo no existe o ya no estás en él."


class GruposState(rx.State):
    """Estado de la pantalla de grupos."""

    grupos: list[dict[str, str]] = []  # id, nombre y rol (ya con su etiqueta)
    cargando: bool = True
    ocupado: bool = False
    error: str = ""

    # El grupo abierto (``/grupos?grupo=ID``): 0 = ninguno.
    grupo_id: int = 0
    grupo: dict[str, str] = {}  # nombre y rol (con su etiqueta)
    miembros: list[dict[str, str]] = []  # username, rol y email (vacío si la API no lo da: solo lo ve un admin)
    error_grupo: str = ""

    @rx.event
    async def cargar(self):
        """``on_load``: mis grupos y, si la dirección trae ``?grupo=ID``, el detalle de ese."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:  # require_login ya redirige; aquí solo no se pide nada
            return
        self.error = ""
        self.cargando = not self.grupos
        yield
        pedido = self.router.url.query_parameters.get("grupo", "")
        self.grupo_id = int(pedido) if pedido.isdigit() else 0
        sesion = await self._recargar(auth)
        if sesion is None and self.grupo_id:
            sesion = await self._cargar_grupo(auth)
        self.cargando = False
        if sesion is not None:
            yield sesion

    async def _cargar_grupo(self, auth: AuthState):
        """El detalle del grupo abierto. Devuelve el evento de «sesión caducada» si hace falta."""
        try:
            g = await api.get(f"/api/groups/{self.grupo_id}", auth.token)
        except api.ApiError as e:
            if e.caducada:
                return AuthState.sesion_caducada
            self.grupo, self.miembros = {}, []
            self.error_grupo = mensaje_error(e, {404: MSG_GRUPO_404})
            return None
        self.error_grupo = ""
        self.grupo = {"nombre": g.get("name", ""), "rol": ROL_ETIQUETA.get(g.get("mi_rol", ""), "")}
        self.miembros = [
            {"username": m.get("username", ""), "rol": ROL_ETIQUETA.get(m.get("role", ""), ""), "email": m.get("email") or ""}
            for m in g.get("members") or []
        ]
        return None

    @rx.event
    async def abrir(self, grupo_id: str):
        """«Abrir» de una fila: enseña el detalle y deja ``?grupo=ID`` en la dirección."""
        if not grupo_id.isdigit():
            return
        auth = await self.get_state(AuthState)
        self.grupo_id = int(grupo_id)
        sesion = await self._cargar_grupo(auth)
        yield sesion if sesion is not None else rx.redirect(f"/grupos?grupo={grupo_id}")

    @rx.event
    def cerrar(self):
        """«Cerrar» del detalle."""
        self.grupo_id = 0
        return rx.redirect("/grupos")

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
