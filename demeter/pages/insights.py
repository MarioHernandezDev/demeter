"""``/insights?parcela=ID``: lo que Demeter calcula de una parcela (E7, issue #6, e idea #58).

Cuatro bloques, de lo más urgente a lo más «de oficina»:

1. **Riego**: qué hacer hoy y por qué (humedad, lluvia, depósitos) y el horario por zonas.
2. **Próximas 24 h**: la predicción de cada sensor con su banda y el aviso de si saldrá de margen.
3. **Sensores**: cuánto de la finca vigilan los de suelo y cuántos harían falta (idea #57).
4. **Economía**: ingresos, gastos (con el agua aparte) y saldo por periodo; apuntar movimientos.
5. **Pregúntale a Demetreo**: chatbot de árbol de decisiones (``components/chatbot.py``).

Arriba, «Descargar lecturas» baja todas las lecturas de la semana en CSV o para Excel (#8).
Estilos: ``assets/app/insights.css`` sobre ``parcela.css``. Lógica: ``InsightsState``.
"""

import reflex as rx

from demeter.components import prototipo
from demeter.components.chatbot import chatbot
from demeter.components.layout import layout
from demeter.state.auth import AuthState
from demeter.state.insights_state import InsightsState as S
from demeter.state.insights_vista import ALTO, ANCHO, CATEGORIAS, PERIODOS

HOJA = "/app/insights.css"


def _cabecera_sec(titulo: str, *derecha: rx.Component) -> rx.Component:
    return rx.el.div(rx.el.h3(titulo), *derecha, class_name="sec__h")


# ---------------------------------------------------------------- 1. riego

def _factor(f) -> rx.Component:
    return rx.el.div(rx.el.dt(f["k"]), rx.el.dd(f["v"], class_name="mono"), class_name="in-factor")


def _zona(z) -> rx.Component:
    return rx.el.tr(
        rx.el.td(z["nombre"]), rx.el.td(z["hora"], class_name="mono"), rx.el.td(z["litros"], class_name="mono"),
        rx.el.td(z["duracion"], class_name="mono"), rx.el.td(z["razon"], class_name="in-razon"),
    )


def _riego() -> rx.Component:
    r = S.riego
    return rx.el.section(
        _cabecera_sec("Riego de hoy", rx.el.span(r["agua"], class_name="dt-sec__dato")),
        rx.cond(
            r["hay"].to(bool),
            rx.el.div(
                rx.el.div(
                    rx.el.p("Consejo", class_name="kick"),
                    rx.el.h2(r["titulo"], class_name="in-riego__t"),
                    rx.el.p(r["resumen"], class_name="in-riego__txt"),
                    rx.cond(r["litros"].to(str) != "", rx.el.p(r["litros"], class_name="in-cifra")),
                    class_name="in-riego__consejo in-tono--" + r["tono"].to(str),
                ),
                rx.el.dl(rx.foreach(r["factores"].to(list[dict[str, str]]), _factor), class_name="in-factores"),
                class_name="in-riego glass",
            ),
            rx.el.p(r["resumen"], class_name="dt-vacio__txt"),
        ),
        rx.cond(
            r["zonas"].to(list[dict[str, str]]).length() > 0,
            rx.el.div(
                rx.el.table(
                    rx.el.thead(rx.el.tr(*[rx.el.th(t) for t in ("Zona", "Empieza", "Litros", "Dura", "Por qué")])),
                    rx.el.tbody(rx.foreach(r["zonas"].to(list[dict[str, str]]), _zona)),
                    class_name="in-tabla",
                ),
                class_name="in-tabla__caja",
            ),
        ),
        rx.el.p("Es una estimación con la humedad del suelo, la previsión del tiempo y el agua de los depósitos. "
                "Las horas son de la finca.", class_name="in-nota"),
        class_name="sec",
    )


# ---------------------------------------------------------------- 2. predicción

