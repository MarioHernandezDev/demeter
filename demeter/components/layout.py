"""``layout()``: el marco común de todas las páginas (C2, issue #29).

Reproduce la barra y las pestañas del prototipo «Demeter web completa con
Demetreo griego», pero en Reflex, para que la sesión, el contador de alertas y la
sección activa salgan del estado y no de HTML fijo:

- ``barra="app"`` (páginas con sesión): el logo (lleva a /parcelas, la vista principal; al panel
  se entra eligiendo una parcela), la campana de Alertas, el engranaje de Ajustes, el usuario y
  «Salir». En móvil (≤ 760 px, ``assets/proto/app.css``) los dos iconos pasan a una píldora abajo.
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
    Seccion("/alertas", "Alertas", "bell"),
    Seccion("/ajustes", "Ajustes", "settings"),
)

# Enlaces de la barra de la portada. «Panel» baja a su sección de la portada; el resto
# lleva a la app (sin sesión, require_login manda antes al login y luego vuelve) o fuera.
# Documentación de la API: junto a la API, donde esté (en local :8000; en el servidor /sites/demeter/docs).
API_DOCS = f"{rx.config.get_config().api_url.rstrip('/')}/docs"
REPO = "https://github.com/MarioHernandezDev/demeter"
ANCLAS_PORTADA: tuple[tuple[str, str], ...] = (
    ("#panel", "Panel"),
    ("/parcelas", "Cultivos"),
    (API_DOCS, "API"),
    (REPO, "Código"),
)


def _enlace_portada(href: str, texto: str) -> rx.Component:
    """Los enlaces externos (API, GitHub) se abren en otra pestaña."""
    fuera = href.startswith("http")
    return rx.el.a(texto, href=href, **({"target": "_blank", "rel": "noopener"} if fuera else {}))


def _marca(href: str = "/") -> rx.Component:
    logos = [rx.el.img(src=ruta(f"/marca/logo-{c}.png"), alt="", class_name=f"bar__marca bar__marca--{c}") for c in ("negro", "blanco")]
    return rx.el.a(*logos, "Demeter", href=href, class_name="bar__logo")


def volver(href: str = "/parcelas", texto: str = "Volver al mapa", cta: bool = False) -> rx.Component:
    """«← Volver al mapa» al principio de cada vista: el mapa de parcelas es la vista principal.

    ``cta``: botón lleno (``pill--ink``), para donde el enlace discreto se pierde (el panel)."""
    if cta:
        return rx.el.a(rx.icon("arrow-left", size=16, aria_hidden="true"), texto, href=href, view_transition=True,
                       data_dm_vt="", class_name="pill pill--ink pill--s dm-volver--cta")
    return rx.el.a(rx.el.span(rx.icon("arrow-left", size=16, aria_hidden="true"), class_name="dm-volver__i"),
                   texto, href=href, view_transition=True, data_dm_vt="", class_name="dm-volver")


def _enlace(s: Seccion, activa: str) -> rx.Component:
    hijos: list = [rx.icon(s.icono, size=22, aria_hidden="true")]
    if s.ruta == "/alertas":
        # Los scripts del prototipo leen y actualizan [data-unread]; por eso se pinta
        # siempre, vacío cuando no hay alertas.
        hijos.append(rx.el.b(UIState.texto_alertas, data_unread=""))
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
        rx.el.nav(*[_enlace_portada(h, t) for h, t in ANCLAS_PORTADA], class_name="bar__nav", aria_label="Principal"),
        boton_tema(),
        rx.el.button("Ver el panel en vivo", type="button", on_click=AuthState.ir_al_panel, class_name="bar__cta"),
    ]


def _barra_acceso() -> list[rx.Component]:
    return [_marca(), boton_tema(), rx.el.a("Volver al inicio", href="/", class_name="bar__cta bar__cta--ghost")]


# Pantallas que no tienen pestaña propia y cuelgan de otra sección: en las pestañas de móvil (que solo
# tienen cuatro) se marca esa. «Usuarios» y «Mi cuenta» salen de Ajustes.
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
