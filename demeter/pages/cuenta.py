"""Pantallas de cuenta: registro, recuperar contraseña, verificar el correo y «mi cuenta».

Todo lo que hacen sale de ``CuentaState`` (``demeter/state/cuenta.py``). Su aspecto sigue al resto de la app:

- ``/registro``, ``/recuperar``, ``/restablecer``, ``/verificar`` y ``/confirmar-correo`` usan la **escena del
  login** (fondo Aurora, Demetreo y caja de cristal), igual que entrar: ``login.acceso``.
- ``/cuenta`` es una pantalla de la app, como el panel: misma cabecera, tarjetas sobre ``papel-2`` y los
  colores del tema (``assets/app/cuenta.css``).

| Ruta                  | Quién la abre                             | Sesión |
|-----------------------|-------------------------------------------|--------|
| ``/registro``         | «Crear cuenta» del login                  | no     |
| ``/recuperar``        | «¿Has olvidado tu contraseña?» del login  | no     |
| ``/restablecer``      | enlace del correo de recuperar            | no     |
| ``/verificar``        | enlace del correo de bienvenida           | no     |
| ``/confirmar-correo`` | enlace del correo de «cambiar correo»     | no     |
| ``/cuenta``           | el nombre de usuario de la barra          | sí     |
"""

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout
from demeter.pages.login import acceso
from demeter.state.auth import AuthState
from demeter.state.cuenta import PASSWORD_MAX, PASSWORD_MIN, CuentaState
from demeter.despliegue import ruta


# ---------------------------------------------------------------- piezas de la escena de acceso

def _campo(etiqueta: str, id_: str, nombre: str, tipo: str = "text", auto: str = "off",
           extra: rx.Component | None = None, **atributos) -> rx.Component:
    """Etiqueta + campo con el estilo del login. ``name`` es el que lee el estado en ``form_data``."""
    return rx.el.div(
        rx.el.label(etiqueta, html_for=id_, class_name="pl-label"),
        rx.el.div(
            rx.el.input(
                id=id_, name=nombre, type=tipo, auto_complete=auto, spell_check=False, auto_capitalize="none",
                aria_invalid=rx.cond(CuentaState.error != "", "true", "false"),
                aria_describedby="pl4-err", class_name="pl-input", **atributos,
            ),
            extra if extra is not None else rx.fragment(),
            class_name="pl-control",
        ),
        class_name="pl-field",
    )


def _casilla(texto: str, id_: str, nombre: str, valor: str, ayuda: str) -> rx.Component:
    """Casilla de la escena de acceso. Marcada, el formulario manda ``nombre=valor``; sin marcar, no manda nada."""
    return rx.el.div(
        rx.el.label(
            rx.el.input(type="checkbox", id=id_, name=nombre, value=valor, class_name="pl-check__box",
                        aria_describedby=id_ + "-ayuda"),
            rx.el.span(texto), html_for=id_, class_name="pl-check",
        ),
        rx.el.p(ayuda, id=id_ + "-ayuda", class_name="pl-help"),
        class_name="pl-field",
    )


def _mostrar() -> rx.Component:
    """«Mostrar» de la contraseña: lo gestiona ``demetreo.js`` (cambia el tipo y la pose de Demetreo)."""
    return rx.el.button(
        "Mostrar", type="button", id="pl4-ojo", aria_pressed="false", aria_controls="pl4-password",
        class_name="pl4__ojo",
    )


def _error() -> rx.Component:
    """El error, anunciado a lectores de pantalla. Demetreo lo comenta al aparecer (``id="pl4-err"``)."""
    return rx.el.p(CuentaState.error, id="pl4-err", class_name="pl-err", role="alert")


def _aviso() -> rx.Component:
    return rx.cond(CuentaState.aviso != "", rx.el.p(CuentaState.aviso, id="pl4-ok", class_name="pl-ok", role="status"))


def _boton(texto: str, cargando: str) -> rx.Component:
    return rx.el.button(
        rx.cond(CuentaState.loading, cargando, texto),
        type="submit", disabled=CuentaState.loading, class_name="pl4__btn",
    )


def _boton_enlace(texto: str, href: str) -> rx.Component:
    return rx.el.a(texto, href=href, class_name="pl4__btn")


def _enlace(texto: str, href: str) -> rx.Component:
    return rx.el.a(texto, href=href, class_name="pl4__link")


def _volver(texto: str, href: str, flecha: bool = True) -> rx.Component:
    """Botón secundario (píldora con borde) para salir de la pantalla: «← Volver a entrar»."""
    return rx.el.a(
        rx.cond(flecha, rx.el.span("←", aria_hidden="true"), rx.fragment()), texto,
        href=href, class_name="pl4__ghost pl4__ghost--full",
    )


