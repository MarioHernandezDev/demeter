"""El panel de una parcela, que pinta ``/dashboard?parcela=ID`` (``demeter/pages/dashboard.py``).

Todo sale de la API (``demeter/state/parcela.py``); no usa plantillas ni ``assets/proto/app.js``:

Arriba, a pantalla completa, el **centro de mando** (la estética de la maqueta del prototipo, clases
``.cmd``, ``.ro``, ``.layers``, ``.irr`` y ``.fc`` de ``assets/proto/app.css``):

- Centro: el gemelo 3D de la parcela si lo tiene guardado (:func:`gemelo3d` en modo «panel») o, si
  no, su plano 2D con el contorno. Los sensores flotan encima con su valor; pulsarlos los elige.
- Izquierda (``.ro``): finca, estado, resumen y lo que pide atención; chips de sensores; la lectura
  grande del sensor elegido con su margen y su mini histórico; lugar, selector, «Editar gemelo».
- Arriba (``.layers``): «Capa», un botón por tipo de sensor, y la leyenda con todos los valores.
- Derecha (``.fc``): los 7 días y los depósitos.
- Abajo (``.irr``): el riego que aconseja la API, minutos con simulación y «Programar riego».

Debajo, el detalle:

Todo va dentro de «Datos de la finca» (:func:`datos_finca`, #122): un riel lateral con una sección
a la vista cada vez — Hoy (2), Sensores (3 y 4), Predicción, Riego y agua (6 y el riego de la antigua
``/insights``) y Economía — y «Descargar lecturas». Ver ``docs/dashboard-datos.md``.

2. Lo que pide atención: la frase de «Hoy toca» (``parcelas_vista.accion``), los riegos programados
   que tocan, las salidas de umbral previstas y la lluvia; y las tareas de hoy (una por alerta
   activa: tacharla = marcar la alerta como leída).
3. Tarjetas de sensor: valor, estado, margen, mini histórico, tendencia y salida de umbral prevista.
4. Gráfica del sensor elegido: 24 h / 7 días / 30 días con la franja mín–máx, el margen y la
   predicción a 24 h; cifras del rango, últimos tramos y exportar CSV.
6. Agua (depósitos, total, autonomía y reparto) y clima: la tarjeta «7 días»
   (``demeter/components/clima_panel.py``) de la misma finca.

``&sensor=h001`` abre ese sensor en la gráfica.
"""

from __future__ import annotations

import reflex as rx

from demeter.components import prototipo
from demeter.components.clima_panel import tarjeta_7_dias
from demeter.components.datos_finca import datos_finca
from demeter.components.gemelo3d import gemelo3d
from demeter.state import panel_vista as cm
from demeter.state.auth import AuthState
from demeter.state.parcela import ParcelaState
from demeter.state.parcela_vista import TarjetaSensor
from demeter.despliegue import ruta

S = ParcelaState


# ---------------------------------------------------------------- detalle (debajo del centro de mando)
# Mismo lenguaje que el resto de la web (assets/proto/app.css): secciones con cabecera mono y raya de
# tinta (.sec, .sec__h), tarjetas de cristal (.glass), cifras grandes en Mona Sans estrecha, pastillas
# (.pill) y la tabla .tbl. Las clases propias empiezan por «dt-» (assets/app/parcela.css).


def _cabecera_sec(titulo, *derecha: rx.Component) -> rx.Component:
    return rx.el.div(rx.el.h3(titulo), *derecha, class_name="sec__h")


# ---------------------------------------------------------------- 2 · hoy: lo que pide atención y tareas
def _tarea(t: rx.Var) -> rx.Component:
    return rx.el.li(
        rx.el.label(
            rx.el.input(
                type="checkbox",
                checked=t["hecha"].to(bool),
                disabled=~S.puede_marcar | (S.marcando != 0),
                on_change=lambda v: S.marcar_tarea(t["alerta_id"].to(int), v, t["propia_id"].to(int)),
                class_name="dt-tarea__in",
            ),
            rx.el.span(class_name="dt-tarea__caja", aria_hidden="true"),
            rx.el.span(rx.el.b(t["texto"]), rx.el.small(t["cuando"]), class_name="dt-tarea__txt"),
        ),
        class_name=rx.cond(t["hecha"].to(bool), "dt-tarea is-hecha", "dt-tarea is-" + t["tono"].to(str)),
    )


def _proxima(t: rx.Var) -> rx.Component:
    return rx.el.li(
        rx.el.span(rx.el.b(t["texto"]), rx.el.small(t["cuando"]), class_name="dt-tarea__txt"),
        rx.cond(
            S.puede_marcar,
            rx.el.button("×", type="button", on_click=S.borrar_tarea(t["id"].to(int)), class_name="dt-prox__x",
                         aria_label="Borrar la tarea", title="Borrar la tarea"),
        ),
        class_name="dt-prox",
    )


