"""Estado de ``/grupos``: mis grupos y crear uno (la API decide quién puede qué; aquí solo se conecta con la pantalla)."""

from __future__ import annotations

from datetime import datetime

import reflex as rx

from demeter.state import api
from demeter.state.auth import AuthState
from demeter.state.cuenta import mensaje_error

ROL_ETIQUETA = {"admin": "Admin", "tecnico": "Técnico", "lector": "Lector"}
MSG_NOMBRE = "Pon un nombre de 1 a 100 caracteres"
MSG_GRUPO_404 = "Ese grupo no existe o ya no estás en él."
MSG_FINCA_409 = "Esa finca ya no se puede pasar a este grupo."


class GruposState(rx.State):
    """Estado de la pantalla de grupos."""

    grupos: list[dict[str, str]] = []  # id, nombre y rol (ya con su etiqueta)
    cargando: bool = True
    ocupado: bool = False
    error: str = ""

    # Invitaciones que me han hecho (llegan a la app, sin correo): id, código, grupo, rol, quién y caducidad dd/mm.
    recibidas: list[dict[str, str]] = []

    # El grupo abierto (``/grupos?grupo=ID``): 0 = ninguno.
    grupo_id: int = 0
    grupo: dict[str, str] = {}  # nombre y rol (con su etiqueta)
    miembros: list[dict[str, str]] = []  # user_id, username, rol (etiqueta y crudo) y email (vacío si no lo da la API)
    error_grupo: str = ""
    error_miembros: str = ""  # fallo al cambiar un rol, sacar a alguien…: el detalle sigue a la vista
    confirmar: str = ""  # «sacar:ID» del miembro que espera confirmación (vacío = ninguno)

    # Invitar (solo un admin del grupo): la invitación recién creada (url y código; vacío = ninguna).
    invitacion: dict[str, str] = {}
    error_invitacion: str = ""
    copiado: bool = False
    invitaciones: list[dict[str, str]] = []  # las vigentes (solo las ve un admin): id, rol, email y caducidad dd/mm

    # «Añadir una de mis fincas» (admin y técnico del grupo): mis fincas personales que se pueden pasar a él.
    fincas_grupo: list[dict[str, str]] = []  # las fincas que ya son del grupo abierto: id, nombre y cultivo
    candidatas: list[dict[str, str]] = []  # id y nombre
    finca_elegida: str = ""  # id de la candidata marcada en el select
    aviso_finca: str = ""  # ««X» ya es del grupo.» (aria-live)
    error_finca: str = ""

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
            self.grupo, self.miembros, self.fincas_grupo = {}, [], []
            self.error_grupo = mensaje_error(e, {404: MSG_GRUPO_404})
            return None
        self.error_grupo = self.error_invitacion = self.error_finca = self.aviso_finca = ""
        self.invitacion, self.copiado = {}, False
        self._poner_detalle(g)
        sesion = await self._recargar_invitaciones(auth) if g.get("mi_rol") == "admin" else None
        if self.grupo["puede_fincas"] != "1":
            self.candidatas = []  # las de otro grupo abierto antes
        if sesion is None:
            sesion = await self._recargar_fincas(auth)
        return sesion

    async def _recargar_fincas(self, auth: AuthState):
        """Las fincas del grupo abierto (las ve todo miembro) y, si puedo añadir, mis personales que puedo pasarle.

        Devuelve el evento de «sesión caducada» si hace falta."""
        try:
            lista = await api.get("/api/parcels", auth.token)
        except api.ApiError as e:
            if e.caducada:
                return AuthState.sesion_caducada
            self.fincas_grupo, self.candidatas, self.error_finca = [], [], mensaje_error(e)
            return None
        self.fincas_grupo = [
            {"id": str(p["id"]), "nombre": p.get("name", ""), "cultivo": p.get("crop") or ""}
            for p in lista if p.get("grupo_id") == self.grupo_id and p.get("is_active", True)
        ]
        if self.grupo["puede_fincas"] != "1":
            return None
        self.candidatas = [
            {"id": str(p["id"]), "nombre": p.get("name", "")}
            for p in lista
            # solo el dueño puede pasarla (el admin de plataforma también ve, y edita, fincas personales ajenas)
            if p.get("grupo_id") is None and p.get("is_active") and p.get("puede_editar") and p.get("es_propietario")
        ]
        if self.finca_elegida not in [c["id"] for c in self.candidatas]:
            self.finca_elegida = self.candidatas[0]["id"] if self.candidatas else ""
        return None

    async def _recargar_invitaciones(self, auth: AuthState):
        """Las invitaciones vigentes del grupo abierto. Devuelve el evento de «sesión caducada» si hace falta."""
        try:
            lista = await api.get(f"/api/groups/{self.grupo_id}/invitations", auth.token)
        except api.ApiError as e:
            if e.caducada:
                return AuthState.sesion_caducada
            self.invitaciones = []
            self.error_invitacion = mensaje_error(e)
            return None
        self.invitaciones = [
            {"id": str(i["id"]), "rol": ROL_ETIQUETA.get(i.get("role", ""), ""), "email": i.get("email") or "",
             "caduca": datetime.fromisoformat(i["expires_at"]).strftime("%d/%m")}
            for i in lista
        ]
        return None

    def _poner_detalle(self, g: dict) -> None:
        """El ``GroupDetail`` de la API en el estado."""
        self.error_miembros = ""
        self.grupo = {
            "nombre": g.get("name", ""), "rol": ROL_ETIQUETA.get(g.get("mi_rol", ""), ""),
            "es_admin": "1" if g.get("mi_rol") == "admin" else "0",
            "puede_fincas": "1" if g.get("puede_crear_fincas") else "0",
        }
        self.miembros = [
            {"user_id": str(m.get("user_id", "")), "username": m.get("username", ""), "role": m.get("role", ""),
             "rol": ROL_ETIQUETA.get(m.get("role", ""), ""), "email": m.get("email") or ""}
            for m in g.get("members") or []
        ]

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
        try:  # la bandeja de invitaciones: si falla no se rompe la pantalla, solo no hay bandeja
            pendientes = await api.get("/api/invitations", auth.token)
        except api.ApiError:
            pendientes = []
        self.recibidas = [
            {"id": str(i["id"]), "code": i.get("code", ""), "grupo": i.get("group_name", ""),
             "rol": ROL_ETIQUETA.get(i.get("role", ""), ""), "de": i.get("invited_by", ""),
             "caduca": datetime.fromisoformat(i["expires_at"]).strftime("%d/%m")}
            for i in pendientes
        ]
        return None

    @rx.event
    async def aceptar_recibida(self, codigo: str):
        """«Aceptar» de una invitación recibida: entro en el grupo y se abre."""
        auth = await self.get_state(AuthState)
        self.error = ""
        self.ocupado = True
        yield
        try:
            detalle = await api.send("POST", "/api/invitations/accept", auth.token, json={"code": codigo})
        except api.ApiError as e:
            self.ocupado = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = mensaje_error(e, {404: "Esa invitación ya no vale.", 409: "Ya estás en ese grupo."})
            sesion = await self._recargar(auth)
            if sesion is not None:
                yield sesion
            return
        self.ocupado = False
        yield rx.redirect(f"/grupos?grupo={detalle['id']}")

    @rx.event
    async def rechazar_recibida(self, invitacion_id: str):
        """«Rechazar»: anula la invitación y desaparece de la bandeja."""
        if not invitacion_id.isdigit():
            return
        auth = await self.get_state(AuthState)
        self.error = ""
        self.ocupado = True
        yield
        try:
            await api.send("POST", f"/api/invitations/{invitacion_id}/decline", auth.token)
        except api.ApiError as e:
            if e.caducada:
                self.ocupado = False
                yield AuthState.sesion_caducada
                return
            self.error = mensaje_error(e, {404: "Esa invitación ya no está."})
        sesion = await self._recargar(auth)
        self.ocupado = False
        if sesion is not None:
            yield sesion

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

    @rx.event
    async def invitar(self, form: dict):
        """Formulario «Invitar» (``role`` y ``email`` opcional): crea un enlace de un solo uso."""
        rol = form.get("role") or "tecnico"
        destino = (form.get("email") or "").strip()  # «usuario o correo»
        correo = destino
        self.error_invitacion = ""
        if rol not in ROL_ETIQUETA or self.grupo.get("es_admin") != "1":
            return  # el botón no existe para quien no es admin; la API lo vuelve a comprobar
        auth = await self.get_state(AuthState)
        self.ocupado = True
        yield
        try:
            nueva = await api.send("POST", f"/api/groups/{self.grupo_id}/invitations", auth.token,
                                   json={"role": rol, **({("email" if "@" in destino else "username"): destino} if destino else {})})
        except api.ApiError as e:
            self.ocupado = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error_invitacion = mensaje_error(
                e, {422: "Ese correo no es válido.", 404: "No hay ninguna cuenta con ese usuario.",
                    403: "Solo un admin del grupo puede invitar."})
            return
        self.ocupado = False
        self.copiado = False
        self.invitacion = {"url": nueva.get("url", ""), "code": nueva.get("code", ""), "para": destino}
        sesion = await self._recargar_invitaciones(auth)
        if sesion is not None:
            yield sesion

    @rx.event
    async def anular(self, invitacion_id: str):
        """«Anular» una invitación vigente (solo un admin): ``DELETE …/invitations/{id}`` → 204 y se recarga la lista."""
        if not invitacion_id.isdigit() or self.grupo.get("es_admin") != "1":
            return
        auth = await self.get_state(AuthState)
        self.error_invitacion = ""
        self.ocupado = True
        yield
        try:
            await api.send("DELETE", f"/api/groups/{self.grupo_id}/invitations/{invitacion_id}", auth.token)
        except api.ApiError as e:
            if e.caducada:
                self.ocupado = False
                yield AuthState.sesion_caducada
                return
            self.error_invitacion = mensaje_error(
                e, {404: "Esa invitación ya no está vigente.", 403: "Solo un admin del grupo puede anular invitaciones."})
        sesion = await self._recargar_invitaciones(auth)
        self.ocupado = False
        if sesion is not None:
            yield sesion

    @rx.event
    def elegir_finca(self, finca_id: str):
        """El select «Finca»: cambiar de finca cierra la confirmación pendiente."""
        self.finca_elegida, self.confirmar = finca_id, ""

    @rx.event
    async def pasar_finca(self):
        """«Sí, pasar» (admin o técnico del grupo): ``PUT /api/parcels/{id}/group``; es de un solo sentido."""
        elegida = next((c for c in self.candidatas if c["id"] == self.finca_elegida), None)
        if elegida is None or self.grupo.get("puede_fincas") != "1":
            return  # el botón no existe sin esto; la API lo vuelve a comprobar
        auth = await self.get_state(AuthState)
        self.error_finca = self.aviso_finca = self.confirmar = ""
        self.ocupado = True
        yield
        try:
            await api.send("PUT", f"/api/parcels/{elegida['id']}/group", auth.token, json={"group_id": self.grupo_id})
        except api.ApiError as e:
            self.ocupado = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error_finca = (e.detail or MSG_FINCA_409) if e.status == 409 else mensaje_error(e, {
                403: "Solo el dueño de la finca puede pasarla a un grupo, y no siendo lector en él.",
                404: MSG_GRUPO_404})
            return
        sesion = await self._recargar_fincas(auth)
        self.ocupado = False
        self.aviso_finca = f"«{elegida['nombre']}» ya es del grupo."
        if sesion is not None:
            yield sesion

    @rx.event
    async def cambiar_rol(self, user_id: str, rol: str):
        """El ``<select>`` de rol de un miembro (solo un admin): la API devuelve el detalle ya actualizado."""
        if rol not in ROL_ETIQUETA or not user_id.isdigit() or self.grupo.get("es_admin") != "1":
            return
        auth = await self.get_state(AuthState)
        self.error_miembros = ""
        self.ocupado = True
        yield
        try:
            g = await api.send("PATCH", f"/api/groups/{self.grupo_id}/members/{user_id}", auth.token, json={"role": rol})
        except api.ApiError as e:
            self.ocupado = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            msg = mensaje_error(e, {
                409: "Tiene que quedar al menos un admin en el grupo.", 403: "Solo un admin del grupo puede cambiar roles."})
            await self._cargar_grupo(auth)  # el select vuelve al rol que de verdad tiene
            self.error_miembros = msg
            return
        self.ocupado = False
        self._poner_detalle(g)

    @rx.event
    def pedir(self, accion: str):
        """Abre la confirmación de una acción (``sacar:5``). Pulsar otra vez la misma la cierra."""
        self.error_miembros = ""
        self.confirmar = "" if self.confirmar == accion else accion

    @rx.event
    def cancelar(self):
        self.confirmar = ""

    @rx.event
    async def sacar(self, user_id: str):
        """«Sacar» (un admin, a otro) o «Salir del grupo» (cualquiera, a sí mismo): ``DELETE …/members/{id}`` → 204."""
        auth = await self.get_state(AuthState)
        propio = any(m["user_id"] == user_id and m["username"] == auth.username for m in self.miembros)
        if not user_id.isdigit() or not (propio or self.grupo.get("es_admin") == "1"):
            return
        self.error_miembros, self.confirmar = "", ""
        self.ocupado = True
        yield
        try:
            await api.send("DELETE", f"/api/groups/{self.grupo_id}/members/{user_id}", auth.token)
        except api.ApiError as e:
            self.ocupado = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error_miembros = mensaje_error(e, {
                409: "Eres el último admin: nombra a otro admin antes de " + ("salir." if propio else "sacarlo."),
                403: "Solo un admin del grupo puede sacar a otras personas."})
            return
        if propio:  # ya no soy miembro: se recarga la lista y se cierra el detalle
            sesion = await self._recargar(auth)
            self.ocupado = False
            yield sesion if sesion is not None else GruposState.cerrar
            return
        sesion = await self._cargar_grupo(auth)
        self.ocupado = False
        if sesion is not None:
            yield sesion

    @rx.event
    def marcar_copiado(self):
        """Tras «Copiar enlace»: el botón pasa a «Copiado» (y se anuncia con ``aria-live``)."""
        self.copiado = True