def _form(on_submit, *hijos: rx.Component) -> rx.Component:
    return rx.el.form(*hijos, on_submit=on_submit, class_name="pl4__form", no_validate=True)


def _titulo(antes: str, em: str) -> rx.Component:
    """«Crea tu *cuenta.*»: el titular del login, con la cursiva de acento."""
    return rx.el.h1(antes, rx.el.em(em), class_name="pl4__h")


def _ayuda(texto: str) -> rx.Component:
    return rx.el.p(texto, class_name="pl-help")


def _pie(*hijos: rx.Component) -> rx.Component:
    """La franja oscura de abajo de la caja (la del «Demo: tecnico / demo1234» del login), con su salida."""
    return rx.el.div(*hijos, class_name="pl4__foot")


# ---------------------------------------------------------------- registro

@rx.page(route="/registro", title="Crear cuenta · Demeter", on_load=CuentaState.abrir_registro)
def registro() -> rx.Component:
    formulario = _form(
        CuentaState.registrar,
        _campo("Usuario", "pl4-username", "username", auto="username"),
        _campo("Correo", "reg-email", "email", "email", "email"),
        _campo("Contraseña", "pl4-password", "password", "password", "new-password", extra=_mostrar()),
        _ayuda(f"De {PASSWORD_MIN} a {PASSWORD_MAX} caracteres."),
        _campo("Repite la contraseña", "reg-password2", "password2", "password", "new-password"),
        _casilla("Quiero ser técnico", "reg-tecnico", "requested_role", "tecnico",
                 "Pedirlo no da el permiso: un administrador lo revisa y te contesta."),
        _error(),
        _boton("Crear cuenta", "Creando…"),
    )
    hecho = rx.fragment(_aviso(), _boton_enlace("Ir a entrar", "/login"))
    cerrado = rx.el.p(
        "El registro está cerrado: pide a un administrador que te cree la cuenta.", class_name="pl-err", role="alert",
    )
    return acceso(
        "Cuenta nueva",
        _titulo("Crea tu ", "cuenta."),
        rx.cond(~CuentaState.registro_abierto, cerrado, rx.cond(CuentaState.hecho, hecho, formulario)),
        _ayuda("Tu cuenta empieza en solo lectura: un administrador te cambia el rol cuando haga falta (o cuando lo pidas)."),
        saludo="¡Bienvenido a Demeter!",
        pie=_pie(rx.el.span("¿Ya tienes cuenta?"), _volver("Entrar", "/login", flecha=False)),
        caja=720,
    )


# ---------------------------------------------------------------- recuperar y restablecer

@rx.page(route="/recuperar", title="Recuperar contraseña · Demeter", on_load=CuentaState.abrir_recuperar)
def recuperar() -> rx.Component:
    formulario = _form(
        CuentaState.pedir_recuperacion,
        _campo("Correo de tu cuenta", "pl4-username", "email", "email", "email"),
        _error(),
        _boton("Enviarme el enlace", "Enviando…"),
    )
    return acceso(
        "Recuperar acceso",
        _titulo("¿Olvidaste tu ", "contraseña?"),
        _ayuda("Escribe el correo de tu cuenta y te enviamos un enlace para elegir otra. Vale 1 hora."),
        rx.cond(CuentaState.hecho, rx.fragment(_aviso(), _ayuda("Revisa también la carpeta de spam.")), formulario),
        saludo="Tranquilo, lo arreglamos",
        pie=_pie(_volver("Volver a entrar", "/login")),
        caja=450,
    )


@rx.page(route="/restablecer", title="Nueva contraseña · Demeter", on_load=CuentaState.abrir)
def restablecer() -> rx.Component:
    formulario = _form(
        CuentaState.restablecer,
        _campo("Contraseña nueva", "pl4-password", "password", "password", "new-password", extra=_mostrar()),
        _ayuda(f"De {PASSWORD_MIN} a {PASSWORD_MAX} caracteres."),
        _campo("Repite la contraseña", "res-password2", "password2", "password", "new-password"),
        _error(),
        _boton("Cambiar contraseña", "Guardando…"),
    )
    return acceso(
        "Recuperar acceso",
        _titulo("Elige una ", "contraseña nueva."),
        rx.cond(CuentaState.hecho, rx.fragment(_aviso(), _boton_enlace("Entrar", "/login")), formulario),
        rx.cond(CuentaState.error != "", _enlace("Pedir otro enlace", "/recuperar")),
        saludo="¡Casi lo tienes!",
        pie=_pie(_volver("Volver a entrar", "/login")),
        caja=535,
    )


