"""``/parcelas/cultivos``: catálogo de cultivos con sus márgenes de aviso y, con ``?finca=ID``, lo plantado en esa finca.

Pantalla de la app (mismo aspecto que «Mi cuenta» y «Usuarios»); la lógica está en ``CultivosState``.
"""

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout, volver
from demeter.state.auth import AuthState
from demeter.state.cultivos import CultivosState as S
from demeter.despliegue import ruta


def _aviso() -> rx.Component:
    """Mensajes de éxito y error; ``aria-live`` hace que el lector de pantalla los lea al aparecer."""
    return rx.el.div(
        rx.cond(S.error != "", rx.el.p(S.error, class_name="cu-err", role="alert")),
        rx.cond(S.aviso != "", rx.el.p(S.aviso, class_name="cu-ok", role="status")),
        class_name="cu-msg", aria_live="polite",
    )


def _fila_plantada(p) -> rx.Component:
    return rx.el.li(
        rx.el.div(
            rx.el.strong(p["cultivo"]),
            rx.el.span(p["sitio"] + " · desde " + p["desde"], class_name="cv-sub"),
            class_name="cv-info",
        ),
        rx.cond(
            S.puede,
            rx.cond(
                S.terminando == p["id"],
                rx.el.form(
                    rx.el.label("Fecha de fin", html_for="cv-fin", class_name="sr-only"),
                    rx.el.input(id="cv-fin", type="date", value=S.fecha_fin, on_change=S.set_fecha_fin, required=True),
                    rx.el.button("Terminar", type="submit", disabled=S.ocupado, class_name="pill pill--ink pill--s"),
                    rx.el.button("Cancelar", type="button", on_click=S.cancelar_fin, class_name="pill pill--s"),
                    on_submit=S.terminar, class_name="cv-fin",
                ),
                rx.el.button("Dar por terminada", type="button", on_click=S.pedir_fin(p["id"]),
                             class_name="pill pill--s"),
            ),
        ),
        class_name="cv-fila",
    )


def _formulario_plantar() -> rx.Component:
    return rx.el.form(
        rx.el.p(
            rx.cond(S.elegido != "", rx.fragment("Cultivo: ", rx.el.strong(S.ficha["name"])),
                    "Elige un cultivo en el catálogo"),
            class_name="cu-help",
        ),
        rx.el.div(
            rx.el.label("Fecha de siembra", html_for="cv-fecha"),
            rx.el.input(id="cv-fecha", type="date", value=S.fecha, on_change=S.set_fecha, required=True),
            class_name="cu-field",
        ),
        rx.el.div(
            rx.el.label("Dónde", html_for="cv-zona"),
            rx.el.select(
                rx.el.option("Toda la finca", value=""),
                rx.foreach(S.zonas, lambda z: rx.el.option(z["name"], value=z["id"])),
                id="cv-zona", value=S.zona, on_change=S.set_zona, class_name="us-rol",
            ),
            class_name="cu-field",
        ),
        rx.el.button("Plantar", type="submit", disabled=S.ocupado | (S.elegido == ""), class_name="pill pill--ink cu-btn"),
        on_submit=S.plantar, class_name="cu-form cv-plantar",
    )


def _plantado() -> rx.Component:
    return rx.cond(
        S.finca != "",
        rx.cond(
            S.finca_ok,
            rx.el.section(
                rx.el.h2("Plantado en " + S.finca_nombre),
                rx.cond(
                    S.plantaciones.length() > 0,
                    rx.el.ul(rx.foreach(S.plantaciones, _fila_plantada), class_name="cv-lista"),
                    rx.el.p("Todavía no hay nada plantado.", class_name="cu-help"),
                ),
                rx.cond(S.puede, _formulario_plantar()),
                class_name="cu-card",
            ),
            rx.el.section(rx.el.p("Esa finca no existe o no tienes acceso", class_name="cu-err", role="alert"),
                          class_name="cu-card"),
        ),
    )


def _etiqueta_epoca(c) -> rx.Component:
    return rx.el.span(
        rx.cond(c["siembra_ahora"] == "1", rx.el.span("🌱", title="Se siembra este mes", class_name="cv-badge")),
        rx.cond(c["cosecha_ahora"] == "1", rx.el.span("🧺", title="Se cosecha este mes", class_name="cv-badge")),
        class_name="cv-badges",
    )


def _opcion(c) -> rx.Component:
    return rx.el.li(
        rx.el.button(
            rx.el.span(c["icono"], class_name="cv-ico", aria_hidden="true"),
            rx.el.strong(c["name"]), rx.el.em(c["scientific_name"]),
            _etiqueta_epoca(c),
            type="button", on_click=S.elegir(c["id"]),
            aria_pressed=S.elegido == c["id"], class_name="cv-tarjeta",
        ),
    )


