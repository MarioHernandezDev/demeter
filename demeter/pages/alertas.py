"""``/alertas``: las alertas reales de todas tus fincas (issue #172; sustituye a la maqueta de C2).

Requiere sesión. Todo sale de la API a través de :class:`~demeter.state.alertas_state.AlertasState`;
los textos los escribe ``demeter/state/alertas_vista.py``. Mismo sistema visual que Ajustes y Parcelas
(``assets/alertas/alertas.css``, variables ``--dm-*`` y modo oscuro).

De arriba abajo, pensado para entenderse a la primera:

1. **Qué es una alerta** en una frase, y el atajo a Ajustes para cambiar los márgenes.
2. **Tres cifras que son botones**: «Sin ver», «Activas» y «Últimos 7 días». Pulsar una filtra la lista.
3. **Filtros**: estado (botones), finca y tipo (desplegables), y «Marcar todas como vistas».
4. **La lista, por días** («Hoy», «Ayer»…). Cada alerta dice qué le pasa al sensor, dónde, el valor
   frente a su margen, si sigue activa y si ya la has visto, con tres acciones: «Marcar como vista»,
   «¿Qué hago?» (los pasos de la guía de Demetreo) y «Ver en el panel».

Accesibilidad: todo son botones y enlaces de verdad (se usa con teclado), el foco se ve, cada
alerta tiene una etiqueta completa para el lector de pantalla, los cambios se anuncian en una
región ``aria-live`` y los objetivos táctiles miden al menos 44 px. Nada depende solo del color.
"""

from __future__ import annotations

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout, volver
from demeter.state.alertas_state import AlertasState as S
from demeter.state.alertas_vista import ESTADOS, TIPOS
from demeter.state.auth import AuthState
from demeter.despliegue import ruta

HOJA = ruta("/alertas/alertas.css")
AYUDA = ("Una alerta salta cuando un sensor se sale de su margen o deja de enviar datos, y se resuelve sola cuando "
         "vuelve a la normalidad. Marcarla como vista solo indica que ya lo sabes.")
NOTA_LECTOR = "No puedes editar esta finca: hace falta ser técnico o administrador de ella para marcar sus alertas como vistas."


def _ic(nombre: str) -> rx.Component:
    """Icono de trazo (24×24, ``currentColor``), decorativo."""
    trazos = {
        "bajo": rx.el.svg.path(d="M12 5v14M6 13l6 6 6-6"),
        "alto": rx.el.svg.path(d="M12 19V5M6 11l6-6 6 6"),
        "sin_senal": rx.fragment(rx.el.svg.path(d="M4 9a12 12 0 0116 0M7.5 12.5a7 7 0 019 0M11 16a2 2 0 012 0"),
                                 rx.el.svg.path(d="M4 4l16 16")),
        "check": rx.el.svg.path(d="M5 12.5l4.5 4.5L19 7.5"),
        "flecha": rx.el.svg.path(d="M7 17L17 7M9 7h8v8"),
        "ayuda": rx.fragment(rx.el.svg.circle(cx="12", cy="12", r="9"), rx.el.svg.path(d="M9.5 9.5a2.5 2.5 0 015 .5c0 1.5-2.5 2-2.5 3.5M12 17h.01")),
    }
    return rx.el.svg(trazos[nombre], view_box="0 0 24 24", class_name="avs-ic", aria_hidden="true")


def _icono_tipo(icono) -> rx.Component:
    return rx.match(icono, ("bajo", _ic("bajo")), ("sin_senal", _ic("sin_senal")), _ic("alto"))


# ---------------------------------------------------------------- cabecera y cifras

def _cifra(clave: str, texto: str, filtro: str) -> rx.Component:
    """Una cifra de arriba, que además es un botón que filtra la lista."""
    return rx.el.button(
        rx.el.b(S.cuentas[clave].to_string()),
        rx.el.span(texto),
        type="button",
        on_click=S.poner_estado(filtro),
        aria_pressed=rx.cond(S.estado == filtro, "true", "false"),
        class_name=f"avs-cifra avs-cifra--{clave}",
    )


def _cabecera() -> rx.Component:
    return rx.el.header(
        rx.el.div(
            volver(),
            rx.el.p("Alertas", class_name="avs-kick"),
            rx.el.h1("Avisos de ", rx.el.em("tus fincas")),
            rx.el.p(AYUDA, class_name="avs-ayuda"),
            class_name="avs-cab__t",
        ),
        rx.el.a("Cambiar márgenes", _ic("flecha"), href="/ajustes", class_name="avs-enlace"),
        class_name="avs-cab",
    )