# ---------------------------------------------------------------- verificar y confirmar el correo

@rx.page(route="/verificar", title="Verificar correo · Demeter", on_load=CuentaState.verificar_correo)
def verificar() -> rx.Component:
    """Con ``?token=`` verifica solo y te lleva al panel. Sin él (o con un enlace caducado), ofrece reenviarlo."""
    reenviar = _form(
        CuentaState.reenviar_verificacion,
        _ayuda("¿No te llegó el correo, o el enlace caducó? Te enviamos otro."),
        _campo("Correo con el que te registraste", "pl4-username", "email", "email", "email"),
        _error(),
        _boton("Enviarme otro enlace", "Enviando…"),
    )
    return acceso(
        "Tu correo",
        _titulo("Verifica tu ", "correo."),
        rx.cond(
            CuentaState.loading,
            _ayuda("Comprobando el enlace…"),
            rx.cond(CuentaState.hecho, _aviso(), reenviar),
        ),
        saludo="Un momento, compruebo tu enlace",
        pie=_pie(_volver("Volver a entrar", "/login")),
        caja=390,
    )


@rx.page(route="/confirmar-correo", title="Confirmar correo · Demeter", on_load=CuentaState.confirmar_cambio_correo)
def confirmar_correo() -> rx.Component:
    return acceso(
        "Tu cuenta",
        _titulo("Confirma tu ", "correo nuevo."),
        rx.cond(CuentaState.loading, _ayuda("Comprobando el enlace…")),
        _error(),
        _aviso(),
        rx.cond(CuentaState.loading, rx.fragment(), _boton_enlace("Ir a entrar", "/login")),
        saludo="Un momento, compruebo tu enlace",
        pie=_pie(_volver("Volver al inicio", "/")),
        caja=365,
    )


# ---------------------------------------------------------------- mi cuenta (pantalla de la app)

ROLES = {"admin": "Administrador", "tecnico": "Técnico", "lector": "Lector"}
ROL_AYUDA = {
    "admin": "Puedes todo: crear parcelas, cambiar umbrales y gestionar usuarios.",
    "tecnico": "Puedes editar el terreno y los umbrales, marcar alertas y programar riegos.",
    "lector": "Solo puedes ver. Pide a un administrador que te dé más permisos si los necesitas.",
}


# Los datos de «mi cuenta» los pone el estado. Que el navegador (o un gestor de contraseñas) los rellene por su
# cuenta (el usuario guardado del login, el correo de su perfil…) haría que la pantalla enseñara datos de otra
# persona o de otra cuenta. `data-*` son las marcas que respetan los gestores de contraseñas habituales.
SIN_AUTORRELLENO = {"data-lpignore": "true", "data-1p-ignore": "true", "data-form-type": "other"}


def _campo_app(etiqueta: str, id_: str, nombre: str, tipo: str = "text", auto: str = "off", **atributos) -> rx.Component:
    return rx.el.div(
        rx.el.label(etiqueta, html_for=id_),
        rx.el.input(
            id=id_, name=nombre, type=tipo, auto_complete=auto, spell_check=False, auto_capitalize="none",
            aria_describedby="cu-msg", custom_attrs=SIN_AUTORRELLENO, **atributos,
        ),
        class_name="cu-field",
    )


def _boton_app(texto: str, cargando: str, peligro: bool = False) -> rx.Component:
    return rx.el.button(
        rx.cond(CuentaState.loading, cargando, texto),
        type="submit", disabled=CuentaState.loading,
        class_name="pill pill--ink cu-btn" + (" cu-btn--peligro" if peligro else ""),
    )


def _tarjeta(titulo: str, *hijos: rx.Component, peligro: bool = False) -> rx.Component:
    return rx.el.section(
        rx.el.h2(titulo), *hijos,
        class_name="cu-card" + (" cu-card--peligro" if peligro else ""),
    )


def _cabecera() -> rx.Component:
    rol = rx.match(
        CuentaState.perfil_rol, *[(k, v) for k, v in ROLES.items()], CuentaState.perfil_rol,
    )
    ayuda = rx.match(CuentaState.perfil_rol, *[(k, v) for k, v in ROL_AYUDA.items()], "")
    return rx.el.header(
        rx.el.div(
            rx.el.h1(CuentaState.perfil_usuario),
            rx.el.p(ayuda, class_name="pd-cab__lugar"),
        ),
        rx.el.div(
            rx.el.span(rx.el.i(), rol, class_name="pd-estado"),
            rx.cond(
                CuentaState.perfil_verificado,
                rx.el.span(rx.el.i(), "Correo verificado", class_name="pd-estado"),
                rx.el.span(rx.el.i(), "Correo sin verificar", class_name="pd-estado warn"),
            ),
            rx.cond(
                CuentaState.perfil_solicitud,
                rx.el.span(rx.el.i(), "Pediste ser técnico · pendiente de revisión", class_name="pd-estado warn",
                           role="status"),
            ),
            class_name="pd-cab__meta",
        ),
        class_name="pd-cab",
    )


