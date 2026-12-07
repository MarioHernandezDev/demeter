"""``layout()``: el marco común de todas las páginas (C2, issue #29).

Reproduce la barra y las pestañas del prototipo «Demeter web completa con
Demetreo griego», pero en Reflex, para que la sesión, el contador de alertas y la
sección activa salgan del estado y no de HTML fijo:

- ``barra="app"`` (páginas con sesión): el logo (lleva a /parcelas, la vista principal; al panel
  se entra eligiendo una parcela), los iconos de Grupos, Alertas (campana) y Ajustes (engranaje),
  el usuario y «Salir». En móvil (≤ 760 px, ``assets/proto/app.css``) los tres iconos pasan a una píldora abajo.
- ``barra="portada"`` (``/``): los anclajes de la portada y «Ver el panel en vivo».
- ``barra="acceso"`` (``/login`` y la 404): solo la marca y «Volver al inicio».

Uso::

    @rx.page(route="/parcelas", on_load=AuthState.require_login)
    def parcelas() -> rx.Component:
        return layout(contenido, activa="/parcelas")
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import reflex as rx

from demeter.components.chatbot import RUTAS_CHAT, chat_flotante
from demeter.components.tema import boton_tema
from demeter.despliegue import ruta
from demeter.state.auth import AuthState
from demeter.state.avisos import AvisosState
from demeter.state.ui import UIState

Barra = Literal["app", "portada", "acceso"]


@dataclass(frozen=True)
class Seccion:
    """Una entrada de la navegación."""

    ruta: str
    texto: str
    icono: str  # nombre de lucide para rx.icon


SECCIONES: tuple[Seccion, ...] = (
    Seccion("/grupos", "Grupos", "users"),
    Seccion("/alertas", "Alertas", "bell"),
    Seccion("/ajustes", "Ajustes", "settings"),
)

# Enlaces de la barra de la portada. «Gemelo» y «API» bajan a su sección; Panel y Parcelas llevan a la app
# (sin sesión, require_login manda antes al login y luego vuelve) y «Código» sale a GitHub.
REPO = "https://github.com/MarioHernandezDev/demeter"
ANCLAS_PORTADA: tuple[tuple[str, str], ...] = (
    ("/dashboard", "Panel"),
    ("/parcelas", "Parcelas"),  # «Cultivos» es /parcelas/cultivos (#228)
    ("#gemelo", "Gemelo"),
    ("#api", "API"),
    (REPO, "Código"),
)


def _enlace_portada(href: str, texto: str) -> rx.Component:
    """Los enlaces externos (API, GitHub) se abren en otra pestaña."""
    fuera = href.startswith("http")
    return rx.el.a(texto, href=href, **({"target": "_blank", "rel": "noopener"} if fuera else {}))


def _marca(href: str = "/") -> rx.Component:
    logos = [rx.el.img(src=ruta(f"/marca/logo-{c}.png"), alt="", class_name=f"bar__marca bar__marca--{c}") for c in ("negro", "blanco")]
    return rx.el.a(*logos, "Demeter", href=href, class_name="bar__logo")


def volver(href: str = "/parcelas", texto: str = "Volver al mapa") -> rx.Component:
    """«← Volver al mapa» al principio de cada vista: el mapa de parcelas es la vista principal."""
    return rx.el.a(rx.el.span(rx.icon("arrow-left", size=16, aria_hidden="true"), class_name="dm-volver__i"),
                   texto, href=href, view_transition=True, data_dm_vt="", class_name="dm-volver")


def _enlace(s: Seccion, activa: str) -> rx.Component:
    hijos: list = [rx.icon(s.icono, size=22, aria_hidden="true")]
    if s.ruta == "/alertas":
        # Los scripts del prototipo leen y actualizan [data-unread]; por eso se pinta
        # siempre, vacío cuando no hay alertas.
        hijos.append(rx.el.b(UIState.texto_alertas, data_unread=""))
    if s.ruta == "/grupos":
        hijos.append(rx.el.b(UIState.texto_invitaciones))  # invitaciones recibidas sin contestar
    # view_transition: React Router cambia de página dentro de document.startViewTransition, y carga.css
    # anima el cambio (la pastilla de la sección activa se desliza y la página nueva entra enfocándose).
    return rx.el.a(*hijos, href=s.ruta, aria_current="page" if s.ruta == activa else None, view_transition=True,
                   data_dm_vt="", aria_label=s.texto, title=s.texto, class_name="nav__icono")


def _barra_app(activa: str) -> list[rx.Component]:
    return [
        _marca("/parcelas"),
        rx.el.nav(
            *[_enlace(s, activa) for s in SECCIONES],
            # Solo la ve un admin (la API lo exige igualmente). En móvil se llega desde «Mi cuenta».
            rx.cond(AuthState.is_admin, rx.el.a("Usuarios", href="/usuarios", aria_current="page" if activa == "/usuarios" else None,
                                                view_transition=True, data_dm_vt="")),
            class_name="bar__nav", aria_label="Secciones",
        ),
        boton_tema(),
        rx.el.a(
            rx.el.span(AuthState.inicial),
            AuthState.username,
            href="/cuenta",
            class_name="bar__user",
            aria_label="Mi cuenta",
        ),
        rx.el.button("Salir", type="button", on_click=AuthState.logout, class_name="bar__cta bar__cta--ghost"),
    ]


def _barra_portada() -> list[rx.Component]:
    return [
        _marca("#top"),
        rx.el.nav(*[_enlace_portada(h, t) for h, t in ANCLAS_PORTADA], class_name="bar__nav bar__nav--portada", aria_label="Principal"),
        # Menú para móvil y tableta estrecha (el CSS lo muestra solo por debajo de 900 px). Sin JS de estado:
        # un <details>; el on_click (script de cliente, sin ir al servidor) lo cierra al pulsar un enlace (los anclas no recargan la página).
        rx.el.details(
            rx.el.summary(rx.el.span(class_name="bar__burger", aria_hidden="true"), aria_label="Menú", class_name="bar__menu-btn"),
            rx.el.nav(*[_enlace_portada(h, t) for h, t in ANCLAS_PORTADA], class_name="bar__menu-lista", aria_label="Menú",
                      on_click=rx.call_script("document.querySelector('.bar__menu')?.removeAttribute('open')")),
            class_name="bar__menu",
        ),
        boton_tema(),
        # Dos textos y el CSS enseña uno: «Ver el panel» en móvil, «Ver el panel en vivo» en el resto.
        rx.el.button(
            "Ver el panel", rx.el.span(" en vivo", class_name="bar__cta-extra"),  # espacio duro: el botón es flex y se come el normal
            type="button", on_click=AuthState.ir_al_panel, class_name="bar__cta",
        ),
    ]


def _barra_acceso() -> list[rx.Component]:
    return [_marca(), boton_tema(), rx.el.a("Volver al inicio", href="/", class_name="bar__cta bar__cta--ghost")]


# Pantallas que no tienen pestaña propia y cuelgan de otra sección: en las pestañas de móvil (que solo
# tienen cinco) se marca esa. «Usuarios» y «Mi cuenta» salen de Ajustes.
PESTANA_DE = {"/usuarios": "/ajustes", "/cuenta": "/ajustes"}


def _aviso_real() -> rx.Component:
    """Nodo oculto con la última alerta nueva de la API (``AvisosState``): ``mascota.js`` lo vigila y, cuando cambia
    ``data-id``, Demetreo se asoma con ella. Al montarse arranca la vigilancia (una por pestaña)."""
    a = AvisosState
    return rx.el.div(
        hidden=True,
        data_aviso_real="",
        data_id=a.aviso_id,
        data_k=a.aviso_k,
        data_t=a.aviso_t,
        data_s=a.aviso_s,
        data_href=a.aviso_href,
        on_mount=AvisosState.vigilar,
    )


def aviso_conexion() -> rx.Component:
    """Sustituye al aviso de Reflex («Cannot connect to server: websocket error…», en inglés y técnico) (#224).

    Sale tras dos fallos seguidos, como el de Reflex, y se quita solo al volver la conexión.
    """
    from reflex_components_core.core.banner import has_too_many_connection_errors

    return rx.cond(
        has_too_many_connection_errors,
        rx.el.div(
            "Se ha perdido la conexión con el servidor. Reintentando…",
            role="status",
            style={
                "position": "fixed", "top": "calc(var(--dm-barra-alto) + 8px)", "left": "50%",
                "transform": "translateX(-50%)", "z_index": "9999", "max_width": "calc(100vw - 32px)",
                "padding": "10px 18px", "border_radius": "999px", "background": "var(--dm-tinta)",
                "color": "var(--dm-papel)", "font_size": "14px", "text_align": "center",
                "box_shadow": "0 6px 20px rgba(0, 0, 0, .18)",
            },
        ),
    )


def layout(*contenido: rx.Component, activa: str = "", barra: Barra = "app") -> rx.Component:
    """Barra superior + contenido (+ pestañas en móvil en las páginas con sesión).

    Args:
        contenido: el ``<main>`` de la página y lo que vaya detrás.
        activa: ruta de la sección actual (``"/parcelas"``), para ``aria-current``.
        barra: ``"app"``, ``"portada"`` o ``"acceso"`` (ver arriba).
    """
    piezas = {"app": lambda: _barra_app(activa), "portada": _barra_portada, "acceso": _barra_acceso}[barra]()
    # `bar--app`: la barra de la app lleva su estilo en el propio HTML. Las clases del <body> (`app has-tabs`) las pone
    # el script de arranque al montarse la página; hasta entonces (o si tarda, o el servidor no responde) el menú salía en
    # blanco sobre gris claro y no se leía.
    partes = [rx.el.header(*piezas, class_name="bar bar--app" if barra == "app" else "bar"), *contenido]
    if barra == "app":
        partes.append(
            rx.el.nav(*[_enlace(s, PESTANA_DE.get(activa, activa)) for s in SECCIONES], class_name="tabs",
                      aria_label="Secciones")
        )
        partes.append(_aviso_real())
        if activa in RUTAS_CHAT:  # Demetreo flotante: solo en el panel, las parcelas y las alertas
            partes.append(chat_flotante())
    return rx.el.div(*partes, class_name=f"dm-shell dm-shell--{barra}")