def _celda_mes(m) -> rx.Component:
    return rx.el.li(
        rx.el.span(m["mes"], class_name="cv-mes__n"),
        rx.el.span(
            rx.cond(m["estado"] == "ambos", "🌱🧺", rx.cond(m["estado"] == "siembra", "🌱", rx.cond(m["estado"] == "cosecha", "🧺", ""))),
            class_name="cv-mes__i",
        ),
        class_name=rx.cond(m["actual"] == "1", "cv-mes cv-mes--" + m["estado"] + " is-actual", "cv-mes cv-mes--" + m["estado"]),
    )


def _enfermedad(e) -> rx.Component:
    return rx.el.li(
        rx.el.span(e["icono"], class_name="cv-enf__i", aria_hidden="true"),
        rx.el.div(
            rx.el.strong(e["nombre"], rx.el.span(e["tipo"], class_name="cv-enf__tipo")),
            rx.el.span("Se favorece con: " + e["favorece"], class_name="cv-sub"),
            rx.el.span(e["consejo"], class_name="cv-enf__consejo"),
        ),
        class_name="cv-enf",
    )


def _chip(t) -> rx.Component:
    return rx.el.span(t, class_name="cv-chip")


def _ficha() -> rx.Component:
    return rx.cond(
        S.elegido != "",
        rx.el.article(
            rx.el.header(
                rx.el.span(S.ficha["icono"], class_name="cv-ficha__ico", aria_hidden="true"),
                rx.el.div(
                    rx.el.h3(S.ficha["name"], class_name="cv-nombre"),
                    rx.el.p(rx.el.em(S.ficha["scientific_name"]), class_name="cv-sub"),
                    rx.cond(S.ficha["cat_nombre"] != "", rx.el.span(S.ficha["cat_nombre"], class_name="cv-cat")),
                ),
                class_name="cv-ficha__cab",
            ),
            rx.el.div(
                rx.cond(S.ficha["kc"] != "", rx.el.div(rx.el.span("Kc", class_name="cv-h4"), rx.el.strong(S.ficha["kc"]),
                                                        class_name="cv-dato")),
                rx.cond(S.agua.length() > 0, rx.el.div(rx.el.span("Agua al día", class_name="cv-h4"),
                                                        rx.el.strong(S.agua["l_m2"] + " L/m²"), class_name="cv-dato")),
                rx.cond(S.agua.length() > 0, rx.el.div(rx.el.span("Coste por ha y día", class_name="cv-h4"),
                                                        rx.el.strong("≈ " + S.agua["euros_ha"] + " €"), class_name="cv-dato")),
                class_name="cv-datos",
            ),
            rx.cond(S.agua.length() > 0, rx.el.p(
                "Agua orientativa: Kc × 4 mm de evapotranspiración de referencia al día, a 0,60 €/m³ (como el panel de economía).",
                class_name="cv-nota")),
            rx.cond(S.ficha["description"] != "", rx.el.p(S.ficha["description"], class_name="cv-sub")),
            rx.el.h4("Calendario", class_name="cv-h4"),
            rx.el.ul(rx.foreach(S.calendario, _celda_mes), class_name="cv-calendario"),
            rx.el.p("🌱 siembra o plantación · 🧺 cosecha · el mes actual va marcado", class_name="cv-nota"),
            rx.el.h4("Márgenes de aviso", class_name="cv-h4"),
            rx.el.div(
                rx.el.table(
                    rx.el.thead(rx.el.tr(rx.el.th("Sensor"), rx.el.th("Desde"), rx.el.th("Hasta"))),
                    rx.el.tbody(rx.foreach(S.margenes, lambda m: rx.el.tr(
                        rx.el.td(m["sensor"]), rx.el.td(m["desde"], class_name="mono"),
                        rx.el.td(m["hasta"], class_name="mono")))),
                    class_name="df-tabla",
                ),
                class_name="df-tabla__caja",
            ),
            rx.cond(S.enfermedades.length() > 0, rx.fragment(
                rx.el.h4("Enfermedades y plagas a vigilar", class_name="cv-h4"),
                rx.el.ul(rx.foreach(S.enfermedades, _enfermedad), class_name="cv-enfs"),
            )),
            rx.cond(S.companeros.length() > 0, rx.fragment(
                rx.el.h4("Buenos compañeros", class_name="cv-h4"),
                rx.el.div(rx.foreach(S.companeros, _chip), class_name="cv-chips cv-chips--bien"),
            )),
            rx.cond(S.evitar.length() > 0, rx.fragment(
                rx.el.h4("Mejor lejos de", class_name="cv-h4"),
                rx.el.div(rx.foreach(S.evitar, _chip), class_name="cv-chips cv-chips--mal"),
            )),
            rx.el.p("Todo son datos orientativos, sin validar por un agrónomo: no sustituyen el consejo de un técnico.",
                    class_name="cu-help"),
            class_name="cv-ficha",
        ),
        rx.el.div(
            rx.image(src=ruta("/login/img/demetreo-3.webp"), alt="Demetreo", class_name="cv-vacio__img"),
            rx.el.p("Elige un cultivo para ver su ficha: calendario, márgenes de aviso, plagas y compañeros.",
                    class_name="cu-help"),
            class_name="cv-vacio",
        ),
    )


