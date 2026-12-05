"""Cuenta y sesión: registro, verificar el correo, recuperar la contraseña y «mi cuenta».

Esta es la parte **funcional**: lo que hace cada botón y qué enseña cada pantalla. La API ya lo tenía
todo (``/api/auth/*`` y ``/api/users/me``); aquí se conecta con la interfaz. El aspecto lo pone quien
lleve la interfaz: las páginas (``demeter/pages/cuenta.py``) son sencillas a propósito, y su contrato
(campos, variables y mensajes) está en ``docs/cuenta-interfaz.md``.

Cada formulario manda un ``dict`` con sus campos a un evento de :class:`CuentaState`, que:

1. valida lo evidente en el servidor (para dar un mensaje claro y no un 422 de la API),
2. llama a la API con :mod:`demeter.state.api`,
3. deja el resultado en ``error`` (algo falló) o ``aviso`` (todo bien) y, si hace falta, ``hecho=True``
   para que la página sustituya el formulario por el mensaje final.

Lo que no revela nada: «registro», «recuperar» y «reenviar» responden **siempre lo mismo** exista o no
el correo (así nadie puede averiguar qué correos tienen cuenta). Aquí se enseña el mensaje de la API tal cual.
"""

from __future__ import annotations

import re

import reflex as rx

from demeter.state import api
from demeter.state.auth import HOME_AFTER_LOGIN, LOGIN_ROUTE, AuthState
from demeter.state.types import LoginResponse

# Las mismas reglas que valida la API (demeter/api/schemas.py). Se comprueban antes para dar el mensaje
# en cristiano; si un día cambian allí, cambian aquí.
USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,30}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PASSWORD_MIN, PASSWORD_MAX = 8, 72

MSG_USUARIO = "El usuario debe tener de 3 a 30 caracteres: letras, números, punto, guion o guion bajo."
MSG_CORREO = "Escribe un correo válido, por ejemplo ana@correo.es."
MSG_PASSWORD = f"La contraseña debe tener entre {PASSWORD_MIN} y {PASSWORD_MAX} caracteres."
MSG_REPETIR = "Las dos contraseñas no coinciden."
MSG_SIN_CONEXION = "No se puede conectar con el servidor. Inténtalo de nuevo."
MSG_ENLACE_ROTO = "Este enlace no es válido. Pide uno nuevo."


def problema_password(nueva: str, repetida: str | None = None) -> str:
    """El motivo por el que una contraseña nueva no vale (texto vacío si vale)."""
    if not (PASSWORD_MIN <= len(nueva) <= PASSWORD_MAX):
        return MSG_PASSWORD
    if repetida is not None and nueva != repetida:
        return MSG_REPETIR
    return ""


def mensaje_error(error: api.ApiError, por_estado: dict[int, str] | None = None) -> str:
    """Qué decirle a la persona ante un fallo de la API.

    ``por_estado`` permite poner un texto propio a un código concreto. El resto sale del ``detail`` que
    manda la API (ya está en español y no revela nada que no deba); sin conexión o con un fallo del
    servidor se usa un texto genérico.
    """
    if por_estado and error.status in por_estado:
        return por_estado[error.status]
    if error.status == 0:
        return MSG_SIN_CONEXION
    if error.status == 422:
        return "Revisa los datos: alguno no es válido."
    if error.status >= 500 or not error.detail:
        return "El servidor no ha podido completarlo. Inténtalo de nuevo."
    return error.detail