def _cifras() -> rx.Component:
    return rx.el.div(
        _cifra("sin_ver", "sin ver", "sin_ver"),
        _cifra("activas", "activas ahora", "activas"),
        _cifra("todas", "en total", "todas"),
        rx.el.p(S.resumen, class_name="sr-only", role="status"),
        class_name="avs-cifras",
        role="group",
        aria_label="Resumen. Pulsa una cifra para ver esas alertas",
    )


# ---------------------------------------------------------------- filtros

def _filtros() -> rx.Component:
    estados = rx.el.div(
        *[rx.el.button(t, type="button", on_click=S.poner_estado(k), aria_pressed=rx.cond(S.estado == k, "true", "false"),
                       class_name="avs-seg__b") for k, t in ESTADOS.items()],
        class_name="avs-seg", role="group", aria_label="Qué alertas ver",
    )
    finca = rx.el.div(
        rx.el.label("Finca", html_for="avs-finca"),
        rx.el.select(
            rx.el.option("Todas las fincas", value=""),
            rx.foreach(S.fincas, lambda f: rx.el.option(f["nombre"], value=f["id"])),
            id="avs-finca", value=S.finca, on_change=S.poner_finca,
        ),
        class_name="avs-campo",
    )
    tipo = rx.el.div(
        rx.el.label("Tipo", html_for="avs-tipo"),
        rx.el.select(*[rx.el.option(t, value=k) for k, t in TIPOS.items()], id="avs-tipo", value=S.tipo,
                     on_change=S.poner_tipo),
        class_name="avs-campo",
    )
    return rx.el.div(
        estados,
        rx.el.div(
            finca, tipo,
            rx.cond(S.hay_filtros, rx.el.button("Quitar filtros", type="button", on_click=S.quitar_filtros,
                                                class_name="avs-btn avs-btn--linea")),
            rx.cond(
                S.puede_marcar & (S.cuentas["todas"] > 0),  # sin ninguna alerta no hay nada que marcar (#230)
                rx.el.button(
                    _ic("check"), "Marcar todas como vistas", type="button", on_click=S.marcar_todas,
                    disabled=(S.cuentas["sin_ver"] == 0) | S.ocupado, class_name="avs-btn avs-btn--tinta avs-todas",
                ),
            ),
            class_name="avs-filtros__fila",
        ),
        class_name="avs-filtros",
    )


# ---------------------------------------------------------------- una alerta

def _alerta(a) -> rx.Component:
    ident = "avs-a-" + a["id"].to(str)
    activa = a["activa"].to(bool)
    vista = a["vista"].to(bool)
    abierta = S.abierta == a["id"].to(str)
    return rx.el.li(
        rx.el.article(
            rx.el.div(_icono_tipo(a["icono"].to(str)), class_name="avs-a__ic"),
            rx.el.div(
                rx.el.div(
                    rx.el.h3(a["titulo"].to(str), id=ident),
                    rx.el.div(
                        rx.el.span(rx.el.i(aria_hidden="true"), a["estado_txt"].to(str),
                                   class_name=rx.cond(activa, "avs-chip avs-chip--activa", "avs-chip avs-chip--resuelta")),
                        rx.el.span(a["vista_txt"].to(str),
                                   class_name=rx.cond(vista, "avs-chip avs-chip--vista", "avs-chip avs-chip--sin-ver")),
                        class_name="avs-a__chips",
                    ),
                    class_name="avs-a__cab",
                ),
                rx.el.p(a["donde"].to(str), class_name="avs-a__donde"),
                rx.el.p(rx.el.b(a["medida"].to(str)), rx.el.span(" · "),
                        rx.el.time(a["hace"].to(str), date_time=a["iso"].to(str), title=a["cuando"].to(str)),
                        class_name="avs-a__medida"),
                rx.el.div(
                    rx.cond(
                        a["puede"].to(bool),
                        rx.cond(
                            vista,
                            rx.el.button("Marcar como no vista", type="button", on_click=S.marcar(a["id"].to(str), False),
                                         disabled=S.ocupado, class_name="avs-btn avs-btn--suave"),
                            rx.el.button(_ic("check"), "Marcar como vista", type="button",
                                         on_click=S.marcar(a["id"].to(str), True), disabled=S.ocupado,
                                         class_name="avs-btn avs-btn--tinta"),
                        ),
                    ),
                    rx.cond(
                        a["pasos"].to(list[str]).length() > 0,
                        rx.el.button(_ic("ayuda"), "¿Qué hago?", type="button", on_click=S.alternar_consejo(a["id"].to(str)),
                                     aria_expanded=rx.cond(abierta, "true", "false"), aria_controls="avs-c-" + a["id"].to(str),
                                     class_name="avs-btn avs-btn--linea"),
                    ),
                    rx.cond(a["panel"].to(str) != "",
                            rx.el.a("Ver en el panel", _ic("flecha"), href=a["panel"].to(str), class_name="avs-btn avs-btn--linea")),
                    class_name="avs-a__acc",
                ),
                rx.cond(
                    abierta,
                    rx.el.div(
                        rx.el.p(a["porque"].to(str)),
                        rx.el.ol(rx.foreach(a["pasos"].to(list[str]), lambda p: rx.el.li(p))),
                        rx.el.small("Son consejos generales de campo: el técnico de la finca decide."),
                        id="avs-c-" + a["id"].to(str), class_name="avs-consejo",
                    ),
                ),
                class_name="avs-a__cuerpo",
            ),
            aria_label=a["etiqueta"].to(str),
            class_name="avs-a",
            data_kind=a["kind"].to(str),
            data_activa=rx.cond(activa, "1", "0"),
            data_vista=rx.cond(vista, "1", "0"),
        ),
        key=a["id"].to(str),
    )


