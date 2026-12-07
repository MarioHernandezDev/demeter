"""Contenido del prototipo «Demeter web completa con Demetreo griego» dentro de Reflex.

Mientras cada rama no rehaga su pantalla con componentes Reflex y datos de la API,
la página muestra la maqueta del prototipo tal cual:

- El HTML de cada pantalla está en ``demeter/pages/plantillas/<nombre>.html`` (solo
  el contenido: la barra y las pestañas las pone ``layout()`` en Reflex).
- Estilos, scripts e imágenes están en ``assets/proto/``. Los datos que pintan los
  scripts son de ejemplo (``app.js``) y no salen de la API.

Cuando una rama sustituya su plantilla (p. ej. ``feature/dashboard-graficas`` en el
panel), borra el ``.html`` y deja de llamar a :func:`contenido`.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

import reflex as rx

from demeter import theme
from demeter.components.tema import url_api, url_docs
from demeter.despliegue import ruta

PLANTILLAS = Path(__file__).resolve().parent.parent / "pages" / "plantillas"


def con_prefijo(html: str, base: str | None = None) -> str:
    """Pone el prefijo del servidor (``/sites/demeter``) a los ``href="/…"`` y ``src="/…"`` de un HTML escrito a mano.

    Las plantillas son HTML crudo: Reflex no les reescribe las rutas. Sin ruta base no cambia nada.
    """
    return re.sub(r'\b(href|src|action)="(/[^/"][^"]*|/)"', lambda m: f'{m.group(1)}="{ruta(m.group(2), base)}"', html)


@lru_cache(maxsize=None)
def plantilla(nombre: str) -> str:
    """HTML de una pantalla del prototipo (se lee una vez al compilar)."""
    return con_prefijo((PLANTILLAS / f"{nombre}.html").read_text(encoding="utf-8"))


FINCA_DEMO = PLANTILLAS.parent.parent / "db" / "fincas_demo" / "parcela_por_defecto.json"


@lru_cache(maxsize=None)
def finca_portada() -> str:
    """La Parcela por defecto (contorno, árboles, tuberías, sensores, balsa) para el hero de la portada.

    La portada no puede pedirla a la API (exige sesión): va escrita en la página, dentro de un
    ``<script type="application/json">``; ``</`` se escapa para que el JSON no cierre la etiqueta.
    """
    d = json.loads(FINCA_DEMO.read_text(encoding="utf-8"))
    claves = ("contorno", "zonas", "arboles", "tuberias", "sensores", "deposito")
    return json.dumps({k: d[k] for k in claves}, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def _arranque(clase_body: str, niebla: bool, scripts: tuple[str, ...]) -> str:
    """JavaScript que prepara la página y carga los scripts del prototipo.

    - Pone en ``<body>`` y ``<html>`` las clases que esperan las hojas del prototipo.
    - Carga cada script como módulo y en orden. El ``?v=`` fuerza a ejecutarlo de
      nuevo si Reflex cambia de página sin recargar (p. ej. tras el login).
    - Mientras cargan, ``<html data-dm-scripts>``: la pantalla de carga del aguacate
      (``assets/proto/carga.js``) espera a que se quite.
    - Quita el pie y el aviso de Demetreo de la página anterior (``mascota.js`` los cuelga de
      ``<body>``). Si la página nueva los quiere, ``mascota.js`` los vuelve a poner; si no
      (el login), se quedarían sin estilos y el dibujo saldría a pantalla completa.
    """
    return (
        "(async () => {"
        "const raiz = document.documentElement; raiz.setAttribute('data-dm-scripts', '');"
        "try {"
        "document.querySelectorAll('footer.mf, .mpeek').forEach((n) => n.remove());"
        f"document.body.className = {json.dumps(clase_body)};"
        f"raiz.classList.toggle('is-fog', {json.dumps(niebla)});"
        "const v = Date.now();"
        f"for (const s of {json.dumps(list(scripts))}) {{ await import(`{ruta("/proto")}/${{s}}?v=${{v}}`); }}"
        "} finally { raiz.removeAttribute('data-dm-scripts'); }"
        "})();"
    )


def hojas(app: bool = True) -> list[rx.Component]:
    """``<link>`` a las hojas del prototipo (la portada no usa ``app.css``)."""
    return [rx.el.link(rel="stylesheet", href=ruta(h)) for h in (theme.HOJAS_APP if app else theme.HOJAS_PORTADA)]


def preparar(clase_body: str, niebla: bool = True, scripts: tuple[str, ...] = ("mascota.js",)) -> rx.Component:
    """Elemento invisible que, al montarse, ejecuta :func:`_arranque`."""
    return rx.el.div(
        hidden=True,
        on_mount=rx.call_script(_arranque(clase_body, niebla, scripts)),
    )


def contenido(
    nombre: str,
    clase_body: str,
    niebla: bool = True,
    scripts: tuple[str, ...] = ("app.js", "mascota.js"),
    app: bool = True,
) -> rx.Component:
    """La plantilla ``nombre`` con sus hojas y sus scripts."""
    return rx.fragment(
        *hojas(app),
        rx.html(plantilla(nombre), class_name="proto"),
        preparar(clase_body, niebla, scripts),
    )


def contenido_con_centro(
    nombre: str,
    marcador: str,
    centro: rx.Component,
    clase_body: str,
    niebla: bool = True,
    scripts: tuple[str, ...] = ("app.js", "mascota.js"),
    app: bool = True,
) -> rx.Component:
    """Como :func:`contenido`, pero mete un componente Reflex en el sitio del ``marcador``.

    La plantilla empieza por ``<main id="top">`` y acaba en ``</main>``: el ``<main>`` lo pone
    Reflex y dentro van el HTML de antes del marcador, el componente y el HTML de después.
    """
    # @API_DOCS@ y @API@: la documentación y la base de la API, que no se conocen hasta ejecutar.
    html = plantilla(nombre).strip().replace("@API_DOCS@", url_docs()).replace("@API@", url_api()).replace("@FINCA@", finca_portada())
    apertura, cierre = '<main id="top">', "</main>"
    if not (html.startswith(apertura) and html.endswith(cierre)):
        msg = f"La plantilla {nombre!r} debe ir envuelta en {apertura}…{cierre}"
        raise ValueError(msg)
    cuerpo = html[len(apertura) : -len(cierre)]
    if marcador not in cuerpo:
        msg = f"La plantilla {nombre!r} no tiene el marcador {marcador!r}"
        raise ValueError(msg)
    antes, despues = cuerpo.split(marcador, 1)
    return rx.fragment(
        *hojas(app),
        rx.el.div(rx.el.main(rx.html(antes), centro, rx.html(despues), id="top"), class_name="proto"),
        preparar(clase_body, niebla, scripts),
    )


def contenido_con_pieza_en_seccion(
    nombre: str,
    seccion: str,
    marcador: str,
    pieza: rx.Component,
    clase_body: str,
    niebla: bool = True,
    scripts: tuple[str, ...] = ("app.js", "mascota.js"),
    app: bool = True,
) -> rx.Component:
    """Como :func:`contenido_con_centro`, pero la pieza va al final de la primera sección del ``<main>``.

    La plantilla empieza por ``<main id="top"><section class="{seccion}">`` y el ``marcador`` es lo
    último de esa sección (p. ej. la tarjeta «7 días» dentro de ``section.cmd`` del panel). Reflex
    pone el ``<main>`` y la ``<section>``; el HTML de la maqueta va en bloques con
    ``display: contents`` para que no cuenten en la rejilla ni en las posiciones del CSS.
    """
    html = plantilla(nombre).strip()
    apertura, cierre = '<main id="top">', "</main>"
    abre_seccion, cierra_seccion = f'<section class="{seccion}">', "</section>"
    if not (html.startswith(apertura) and cierre in html):
        msg = f"La plantilla {nombre!r} debe empezar por {apertura} y tener {cierre}"
        raise ValueError(msg)
    # Lo que va tras </main> (p. ej. el aviso ``.toast`` del panel) se queda tras el <main>.
    cuerpo, fuera = html[len(apertura) :].rsplit(cierre, 1)
    cuerpo = cuerpo.strip()
    if not cuerpo.startswith(abre_seccion) or marcador not in cuerpo:
        msg = f"La plantilla {nombre!r} debe empezar por {abre_seccion} y tener el marcador {marcador!r}"
        raise ValueError(msg)
    dentro, despues = cuerpo[len(abre_seccion) :].split(marcador, 1)
    despues = despues.strip()
    if not despues.startswith(cierra_seccion):
        msg = f"En {nombre!r} el marcador {marcador!r} debe ser lo último de {abre_seccion}"
        raise ValueError(msg)
    sin_caja = {"display": "contents"}
    return rx.fragment(
        *hojas(app),
        rx.el.div(
            rx.el.main(
                rx.el.section(rx.html(dentro, style=sin_caja), pieza, class_name=seccion),
                rx.html(despues[len(cierra_seccion) :], style=sin_caja),
                id="top",
            ),
            rx.html(fuera, style=sin_caja),
            class_name="proto",
        ),
        preparar(clase_body, niebla, scripts),
    )