def _nueva_tarea() -> rx.Component:
    return rx.el.form(
        rx.el.input(name="title", type="text", placeholder="Qué hay que hacer (p. ej. podar el bancal 3)",
                    required=True, max_length=200, auto_focus=True, aria_label="Tarea", class_name="dt-nueva__txt"),
        rx.el.input(name="due_on", type="date", default_value=S.hoy_iso, min=S.hoy_iso, aria_label="Día",
                    class_name="dt-nueva__dia"),
        rx.el.button(rx.cond(S.guardando_tarea, "Guardando…", "Añadir"), type="submit", disabled=S.guardando_tarea,
                     class_name="pill pill--s pill--ink"),
        on_submit=S.nueva_tarea, reset_on_submit=True, class_name="dt-nueva",
    )


def _hoy() -> rx.Component:
    return rx.el.section(
        _cabecera_sec(
            rx.fragment("Hoy en ", S.nombre),
            rx.el.span(rx.el.i(), S.estado_texto, class_name="pd-estado " + S.estado_clase),
        ),
        rx.el.div(
            rx.el.article(
                rx.el.p("Lo que pide atención", class_name="kick"),
                rx.el.h2(S.atencion_titulo, class_name="dt-foco__t"),
                rx.el.p(S.atencion_texto, class_name="dt-foco__txt"),
                rx.cond(
                    S.avisos.length() > 0,
                    rx.el.ul(
                        rx.foreach(S.avisos, lambda a: rx.el.li(rx.el.i(), a["texto"], class_name="is-" + a["tono"].to(str))),
                        class_name="dt-avisos",
                    ),
                ),
                class_name="dt-foco glass is-" + S.atencion_tono,
                aria_live="polite",
            ),
            rx.el.article(
                rx.el.div(
                    rx.el.p("Tareas de hoy", class_name="kick"),
                    rx.el.span(S.tareas_pendientes, rx.el.small(" pendientes"), class_name="dt-tareas__n"),
                    class_name="dt-tareas__h",
                ),
                rx.cond(
                    S.puede_marcar,
                    rx.el.button(rx.cond(S.anadiendo_tarea, "Cancelar", "+ Añadir tarea"), type="button",
                                 on_click=S.alternar_nueva_tarea, class_name="pill pill--s dt-tareas__mas"),
                ),
                rx.cond(S.anadiendo_tarea, _nueva_tarea()),
                rx.cond(
                    S.tareas.length() > 0,
                    rx.el.ul(rx.foreach(S.tareas, _tarea), class_name="dt-tareas__l"),
                    rx.el.p("Nada que hacer hoy en esta parcela.", class_name="dt-vacio__txt"),
                ),
                rx.cond(
                    S.proximas.length() > 0,
                    rx.el.div(
                        rx.el.p("Próximas", class_name="kick"),
                        rx.el.ul(rx.foreach(S.proximas, _proxima), class_name="dt-tareas__l"),
                        class_name="dt-proximas",
                    ),
                ),
                rx.cond(~S.puede_marcar, rx.el.small("Solo un técnico o un administrador puede tacharlas.", class_name="dt-nota")),
                class_name="dt-tareas glass",
            ),
            class_name="dt-hoy",
        ),
        class_name="sec",
        aria_label="Lo que pide atención hoy",
    )


# ---------------------------------------------------------------- 6 · agua
def _deposito(d: rx.Var) -> rx.Component:
    return rx.el.div(
        rx.el.div(rx.el.span(d["nombre"]), rx.el.b(d["pct"]), class_name="dt-dep__h"),
        rx.el.div(rx.el.i(style={"width": d["ancho"]}), class_name="dt-dep__bar"),
        rx.el.small(d["litros"], class_name="mono"),
        class_name="dt-dep " + d["clase"].to(str),
    )


def _agua() -> rx.Component:
    return rx.el.section(
        _cabecera_sec("Agua", rx.cond(S.agua_hay, rx.el.span(S.agua_pct, " de capacidad", class_name="dt-sec__dato"))),
        rx.cond(
            S.agua_hay,
            rx.el.div(
                rx.el.article(
                    rx.el.p("Disponible ahora", class_name="kick"),
                    rx.el.p(S.agua_total, class_name="dt-cifra"),
                    rx.cond(S.agua_autonomia != "", rx.el.p(S.agua_autonomia, class_name="dt-agua__aut")),
                    rx.el.div(rx.foreach(S.depositos, _deposito), class_name="dt-deps"),
                    class_name="dt-agua__total glass",
                ),
                rx.el.article(
                    rx.el.p("Reparto propuesto hoy", class_name="kick"),
                    rx.cond(
                        S.reparto.length() > 0,
                        rx.el.ul(
                            rx.foreach(
                                S.reparto,
                                lambda r: rx.el.li(
                                    rx.el.b(r["pct"]),
                                    rx.el.span(r["zona"], rx.el.small(r["motivo"])),
                                    rx.el.em(r["litros"], class_name="mono"),
                                    title=r["motivo"],
                                ),
                            ),
                            class_name="dt-reparto",
                        ),
                        rx.el.p("Hoy no hay reparto: no toca regar.", class_name="dt-vacio__txt"),
                    ),
                    class_name="dt-agua__rep glass",
                ),
                class_name="dt-agua",
            ),
            rx.el.div(
                rx.el.p("Sin depósitos", class_name="kick"),
                rx.el.p("Esta parcela no tiene depósitos con datos.", class_name="dt-vacio__txt"),
                class_name="dt-vacio glass",
            ),
        ),
        class_name="sec",
        aria_label="Agua",
    )


