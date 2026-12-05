"""``/grupos``: mis grupos y crear uno. Toda la lógica está en ``GruposState``.

Reutiliza las hojas de «Usuarios» (lista y chips) y de «Mi cuenta» (tarjetas, campos y mensajes): no hay CSS propio.
"""

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout
from demeter.despliegue import ruta
from demeter.state.auth import AuthState
from demeter.state.grupos import GruposState as S


def _fila(g) -> rx.Component:
    return rx.el.li(
        rx.el.div(rx.el.strong(g["nombre"]), class_name="us-nombre"),
        rx.el.span(g["rol"], class_name="us-chip"),
        rx.el.div(
            rx.el.button("Abrir", type="button", on_click=S.abrir(g["id"]), class_name="pill pill--s"),
            class_name="us-acc",
        ),
        class_name="us-fila",
    )


def _miembro(m) -> rx.Component:
    return rx.el.li(
        rx.el.div(
            rx.el.strong(m["username"]),
            rx.cond(m["email"] != "", rx.el.div(rx.el.span(m["email"]), class_name="us-correo")),
            class_name="us-info",
        ),
        rx.el.span(m["rol"], class_name="us-chip"),
        rx.el.div(class_name="us-acc"),
        class_name="us-fila",
    )


def _detalle() -> rx.Component:
    return rx.cond(
        S.grupo_id > 0,
        rx.el.section(
            rx.cond(
                S.error_grupo != "",
                rx.el.p(S.error_grupo, class_name="cu-err", role="alert"),
                rx.fragment(
                    rx.el.h2(S.grupo["nombre"], rx.el.span(S.grupo["rol"], class_name="us-chip")),
                    rx.el.p("Miembros", class_name="cu-help"),
                    rx.el.ul(rx.foreach(S.miembros, _miembro), class_name="us-lista"),
                ),
            ),
            rx.el.button("Cerrar", type="button", on_click=S.cerrar, class_name="pill pill--s"),
            class_name="cu-card",
        ),
    )


def _crear() -> rx.Component:
    return rx.el.section(
        rx.el.h2("Crear grupo"),
        rx.el.form(
            rx.el.div(
                rx.el.label("Nombre del grupo", html_for="gr-nombre"),
                rx.el.input(id="gr-nombre", name="nombre", type="text", max_length=100, auto_complete="off"),
                class_name="cu-field",
            ),
            rx.el.button(rx.cond(S.ocupado, "Creando…", "Crear grupo"), type="submit", disabled=S.ocupado,
                         class_name="pill pill--ink cu-btn"),
            on_submit=S.crear, reset_on_submit=True, class_name="cu-form", no_validate=True,
        ),
        class_name="cu-card",
    )


def _contenido() -> rx.Component:
    return rx.fragment(
        rx.el.header(
            rx.el.div(
                rx.el.h1("Grupos"),
                rx.el.p("Con quién compartes fincas y qué puedes hacer en cada grupo.", class_name="pd-cab__lugar"),
            ),
            class_name="pd-cab",
        ),
        rx.cond(S.error != "", rx.el.div(rx.el.p(S.error, class_name="cu-err", role="alert"), class_name="cu-msg")),
        rx.el.section(
            rx.el.h2("Mis grupos"),
            rx.cond(
                S.cargando,
                rx.el.p("Cargando grupos…", class_name="cu-help"),
                rx.cond(
                    S.grupos.length() > 0,
                    rx.el.ul(rx.foreach(S.grupos, _fila), class_name="us-lista"),
                    rx.el.p("Aún no estás en ningún grupo. Crea uno o pide a alguien que te invite.", class_name="cu-help"),
                ),
            ),
            class_name="cu-card",
        ),
        _detalle(),
        _crear(),
    )


@rx.page(route="/grupos", title="Grupos · Demeter", on_load=[AuthState.require_login, S.cargar])
def grupos() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=ruta("/app/parcela.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/cuenta.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/usuarios.css")),
        rx.el.main(
            rx.el.section(rx.el.div(_contenido(), class_name="page__in pd cu"), class_name="page page--top"),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-grupos datos-reales", scripts=("mascota.js",)),
        activa="/grupos",
    )
