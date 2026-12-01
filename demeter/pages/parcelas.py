"""``/parcelas``: las fincas del usuario en un mapa y en tarjetas ordenadas por urgencia (C4, #31).

Requiere sesión. Sustituye a la maqueta del prototipo (``plantillas/parcelas.html``): todo lo que
se ve sale de la API a través de :class:`ParcelasState`.

- Arriba: el título, «En vivo» (los datos se refrescan solos) y el buscador.
- El mapa (:mod:`demeter.components.mapa_parcelas`): capas Estado / Humedad del suelo /
  Depósitos / Sin señal, fondo de mapa o de ortofoto, la tarjeta de la finca destacada y
  «centrar en mis fincas», y el botón «3D» que levanta el relieve y inclina la cámara. Si alguna finca está fuera de margen, Demetreo lo avisa.
- Debajo: las fincas por urgencia, con filtros por estado y cultivo y, para el admin, las dadas
  de baja. Cada tarjeta: foto según el cultivo, un punto por sensor, el sensor crítico con su
  mini gráfica de las últimas lecturas, qué hacer, el depósito y la próxima lluvia.
- Mapa y fincas lado a lado y, debajo, la agenda del día: la tira de las últimas 24 h de cada finca (una
  casilla por hora con su peor estado) y «Hoy toca», una tarea por alerta activa que se tacha
  marcando la alerta como leída (solo admin y técnico).
- En el móvil se elige entre ver el mapa o la lista (la agenda va con la lista).

Tipografía: esta pantalla prueba Schibsted Grotesk + JetBrains Mono (``assets/parcelas/parcelas.css``)
sin tocar ``theme.py``; si el equipo la aprueba, se pasa al tema de toda la app.
"""

from __future__ import annotations

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout
from demeter.components.mapa_parcelas import mapa_parcelas
from demeter.state.auth import AuthState
from demeter.state.parcelas import ParcelasState as S

FUENTES = (
    "https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400..700"
    "&family=JetBrains+Mono:wght@400..600&family=Instrument+Serif:ital@1&display=swap"
)
HOJA = "/parcelas/parcelas.css"
DEMETREO = "/login/img/demetreo-1.webp"

CAPAS = (("estado", "Estado"), ("humedad", "Humedad del suelo"), ("depositos", "Depósitos"), ("sin_senal", "Sin señal"))
FONDOS = (("mapa", "Mapa"), ("satelite", "Satélite"))
FILTROS = (("todas", "Todas"), ("avisos", "Con avisos"), ("margen", "En margen"))

# Leyenda de cada capa: (clase del color, texto).
LEYENDAS = {
    "estado": (("ok", "En margen"), ("alerta", "Fuera de margen"), ("sin_senal", "Sin señal"), ("sin_datos", "Esperando datos")),
    "humedad": (("seco", "Menos de 25 %"), ("medio", "25–35 %"), ("ok", "35–60 %"), ("humedo", "Más de 60 %")),
    "depositos": (("alerta", "Menos de 20 %"), ("medio", "20–50 %"), ("agua", "Más de 50 %"), ("sin_datos", "Sin depósito")),
    "sin_senal": (("sin_senal", "Algún sensor sin señal"), ("apagado", "El resto")),
}


# ---------------------------------------------------------------------------------------- piezas
def _grupo(opciones, actual, al_pulsar, etiqueta: str, clase: str = "parc-seg") -> rx.Component:
    """Botones de opción única (``aria-pressed``)."""
    return rx.el.div(
        *[
            rx.el.button(
                texto,
                type="button",
                aria_pressed=rx.cond(actual == valor, "true", "false"),
                on_click=al_pulsar(valor),
            )
            for valor, texto in opciones
        ],
        role="group",
        aria_label=etiqueta,
        class_name=clase,
    )


def _leyenda() -> rx.Component:
    def una(capa: str) -> rx.Component:
        return rx.el.ul(
            *[rx.el.li(rx.el.i(class_name=f"parc-ley parc-ley--{c}", aria_hidden="true"), t) for c, t in LEYENDAS[capa]],
            class_name="parc-leyenda",
            aria_label="Leyenda",
        )

    return rx.match(S.capa, *[(c, una(c)) for c in LEYENDAS], una("estado"))