def _grupo(g) -> rx.Component:
    return rx.el.section(
        rx.el.h2(g["dia"].to(str), rx.el.span(" · ", class_name="avs-sep"), rx.el.small(g["n"].to(str)), class_name="avs-dia"),
        rx.el.ul(rx.foreach(g["alertas"].to(list[dict]), _alerta), class_name="avs-lista"),
        class_name="avs-grupo",
    )


def _lista() -> rx.Component:
    return rx.cond(
        S.cargando,
        rx.el.ul(*[rx.el.li(class_name="avs-sk") for _ in range(3)], class_name="avs-lista", aria_busy="true",
                 aria_label="Cargando alertas"),
        rx.cond(
            S.hay_grupos,
            rx.el.div(rx.foreach(S.grupos, _grupo), class_name="avs-grupos"),
            rx.el.div(
                rx.el.p(S.vacio_titulo, class_name="avs-vacio__t"),
                rx.el.p(S.vacio_texto, class_name="avs-vacio__s"),
                rx.cond((S.estado != "todas") & (S.cuentas["todas"] > 0), rx.el.button("Ver todas las alertas", type="button",
                                                          on_click=S.poner_estado("todas"), class_name="avs-btn avs-btn--linea")),
                class_name="avs-vacio",
            ),
        ),
    )


def _contenido() -> rx.Component:
    return rx.fragment(
        _cabecera(),
        rx.cond(S.error != "", rx.el.div(
            rx.el.p(S.error, role="alert"),
            rx.el.button("Reintentar", type="button", on_click=S.reintentar, class_name="avs-btn avs-btn--linea"),
            class_name="avs-aviso",
        )),
        _cifras(),
        # sin alertas no hay nada que marcar: la nota de permisos sobra (#230)
        rx.cond(~S.cargando & ~S.puede_marcar & (S.cuentas["todas"] > 0),
                rx.el.p(NOTA_LECTOR, class_name="avs-nota", role="note")),
        _filtros(),
        # key = filtro actual: al cambiarlo React re-monta la lista y se repite el fundido de entrada (.avs-entra)
        rx.el.div(_lista(), key=S.estado + "|" + S.finca + "|" + S.tipo, class_name="avs-entra"),
        rx.el.p(S.anuncio, class_name="sr-only", role="status", aria_live="polite"),
    )


@rx.page(route="/alertas", title="Alertas · Demeter", on_load=[AuthState.require_login, S.cargar])
def alertas() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=HOJA),
        rx.el.main(
            rx.el.section(rx.el.div(_contenido(), class_name="page__in avs"), class_name="page page--top"),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-alertas datos-reales", scripts=("mascota.js",)),
        activa="/alertas",
    )
