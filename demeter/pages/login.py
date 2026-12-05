"""``/login``: acceso con fondo «Aurora» y Demetreo (C3 #30).

Diseño elegido en el prototipo «Login Demeter» (variante Aurora):

- Fondo WebGL con la paleta de Demeter y la palabra «Demeter» gigante detrás.
- Caja de cristal centrada con el formulario.
- Demetreo llega corriendo, se sienta sobre la caja, sigue con los ojos lo que escribes en
  «Usuario» y se tapa los ojos al escribir la contraseña (con «Mostrar» espía con uno).

El formulario es Reflex: envía a ``AuthState.login`` y pinta ``AuthState.error``. Demetreo y
el fondo son solo decoración (``aria-hidden``) y viven en ``assets/login/``; el estado real
del formulario lo anuncia el ``<p role="alert">`` del error.
"""

import os
from functools import lru_cache
from pathlib import Path

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout
from demeter.state.auth import AuthState
from demeter.despliegue import ruta

SVG_DEMETREO = Path(__file__).resolve().parent.parent / "components" / "demetreo_login.svg"
FOTOGRAMAS = 6  # assets/login/img/demetreo-1..6.webp: la llegada corriendo


@lru_cache(maxsize=None)
def _svg_demetreo() -> str:
    """El Demetreo vivo del login (SVG). Sus ojos, manos y boca los mueve ``demetreo.js``."""
    return SVG_DEMETREO.read_text(encoding="utf-8")


def _demetreo(saludo: str = "¡Hola! Listo para entrar") -> list[rx.Component]:
    """Bocadillo + Demetreo + los fotogramas de su llegada."""
    llegada = rx.el.div(
        rx.el.span(class_name="pl4__shade"),
        rx.el.div(
            *[
                rx.el.img(
                    src=ruta(f"/login/img/demetreo-{n}.webp"),
                    alt="",
                    width="280",
                    height="330",
                    class_name=f"pl4__f pl4__f{n}",
                )
                for n in range(1, FOTOGRAMAS + 1)
            ],
            class_name="pl4__run",
        ),
        class_name="pl4__runway",
    )
    return [
        # Lo que dice Demetreo lo escribe el JS (decorativo).
        rx.el.div(
            rx.el.span(saludo, id="av-bubble-text"),
            id="av-bubble",
            class_name="pl4__bubble",
            aria_hidden="true",
        ),
        rx.el.div(rx.html(_svg_demetreo()), llegada, id="av-wrap", class_name="pl4__av", aria_hidden="true"),
    ]


def _campo(etiqueta: str, para: str, input_: rx.Component, *extra: rx.Component) -> rx.Component:
    return rx.el.div(
        rx.el.label(etiqueta, html_for=para, class_name="pl-label"),
        rx.el.div(input_, *extra, class_name="pl-control"),
        class_name="pl-field",
    )


def _formulario() -> rx.Component:
    # Con error, los dos campos se marcan como inválidos (borde y lectores de pantalla).
    invalido = rx.cond(AuthState.error != "", "true", "false")
    usuario = rx.el.input(
        id="pl4-username",
        name="username",
        auto_complete="username",
        # En modo demo el usuario de prueba ya viene escrito; fuera de él, el campo sale vacío.
        default_value="tecnico" if modo_demo() else "",
        spell_check=False,
        auto_capitalize="none",
        aria_invalid=invalido,
        aria_describedby="pl4-err",
        class_name="pl-input",
    )
    contrasena = rx.el.input(
        id="pl4-password",
        name="password",
        type="password",
        auto_complete="current-password",
        aria_invalid=invalido,
        aria_describedby="pl4-err",
        class_name="pl-input",
    )
    # «Mostrar» lo gestiona demetreo.js: cambia el tipo del campo y la pose de Demetreo.
    mostrar = rx.el.button(
        "Mostrar",
        type="button",
        id="pl4-ojo",
        aria_pressed="false",
        aria_controls="pl4-password",
        class_name="pl4__ojo",
    )
    return rx.el.form(
        _campo("Usuario", "pl4-username", usuario),
        _campo("Contraseña", "pl4-password", contrasena, mostrar),
        rx.el.p(AuthState.error, id="pl4-err", class_name="pl-err", role="alert"),
        rx.el.button(
            rx.cond(AuthState.loading, "Entrando…", "Entrar"),
            type="submit",
            disabled=AuthState.loading,
            class_name="pl4__btn",
        ),
        # Si falta verificar el correo (403 de la API), el camino para pedir otro enlace está aquí mismo.
        rx.cond(
            AuthState.error.contains("verificar"),
            rx.el.a("Reenviar el correo de verificación", href="/verificar", class_name="pl4__link"),
        ),
        # Crear cuenta es una acción de verdad (botón secundario); olvidar la contraseña, un enlace discreto.
        # Las dos salidas en una sola fila (el botón secundario y el enlace), para no alargar la caja.
        rx.el.div(
            rx.el.a("Crear cuenta", href="/registro", class_name="pl4__ghost"),
            rx.el.a("¿Has olvidado tu contraseña?", href="/recuperar", class_name="pl4__link"),
            class_name="pl4__alt",
        ),
        on_submit=AuthState.login,
        class_name="pl4__form",
        no_validate=True,
    )