def _chip_categoria(c) -> rx.Component:
    return rx.el.button(
        rx.el.span(c["icono"], aria_hidden="true"), c["nombre"], rx.el.span(c["n"], class_name="cv-filtro__n"),
        type="button", on_click=S.set_categoria(c["key"]), aria_pressed=S.categoria == c["key"], class_name="cv-filtro",
    )


def _catalogo() -> rx.Component:
    return rx.el.section(
        rx.el.div(
            rx.el.h2("Catálogo de cultivos"),
            rx.el.div(
                rx.el.span(S.total.to(str) + " cultivos", class_name="cv-stat"),
                rx.el.span(S.categorias.length().to(str) + " categorías", class_name="cv-stat"),
                class_name="cv-stats",
            ),
            class_name="cv-cab",
        ),
        rx.el.div(
            rx.el.label("Buscar cultivo", html_for="cv-q", class_name="sr-only"),
            rx.el.input(id="cv-q", type="search", value=S.q, on_change=S.set_q,
                        placeholder="Buscar por nombre o nombre científico", auto_complete="off", spell_check=False),
            class_name="us-buscar",
        ),
        rx.el.div(
            rx.el.button("🌱 Se siembra en " + S.nombre_mes + " · " + S.n_siembra.to(str), type="button",
                         on_click=S.set_epoca("siembra"), aria_pressed=S.epoca == "siembra", class_name="cv-filtro cv-filtro--epoca"),
            rx.el.button("🧺 Se cosecha en " + S.nombre_mes + " · " + S.n_cosecha.to(str), type="button",
                         on_click=S.set_epoca("cosecha"), aria_pressed=S.epoca == "cosecha", class_name="cv-filtro cv-filtro--epoca"),
            rx.cond((S.q != "") | (S.categoria != "") | (S.epoca != ""),
                    rx.el.button("Quitar filtros", type="button", on_click=S.limpiar_filtros, class_name="cv-filtro cv-filtro--quitar")),
            class_name="cv-filtros",
        ),
        rx.el.div(rx.foreach(S.categorias, _chip_categoria), class_name="cv-filtros cv-filtros--cat"),
        rx.el.div(
            rx.el.div(
                rx.cond(
                    S.cargando,
                    rx.el.p("Cargando cultivos…", class_name="cu-help"),
                    rx.cond(
                        S.visibles.length() > 0,
                        rx.el.ul(rx.foreach(S.visibles, _opcion), class_name="cv-rejilla"),
                        rx.el.p("Ningún cultivo coincide con la búsqueda.", class_name="cu-help"),
                    ),
                ),
                class_name="cv-izq",
            ),
            _ficha(),
            class_name="cv-cuerpo",
        ),
        class_name="cu-card",
    )


def _contenido() -> rx.Component:
    return rx.fragment(
        volver(),
        rx.el.header(
            rx.el.div(
                rx.el.h1("Cultivos"),
                rx.el.p("Qué se planta, cuándo, qué vigilar y entre qué márgenes avisa Demeter.", class_name="pd-cab__lugar"),
            ),
            class_name="pd-cab",
        ),
        _aviso(),
        _plantado(),
        _catalogo(),
    )


@rx.page(route="/parcelas/cultivos", title="Cultivos · Demeter", on_load=[AuthState.require_login, S.cargar])
def cultivos() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=ruta("/app/parcela.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/cuenta.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/usuarios.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/datos.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/cultivos.css")),
        rx.el.main(
            rx.el.section(rx.el.div(_contenido(), class_name="page__in pd cu"), class_name="page page--top"),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-usuarios datos-reales", scripts=("mascota.js",)),
        activa="/parcelas",
    )
