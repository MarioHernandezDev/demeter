"""Gestión de usuarios para administradores (``/usuarios``): ver, crear, cambiar el rol, dar de baja y eliminar.

La API ya lo hace todo (``/api/users``, solo admin) y **es ella quien decide**: aquí solo se conecta con la
interfaz. Que un no admin no vea la pantalla es comodidad; aunque abriera la dirección, la API le respondería 403.

Reglas que impone la API y que el mensaje de error explica (no se repiten aquí para no desincronizarlas):

- un admin no puede quitarse a sí mismo el rol ni darse de baja ni eliminarse por aquí;
- siempre debe quedar al menos un admin activo;
- no se elimina a quien tenga parcelas (hay que darlo de baja, que se puede deshacer).

Las acciones que no se pueden deshacer (eliminar) o que cortan el acceso (dar de baja) piden **confirmación en la
propia fila** (``confirmar``): el primer clic la abre y el segundo ejecuta.
"""

from __future__ import annotations

import reflex as rx

from demeter.state import api
from demeter.state.auth import HOME_AFTER_LOGIN, LOGIN_ROUTE, AuthState
from demeter.state.cuenta import EMAIL_RE, MSG_CORREO, PASSWORD_MAX, PASSWORD_MIN, USERNAME_RE, MSG_USUARIO, mensaje_error

ROLES = ("admin", "tecnico", "lector")
ROL_ETIQUETA = {"admin": "Administrador", "tecnico": "Técnico", "lector": "Lector"}


def _fila(u: dict, yo: str) -> dict[str, str]:
    """Un usuario de la API como diccionario de textos (lo que pinta la lista). ``yo`` marca la propia fila."""
    return {
        "id": str(u["id"]),
        "username": u.get("username", ""),
        "email": u.get("email") or "",
        "role": u.get("role", "lector"),
        "activo": "1" if u.get("is_active", True) else "0",
        "verificado": "1" if u.get("email_verified") else "0",
        "yo": "1" if u.get("username", "") == yo else "0",
        # «Quiero ser técnico»: solo la tiene un lector que lo pidió al registrarse y aún no ha recibido respuesta
        "solicita": "1" if u.get("requested_role") == "tecnico" else "0",
    }