def acceso(kicker: str, titulo: rx.Component, *cuerpo: rx.Component, saludo: str = "¡Hola! Listo para entrar",
           pie: rx.Component | None = None, caja: int = 460) -> rx.Component:
    """La escena de acceso completa: fondo Aurora, Demetreo y la caja de cristal con ``cuerpo`` dentro.

    La usan ``/login`` y las pantallas de cuenta (``demeter/pages/cuenta.py``), para que registrarse o recuperar
    la contraseña tengan el mismo aspecto que entrar. Demetreo mira por los campos ``pl4-username`` y
    ``pl4-password`` y comenta el ``<p id="pl4-err">`` si existen; ninguno es obligatorio.

    ``caja`` es el alto aproximado (en px, en escritorio) de la caja de esa pantalla. El CSS lo usa para decidir qué tan
    grande puede ser el aguacate y cuánto puede subir el panel sin que su salto quede por detrás de la barra: una caja
    alta (el registro) deja menos sitio que una baja (confirmar el correo). Si cambia la caja, se actualiza aquí y se
    añade el valor a la lista de ``pl-caja-N`` de ``assets/login/login.css``.
    """
    return layout(
        rx.el.link(rel="stylesheet", href=ruta("/proto/proto.css")),
        rx.el.link(rel="stylesheet", href=ruta("/login/login.css")),
        rx.el.main(
            rx.el.section(
                rx.el.div(rx.el.span("Demeter", class_name="pl4__big"), class_name="pl4__deco", aria_hidden="true"),
                rx.el.canvas(class_name="pl4__fx", aria_hidden="true"),
                rx.el.div(
                    *_demetreo(saludo),
                    rx.el.div(
                        rx.el.div(
                            rx.el.p(kicker, class_name="pl-kick"),
                            titulo,
                            *cuerpo,
                            class_name="pl4__body",
                        ),
                        pie if pie is not None else rx.fragment(),
                        class_name="pl4__box",
                    ),
                    class_name="pl4__right",
                ),
                class_name="pl4",
            ),
            # ``pl-caja-N``: el alto de la caja de esta pantalla (ver login.css). Va en una clase y no en un estilo en
            # línea porque el script del fondo reescribe el atributo ``style`` de este elemento.
            class_name=f"pl-login pl-caja-{caja}",
            id="top",
        ),
        prototipo.preparar("p-login", niebla=False, scripts=()),
        # Scripts de la decoración, como módulos (?v= para que se ejecuten de nuevo al volver).
        rx.el.div(
            hidden=True,
            on_mount=rx.call_script(
                "(() => { const v = Date.now();"
                f" import('{ruta('/login/fondo.js')}?v=' + v); import('{ruta('/login/demetreo.js')}?v=' + v); }})()"
            ),
        ),
        barra="acceso",
    )


def modo_demo() -> bool:
    """¿Está activado el modo demo (``DEMETER_DEMO=1``)? Apagado por defecto: solo entonces el login enseña la cuenta de prueba.

    Se lee al compilar la página, igual que el resto de ``DEMETER_*`` (ver ``.env.example``).
    """
    return os.environ.get("DEMETER_DEMO", "0").strip().lower() in ("1", "true", "yes", "si", "sí", "on")


def _pie_demo() -> rx.Component | None:
    """La franja «Demo: tecnico / demo1234» o nada: apagado no se pinta ni el contenedor (sin franja vacía)."""
    if not modo_demo():
        return None
    return rx.el.div(rx.el.span("Demo: tecnico / demo1234", class_name="pl4__demo"), class_name="pl4__dash")


@rx.page(route="/login", title="Entrar · Demeter", on_load=AuthState.redirect_if_logged_in)
def login() -> rx.Component:
    return acceso(
        "Acceso · técnicos y agricultores",
        rx.el.h1("Entra a ", rx.el.em("tu panel."), class_name="pl4__h"),
        _formulario(),
        pie=_pie_demo(),
        # Con la franja «Demo: …» la caja mide ~465 px; sin ella (lo normal), ~425.
        caja=465 if modo_demo() else 425,
    )


@rx.page(route="/salir", title="Saliendo · Demeter", on_load=AuthState.logout)
def salir() -> rx.Component:
    """``/salir``: cierra la sesión y vuelve al login.

    Existe para los enlaces HTML de las plantillas (p. ej. «Cerrar sesión» en Ajustes),
    que no pueden llamar a ``AuthState.logout`` directamente.
    """
    return rx.el.p("Cerrando sesión…", class_name="pl-kick")

