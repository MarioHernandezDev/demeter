"""El panel de una parcela, que pinta ``/dashboard?parcela=ID`` (``demeter/pages/dashboard.py``).

Todo sale de la API (``demeter/state/parcela.py``); no usa plantillas ni ``assets/proto/app.js``:

1. Cabecera: nombre, municipio y cultivo, estado general, resumen, selector y «En directo».
2. Lo que pide atención: la frase de «Hoy toca» (``parcelas_vista.accion``), los riegos programados
   que tocan, las salidas de umbral previstas y la lluvia; y las tareas de hoy (una por alerta
   activa: tacharla = marcar la alerta como leída).
3. Tarjetas de sensor: valor, estado, margen, mini histórico, tendencia y salida de umbral prevista.
4. Gráfica del sensor elegido: 24 h / 7 días / 30 días con la franja mín–máx, el margen y la
   predicción a 24 h; cifras del rango, últimos tramos y exportar CSV.
6. Agua (depósitos, total, autonomía y reparto) y clima: la tarjeta «7 días»
   (``demeter/components/clima_panel.py``) de la misma finca.

``&sensor=h001`` abre ese sensor en la gráfica. Aspecto mínimo: la estética va en otra fase.
"""

from __future__ import annotations

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout
from demeter.components.clima_panel import tarjeta_7_dias
from demeter.state.parcela import ParcelaState
from demeter.state.parcela_vista import TarjetaSensor

S = ParcelaState


# ---------------------------------------------------------------- 1 · cabecera
def _cabecera() -> rx.Component:
    return rx.el.header(
        rx.el.div(
            rx.el.h1(S.nombre),
            rx.el.p(S.lugar, class_name="pd-cab__lugar"),
        ),
        rx.cond(
            S.otras_parcelas.length() > 1,
            rx.el.label(
                rx.el.span("Parcela", class_name="sr-only", style={"display": "none"}),
                rx.el.select(
                    rx.foreach(S.otras_parcelas, lambda p: rx.el.option(p["nombre"], value=p["id"])),
                    value=S.pid.to_string(),
                    on_change=S.cambiar_parcela,
                    aria_label="Cambiar de parcela",
                ),
            ),
        ),
        rx.el.div(
            rx.el.span(rx.el.i(), S.estado_texto, class_name="pd-estado " + S.estado_clase),
            rx.el.span(S.resumen),
            rx.cond(S.actualizado != "", rx.el.span("Actualizado ", S.actualizado, class_name="mono")),
            rx.cond(S.en_vivo, rx.el.span(rx.el.i(), "En directo", class_name="pd-vivo")),
            # Gemelo digital (fase 4): revisar los muros de bancal y ver la finca en 3D. Solo admin y técnico.
            rx.cond(
                S.puede_marcar & (S.pid > 0),
                rx.el.a(
                    "Editar gemelo",
                    href="/parcelas/nueva?editar=" + S.pid.to_string(),
                    class_name="pd-gemelo",
                    title="Revisar los bancales y ver la finca en 3D",
                ),
            ),
            class_name="pd-cab__meta",
        ),
        class_name="pd-cab",
    )


# ---------------------------------------------------------------- 2 · lo que pide atención
def _tarea(t: rx.Var) -> rx.Component:
    return rx.el.li(
        rx.el.label(
            rx.el.input(
                type="checkbox",
                checked=t["hecha"].to(bool),
                disabled=~S.puede_marcar | (S.marcando != 0),
                on_change=lambda v: S.marcar_tarea(t["alerta_id"].to(int), v),
            ),
            rx.el.span(rx.el.b(t["texto"]), rx.el.small(t["cuando"])),
        ),
        class_name=rx.cond(t["hecha"].to(bool), "pd-tarea hecha", "pd-tarea " + t["tono"].to(str)),
    )


def _atencion() -> rx.Component:
    return rx.el.section(
        rx.el.div(
            rx.el.p(S.atencion_titulo, class_name="pd-at__t"),
            rx.el.p(S.atencion_texto),
            class_name="pd-at__principal " + S.atencion_tono,
        ),
        rx.cond(
            S.avisos.length() > 0,
            rx.el.ul(
                rx.foreach(S.avisos, lambda a: rx.el.li(a["texto"], class_name=a["tono"])),
                class_name="pd-at__avisos",
            ),
        ),
        rx.cond(
            S.tareas.length() > 0,
            rx.el.div(
                rx.el.h2("Tareas de hoy", class_name="pd-sub"),
                rx.el.ul(rx.foreach(S.tareas, _tarea), class_name="pd-tareas"),
                rx.cond(~S.puede_marcar, rx.el.small("Solo un técnico o un administrador puede tacharlas.")),
            ),
        ),
        class_name="pd-at",
        aria_label="Lo que pide atención",
        aria_live="polite",
    )