class UsuariosState(rx.State):
    """Estado de ``/usuarios``."""

    usuarios: list[dict[str, str]] = []
    cargando: bool = False
    ocupado: bool = False  # hay una acción en curso
    error: str = ""
    aviso: str = ""

    # filtros (se aplican en el navegador sobre la lista ya cargada)
    q: str = ""
    filtro_rol: str = "todos"
    filtro_estado: str = "todos"
    solo_solicitudes: bool = False  # ver solo a quienes piden ser técnico

    # qué acción espera confirmación: "baja:5" o "del:5"
    confirmar: str = ""
    # formulario «Nuevo usuario» abierto
    creando: bool = False

    # ------------------------------------------------------------------ lo que ve la pantalla

    @rx.var
    def visibles(self) -> list[dict[str, str]]:
        q = self.q.strip().lower()
        return [
            u for u in self.usuarios
            if (not q or q in u["username"].lower() or q in u["email"].lower())
            and (self.filtro_rol == "todos" or u["role"] == self.filtro_rol)
            and (self.filtro_estado == "todos" or (u["activo"] == "1") == (self.filtro_estado == "activos"))
            and (not self.solo_solicitudes or u["solicita"] == "1")
        ]

    @rx.var
    def resumen(self) -> str:
        total = len(self.usuarios)
        if not total:
            return "Sin usuarios"
        n = len(self.visibles)
        base = f"{total} usuario" + ("" if total == 1 else "s")
        return base if n == total else f"{n} de {base}"

    @rx.var
    def pendientes(self) -> int:
        """Cuántas personas piden ser técnico y esperan respuesta."""
        return sum(1 for u in self.usuarios if u["solicita"] == "1")

    @rx.var
    def hay_filtro(self) -> bool:
        return (bool(self.q.strip()) or self.filtro_rol != "todos" or self.filtro_estado != "todos"
                or self.solo_solicitudes)

    # ------------------------------------------------------------------ cargar

    @rx.event
    async def cargar(self):
        """``on_load``: solo un admin con sesión ve la pantalla; el resto, fuera."""
        self.error = self.aviso = ""
        self.confirmar = ""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            yield rx.redirect(f"{LOGIN_ROUTE}?next=/usuarios")
            return
        if not auth.is_admin:
            yield rx.redirect(HOME_AFTER_LOGIN)
            return
        self.cargando = True
        yield
        sesion = await self._recargar(auth)
        self.cargando = False
        if sesion is not None:
            yield sesion

    async def _recargar(self, auth: AuthState):
        """Vuelve a pedir la lista. Devuelve el evento de «sesión caducada» si hace falta."""
        try:
            lista = await api.get("/api/users", auth.token, {"limit": 500})
        except api.ApiError as e:
            if e.caducada:
                return AuthState.sesion_caducada
            self.error = mensaje_error(e, {403: "Solo un administrador puede ver los usuarios."})
            return None
        self.usuarios = [_fila(u, auth.username) for u in lista]
        if self.solo_solicitudes and not self.pendientes:
            self.solo_solicitudes = False  # se atendió la última solicitud: no dejar un filtro que ya no enseña nada
        return None

    # ------------------------------------------------------------------ filtros

    @rx.event
    def set_q(self, valor: str):
        self.q = valor

    @rx.event
    def set_filtro_rol(self, valor: str):
        self.filtro_rol = valor

    @rx.event
    def set_filtro_estado(self, valor: str):
        self.filtro_estado = valor

    @rx.event
    def alternar_solicitudes(self):
        """El contador «N piden ser técnico» de la cabecera: enseña solo a esas personas (y otra vez, a todas)."""
        self.solo_solicitudes = not self.solo_solicitudes

    @rx.event
    def limpiar_filtros(self):
        self.q, self.filtro_rol, self.filtro_estado = "", "todos", "todos"
        self.solo_solicitudes = False

    # ------------------------------------------------------------------ acciones sobre un usuario

    @rx.event
    def pedir(self, accion: str):
        """Abre la confirmación de una acción (``baja:5``, ``del:5``). Pulsar otra vez la misma la cierra."""
        self.error = self.aviso = ""
        self.confirmar = "" if self.confirmar == accion else accion

    @rx.event
    def cancelar(self):
        self.confirmar = ""

    async def _llamar(self, metodo: str, ruta: str, cuerpo: dict | None, hecho: str):
        """Una llamada de administración y recargar la lista. Deja ``aviso`` o ``error``."""
        auth = await self.get_state(AuthState)
        self.error = self.aviso = ""
        self.confirmar = ""
        self.ocupado = True
        yield
        try:
            await api.send(metodo, ruta, auth.token, cuerpo)
        except api.ApiError as e:
            self.ocupado = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = mensaje_error(e)
            await self._recargar(auth)  # por si lo que se veía ya no es verdad
            return
        self.aviso = hecho
        sesion = await self._recargar(auth)
        self.ocupado = False
        if sesion is not None:
            yield sesion

    @rx.event
    async def cambiar_rol(self, user_id: str, rol: str):
        """El selector de rol de una fila. Vale al instante (la API lee el rol en cada petición)."""
        if rol not in ROLES:
            return
        async for x in self._llamar("PATCH", f"/api/users/{int(user_id)}", {"role": rol},
                                    f"Rol cambiado a {ROL_ETIQUETA[rol].lower()}."):
            yield x

    @rx.event
    async def alternar_baja(self, user_id: str, dar_de_baja: bool):
        """Dar de baja (corta su acceso y se puede deshacer) o reactivar."""
        msg = "Usuario dado de baja: ya no puede entrar." if dar_de_baja else "Usuario reactivado."
        async for x in self._llamar("PATCH", f"/api/users/{int(user_id)}", {"is_active": not dar_de_baja}, msg):
            yield x

    @rx.event
    async def descartar_solicitud(self, user_id: str):
        """«Descartar»: cierra la solicitud de ser técnico sin cambiar el rol (``requested_role: null``).

        Aprobarla no necesita un evento propio: es ``cambiar_rol(id, "tecnico")``, y la API cierra la solicitud sola.
        """
        async for x in self._llamar("PATCH", f"/api/users/{int(user_id)}", {"requested_role": None},
                                    "Solicitud descartada: sigue siendo lector."):
            yield x

    @rx.event
    async def aprobar_solicitud(self, user_id: str):
        """«Aprobar»: lo sube a técnico. Es el cambio de rol de siempre, con un mensaje que dice lo que ha pasado."""
        async for x in self._llamar("PATCH", f"/api/users/{int(user_id)}", {"role": "tecnico"},
                                    "Solicitud aprobada: ahora es técnico."):
            yield x

    @rx.event
    async def eliminar(self, user_id: str):
        """Elimina para siempre. La API no deja si tiene parcelas, si es el último admin o si eres tú."""
        async for x in self._llamar("DELETE", f"/api/users/{int(user_id)}", None, "Usuario eliminado."):
            yield x

    @rx.event
    async def enviar_enlace(self, user_id: str):
        """Manda al usuario el enlace para elegir contraseña nueva. El admin no la ve ni la elige."""
        async for x in self._llamar("POST", f"/api/users/{int(user_id)}/password-reset", None,
                                    "Enlace enviado al correo del usuario."):
            yield x

    # ------------------------------------------------------------------ nuevo usuario

    @rx.event
    def alternar_creando(self):
        self.creando = not self.creando
        self.error = self.aviso = ""

    @rx.event
    async def crear(self, form: dict):
        """Formulario «Nuevo usuario» (``username``, ``email``, ``password``, ``role``). Sale verificado."""
        usuario = (form.get("username") or "").strip()
        correo = (form.get("email") or "").strip().lower()
        clave = form.get("password") or ""
        rol = form.get("role") or "lector"
        self.error = self.aviso = ""
        if not USERNAME_RE.match(usuario):
            self.error = MSG_USUARIO
            return
        if not EMAIL_RE.match(correo):
            self.error = MSG_CORREO
            return
        if not (PASSWORD_MIN <= len(clave) <= PASSWORD_MAX):
            self.error = f"La contraseña debe tener entre {PASSWORD_MIN} y {PASSWORD_MAX} caracteres."
            return
        if rol not in ROLES:
            self.error = "Elige un rol."
            return
        auth = await self.get_state(AuthState)
        self.ocupado = True
        yield
        try:
            await api.send("POST", "/api/users", auth.token,
                           {"username": usuario, "email": correo, "password": clave, "role": rol})
        except api.ApiError as e:
            self.ocupado = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = mensaje_error(e)
            return
        self.creando = False
        self.aviso = f"Usuario «{usuario}» creado como {ROL_ETIQUETA[rol].lower()}. Ya puede entrar."
        sesion = await self._recargar(auth)
        self.ocupado = False
        if sesion is not None:
            yield sesion
