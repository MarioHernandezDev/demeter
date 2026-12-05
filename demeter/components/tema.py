"""Modo oscuro y pantalla de carga: el botón sol/luna de la barra y lo que va en el ``<head>``.

- El estado es el modo de color de Reflex (clase ``dark``/``light`` en ``<html>`` y
  ``localStorage.theme``); su script del ``<head>`` lo aplica antes de pintar.
- ``assets/proto/tema.js`` hace el cambio con una mancha de tinta que sale del botón y se
  extiende deshaciéndose en vetas y humo (campo en WebGL2 + View Transitions + filtro SVG);
  ``assets/proto/tema.css`` tiene el botón y la paleta oscura.
"""

from __future__ import annotations

import math
from pathlib import Path

import reflex as rx

from demeter import theme
from demeter.despliegue import ruta

HOJA = "/proto/tema.css"
SCRIPT = "/proto/tema.js"
S = rx.el.svg  # elementos SVG (mask, circle, line…)


# Hojas de estilo de todas las pantallas. Cada página sigue enlazando las suyas, pero además van todas en el
# <head> desde el principio: así, al cambiar de pestaña, la página nueva ya tiene sus estilos y no se ve un instante
# sin ellos (HTML en blanco con el dibujo de Demetreo gigante). Todas están acotadas a su pantalla (.parc, .cu-,
# body.p-login…), salvo app.css, que solo se activa en las pantallas con sesión (ver _APP_CSS).
_ASSETS = Path(__file__).resolve().parent.parent.parent / "assets"
HOJAS_PANTALLAS = tuple(
    h for h in (
        *dict.fromkeys((*theme.HOJAS_PORTADA, *theme.HOJAS_APP)),
        "/login/login.css",
        "/parcelas/parcelas.css", "/parcelas/mapa.css", "/parcelas/movimiento.css",
        "/ajustes/ajustes.css", "/alertas/alertas.css",
        "/app/parcela.css", "/app/cuenta.css", "/app/usuarios.css", "/app/datos.css", "/app/chatbot.css", "/app/cultivos.css",
        "/gemelo/nueva.css",
    )
    if (_ASSETS / h.lstrip("/")).is_file()
)
# app.css tiene reglas de la barra sin acotar que cambiarían la portada y el login: en el <head> va con
# media="not all" (se descarga pero no se aplica) y carga.js la enciende en las pantallas con sesión.
_APP_CSS = "/proto/app.css"


def _hoja_global(href: str) -> rx.Component:
    if href == _APP_CSS:
        return rx.el.link(rel="stylesheet", href=ruta(href), media="not all", id="dm-app-css")
    return rx.el.link(rel="stylesheet", href=ruta(href))


def url_api() -> str:
    """Dirección base de la API; en Docker va en el mismo puerto."""
    return rx.config.get_config().api_url.rstrip("/")


def url_docs() -> str:
    """Documentación de la API (OpenAPI)."""
    return f"{url_api()}/docs"


def cabeza() -> list[rx.Component]:
    """Para ``head_components`` de la app (en todas las páginas): tema y pantalla de carga.

    La pantalla de carga (el aguacate que gira, ``assets/proto/carga.css``) es CSS puro y se ve
    desde el primer pintado; ``carga.js`` la quita cuando la página está lista.
    """
    return [
        # El nginx del servidor manda «Referrer-Policy: same-origin»: el navegador no envía Referer a
        # otros dominios y OpenStreetMap bloquea (403) los mosaicos sin él. Con esto se envía solo el
        # origen (https://demeter...), que es lo que pide su política de uso.
        rx.el.meta(name="referrer", content="strict-origin-when-cross-origin"),
        rx.el.meta(name="demeter-api", content=url_docs()),  # lo lee fin.js (sección API de la portada)
        rx.el.link(rel="stylesheet", href=ruta(HOJA)),
        rx.el.link(rel="stylesheet", href=ruta("/proto/carga.css")),
        *[_hoja_global(h) for h in HOJAS_PANTALLAS],
        rx.el.link(rel="preload", href=ruta("/proto/img/carga/aguacate-frente.svg"), custom_attrs={"as": "image"}),
        rx.el.link(rel="preload", href=ruta("/proto/img/carga/aguacate-dorso.svg"), custom_attrs={"as": "image"}),
        rx.el.script(src=ruta(SCRIPT), defer=True),
        rx.el.script(src=ruta("/proto/carga.js"), defer=True),
    ]


def _rayo(k: int) -> rx.Component:
    a = k * math.pi / 4
    c, s = math.cos(a), math.sin(a)
    return S.line(x1=f"{12 + 8 * c:.2f}", y1=f"{12 + 8 * s:.2f}", x2=f"{12 + 10.5 * c:.2f}", y2=f"{12 + 10.5 * s:.2f}")


def _icono() -> rx.Component:
    """Sol que se vuelve luna: el «bocado» de la máscara entra en el disco y los rayos se recogen."""
    return S(
        S.mask(
            S.rect(x="0", y="0", width="24", height="24", fill="#fff"),
            S.circle(class_name="tema__bocado", cx="30", cy="-6", r="8", fill="#000"),
            id="dm-tema-mascara",
        ),
        S.circle(class_name="tema__astro", cx="12", cy="12", r="5", fill="currentColor", mask="url(#dm-tema-mascara)"),
        S.g(
            *[_rayo(k) for k in range(8)],
            class_name="tema__rayos",
            stroke="currentColor",
            stroke_width="2",
            stroke_linecap="round",
        ),
        view_box="0 0 24 24",
        class_name="tema__ico",
        aria_hidden="true",
    )


def boton_tema() -> rx.Component:
    """Botón de la barra que cambia entre claro y oscuro (lo maneja ``tema.js``)."""
    return rx.el.button(
        _icono(),
        type="button",
        class_name="bar__tema",
        data_tema="",
        aria_label="Cambiar entre modo claro y oscuro",
        title="Modo claro / oscuro",
    )