# ---------------------------------------------------------------- 6 · agua
def _deposito(d: rx.Var) -> rx.Component:
    return rx.el.div(
        rx.el.div(rx.el.span(d["nombre"]), rx.el.b(d["pct"])),
        rx.el.div(rx.el.i(style={"width": d["ancho"]}), class_name="pd-agua__bar"),
        rx.el.small(d["litros"]),
        class_name="pd-agua__dep " + d["clase"].to(str),
    )


def _agua() -> rx.Component:
    return rx.el.section(
        rx.el.h2("Agua", class_name="pd-sub"),
        rx.cond(
            S.agua_hay,
            rx.fragment(
                rx.el.p(rx.el.b(S.agua_total), " disponibles · ", S.agua_pct, class_name="pd-agua__total"),
                rx.cond(S.agua_autonomia != "", rx.el.p(S.agua_autonomia, class_name="pd-agua__aut")),
                rx.foreach(S.depositos, _deposito),
                rx.cond(
                    S.reparto.length() > 0,
                    rx.el.div(
                        rx.el.small("Reparto propuesto hoy", class_name="pd-agua__k"),
                        rx.foreach(
                            S.reparto,
                            lambda r: rx.el.p(rx.el.span(r["zona"]), rx.el.b(r["litros"]), rx.el.small(r["pct"]), title=r["motivo"]),
                        ),
                        class_name="pd-agua__reparto",
                    ),
                ),
            ),
            rx.el.p("Esta parcela no tiene depósitos con datos.", class_name="pd-aviso"),
        ),
        class_name="pd-agua",
    )


# ---------------------------------------------------------------- 3 · tarjetas de sensor
def _tarjeta(t: TarjetaSensor) -> rx.Component:
    return rx.el.button(
        rx.el.div(
            rx.el.span(rx.el.b(t.nombre), rx.el.small(t.descripcion, " · ", t.id)),
            rx.el.span(rx.el.i(), t.etiqueta, class_name="pd-sen__st"),
            class_name="pd-sen__h",
        ),
        rx.el.p(t.valor, rx.el.small(t.unidad), class_name="pd-sen__v"),
        rx.el.div(
            rx.el.span(style={"left": t.banda_ini.to_string() + "%", "width": t.banda_ancho.to_string() + "%"}),
            rx.cond(t.pos_valor >= 0, rx.el.i(style={"left": t.pos_valor.to_string() + "%"})),
            class_name="pd-sen__bar",
            title="Margen " + t.margen,
        ),
        rx.el.div(
            rx.el.span("margen ", t.margen),
            rx.cond(t.hora != "", rx.el.span(t.hora)),
            class_name="pd-sen__pie",
        ),
        rx.cond(
            t.sparkline != "",
            rx.el.svg(
                rx.el.svg.polyline(points=t.sparkline),
                view_box="0 0 100 30",
                preserve_aspect_ratio="none",
                aria_hidden="true",
            ),
        ),
        rx.cond(
            (t.texto_tendencia != "") | (t.prevision != ""),
            rx.el.p(
                t.texto_tendencia,
                rx.cond(t.prevision != "", rx.el.span(" · ", rx.el.em(t.prevision))),
                class_name="pd-sen__prev",
            ),
        ),
        type="button",
        on_click=S.elegir_sensor(t.id),
        aria_pressed=rx.cond(S.sensor_sel == t.id, "true", "false"),
        class_name="pd-sen " + t.clase,
    )


def _tarjetas() -> rx.Component:
    return rx.cond(
        S.hay_sensores,
        rx.el.section(rx.foreach(S.tarjetas, _tarjeta), class_name="pd-sens", aria_label="Sensores"),
        rx.el.p("Esta parcela todavía no tiene sensores.", class_name="pd-aviso"),
    )


# ---------------------------------------------------------------- 4 · gráfica del sensor
COLOR_LINEA = "var(--dm-tinta)"
COLOR_RANGO = "var(--dm-tinta)"
COLOR_MARGEN = "var(--dm-ok)"
COLOR_PREVISION = "var(--dm-acento)"