class CuentaState(rx.State):
    """Estado de las pantallas de cuenta. Se comparte entre ellas, así que cada ``on_load`` lo limpia."""

    # ---- resultado de la última acción (lo pinta cada página)
    error: str = ""  # algo falló; texto listo para enseñar
    aviso: str = ""  # todo bien; texto listo para enseñar
    hecho: bool = False  # la acción terminó: la página puede ocultar el formulario
    loading: bool = False  # hay una petición en curso (para desactivar el botón)

    # ---- qué ofrece este servidor (GET /api/auth/config)
    registro_abierto: bool = True
    verifica_correo: bool = True

    # ---- «mi cuenta» (GET /api/auth/me)
    perfil_usuario: str = ""
    perfil_correo: str = ""
    perfil_rol: str = ""
    perfil_verificado: bool = False
    correo_pendiente: bool = False  # se pidió cambiar el correo y falta abrir el enlace
    perfil_solicitud: bool = False  # pidió ser técnico y un admin aún no ha respondido

    # ------------------------------------------------------------------ utilidades

    def _limpiar(self) -> None:
        self.error = ""
        self.aviso = ""
        self.hecho = False
        self.loading = False

    def _token_del_enlace(self) -> str:
        """El ``?token=`` de la dirección (los enlaces de los correos lo llevan)."""
        return self.router.url.query_parameters.get("token", "").strip()

    def _ip(self) -> str:
        """La IP del navegador, para que los límites de intentos sean por persona."""
        try:
            return self.router.session.client_ip or ""
        except AttributeError:
            return ""

    # ------------------------------------------------------------------ entrar a las pantallas

    @rx.event
    def abrir(self):
        """``on_load`` de las pantallas sin más lógica (recuperar, restablecer…): deja el estado limpio."""
        self._limpiar()

    @rx.event
    async def abrir_registro(self):
        """``on_load`` de ``/registro``: limpia, y mira si el registro está abierto en este servidor."""
        self._limpiar()
        auth = await self.get_state(AuthState)
        if auth.is_authenticated:
            return rx.redirect(HOME_AFTER_LOGIN)
        try:
            cfg = await api.get("/api/auth/config", "")
        except api.ApiError:
            return  # sin config se deja intentar: la API dirá si está cerrado (403)
        self.registro_abierto = bool(cfg.get("registration_enabled", True))
        self.verifica_correo = bool(cfg.get("email_verification_required", True))

    @rx.event
    async def abrir_recuperar(self):
        """``on_load`` de ``/recuperar``: con sesión iniciada se cambia la contraseña desde «mi cuenta»."""
        self._limpiar()
        auth = await self.get_state(AuthState)
        if auth.is_authenticated:
            return rx.redirect("/cuenta")

    # ------------------------------------------------------------------ registro

    @rx.event
    async def registrar(self, form: dict):
        """Formulario de ``/registro``: ``username``, ``email``, ``password``, ``password2`` y, opcional, la casilla
        ``requested_role`` («Quiero ser técnico»). Pedirlo no da el rol: solo avisa al admin."""
        usuario = (form.get("username") or "").strip()
        correo = (form.get("email") or "").strip().lower()
        clave, repetida = form.get("password") or "", form.get("password2") or ""
        pide_tecnico = bool(form.get("requested_role"))  # una casilla marcada llega como texto; sin marcar, no llega
        self.error = self.aviso = ""
        if not USERNAME_RE.match(usuario):
            self.error = MSG_USUARIO
            return
        if not EMAIL_RE.match(correo) or len(correo) > 254:
            self.error = MSG_CORREO
            return
        if problema := problema_password(clave, repetida):
            self.error = problema
            return

        self.loading = True
        yield  # pinta «Creando…» antes de esperar a la API
        try:
            datos = {"username": usuario, "email": correo, "password": clave}
            if pide_tecnico:
                datos["requested_role"] = "tecnico"  # la API solo admite «tecnico»; el rol sigue siendo lector
            r = await api.send("POST", "/api/auth/register", "", datos, ip=self._ip())
        except api.ApiError as e:
            self.loading = False
            self.error = mensaje_error(e)
            return
        self.loading = False
        self.hecho = True
        self.aviso = r.get("message", "") if isinstance(r, dict) else ""

    # ------------------------------------------------------------------ verificar el correo

    @rx.event
    async def verificar_correo(self):
        """``on_load`` de ``/verificar?token=…`` (el enlace del correo de bienvenida).

        El token prueba que controla el buzón, así que la API **abre sesión**: se guarda y se va al panel.
        Sin ``token`` (o roto) se queda en la página para pedir otro enlace.
        """
        self._limpiar()
        token = self._token_del_enlace()
        if not token:
            return  # sin enlace: la página enseña «reenviar»
        self.loading = True
        yield
        try:
            r = await api.send("POST", "/api/auth/verify-email", "", {"token": token}, ip=self._ip())
        except api.ApiError as e:
            self.loading = False
            self.error = mensaje_error(e, {400: "El enlace no es válido o ha caducado. Pide uno nuevo."})
            return
        login = LoginResponse.from_api(r)
        auth = await self.get_state(AuthState)
        auth._open_session(login.access_token, login.user.username if login.user else "",
                           login.user.role if login.user else "")
        self.loading = False
        self.hecho = True
        destino = auth._next_route()  # a la invitación pendiente, si la hay; si no, al panel
        self.aviso = ("¡Correo verificado! Te llevamos a tu invitación." if destino != HOME_AFTER_LOGIN
                      else "¡Correo verificado! Te llevamos a tu panel.")
        yield rx.redirect(destino)

    @rx.event
    async def reenviar_verificacion(self, form: dict):
        """Formulario «No me llegó el correo» (``email``). Responde igual exista o no la cuenta."""
        correo = (form.get("email") or "").strip().lower()
        self.error = self.aviso = ""
        if not EMAIL_RE.match(correo):
            self.error = MSG_CORREO
            return
        self.loading = True
        yield
        try:
            r = await api.send("POST", "/api/auth/resend-verification", "", {"email": correo}, ip=self._ip())
        except api.ApiError as e:
            self.loading = False
            self.error = mensaje_error(e)
            return
        self.loading = False
        self.hecho = True
        self.aviso = r.get("message", "") if isinstance(r, dict) else ""

    # ------------------------------------------------------------------ recuperar la contraseña

    @rx.event
    async def pedir_recuperacion(self, form: dict):
        """Formulario de ``/recuperar`` (``email``): manda el enlace para elegir otra contraseña."""
        correo = (form.get("email") or "").strip().lower()
        self.error = self.aviso = ""
        if not EMAIL_RE.match(correo) or len(correo) > 254:
            self.error = MSG_CORREO
            return
        self.loading = True
        yield
        try:
            r = await api.send("POST", "/api/auth/forgot-password", "", {"email": correo}, ip=self._ip())
        except api.ApiError as e:
            self.loading = False
            self.error = mensaje_error(e)
            return
        self.loading = False
        self.hecho = True
        self.aviso = r.get("message", "") if isinstance(r, dict) else ""

    @rx.event
    async def restablecer(self, form: dict):
        """Formulario de ``/restablecer?token=…`` (``password``, ``password2``). El token viene en la dirección."""
        token = self._token_del_enlace()
        self.error = self.aviso = ""
        if not token:
            self.error = MSG_ENLACE_ROTO
            return
        clave = form.get("password") or ""
        if problema := problema_password(clave, form.get("password2") or ""):
            self.error = problema
            return
        self.loading = True
        yield
        try:
            r = await api.send("POST", "/api/auth/reset-password", "",
                               {"token": token, "new_password": clave}, ip=self._ip())
        except api.ApiError as e:
            self.loading = False
            self.error = mensaje_error(e, {400: "El enlace no es válido o ya se usó. Pide uno nuevo."})
            return
        self.loading = False
        self.hecho = True
        self.aviso = r.get("message", "Contraseña cambiada. Ya puedes entrar con la nueva.")

    # ------------------------------------------------------------------ cambiar el correo (enlace)

    @rx.event
    async def confirmar_cambio_correo(self):
        """``on_load`` de ``/confirmar-correo?token=…``: el enlace que llega al correo NUEVO."""
        self._limpiar()
        token = self._token_del_enlace()
        if not token:
            self.error = MSG_ENLACE_ROTO
            return
        self.loading = True
        yield
        try:
            await api.send("POST", "/api/auth/confirm-email-change", "", {"token": token}, ip=self._ip())
        except api.ApiError as e:
            self.loading = False
            self.error = mensaje_error(e, {400: "El enlace no es válido o ha caducado.",
                                           409: "Ese correo ya lo usa otra cuenta."})
            return
        self.loading = False
        self.hecho = True
        self.aviso = "Correo cambiado. Desde ahora entra con el nuevo."

    # ------------------------------------------------------------------ «mi cuenta»

    @rx.event
    async def abrir_cuenta(self):
        """``on_load`` de ``/cuenta`` (privada): carga tus datos."""
        self._limpiar()
        # Nada de la cuenta anterior: el estado vive mientras la pestaña esté abierta, y si se cierra sesión y se
        # entra con otra cuenta, aún tendría los datos de la primera hasta que llegue la respuesta.
        self.perfil_usuario = self.perfil_correo = self.perfil_rol = ""
        self.perfil_verificado = self.correo_pendiente = self.perfil_solicitud = False
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return rx.redirect(f"{LOGIN_ROUTE}?next=/cuenta")
        try:
            me = await api.get("/api/auth/me", auth.token)
        except api.ApiError as e:
            if e.caducada:
                return AuthState.sesion_caducada
            self.error = mensaje_error(e)
            return
        self._poner_perfil(me)

    def _poner_perfil(self, me: dict) -> None:
        self.perfil_usuario = me.get("username", "")
        self.perfil_correo = me.get("email") or ""
        self.perfil_rol = me.get("role", "")
        self.perfil_verificado = bool(me.get("email_verified", False))
        self.perfil_solicitud = me.get("requested_role") == "tecnico" and self.perfil_rol == "lector"

    @rx.event
    async def guardar_perfil(self, form: dict):
        """Formulario «Mis datos» (``username``, ``email``). Solo se manda lo que ha cambiado.

        El nombre cambia al momento. El correo **no**: se envía un enlace al correo nuevo y hasta abrirlo
        sigue valiendo el actual (``correo_pendiente``).
        """
        usuario = (form.get("username") or "").strip()
        correo = (form.get("email") or "").strip().lower()
        self.error = self.aviso = ""
        cambios: dict[str, str] = {}
        if usuario and usuario.lower() != self.perfil_usuario:
            if not USERNAME_RE.match(usuario):
                self.error = MSG_USUARIO
                return
            cambios["username"] = usuario
        if correo and correo != self.perfil_correo:
            if not EMAIL_RE.match(correo) or len(correo) > 254:
                self.error = MSG_CORREO
                return
            cambios["email"] = correo
        if not cambios:
            self.aviso = "No hay cambios que guardar."
            return

        auth = await self.get_state(AuthState)
        self.loading = True
        yield
        try:
            r = await api.send("PATCH", "/api/users/me", auth.token, cambios, ip=self._ip())
        except api.ApiError as e:
            self.loading = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = mensaje_error(e)
            return
        self.loading = False
        self._poner_perfil(r.get("user", {}))
        auth.username = self.perfil_usuario  # el avatar y el menú enseñan el nombre nuevo
        self.correo_pendiente = bool(r.get("email_change_pending"))
        self.aviso = r.get("message") or "Cambios guardados."

    @rx.event
    async def cambiar_password(self, form: dict):
        """Formulario «Cambiar contraseña» (``actual``, ``password``, ``password2``).

        La API cierra las **demás** sesiones y devuelve un token nuevo para esta, que se guarda aquí.
        """
        actual = form.get("actual") or ""
        nueva = form.get("password") or ""
        self.error = self.aviso = ""
        if not actual:
            self.error = "Escribe tu contraseña actual."
            return
        if problema := problema_password(nueva, form.get("password2") or ""):
            self.error = problema
            return
        auth = await self.get_state(AuthState)
        self.loading = True
        yield
        try:
            r = await api.send("POST", "/api/users/me/password", auth.token,
                               {"current_password": actual, "new_password": nueva}, ip=self._ip())
        except api.ApiError as e:
            self.loading = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = mensaje_error(e, {403: "La contraseña actual no es correcta."})
            return
        login = LoginResponse.from_api(r)
        auth._open_session(login.access_token, auth.username, auth.role)
        self.loading = False
        self.aviso = "Contraseña cambiada. Se han cerrado tus otras sesiones."

    @rx.event
    async def eliminar_cuenta(self, form: dict):
        """Formulario «Eliminar mi cuenta» (``password``). **No se puede deshacer.**

        La API no deja si eres el último admin o si tienes parcelas (409): el mensaje lo explica.
        """
        clave = form.get("password") or ""
        self.error = self.aviso = ""
        if not clave:
            self.error = "Escribe tu contraseña para confirmar."
            return
        auth = await self.get_state(AuthState)
        self.loading = True
        yield
        try:
            await api.send("DELETE", "/api/users/me", auth.token, {"password": clave}, ip=self._ip())
        except api.ApiError as e:
            self.loading = False
            if e.caducada:
                yield AuthState.sesion_caducada
                return
            self.error = mensaje_error(e, {403: "La contraseña no es correcta."})
            return
        self.loading = False
        yield AuthState.logout