def _cabecera() -> rx.Component:
    return rx.el.div(
        rx.el.h1("Tus ", rx.el.em("parcelas")),
        rx.el.span(rx.el.i(aria_hidden="true"), S.texto_en_vivo, class_name="parc-vivo", role="status"),
        rx.el.span(class_name="parc-hueco"),
        rx.el.label(
            rx.html('<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><circle cx="11" cy="11" r="7"></circle><path d="m20 20-3.5-3.5"></path></svg>'),
            rx.el.input(
                type="search",
                placeholder="Buscar finca o cultivo",
                aria_label="Buscar finca o cultivo",
                value=S.busqueda,
                on_change=S.poner_busqueda.debounce(250),
            ),
            class_name="parc-buscar",
        ),
        # «Añadir parcela»: asistente con el mapa para dibujar el contorno (gemelo digital, fase 1).
        # Solo admin y técnico pueden dar de alta parcelas; el lector ve el botón apagado.
        rx.cond(
            (AuthState.role == "admin") | (AuthState.role == "tecnico"),
            rx.el.a("+ Añadir parcela", href="/parcelas/nueva", class_name="parc-btn parc-btn--verde"),
            rx.el.button(
                "+ Añadir parcela",
                type="button",
                disabled=True,
                title="Solo un técnico o un admin puede añadir parcelas",
                class_name="parc-btn parc-btn--verde",
            ),
        ),
        class_name="parc-cab",
    )


def _resumen() -> rx.Component:
    c = S.cifras
    return rx.el.p(
        rx.el.span(c["fincas"].to_string(), " fincas · ", c["sensores"].to_string(), " sensores"),
        rx.cond(c["fuera"] > 0, rx.el.span(c["fuera"].to_string(), " fuera de margen", class_name="is-alerta")),
        rx.cond(c["sin_senal"] > 0, rx.el.span(c["sin_senal"].to_string(), " sin señal", class_name="is-off")),
        class_name="parc-resumen",
    )


def _demetreo() -> rx.Component:
    """Si hay fincas fuera de margen, Demetreo asoma en la esquina del mapa y lo dice."""
    urgente = S.visibles[0]
    return rx.cond(
        S.cifras["fuera"] > 0,
        rx.el.div(
            rx.el.img(src=DEMETREO, alt="", width=72, height=72),
            rx.el.p(rx.el.b(urgente["nombre"]), " necesita que la mires: ", urgente["accion_titulo"]),
            class_name="parc-demetreo",
            role="note",
        ),
    )


def _mapa() -> rx.Component:
    return rx.el.section(
        mapa_parcelas(
            fincas=S.visibles,
            destacada=S.destacada,
            capa=S.capa,
            fondo=S.fondo,
            tresd=S.tresd,
            on_seleccionar=S.seleccionar,
        ),
        rx.el.div(
            _grupo(CAPAS, S.capa, S.poner_capa, "Capa del mapa"),
            rx.el.div(
                rx.el.button(
                    "3D",
                    type="button",
                    aria_pressed=rx.cond(S.tresd, "true", "false"),
                    on_click=S.cambiar_3d,
                    title="Ver el relieve en 3D",
                    class_name="parc-3d",
                ),
                _grupo(FONDOS, S.fondo, S.poner_fondo, "Fondo del mapa", "parc-seg"),
                class_name="parc-mapa__vista",
            ),
            class_name="parc-mapa__capas",
        ),
        rx.el.div(_leyenda(), class_name="parc-mapa__leyenda"),
        _demetreo(),
        class_name="parc-mapa",
        aria_label="Mapa de las fincas",
    )


def _spark(f) -> rx.Component:
    return rx.el.svg(
        rx.cond(
            f["spark_umbral_y"].to(float) >= 0,
            rx.el.svg.line(x1="0", x2="160", y1=f["spark_umbral_y"], y2=f["spark_umbral_y"], class_name="parc-spark__umbral"),
        ),
        rx.el.svg.polyline(points=f["spark"], class_name="parc-spark__linea"),
        view_box="0 0 160 40",
        preserve_aspect_ratio="none",
        class_name="parc-spark",
        aria_hidden="true",
    )