def _mensajes_app() -> rx.Component:
    """Error y aviso de la última acción, juntos y anunciados a lectores de pantalla."""
    return rx.el.div(
        rx.cond(CuentaState.error != "", rx.el.p(CuentaState.error, class_name="cu-err", role="alert")),
        rx.cond(CuentaState.aviso != "", rx.el.p(CuentaState.aviso, class_name="cu-ok", role="status")),
        id="cu-msg", class_name="cu-msg",
    )


def _contenido_cuenta() -> rx.Component:
    datos = _tarjeta(
        "Tus datos",
        rx.el.form(
            _campo_app("Usuario", "cta-username", "username", default_value=CuentaState.perfil_usuario),
            _campo_app("Correo", "cta-email", "email", "email", default_value=CuentaState.perfil_correo),
            rx.cond(
                CuentaState.correo_pendiente,
                rx.el.p("Falta confirmar el correo nuevo: abre el enlace que te hemos enviado. Mientras, sigue "
                        "valiendo el actual.", class_name="cu-help"),
                rx.el.p("Si cambias el correo, te enviamos un enlace al nuevo para confirmarlo.", class_name="cu-help"),
            ),
            _boton_app("Guardar cambios", "Guardando…"),
            on_submit=CuentaState.guardar_perfil, class_name="cu-form", no_validate=True,
            # Se vuelve a crear cuando llegan los datos (y si cambia la cuenta): así los campos nunca se quedan
            # con lo que hubiera antes ni con lo que haya rellenado el navegador.
            key=CuentaState.perfil_usuario + "|" + CuentaState.perfil_correo,
        ),
    )
    clave = _tarjeta(
        "Contraseña",
        rx.el.form(
            _campo_app("Contraseña actual", "cta-actual", "actual", "password", "current-password"),
            _campo_app("Contraseña nueva", "cta-password", "password", "password", "new-password"),
            _campo_app("Repite la contraseña nueva", "cta-password2", "password2", "password", "new-password"),
            rx.el.p(f"De {PASSWORD_MIN} a {PASSWORD_MAX} caracteres. Al cambiarla se cierran tus otras sesiones.",
                    class_name="cu-help"),
            _boton_app("Cambiar contraseña", "Guardando…"),
            on_submit=CuentaState.cambiar_password, class_name="cu-form", no_validate=True,
        ),
    )
    baja = _tarjeta(
        "Eliminar cuenta",
        rx.el.form(
            rx.el.p("Esto borra tu cuenta para siempre y no se puede deshacer. Si prefieres algo reversible, pide a "
                    "un administrador que te dé de baja.", class_name="cu-help"),
            _campo_app("Tu contraseña, para confirmar", "cta-baja", "password", "password", "current-password"),
            _boton_app("Eliminar mi cuenta", "Eliminando…", peligro=True),
            on_submit=CuentaState.eliminar_cuenta, class_name="cu-form", no_validate=True,
        ),
        peligro=True,
    )
    return rx.fragment(
        rx.el.nav(rx.el.a("Ajustes", href="/ajustes"), " › Mi cuenta", class_name="pd__migas", aria_label="Migas"),
        _cabecera(),
        _mensajes_app(),
        rx.el.div(
            datos, clave, baja,
            # Solo para administradores: el camino a la gestión de usuarios (también en móvil, donde la barra no lo lleva).
            rx.cond(
                AuthState.is_admin,
                _tarjeta(
                    "Administración",
                    rx.el.p("Cambia el rol de las cuentas, da de baja o crea usuarios.", class_name="cu-help"),
                    rx.el.a("Gestionar usuarios", href="/usuarios", class_name="pill pill--ink cu-btn"),
                ),
            ),
            class_name="cu-grid",
        ),
        rx.el.div(rx.el.a("Cerrar sesión", href="/salir", class_name="pill"), class_name="cu-salir"),
    )


@rx.page(route="/cuenta", title="Mi cuenta · Demeter", on_load=CuentaState.abrir_cuenta)
def cuenta() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=ruta("/app/parcela.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/cuenta.css")),
        rx.el.main(
            rx.el.section(
                rx.el.div(_contenido_cuenta(), class_name="page__in pd cu"),
                class_name="page page--top",
            ),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-cuenta datos-reales", scripts=("mascota.js",)),
        activa="/ajustes",
    )
