"""``/unirse?codigo=…``: acepta una invitación a un grupo. Toda la lógica está en ``UnirseState``.

Reutiliza las hojas de «Mi cuenta» (tarjeta y mensajes): no hay CSS propio.
"""

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout, volver
from demeter.despliegue import ruta
from demeter.state.auth import AuthState
from demeter.state.grupos import UnirseState as S


def _contenido() -> rx.Component:
    return rx.fragment(
        volver(),
        rx.el.header(rx.el.h1("Unirse a un grupo"), class_name="pd-cab"),
        rx.el.section(
            rx.cond(
                S.mensaje == "",
                rx.el.p("Uniéndote al grupo…", class_name="cu-help", role="status", aria_live="polite"),
                rx.el.div(
                    rx.el.p(S.mensaje, class_name="cu-err", role="alert"),
                    rx.cond(S.enlace != "", rx.el.a(S.texto_enlace, href=S.enlace, class_name="pill pill--s")),
                ),
            ),
            class_name="cu-card",
        ),
    )


@rx.page(route="/unirse", title="Unirse a un grupo · Demeter", on_load=[AuthState.require_login, S.aceptar])
def unirse() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=ruta("/app/parcela.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/cuenta.css")),
        rx.el.main(
            rx.el.section(rx.el.div(_contenido(), class_name="page__in pd cu"), class_name="page page--top"),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-grupos datos-reales", scripts=("mascota.js",)),
        activa="/grupos",
    )
