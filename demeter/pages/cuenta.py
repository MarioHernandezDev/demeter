"""Pantallas de cuenta: registro, recuperar contraseña, verificar el correo y «mi cuenta».

Son **funcionales y sencillas a propósito**: todo lo que hacen sale de ``CuentaState``
(``demeter/state/cuenta.py``). Reutilizan la caja de cristal del login (``assets/login/login.css``) para
que no desentonen, pero sin Demetreo ni fondo animado: quien lleve la interfaz las viste como quiera
sin tocar la lógica. Qué pinta cada una y qué variables lee, en ``docs/cuenta-interfaz.md``.

| Ruta                | Quién la abre                             | Sesión |
|---------------------|-------------------------------------------|--------|
| ``/registro``       | enlace «Crear cuenta» del login           | no     |
| ``/recuperar``      | enlace «¿Has olvidado tu contraseña?»     | no     |
| ``/restablecer``    | enlace del correo de recuperar            | no     |
| ``/verificar``      | enlace del correo de bienvenida           | no     |
| ``/confirmar-correo`` | enlace del correo de «cambiar correo»   | no     |
| ``/cuenta``         | menú de usuario / Ajustes                 | sí     |
"""

import reflex as rx

from demeter.components.layout import layout
from demeter.state.cuenta import PASSWORD_MAX, PASSWORD_MIN, CuentaState


# ---------------------------------------------------------------- piezas

def _campo(etiqueta: str, id_: str, nombre: str, tipo: str = "text", auto: str = "off", **extra) -> rx.Component:
    """Etiqueta + campo. ``name`` es el que lee el estado en ``form_data``."""
    return rx.el.div(
        rx.el.label(etiqueta, html_for=id_, class_name="pl-label"),
        rx.el.div(
            rx.el.input(
                id=id_, name=nombre, type=tipo, auto_complete=auto, spell_check=False, auto_capitalize="none",
                aria_invalid=rx.cond(CuentaState.error != "", "true", "false"),
                aria_describedby="cuenta-err", class_name="pl-input", **extra,
            ),
            class_name="pl-control",
        ),
        class_name="pl-field",
    )


def _mensajes() -> rx.Component:
    """El error (rojo, anunciado a lectores de pantalla) y el aviso de «todo bien»."""
    return rx.fragment(
        rx.el.p(CuentaState.error, id="cuenta-err", class_name="pl-err", role="alert"),
        rx.cond(CuentaState.aviso != "", rx.el.p(CuentaState.aviso, id="cuenta-ok", class_name="pl-kick", role="status")),
    )


def _boton(texto: str, cargando: str) -> rx.Component:
    return rx.el.button(
        rx.cond(CuentaState.loading, cargando, texto),
        type="submit", disabled=CuentaState.loading, class_name="pl4__btn",
    )


def _enlace(texto: str, href: str) -> rx.Component:
    return rx.el.a(texto, href=href, class_name="pl-kick", style={"textDecoration": "underline"})


def _caja(kicker: str, titulo: str, *contenido: rx.Component) -> rx.Component:
    return rx.el.main(
        rx.el.section(
            rx.el.div(
                rx.el.div(
                    rx.el.div(
                        rx.el.p(kicker, class_name="pl-kick"),
                        rx.el.h1(titulo, class_name="pl4__h"),
                        *contenido,
                        class_name="pl4__body",
                    ),
                    class_name="pl4__box",
                ),
                class_name="pl4__right",
            ),
            class_name="pl4", style={"gridTemplateColumns": "minmax(0, 1fr)"},
        ),
        class_name="pl-login", id="top",
    )


def _pagina(contenido: rx.Component, barra: str = "acceso", activa: str = "") -> rx.Component:
    return layout(
        rx.el.link(rel="stylesheet", href="/proto/proto.css"),
        rx.el.link(rel="stylesheet", href="/login/login.css"),
        contenido,
        barra=barra, activa=activa,
    )


def _form(on_submit, *hijos: rx.Component) -> rx.Component:
    return rx.el.form(*hijos, on_submit=on_submit, class_name="pl4__form", no_validate=True)


# ---------------------------------------------------------------- registro

@rx.page(route="/registro", title="Crear cuenta · Demeter", on_load=CuentaState.abrir_registro)
def registro() -> rx.Component:
    formulario = _form(
        CuentaState.registrar,
        _campo("Usuario", "reg-username", "username", auto="username"),
        _campo("Correo", "reg-email", "email", "email", "email"),
        _campo("Contraseña", "reg-password", "password", "password", "new-password"),
        rx.el.p(f"De {PASSWORD_MIN} a {PASSWORD_MAX} caracteres.", class_name="pl-kick"),
        _campo("Repite la contraseña", "reg-password2", "password2", "password", "new-password"),
        _mensajes(),
        _boton("Crear cuenta", "Creando…"),
    )
    return _pagina(_caja(
        "Cuenta nueva", "Crea tu cuenta",
        rx.cond(
            ~CuentaState.registro_abierto,
            rx.el.p("El registro está cerrado: pide a un administrador que te cree la cuenta.", class_name="pl-err"),
            rx.cond(CuentaState.hecho, rx.fragment(_mensajes(), _enlace("Ir a entrar", "/login")), formulario),
        ),
        rx.el.p("Tu cuenta nueva será de solo lectura hasta que un administrador te cambie el rol.", class_name="pl-kick"),
        _enlace("Ya tengo cuenta", "/login"),
    ))