def _tarjeta(f) -> rx.Component:
    return rx.el.article(
        rx.el.div(
            rx.el.img(src=f["foto"], alt="", loading="lazy", width=84, height=84),
            rx.el.div(
                rx.el.h3(f["nombre"]),
                rx.el.small(f["municipio"], " · ", f["cultivo_txt"]),
                rx.el.ul(
                    rx.foreach(f["puntos"].to(list[dict]), lambda p: rx.el.li(class_name=f"parc-punto parc-punto--{p['estado']}", title=p["titulo"])),
                    class_name="parc-puntos",
                    aria_label=f"{f['n_sensores']} sensores: {f['estado_txt']}",
                ),
                class_name="parc-card__id",
            ),
            rx.el.small(f["hace_txt"], class_name="parc-card__hace"),
            class_name="parc-card__top",
        ),
        rx.cond(
            f["critico_nombre"].to(str) != "",
            rx.el.div(
                rx.el.span(rx.el.small(f["critico_nombre"]), rx.el.b(f["critico_valor"]), class_name="parc-card__cifra"),
                rx.cond(f["spark"].to(str) != "", _spark(f)),
                class_name="parc-card__crit",
            ),
        ),
        rx.el.p(rx.el.b(f["accion_titulo"]), " ", f["accion_texto"], class_name=f"parc-card__accion parc-card__accion--{f['accion_tono']}"),
        rx.el.p(
            rx.el.span(f["deposito_txt"]),
            rx.el.span(f["lluvia_txt"]),
            class_name="parc-card__extra",
        ),
        rx.cond(~f["activa"].to(bool), rx.el.p("Dada de baja", class_name="parc-card__baja")),
        rx.el.div(
            rx.el.button("Ver en el mapa", type="button", on_click=S.ver_en_mapa(f["id"]), class_name="parc-btn parc-btn--linea"),
            rx.el.a("Abrir panel", href=f"/dashboard?parcela={f['id']}", class_name="parc-btn parc-btn--tinta"),
            class_name="parc-card__acciones",
        ),
        class_name=rx.cond(
            f["id"] == S.destacada,
            f"parc-card parc-card--{f['estado']} is-destacada",
            f"parc-card parc-card--{f['estado']}",
        ),
    )


def _celda(t) -> rx.Component:
    return rx.el.li(class_name=f"parc-hora parc-hora--{t['estado']}", title=t["titulo"])


def _fila_tira(f) -> rx.Component:
    return rx.el.li(
        rx.el.button(
            rx.el.b(f["nombre"]),
            rx.el.small(f["accion_titulo"], class_name=f"parc-tira__que parc-tira__que--{f['accion_tono']}"),
            type="button",
            on_click=S.ver_en_mapa(f["id"]),
            class_name="parc-tira__finca",
        ),
        rx.el.ul(
            rx.foreach(f["tira"].to(list[dict]), _celda),
            class_name="parc-tira__horas",
            aria_label=f"{f['nombre']}: estado hora a hora en las últimas 24 horas",
        ),
        class_name="parc-tira__fila",
    )


def _tarea(t) -> rx.Component:
    return rx.el.li(
        rx.el.label(
            rx.el.input(
                type="checkbox",
                name="tarea",
                checked=t["hecha"].to(bool),
                disabled=~S.puede_marcar | (S.marcando == t["alerta_id"].to(int)),
                on_change=lambda v: S.marcar_tarea(t["alerta_id"], v),
            ),
            rx.el.span(
                rx.el.span(t["texto"], class_name=rx.cond(t["hecha"].to(bool), "parc-tarea__txt is-hecha", "parc-tarea__txt")),
                rx.el.small(t["cuando"]),
            ),
        ),
        class_name=f"parc-tarea parc-tarea--{t['tono']}",
    )