# ---------------------------------------------------------------- 3 · tarjetas de sensor
def _tarjeta(t: TarjetaSensor) -> rx.Component:
    return rx.el.button(
        rx.el.div(
            rx.el.span(t.nombre, class_name="kick"),
            rx.cond(~S.esperando, rx.el.span(rx.el.i(), t.etiqueta, class_name="dt-sen__st")),
            class_name="dt-sen__h",
        ),
        rx.el.p(t.valor, rx.el.small(t.unidad), class_name="dt-sen__v"),
        rx.el.div(
            rx.el.span(class_name="dt-sen__band", style={"left": t.banda_ini.to_string() + "%", "width": t.banda_ancho.to_string() + "%"}),
            rx.cond(t.pos_valor >= 0, rx.el.span(class_name="dt-sen__dot", style={"left": t.pos_valor.to_string() + "%"})),
            class_name="dt-sen__bar",
            title="Margen " + t.margen,
        ),
        rx.el.div(rx.el.span("margen ", t.margen), rx.cond(t.hora != "", rx.el.span(t.hora)), class_name="dt-sen__pie mono"),
        rx.cond(t.bateria != "", _bateria(t)),
        rx.cond(
            t.sparkline != "",
            rx.el.svg(
                rx.el.svg.polyline(points=t.sparkline),
                view_box="0 0 100 30",
                preserve_aspect_ratio="none",
                aria_hidden="true",
                class_name="dt-sen__spark",
            ),
        ),
        rx.cond(
            (t.texto_tendencia != "") | (t.prevision != ""),
            rx.el.p(
                t.texto_tendencia,
                rx.cond(t.prevision != "", rx.el.span(" · ", rx.el.em(t.prevision))),
                class_name="dt-sen__prev",
            ),
        ),
        rx.el.small(rx.cond(t.descripcion != "", t.descripcion + " · " + t.id, t.id), class_name="dt-sen__id mono"),
        type="button",
        on_click=S.elegir_sensor(t.id),
        aria_pressed=rx.cond(S.sensor_sel == t.id, "true", "false"),
        class_name="dt-sen glass " + t.clase,
    )


def _bateria(t: TarjetaSensor) -> rx.Component:
    """«Batería 64 %» o «Batería baja · 15 %» con su icono: el aviso va en texto, no solo en color."""
    return rx.el.p(
        rx.el.svg(
            rx.el.svg.rect(x="1", y="3", width="11", height="8", rx="1.5"),
            rx.el.svg.path(d="M14 6v2"),
            rx.el.svg.rect(x="3", y="5", width=rx.cond(t.bateria_baja, "2", "7"), height="4", class_name="dt-bat__nivel"),
            view_box="0 0 16 14", aria_hidden="true", class_name="dt-bat__ico",
        ),
        rx.cond(t.bateria_baja, "Batería baja · ", "Batería "),
        t.bateria,
        class_name=rx.cond(t.bateria_baja, "dt-bat is-baja mono", "dt-bat mono"),
    )