class UnirseState(rx.State):
    """Estado de ``/unirse?codigo=…``: acepta la invitación y lleva al grupo."""

    mensaje: str = ""  # vacío mientras se está uniendo
    enlace: str = ""  # a dónde mandar tras un error (vacío = a ningún sitio)
    texto_enlace: str = ""

    @rx.event
    async def aceptar(self):
        """``on_load``: ``POST /api/invitations/accept`` con el código de la dirección."""
        auth = await self.get_state(AuthState)
        codigo = str(self.router.url.query_parameters.get("codigo", "")).strip()
        if not auth.is_authenticated:  # require_login ya redirige; se guarda el código para tras registrarse
            if codigo:
                auth.invitacion = codigo
            return
        self.mensaje = self.enlace = self.texto_enlace = ""
        if not codigo:
            self.mensaje = "Este enlace no tiene código de invitación."
            return
        try:
            detalle = await api.send("POST", "/api/invitations/accept", auth.token, json={"code": codigo})
        except api.ApiError as e:
            if e.caducada:
                return AuthState.sesion_caducada
            auth.invitacion = ""
            if e.status == 409:
                self.mensaje, self.enlace, self.texto_enlace = "Ya estás en este grupo.", "/grupos", "Ir a Grupos"
            else:  # el mismo texto para todo, a propósito: no se dice por qué no vale el código
                self.mensaje = "El código no vale o ha caducado. Pide una invitación nueva."
                self.enlace, self.texto_enlace = "/grupos", "Ir a Grupos"
            return
        auth.invitacion = ""
        return rx.redirect(f"/grupos?grupo={detalle['id']}")