def _agenda() -> rx.Component:
    """Agenda del día: la tira de 24 h de cada finca y «Hoy toca» (las alertas activas como tareas)."""
    return rx.el.section(
        rx.el.div(
            rx.el.div(
                rx.el.h2("Las últimas ", rx.el.em("24 horas")),
                rx.el.small("cada casilla es una hora · pasa por encima"),
                class_name="parc-agenda__cab",
            ),
            rx.cond(
                S.hay_tiras,
                rx.el.ul(rx.foreach(S.visibles, _fila_tira), class_name="parc-tira"),
                rx.el.p("Aún no hay lecturas de las últimas 24 horas.", class_name="parc-agenda__vacio"),
            ),
            rx.el.p(rx.el.span("hace 24 h"), rx.el.span("hace 12 h"), rx.el.span("ahora"), class_name="parc-tira__escala", aria_hidden="true"),
            rx.el.ul(
                *[rx.el.li(rx.el.i(class_name=f"parc-hora parc-hora--{c}", aria_hidden="true"), t) for c, t in (
                    ("ok", "En margen"), ("cerca", "Cerca del límite"), ("alerta", "Fuera de margen"),
                    ("sin_senal", "Algún sensor callado"), ("sin_datos", "Sin lecturas"),
                )],
                class_name="parc-tira__leyenda",
                aria_label="Leyenda de la tira",
            ),
            class_name="parc-agenda__tira",
        ),
        rx.el.div(
            rx.el.div(rx.el.h2("Hoy ", rx.el.em("toca")), rx.el.small(S.texto_tareas), class_name="parc-agenda__cab"),
            rx.cond(
                S.tareas.length() > 0,
                rx.el.ul(rx.foreach(S.tareas_vista, _tarea), class_name="parc-tareas"),
                rx.el.p("Nada pendiente: todas las fincas están en margen.", class_name="parc-agenda__vacio"),
            ),
            rx.cond(S.texto_mas_tareas != "", rx.el.a(S.texto_mas_tareas, href="/alertas", class_name="parc-agenda__mas")),
            rx.el.p(
                rx.cond(
                    S.puede_marcar,
                    "Al tachar una tarea, su alerta queda marcada como leída para todo el equipo.",
                    "Solo un técnico o un admin puede tachar tareas.",
                ),
                class_name="parc-agenda__nota",
            ),
            class_name="parc-agenda__hoy",
        ),
        class_name="parc-agenda",
        aria_label="Agenda del día",
    )


def _filtros() -> rx.Component:
    return rx.el.div(
        rx.el.h2("Por urgencia"),
        _grupo(FILTROS, S.filtro, S.poner_filtro, "Filtrar por estado"),
        rx.el.label(
            "Cultivo",
            rx.el.select(
                rx.el.option("Todos", value="todos"),
                rx.foreach(S.cultivos, lambda c: rx.el.option(c.capitalize(), value=c)),
                value=rx.cond(S.cultivo == "", "todos", S.cultivo),
                on_change=S.poner_cultivo,
            ),
            class_name="parc-campo",
        ),
        rx.cond(
            AuthState.is_admin,
            rx.el.label(
                rx.el.input(type="checkbox", checked=S.ver_bajas, on_change=S.cambiar_bajas),
                "Ver dadas de baja",
                class_name="parc-campo",
            ),
        ),
        class_name="parc-filtros",
    )


def _lista() -> rx.Component:
    return rx.el.section(
        _filtros(),
        rx.cond(
            S.cargando,
            rx.el.div(*[rx.el.div(class_name="parc-card parc-card--esqueleto", aria_hidden="true") for _ in range(3)], class_name="parc-grid"),
            rx.cond(
                S.visibles.length() > 0,
                rx.el.div(rx.foreach(S.visibles, _tarjeta), class_name="parc-grid"),
                rx.el.p(
                    rx.cond(S.hay_fincas, "No hay fincas con estos filtros.", "Aún no tienes parcelas."),
                    class_name="parc-vacio",
                ),
            ),
        ),
        class_name="parc-lista",
        aria_label="Fincas ordenadas por urgencia",
    )


@rx.page(
    route="/parcelas",
    title="Parcelas · Demeter",
    on_load=[AuthState.require_login, S.al_entrar],
)
def parcelas() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=FUENTES),
        rx.el.link(rel="stylesheet", href=HOJA),
        rx.el.main(
            _cabecera(),
            _resumen(),
            rx.cond(S.error != "", rx.el.p(S.error, class_name="parc-error", role="alert")),
            _grupo((("mapa", "Mapa"), ("lista", "Lista")), S.vista, S.poner_vista, "Ver como", "parc-seg parc-vista"),
            rx.el.div(_mapa(), _lista(), _agenda(), class_name=f"parc-cuerpo parc-cuerpo--{S.vista}"),
            id="top",
            class_name="parc",
        ),
        prototipo.preparar("app has-tabs p-parcelas", niebla=True, scripts=("mascota.js",)),
        activa="/parcelas",
    )