def _grafica(g) -> rx.Component:
    svg = rx.el.svg(
        rx.el.path(d=g["banda"], class_name="in-g__banda"),
        rx.cond(g["y_alto"].to(float) >= 0,
                rx.el.line(x1="0", x2=str(ANCHO), y1=g["y_alto"], y2=g["y_alto"], class_name="in-g__umbral")),
        rx.cond(g["y_bajo"].to(float) >= 0,
                rx.el.line(x1="0", x2=str(ANCHO), y1=g["y_bajo"], y2=g["y_bajo"], class_name="in-g__umbral")),
        rx.el.path(d=g["linea"], class_name="in-g__linea"),
        rx.cond(g["cruce_x"].to(float) >= 0,
                rx.el.circle(cx=g["cruce_x"], cy=g["cruce_y"], r="4", class_name="in-g__cruce")),
        view_box=f"0 0 {ANCHO:g} {ALTO:g}", preserve_aspect_ratio="none", class_name="in-g__svg",
        role="img", aria_label="Predicción de las próximas 24 horas",
    )
    return rx.el.article(
        rx.el.div(
            rx.el.div(rx.el.b(g["nombre"]), rx.el.small(g["descripcion"], " · ", g["id"], class_name="mono")),
            rx.cond(g["tendencia"].to(str) != "",
                    rx.el.span(g["flecha"], " ", g["tendencia"], class_name="in-g__tend")),
            class_name="in-g__h",
        ),
        rx.cond(
            g["hay"].to(bool),
            rx.fragment(
                svg,
                rx.el.div(rx.el.span(g["desde"], " · ", g["ahora"]), rx.el.span(g["hasta"], " · ", g["dentro_24h"]),
                          class_name="in-g__eje mono"),
            ),
        ),
        rx.el.p(g["aviso"], class_name="in-g__aviso"),
        class_name="in-g glass in-tono--" + g["tono"].to(str),
    )


def _prediccion() -> rx.Component:
    return rx.el.section(
        _cabecera_sec("Próximas 24 horas"),
        rx.cond(
            S.graficas.length() > 0,
            rx.el.div(rx.foreach(S.graficas, _grafica), class_name="in-graficas"),
            rx.el.p("Esta parcela no tiene sensores activos.", class_name="dt-vacio__txt"),
        ),
        rx.el.p("La línea es lo más probable y la sombra, el margen de error (80 %), que crece con las horas. "
                "Las líneas finas son los límites del sensor.", class_name="in-nota"),
        class_name="sec",
    )


# ---------------------------------------------------------------- 3. cobertura de sensores

def _cobertura() -> rx.Component:
    c = S.cobertura
    return rx.cond(
        c["hay"].to(bool),
        rx.el.section(
            _cabecera_sec("Sensores de suelo"),
            rx.el.div(
                rx.el.div(
                    rx.el.div(rx.el.span("Ahora"), rx.el.b(c["antes"], class_name="mono"), class_name="in-cob__fila"),
                    rx.el.div(rx.el.i(style={"width": c["ancho_antes"]}), class_name="in-cob__barra"),
                    rx.el.div(rx.el.span("Con los propuestos"), rx.el.b(c["despues"], class_name="mono"),
                              class_name="in-cob__fila"),
                    rx.el.div(rx.el.i(style={"width": c["ancho_despues"]}), class_name="in-cob__barra in-cob__barra--prop"),
                ),
                rx.el.p(c["texto"], class_name="in-riego__txt"),
                class_name="in-cob glass",
            ),
            class_name="sec",
        ),
    )


# ---------------------------------------------------------------- 4. economía

def _categoria(c) -> rx.Component:
    return rx.el.li(
        rx.el.span(c["nombre"]), rx.el.b(c["importe"], class_name="mono"),
        rx.el.div(rx.el.i(style={"width": c["ancho"]}), class_name="in-cat__barra in-cat__barra--" + c["tipo"].to(str)),
        class_name="in-cat",
    )


def _movimiento(m) -> rx.Component:
    return rx.el.tr(
        rx.el.td(m["fecha"], class_name="mono"), rx.el.td(m["concepto"]), rx.el.td(m["categoria"]),
        rx.el.td(m["importe"], class_name="mono in-imp in-imp--" + m["tipo"].to(str)),
    )


def _formulario() -> rx.Component:
    def campo(etiqueta, control):
        return rx.el.label(rx.el.span(etiqueta), control, class_name="in-campo")

    return rx.el.form(
        campo("Tipo", rx.el.select(rx.el.option("Gasto", value="expense"), rx.el.option("Ingreso", value="income"),
                                   name="kind", default_value="expense")),
        campo("Categoría", rx.el.select(*[rx.el.option(v, value=k) for k, v in CATEGORIAS.items()], name="category",
                                        default_value="agua")),
        campo("Importe (€)", rx.el.input(name="amount", type="text", input_mode="decimal", placeholder="120,50",
                                         required=True)),
        campo("Fecha", rx.el.input(name="occurred_on", type="date")),
        campo("Concepto", rx.el.input(name="description", type="text", placeholder="Recibo de agua de noviembre")),
        rx.el.div(
            rx.el.button(rx.cond(S.ocupado, "Guardando…", "Apuntar"), type="submit", disabled=S.ocupado,
                         class_name="pill pill--ink"),
            rx.el.button("Cancelar", type="button", on_click=S.alternar_apuntar, class_name="pill"),
            class_name="in-form__botones",
        ),
        on_submit=S.apuntar, reset_on_submit=True, class_name="in-form glass",
    )