def _lienzo() -> rx.Component:
    return rx.recharts.composed_chart(
        rx.recharts.cartesian_grid(stroke_dasharray="3 3", vertical=False, stroke="var(--dm-linea)"),
        # Margen bueno (umbral bajo–alto); sin uno de los dos, llega hasta el dato más extremo.
        rx.cond(
            S.franja_y1 != "",
            rx.recharts.reference_area(
                y1=S.franja_y1, y2=S.franja_y2, fill=COLOR_MARGEN, fill_opacity=0.12, if_overflow="extendDomain"
            ),
        ),
        rx.recharts.area(
            data_key="rango", name="mín–máx", stroke="none", fill=COLOR_RANGO, fill_opacity=0.12,
            type_="monotone", is_animation_active=False, connect_nulls=False,
        ),
        rx.recharts.area(
            data_key="banda", name="margen de la previsión", stroke="none", fill=COLOR_PREVISION,
            fill_opacity=0.12, type_="monotone", is_animation_active=False,
        ),
        rx.recharts.line(
            data_key="media", name="media", stroke=COLOR_LINEA, stroke_width=2, dot=False,
            type_="monotone", is_animation_active=False,
        ),
        rx.recharts.line(
            data_key="prevista", name="prevista", stroke=COLOR_PREVISION, stroke_width=2,
            stroke_dasharray="6 4", dot=False, type_="monotone", is_animation_active=False,
        ),
        rx.recharts.x_axis(data_key="t", min_tick_gap=28, tick_line=False, stroke="var(--dm-tinta-suave)", font_size=12),
        rx.recharts.y_axis(unit=" " + S.unidad_sel, width=64, stroke="var(--dm-tinta-suave)", font_size=12, domain=["auto", "auto"]),
        rx.recharts.graphing_tooltip(),
        data=S.grafica,
        width="100%",
        height=320,
    )


def _grafica() -> rx.Component:
    boton_rango = lambda r: rx.el.button(  # noqa: E731
        r["texto"],
        type="button",
        class_name="pill pill--s",
        aria_pressed=rx.cond(S.rango == r["id"], "true", "false"),
        on_click=S.elegir_rango(r["id"]),
    )
    return rx.el.section(
        rx.el.div(
            rx.el.h2(S.titulo_grafica, rx.el.small("margen ", S.margen_sel)),
            rx.el.div(rx.foreach(S.rangos, boton_rango), class_name="pd-graf__tools"),
            rx.el.button("Exportar CSV ↓", type="button", class_name="pill pill--s", on_click=S.exportar_csv),
            class_name="pd-graf__h",
        ),
        rx.cond(
            S.stats.length() > 0,
            rx.el.div(
                rx.foreach(
                    S.stats,
                    lambda st: rx.el.div(rx.el.small(st["k"]), rx.el.b(st["v"]), rx.el.i(st["u"]), class_name=st["clase"]),
                ),
                class_name="pd-stats",
            ),
        ),
        rx.cond(
            S.cargando_grafica,
            rx.el.p("Cargando la gráfica…", class_name="pd-aviso"),
            rx.cond(
                S.aviso_grafica != "",
                rx.el.p(S.aviso_grafica, class_name="pd-aviso"),
                rx.el.div(
                    _lienzo(),
                    rx.el.div(
                        rx.el.span("media", class_name="media"),
                        rx.el.span("mín–máx del tramo", class_name="rango"),
                        rx.el.span("margen", class_name="margen"),
                        rx.cond(S.hay_prevision, rx.el.span("previsión 24 h", class_name="prev")),
                        class_name="pd-leyenda",
                    ),
                    class_name="pd-graf__lienzo",
                ),
            ),
        ),
        rx.cond(
            S.filas.length() > 0,
            rx.el.table(
                rx.el.thead(rx.el.tr(rx.el.th("Tramo"), rx.el.th("Media"), rx.el.th("Mín–máx"), rx.el.th("Estado"))),
                rx.el.tbody(
                    rx.foreach(
                        S.filas,
                        lambda f: rx.el.tr(
                            rx.el.td(f["fecha"], class_name="mono"),
                            rx.el.td(f["valor"]),
                            rx.el.td(f["rango"]),
                            rx.el.td(f["estado"], class_name=f["clase"]),
                        ),
                    )
                ),
                class_name="tbl",
            ),
        ),
        class_name="pd-graf",
        aria_label="Histórico del sensor",
    )


# ---------------------------------------------------------------- página
def _contenido() -> rx.Component:
    return rx.cond(
        S.cargando,
        rx.el.p("Cargando la parcela…", class_name="pd-aviso"),
        rx.cond(
            S.error != "",
            rx.el.div(
                rx.el.p(S.error, class_name="pd-aviso error"),
                rx.el.a("← Volver a tus parcelas", href="/parcelas", class_name="pill pill--s"),
                style={"display": "grid", "gap": "16px", "justify_items": "start"},
            ),
            rx.fragment(
                _cabecera(),
                _atencion(),
                _tarjetas(),
                _grafica(),
                rx.el.div(_agua(), tarjeta_7_dias(con_deposito=False), class_name="pd-clima"),
            ),
        ),
    )


def panel() -> rx.Component:
    """El ``<main>`` del panel con sus hojas y su arranque (para meterlo en ``layout()``)."""
    return rx.fragment(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href="/app/parcela.css"),
        rx.el.main(
            rx.el.section(
                rx.el.div(
                    rx.el.nav(
                        rx.el.a("Parcelas", href="/parcelas"), " › ", S.nombre,
                        class_name="pd__migas", aria_label="Migas",
                    ),
                    _contenido(),
                    class_name="page__in pd",
                ),
                class_name="page page--top",
            ),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-panel datos-reales", scripts=("mascota.js",)),
    )
