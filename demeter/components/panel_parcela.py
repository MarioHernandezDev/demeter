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

Debajo, el detalle de siempre:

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
from demeter.components.gemelo3d import gemelo3d
from demeter.state import panel_vista as cm
from demeter.state.auth import AuthState
from demeter.state.parcela import ParcelaState
from demeter.state.parcela_vista import TarjetaSensor

S = ParcelaState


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
        class_name=rx.cond(S.capa == "color", "plano plano--color", "plano"),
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
        rx.el.b(t.valor, " ", t.unidad),
        type="button",
        class_name="chip",
        aria_pressed=rx.cond(S.sensor_sel == t.id, "true", "false"),
        on_click=S.elegir_sensor(t.id),
        title=t.descripcion + " · " + t.id,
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
                rx.el.p(sel.nombre, rx.el.span(" · ", sel.descripcion, " · ", sel.id, class_name="ro__id"), class_name="ro__name"),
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
            rx.cond(S.actualizado != "", rx.el.small("Actualizado ", S.actualizado, class_name="mono")),
            class_name="ro__meta",
        ),
        class_name=rx.match(S.sel.clase, ("warn", "ro glass is-warn"), ("off", "ro glass is-off"), "ro glass"),
        aria_live="polite",
    )


CAPAS = (("color", "Color real"), ("bn", "Blanco y negro"))


def _capas() -> rx.Component:
    """``.layers``: color real o blanco y negro (3D y plano), «Editar gemelo» y la leyenda de sensores."""
    return rx.el.div(
        rx.el.span("Capa", class_name="kick"),
        *[
            rx.el.button(texto, type="button", aria_pressed=rx.cond(S.capa == clave, "true", "false"), on_click=S.poner_capa(clave))
            for clave, texto in CAPAS
        ],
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
        role="group",
        aria_label="Capa del gemelo",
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
                rx.el.p("Aplica ", rx.el.b(S.riego_litros, " L"), " en ", rx.el.b(S.riego_minutos, " min"), class_name="irr__t"),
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


def _mando() -> rx.Component:
    return rx.el.section(_centro(), _lectura(), rx.cond(S.gemelo_modo != "", _capas()), _riego(), _clima(), class_name="cmd cm")


# ---------------------------------------------------------------- página
def _detalle() -> rx.Component:
    """Lo de debajo del centro de mando: todos los datos en detalle."""
    return rx.el.section(
        rx.el.div(
            rx.el.nav(
                rx.el.a("Parcelas", href="/parcelas"), " › ", S.nombre,
                class_name="pd__migas", aria_label="Migas",
            ),
            _atencion(),
            _tarjetas(),
            _grafica(),
            rx.el.div(_agua(), class_name="pd-clima"),
            class_name="page__in pd",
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
        aviso(rx.el.p("Cargando la parcela…", class_name="pd-aviso")),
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


def panel() -> rx.Component:
    """El ``<main>`` del panel con sus hojas y su arranque (para meterlo en ``layout()``)."""
    return rx.fragment(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href="/app/parcela.css"),
        rx.el.main(_contenido(), id="top"),
        prototipo.preparar("app has-tabs p-panel datos-reales", scripts=("mascota.js",)),
    )