def _economia() -> rx.Component:
    e = S.economia
    return rx.el.section(
        _cabecera_sec(
            "Economía",
            rx.el.div(
                *[rx.el.button(t, type="button", on_click=S.set_periodo(k), aria_pressed=S.periodo == k,
                               class_name="in-seg__b") for k, t in PERIODOS.items()],
                class_name="in-seg", role="group", aria_label="Periodo",
            ),
            rx.cond(S.puede_apuntar,
                    rx.el.button("+ Apuntar", type="button", on_click=S.alternar_apuntar, class_name="pill pill--s")),
        ),
        rx.cond(S.apuntando, _formulario()),
        rx.el.div(
            rx.el.div(rx.el.p("Ingresos", class_name="kick"), rx.el.p(e["ingresos"], class_name="in-cifra"),
                      class_name="in-kpi glass"),
            rx.el.div(rx.el.p("Gastos", class_name="kick"), rx.el.p(e["gastos"], class_name="in-cifra"),
                      rx.el.small("Agua: ", e["agua"], " ", e["agua_pct"], class_name="in-nota"), class_name="in-kpi glass"),
            rx.el.div(rx.el.p("Saldo", class_name="kick"), rx.el.p(e["saldo"], class_name="in-cifra"),
                      class_name="in-kpi glass in-tono--" + e["tono_saldo"].to(str)),
            class_name="in-kpis",
        ),
        rx.cond(
            e["vacio"].to(str) != "",
            rx.el.p(e["vacio"], class_name="dt-vacio__txt"),
            rx.el.div(
                rx.el.ul(rx.foreach(e["categorias"].to(list[dict[str, str]]), _categoria), class_name="in-cats glass"),
                rx.el.div(
                    rx.el.table(
                        rx.el.thead(rx.el.tr(*[rx.el.th(t) for t in ("Fecha", "Concepto", "Categoría", "Importe")])),
                        rx.el.tbody(rx.foreach(e["movimientos"].to(list[dict[str, str]]), _movimiento)),
                        class_name="in-tabla",
                    ),
                    class_name="in-tabla__caja",
                ),
                class_name="in-eco",
            ),
        ),
        class_name="sec",
    )


# ---------------------------------------------------------------- página

def _cabecera() -> rx.Component:
    return rx.el.header(
        rx.el.div(
            rx.el.h1("Insights"),
            rx.el.p(S.finca, rx.cond(S.lugar != "", rx.fragment(" · ", S.lugar)), class_name="pd-cab__lugar"),
        ),
        rx.el.div(
            rx.el.label("Parcela", html_for="in-parcela", class_name="sr-only"),
            rx.el.select(
                rx.foreach(S.parcelas, lambda p: rx.el.option(p["nombre"], value=p["id"])),
                id="in-parcela", value=S.pid.to_string(), on_change=S.cambiar_parcela,
            ),
            rx.el.a("Ver panel", href="/dashboard?parcela=" + S.pid.to_string(), class_name="pd-gemelo"),
            rx.el.button("Descargar lecturas (CSV)", type="button", on_click=S.descargar("csv"), class_name="pill pill--s"),
            rx.el.button("Para Excel", type="button", on_click=S.descargar("excel"), class_name="pill pill--s"),
            class_name="pd-cab__meta",
        ),
        class_name="pd-cab",
    )


def _contenido() -> rx.Component:
    return rx.fragment(
        rx.el.nav(rx.el.a("Panel", href="/dashboard"), " › Insights", class_name="pd__migas", aria_label="Migas"),
        _cabecera(),
        rx.el.div(
            rx.cond(S.error != "", rx.el.p(S.error, class_name="cu-err", role="alert")),
            rx.cond(S.aviso != "", rx.el.p(S.aviso, class_name="cu-ok", role="status")),
        ),
        rx.cond(
            S.cargando,
            rx.el.p("Calculando…", class_name="dt-vacio__txt", role="status"),
            rx.cond(S.pid > 0, rx.fragment(_riego(), _prediccion(), _cobertura(), _economia(), chatbot())),
        ),
    )


@rx.page(route="/insights", title="Insights · Demeter", on_load=[AuthState.require_login, S.cargar])
def insights() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href="/app/parcela.css"),
        rx.el.link(rel="stylesheet", href="/app/cuenta.css"),
        rx.el.link(rel="stylesheet", href=HOJA),
        rx.el.main(
            rx.el.section(rx.el.div(_contenido(), class_name="page__in pd in"), class_name="page page--top"),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-insights datos-reales", scripts=("mascota.js",)),
        activa="/insights",
    )