def _tarjetas() -> rx.Component:
    return rx.el.section(
        _cabecera_sec(
            rx.fragment("Sensores · ", S.tarjetas.length()),
            rx.el.span(S.resumen, class_name="dt-sec__dato"),
        ),
        rx.cond(
            S.hay_sensores,
            rx.fragment(
                rx.cond(S.esperando, rx.el.p(
                    "Esperando datos: los sensores aún no han enviado lecturas.", class_name="dt-vacio__txt", role="status")),
                rx.el.div(rx.foreach(S.tarjetas, _tarjeta), class_name="dt-sens"),
            ),
            rx.el.div(
                rx.el.p("Sin sensores", class_name="kick"),
                rx.el.p("Esta parcela todavía no tiene sensores.", class_name="dt-vacio__txt"),
                class_name="dt-vacio glass",
            ),
        ),
        class_name="sec",
        aria_label="Sensores",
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
    vacio = rx.el.div(
        rx.el.p("Sin lecturas", class_name="kick"),
        rx.el.p(S.aviso_grafica, class_name="dt-vacio__txt"),
        rx.cond(
            S.rango != "30d",
            rx.el.button(
                "Ver un rango más largo →",
                type="button",
                class_name="pill pill--s",
                on_click=S.elegir_rango(rx.cond(S.rango == "24h", "7d", "30d")),
            ),
        ),
        class_name="dt-vacio dt-vacio--graf",
    )
    return rx.el.section(
        rx.el.div(
            rx.el.h3("Histórico · ", S.titulo_grafica),
            rx.el.span("margen ", S.margen_sel, class_name="dt-sec__dato"),
            rx.el.div(rx.foreach(S.rangos, boton_rango), class_name="seg"),
            rx.el.button("Exportar CSV ↓", type="button", class_name="pill pill--s pill--ink", on_click=S.exportar_csv),
            class_name="sec__h dt-graf__h",
        ),
        rx.cond(
            S.stats.length() > 0,
            rx.el.div(
                rx.foreach(
                    S.stats,
                    lambda st: rx.el.div(
                        rx.el.small(st["k"], class_name="kick"),
                        rx.el.p(st["v"], rx.el.small(st["u"]), class_name="dt-cifra dt-cifra--m"),
                        class_name="dt-stat " + st["clase"].to(str),
                    ),
                ),
                class_name="dt-stats",
            ),
        ),
        rx.el.div(
            rx.cond(
                S.cargando_grafica,
                rx.el.div(rx.el.p("Cargando", class_name="kick"), rx.el.p("Pidiendo el histórico…", class_name="dt-vacio__txt"), class_name="dt-vacio dt-vacio--graf"),
                rx.cond(
                    S.aviso_grafica != "",
                    vacio,
                    rx.fragment(
                        _lienzo(),
                        rx.el.div(
                            rx.el.span("media", class_name="media"),
                            rx.el.span("mín–máx del tramo", class_name="rango"),
                            rx.el.span("margen", class_name="margen"),
                            rx.cond(S.hay_prevision, rx.el.span("previsión 24 h", class_name="prev")),
                            class_name="pd-leyenda mono",
                        ),
                    ),
                ),
            ),
            class_name="dt-graf glass",
        ),
        rx.cond(
            S.filas.length() > 0,
            rx.el.div(
                rx.el.p("Últimos tramos", class_name="kick"),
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
                class_name="dt-tabla",
            ),
        ),
        class_name="sec",
        aria_label="Histórico del sensor",
    )


# ---------------------------------------------------------------- centro de mando
def _pin(p: rx.Var) -> rx.Component:
    """Etiqueta de un sensor sobre el plano 2D (la del 3D la pinta ``vista3d.jsx``, igual)."""
    estado = rx.match(p["clase"].to(str), ("warn", " is-warn"), ("off", " is-off"), "").to(str)
    elegido = rx.cond(S.sensor_sel == p["id"].to(str), " is-sel", "").to(str)
    clase = "tw__pin" + estado + elegido
    return rx.el.button(
        rx.el.b(p["valor"]),
        rx.el.span(p["nombre"]),
        rx.el.i(),
        type="button",
        title=p["id"],
        class_name=clase,
        style={"left": p["left"], "top": p["top"]},
        on_click=S.elegir_sensor(p["id"].to(str)),
    )


def _plano() -> rx.Component:
    """Plano 2D: contorno (y muros, si los hay) en una caja ``cm.ANCHO × cm.ALTO``."""
    return rx.el.div(
        rx.el.div(
            rx.el.svg(
                rx.el.svg.polygon(points=S.plano_contorno, class_name="plano__sombra"),
                rx.el.svg.polygon(points=S.plano_contorno, class_name="plano__finca"),
                rx.foreach(S.plano_muros, lambda m: rx.el.svg.polyline(points=m, class_name="plano__muro")),
                rx.el.svg.g(
                    rx.el.svg.line(x1="0", y1="0", x2=S.plano_escala_px.to_string(), y2="0"),
                    rx.el.svg.text(S.plano_escala_txt, x="0", y="-8"),
                    class_name="plano__escala",
                    transform=f"translate(40 {cm.ALTO - 30})",
                ),
                view_box=f"0 0 {cm.ANCHO} {cm.ALTO}",
                aria_label="Plano de la parcela",
                role="img",
            ),
            rx.foreach(S.plano_pines, _pin),
            class_name="plano__caja",
        ),
        rx.el.p(
            "Plano 2D · ",
            rx.cond(S.puede_marcar, rx.el.a("haz su gemelo 3D", href="/parcelas/nueva?editar=" + S.pid.to_string()), "aún sin gemelo 3D"),
            class_name="plano__nota mono",
        ),
        class_name=rx.cond(S.capa == "bn", "plano", "plano plano--color"),
    )


def _centro() -> rx.Component:
    return rx.el.div(
        rx.match(
            S.gemelo_modo,
            (
                "3d",
                gemelo3d(
                    api=S.api_url,
                    token=AuthState.token,
                    parcela=S.pid,
                    version=0,
                    modo="panel",
                    capa=S.capa,
                    sensores=S.pines,
                    sel=S.sensor_sel,
                    on_sensor=S.elegir_sensor,
                    on_caducada=AuthState.sesion_caducada,
                ),
            ),
            ("2d", _plano()),
            (
                "nada",
                rx.el.div(
                    rx.el.b("Esta parcela aún no tiene contorno"),
                    rx.el.small("Dibújalo para ver su plano y su gemelo 3D."),
                    rx.cond(
                        S.puede_marcar,
                        rx.el.a("Dibujar contorno", href="/parcelas/nueva?editar=" + S.pid.to_string(), class_name="pill pill--s"),
                    ),
                    class_name="plano__vacio",
                ),
            ),
            rx.el.div(rx.el.small("Cargando el gemelo…"), class_name="plano__vacio"),
        ),
        rx.el.p(
            rx.cond(S.gemelo_modo == "3d", "Arrastra para girar · pulsa un sensor", "Pulsa un sensor"),
            class_name="tw__hint mono",
        ),
        class_name="tw cm-tw",
    )


def _chip(t: TarjetaSensor) -> rx.Component:
    return rx.el.button(
        rx.el.i(class_name=rx.match(t.clase, ("warn", "is-warn"), ("off", "is-off"), "")),
        t.nombre,
        # el nombre que se le puso al sensor; sin nombre, su código (así dos sensores del mismo tipo se distinguen)
        rx.el.small(rx.cond(t.descripcion != "", t.descripcion, t.id), class_name="chip__n"),
        rx.el.b(t.valor, " ", t.unidad),
        type="button",
        class_name="chip",
        aria_pressed=rx.cond(S.sensor_sel == t.id, "true", "false"),
        on_click=S.elegir_sensor(t.id),
        title=rx.cond(t.descripcion != "", t.descripcion + " · " + t.id, t.id),
    )


def _lectura() -> rx.Component:
    """``.ro``: la columna de la izquierda."""
    sel = S.sel
    return rx.el.aside(
        rx.el.p(
            S.nombre,
            " · ",
            rx.cond(S.en_vivo, rx.el.span(class_name="liveDot")),
            rx.cond(S.en_vivo, "En directo", S.actualizado),
            class_name="kick",
        ),
        rx.el.h1(S.resumen, rx.el.br(), rx.el.em(S.atencion_titulo), class_name="ro__title"),
        rx.cond(S.atencion_texto != "", rx.el.p(S.atencion_texto, class_name="ro__frase")),
        rx.el.div(rx.foreach(S.tarjetas, _chip), class_name="ro__chips"),
        rx.cond(
            S.hay_sensores,
            rx.el.div(
                rx.el.p(sel.nombre, rx.el.span(" · ", rx.cond(sel.descripcion != "", sel.descripcion + " · " + sel.id, sel.id), class_name="ro__id"), class_name="ro__name"),
                rx.el.p(sel.valor, rx.el.small(sel.unidad), class_name="ro__v"),
                rx.el.p(
                    sel.etiqueta,
                    rx.cond(sel.texto_tendencia != "", rx.el.span(" · ", sel.texto_tendencia)),
                    rx.cond(sel.prevision != "", rx.el.span(" · ", sel.prevision)),
                    class_name="ro__st",
                ),
                rx.el.div(
                    rx.el.span(class_name="ro__band", style={"left": sel.banda_ini.to_string() + "%", "width": sel.banda_ancho.to_string() + "%"}),
                    rx.cond(sel.pos_valor >= 0, rx.el.span(class_name="ro__dot", style={"left": sel.pos_valor.to_string() + "%"})),
                    class_name="ro__range",
                ),
                rx.el.div(rx.el.span("margen"), rx.el.span(sel.margen), rx.el.span(sel.hora), class_name="ro__ends mono"),
                rx.cond(sel.bateria != "", _bateria(sel)),
                rx.cond(
                    sel.sparkline != "",
                    rx.el.svg(
                        rx.el.svg.polyline(points=sel.sparkline),
                        view_box="0 0 100 30",
                        preserve_aspect_ratio="none",
                        aria_hidden="true",
                        class_name="ro__spark",
                    ),
                ),
                class_name="ro__read",
            ),
            rx.el.p("Esta parcela todavía no tiene sensores.", class_name="ro__st"),
        ),
        rx.el.div(
            rx.el.p(S.lugar),
            rx.el.span(rx.el.i(), S.estado_texto, class_name="pd-estado " + S.estado_clase),
            rx.cond(
                S.otras_parcelas.length() > 1,
                rx.el.select(
                    rx.foreach(S.otras_parcelas, lambda p: rx.el.option(p["nombre"], value=p["id"])),
                    value=S.pid.to_string(),
                    on_change=S.cambiar_parcela,
                    aria_label="Cambiar de parcela",
                ),
            ),
            rx.cond(
                S.puede_marcar & (S.pid > 0),
                rx.el.a("Editar gemelo", href="/parcelas/nueva?editar=" + S.pid.to_string(), class_name="pd-gemelo",
                        title="Revisar los bancales y ver la finca en 3D"),
            ),
            rx.cond(
                S.puede_marcar & (S.pid > 0),
                rx.el.button("Eliminar parcela", type="button", on_click=S.abrir_borrar, class_name="pd-gemelo pd-borrar",
                             title="Eliminar esta parcela para siempre"),
            ),
            rx.cond(S.actualizado != "", rx.el.small("Actualizado ", S.actualizado, class_name="mono")),
            class_name="ro__meta",
        ),
        class_name=rx.match(S.sel.clase, ("warn", "ro glass is-warn"), ("off", "ro glass is-off"), "ro glass"),
        aria_live="polite",
    )


# (clave, nombre, trazos del icono 24×24): el mismo menú «Capas» que el mapa de /parcelas
CAPAS = (
    ("color", "Color real", ("M4.5 5.5h15v13h-15z", "M4.5 15.5l4-4 4 4 3-3 4 4")),
    ("colores", "Colores", ("M5 19c0-8 5-13 14-14-1 9-6 14-14 14z", "M5 19l7-7")),
    ("bn", "Blanco y negro", ("M12 4a8 8 0 1 0 0 16 8 8 0 1 0 0-16z", "M12 4v16")),
)
ICONO_CAPAS = ("M12 3.5l9 5-9 5-9-5z", "M3 13l9 5 9-5")


def _ic(trazos: tuple[str, ...]) -> rx.Component:
    return rx.el.svg(*[rx.el.svg.path(d=d) for d in trazos], view_box="0 0 24 24", class_name="cm-ic", aria_hidden="true")


def _menu_capas() -> rx.Component:
    """Botón con el icono de capas y, al pulsarlo, la lista de capas (pastilla de tinta en la elegida)."""
    return rx.el.div(
        rx.el.button(
            _ic(ICONO_CAPAS),
            rx.el.span("Capas"),
            type="button",
            aria_expanded=rx.cond(S.capas_abiertas, "true", "false"),
            aria_controls="cm-capas",
            on_click=S.alternar_capas,
            class_name="cm-capas__btn",
        ),
        rx.cond(
            S.capas_abiertas,
            rx.el.div(
                rx.el.p("Capas", class_name="cm-capas__cab"),
                rx.el.div(
                    rx.el.span(class_name="cm-capas__pulgar", aria_hidden="true"),
                    *[
                        rx.el.button(_ic(trazos), texto, type="button", aria_pressed=rx.cond(S.capa == clave, "true", "false"),
                                     on_click=S.poner_capa(clave))
                        for clave, texto, trazos in CAPAS
                    ],
                    class_name="cm-capas__lista",
                    style={"--i": rx.match(S.capa, *[(c[0], i) for i, c in enumerate(CAPAS)], 0)},
                ),
                id="cm-capas",
                role="group",
                aria_label="Capa del gemelo",
                class_name="cm-capas__menu glass",
            ),
        ),
        class_name="cm-capas",
    )


def _capas() -> rx.Component:
    """``.layers``: menú de capas (3D y plano), «Editar gemelo» y la leyenda de sensores."""
    return rx.el.div(
        _menu_capas(),
        rx.cond(
            S.puede_marcar & (S.pid > 0),
            rx.el.a(
                rx.cond(S.gemelo_modo == "3d", "Editar gemelo", "Hacer gemelo 3D"),
                href="/parcelas/nueva?editar=" + S.pid.to_string(),
                class_name="cm-editar",
                title="Revisar muros, bancales y cotas del gemelo",
            ),
        ),
        rx.cond(
            S.puede_marcar & (S.pid > 0) & (S.gemelo_modo == "3d"),
            rx.el.a("Editar finca", href="/parcelas/finca?id=" + S.pid.to_string(), class_name="cm-editar",
                    title="Poner, mover y borrar árboles y zonas sobre el 3D"),
        ),
        rx.cond(
            S.puede_marcar & (S.pid > 0) & (S.gemelo_modo != "nada"),
            rx.el.a("Cambiar borde", href="/parcelas/nueva?contorno=" + S.pid.to_string(), class_name="cm-editar",
                    title="Mover la linde de la parcela en el mapa"),
        ),
        rx.cond(
            S.hay_sensores,
            rx.el.div(
                rx.foreach(
                    S.tarjetas,
                    lambda t: rx.el.span(rx.el.i(class_name="cm-ley " + t.clase), t.id, " · ", t.valor, " ", t.unidad),
                ),
                class_name="legend mono",
            ),
        ),
        class_name="layers glass",
    )


def _deposito_fc(d: rx.Var) -> rx.Component:
    return rx.el.p(
        rx.el.span(d["nombre"]),
        rx.el.b(d["pct"]),
        rx.el.span(rx.el.i(style={"width": d["ancho"]}), class_name="fc__bar"),
        rx.el.small(d["litros"]),
        class_name="fc__water mono " + d["clase"].to(str),
    )


def _clima() -> rx.Component:
    return tarjeta_7_dias(
        False,
        rx.cond(
            S.agua_hay,
            rx.fragment(
                rx.foreach(S.depositos, _deposito_fc),
                rx.el.small(S.agua_total, " disponibles", rx.cond(S.agua_autonomia != "", rx.fragment(" · ", S.agua_autonomia)), class_name="fc__aut mono"),
            ),
        ),
    )


def _mini_grafica() -> rx.Component:
    return rx.recharts.composed_chart(
        rx.recharts.reference_area(
            y1=S.franja_y1, y2=S.franja_y2, fill=COLOR_MARGEN, fill_opacity=0.12, if_overflow="extendDomain"
        ),
        rx.recharts.line(data_key="media", stroke=COLOR_LINEA, stroke_width=1.6, dot=False, type_="monotone", is_animation_active=False),
        rx.recharts.line(
            data_key="prevista", stroke="var(--dm-ok)", stroke_width=2, stroke_dasharray="4 4", dot=False,
            type_="monotone", is_animation_active=False,
        ),
        rx.recharts.x_axis(data_key="t", hide=True),
        rx.recharts.y_axis(hide=True, domain=["auto", "auto"]),
        rx.recharts.graphing_tooltip(),
        data=S.grafica,
        width="100%",
        height=110,
        margin={"top": 6, "right": 6, "bottom": 0, "left": 6},
    )


def _riego() -> rx.Component:
    """``.irr``: el consejo de riego, la barra de minutos (simula al soltarla) y «Programar riego»."""
    return rx.el.section(
        rx.el.div(
            rx.el.p(S.riego_kick, rx.cond(S.riego_accion != "", rx.fragment(" · ", S.riego_accion)), class_name="kick"),
            rx.cond(
                S.riego_litros != "",
                rx.el.p("Aplica ", rx.el.b(S.riego_litros, " L"), " en ", rx.el.b(S.riego_minutos, " min"),
                        rx.cond(S.riego_por_arbol != "", rx.fragment(" · unos ", rx.el.b(S.riego_por_arbol, " L"), " por árbol")),
                        class_name="irr__t"),
                rx.el.p("Riego de ", rx.el.b(S.riego_minutos, " min"), class_name="irr__t"),
            ),
            rx.el.input(
                type="range",
                min="5",
                max=str(cm.MINUTOS_MAX),
                step="5",
                value=S.riego_minutos,
                on_change=S.mover_minutos.debounce(80),
                on_mouse_up=S.simular_riego,
                on_blur=S.simular_riego,
                on_key_up=S.simular_riego,
                class_name="irr__range",
                style={"--f": S.riego_relleno},
                aria_label="Minutos de riego",
            ),
            rx.el.div(
                rx.el.span("suelo ahora ", rx.el.b(rx.cond(S.riego_suelo != "", S.riego_suelo, "—"))),
                rx.el.span("→"),
                rx.el.span(
                    "tras regar ",
                    rx.el.b(rx.cond(S.riego_simulando, "…", rx.cond(S.riego_despues != "", S.riego_despues, "suelta la barra"))),
                ),
                class_name=rx.cond(S.riego_despues != "", "irr__out mono is-ok", "irr__out mono"),
            ),
            class_name="irr__a",
        ),
        rx.el.div(
            rx.el.p(
                rx.cond(S.riego_frase != "", S.riego_frase, S.atencion_texto),
                class_name="irr__frase",
            ),
            rx.cond(S.grafica.length() > 0, _mini_grafica()),
            rx.el.p(
                S.titulo_grafica,
                rx.cond(S.riego_lluvia != "", rx.fragment(" · lluvia ", S.riego_lluvia)),
                rx.cond(S.riego_deposito != "", rx.fragment(" · depósito ", S.riego_deposito)),
                rx.cond(~S.riego_suficiente, rx.fragment(" · no hay agua suficiente")),
                rx.cond(S.riego_sim_aviso != "", rx.fragment(" · ", S.riego_sim_aviso)),
                class_name="irr__pie mono",
            ),
            class_name="irr__chart",
        ),
        rx.cond(
            S.puede_marcar,
            rx.el.button(
                rx.el.span(class_name="irr__fill"),
                rx.el.span(rx.cond(S.programando, "Programando…", "Programar riego")),
                type="button",
                class_name=rx.cond(S.programando, "irr__go is-busy", "irr__go"),
                on_click=S.programar_riego,
                disabled=S.programando,
            ),
            rx.el.span("Solo un técnico o un administrador programa riegos.", class_name="irr__solo mono"),
        ),
        class_name="irr glass",
        aria_label="Riego",
    )


def _volver() -> rx.Component:
    """Vuelta al mapa: botón de cristal sobre el gemelo; al pasar el ratón asoma «Mapa»."""
    return rx.el.a(rx.icon("arrow-left", size=18, aria_hidden="true"), rx.el.span("Mapa", class_name="cm-volver__t"),
                   href="/parcelas", view_transition=True, data_dm_vt="", aria_label="Volver al mapa",
                   title="Volver al mapa", class_name="glass cm-volver")


def _mando() -> rx.Component:
    return rx.el.section(_centro(), _volver(), _lectura(), rx.cond(S.gemelo_modo != "", _capas()), _riego(), _clima(), class_name="cmd cm")


# ---------------------------------------------------------------- página
def _detalle() -> rx.Component:
    """Lo de debajo del centro de mando: todos los datos en detalle."""
    return rx.el.section(
        rx.el.div(
            datos_finca(hoy=_hoy(), sensores=rx.fragment(_tarjetas(), _grafica()), agua=_agua()),
            class_name="page__in pd dt",
        ),
        class_name="page page--below",
        id="contenido",
    )


def _contenido() -> rx.Component:
    aviso = lambda *hijos: rx.el.section(  # noqa: E731
        rx.el.div(*hijos, class_name="page__in pd"), class_name="page page--top"
    )
    return rx.cond(
        S.cargando,
        aviso(
            rx.el.div(
                rx.el.span(class_name="pd-carga__aguacate", aria_hidden="true"),
                rx.el.p("Cargando la parcela…", class_name="kick"),
                class_name="pd-carga",
                role="status",
            )
        ),
        rx.cond(
            S.error != "",
            aviso(
                rx.el.div(
                    rx.el.p(S.error, class_name="pd-aviso error"),
                    rx.el.a("← Volver a tus parcelas", href="/parcelas", class_name="pill pill--s"),
                    style={"display": "grid", "gap": "16px", "justify_items": "start"},
                )
            ),
            rx.fragment(_mando(), _detalle()),
        ),
    )


def _borrar() -> rx.Component:
    """Confirmación de «Eliminar parcela»: lo que se pierde, «no se deshace» y escribir su nombre."""
    return rx.cond(
        S.borrar_abierto,
        rx.el.div(
            rx.el.div(
                rx.el.h2("¿Seguro? Esto no se deshace", id="borrar-titulo"),
                rx.cond(
                    S.borrar_nombre != "",
                    rx.fragment(
                        rx.el.p("Vas a eliminar ", rx.el.b("«", S.borrar_nombre, "»"), " para siempre, con todo lo suyo:"),
                        rx.cond(
                            S.borrar_resumen.length() > 0,
                            rx.el.ul(rx.foreach(S.borrar_resumen, lambda x: rx.el.li(x)), class_name="pd-borrar__lista"),
                            rx.el.p("No tiene sensores, lecturas ni gemelo guardados.", class_name="pd-borrar__nota"),
                        ),
                        rx.el.p("Si solo quieres dejar de verla, un administrador puede darla de baja: eso sí se puede deshacer.",
                                class_name="pd-borrar__nota"),
                        rx.el.label(
                            rx.el.span("Escribe el nombre de la parcela para confirmar"),
                            rx.el.input(value=S.borrar_escrito, on_change=S.escribir_borrar, placeholder=S.borrar_nombre,
                                        auto_complete="off", auto_focus=True, aria_label="Nombre de la parcela"),
                            class_name="pd-borrar__campo",
                        ),
                    ),
                    rx.cond(S.borrar_error == "", rx.el.p("Comprobando lo que tiene la parcela…")),
                ),
                rx.cond(S.borrar_error != "", rx.el.p(S.borrar_error, class_name="pd-borrar__error", role="alert")),
                rx.el.div(
                    rx.el.button("Cancelar", type="button", on_click=S.cerrar_borrar, disabled=S.borrando, class_name="pd-borrar__btn"),
                    rx.el.button(
                        rx.cond(S.borrando, "Eliminando…", "Eliminar para siempre"),
                        type="button", on_click=S.borrar_parcela, disabled=~S.borrar_coincide | S.borrando,
                        class_name="pd-borrar__btn pd-borrar__btn--peligro",
                    ),
                    class_name="pd-borrar__acciones",
                ),
                class_name="pd-borrar__caja",
                role="alertdialog", aria_modal="true", aria_labelledby="borrar-titulo",
            ),
            class_name="pd-borrar__fondo",
        ),
    )


def panel() -> rx.Component:
    """El ``<main>`` del panel con sus hojas y su arranque (para meterlo en ``layout()``)."""
    return rx.fragment(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=ruta("/app/parcela.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/datos.css")),
        rx.el.main(_contenido(), id="top"),
        _borrar(),
        prototipo.preparar("app has-tabs p-panel datos-reales", scripts=("mascota.js", "cuenta.js")),
    )