# ---------------------------------------------------------------- recuperar y restablecer

@rx.page(route="/recuperar", title="Recuperar contraseña · Demeter", on_load=CuentaState.abrir_recuperar)
def recuperar() -> rx.Component:
    formulario = _form(
        CuentaState.pedir_recuperacion,
        _campo("Correo de tu cuenta", "rec-email", "email", "email", "email"),
        _mensajes(),
        _boton("Enviarme el enlace", "Enviando…"),
    )
    return _pagina(_caja(
        "Recuperar acceso", "¿Olvidaste tu contraseña?",
        rx.el.p("Escribe el correo de tu cuenta y te enviamos un enlace para elegir otra (vale 1 hora).", class_name="pl-kick"),
        rx.cond(CuentaState.hecho, _mensajes(), formulario),
        _enlace("Volver a entrar", "/login"),
    ))


@rx.page(route="/restablecer", title="Nueva contraseña · Demeter", on_load=CuentaState.abrir)
def restablecer() -> rx.Component:
    formulario = _form(
        CuentaState.restablecer,
        _campo("Contraseña nueva", "res-password", "password", "password", "new-password"),
        _campo("Repite la contraseña", "res-password2", "password2", "password", "new-password"),
        _mensajes(),
        _boton("Cambiar contraseña", "Guardando…"),
    )
    return _pagina(_caja(
        "Recuperar acceso", "Elige una contraseña nueva",
        rx.cond(CuentaState.hecho, rx.fragment(_mensajes(), _enlace("Entrar", "/login")), formulario),
        rx.cond(CuentaState.error != "", _enlace("Pedir otro enlace", "/recuperar")),
    ))


# ---------------------------------------------------------------- verificar y confirmar el correo

@rx.page(route="/verificar", title="Verificar correo · Demeter", on_load=CuentaState.verificar_correo)
def verificar() -> rx.Component:
    """Con ``?token=`` verifica solo y te lleva al panel. Sin él (o con un enlace caducado), ofrece reenviarlo."""
    reenviar = _form(
        CuentaState.reenviar_verificacion,
        _campo("Correo con el que te registraste", "ver-email", "email", "email", "email"),
        _boton("Enviarme otro enlace", "Enviando…"),
    )
    return _pagina(_caja(
        "Tu correo", "Verifica tu correo",
        rx.cond(CuentaState.loading, rx.el.p("Comprobando el enlace…", class_name="pl-kick", role="status")),
        _mensajes(),
        rx.cond(CuentaState.hecho & (CuentaState.error == ""), rx.fragment(), reenviar),
        _enlace("Volver a entrar", "/login"),
    ))


@rx.page(route="/confirmar-correo", title="Confirmar correo · Demeter", on_load=CuentaState.confirmar_cambio_correo)
def confirmar_correo() -> rx.Component:
    return _pagina(_caja(
        "Tu cuenta", "Confirmar correo nuevo",
        rx.cond(CuentaState.loading, rx.el.p("Comprobando el enlace…", class_name="pl-kick", role="status")),
        _mensajes(),
        _enlace("Ir a entrar", "/login"),
    ))


# ---------------------------------------------------------------- mi cuenta

@rx.page(route="/cuenta", title="Mi cuenta · Demeter", on_load=CuentaState.abrir_cuenta)
def cuenta() -> rx.Component:
    datos = _form(
        CuentaState.guardar_perfil,
        _campo("Usuario", "cta-username", "username", auto="username", default_value=CuentaState.perfil_usuario),
        _campo("Correo", "cta-email", "email", "email", "email", default_value=CuentaState.perfil_correo),
        rx.cond(
            CuentaState.correo_pendiente,
            rx.el.p("Falta confirmar el correo nuevo: abre el enlace que te hemos enviado.", class_name="pl-kick"),
        ),
        rx.cond(~CuentaState.perfil_verificado, rx.el.p("Tu correo aún no está verificado.", class_name="pl-err")),
        _boton("Guardar cambios", "Guardando…"),
    )
    clave = _form(
        CuentaState.cambiar_password,
        _campo("Contraseña actual", "cta-actual", "actual", "password", "current-password"),
        _campo("Contraseña nueva", "cta-password", "password", "password", "new-password"),
        _campo("Repite la contraseña nueva", "cta-password2", "password2", "password", "new-password"),
        _boton("Cambiar contraseña", "Guardando…"),
    )
    baja = _form(
        CuentaState.eliminar_cuenta,
        rx.el.p("Esto borra tu cuenta para siempre. Para confirmarlo, escribe tu contraseña.", class_name="pl-kick"),
        _campo("Contraseña", "cta-baja", "password", "password", "current-password"),
        rx.el.button("Eliminar mi cuenta", type="submit", disabled=CuentaState.loading, class_name="pl4__btn"),
    )
    return _pagina(
        _caja(
            "Mi cuenta", "Tus datos",
            rx.el.p(
                CuentaState.perfil_usuario, " · rol: ", CuentaState.perfil_rol, class_name="pl-kick", id="cta-resumen",
            ),
            _mensajes(),
            datos,
            rx.el.h2("Cambiar contraseña", class_name="pl-kick"),
            clave,
            rx.el.h2("Eliminar cuenta", class_name="pl-kick"),
            baja,
            _enlace("Cerrar sesión", "/salir"),
        ),
        barra="app", activa="/ajustes",
    )
