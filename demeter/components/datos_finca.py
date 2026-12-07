"""«Datos de la finca»: todo lo que va debajo del gemelo digital en el panel (#122; antes también ``/insights``).

Un riel vertical a la izquierda (icono y nombre de cada sección, con una pastilla que se desliza
a la activa) y una sola sección a la vista a la derecha, para que el panel no reviente de datos:

- **Hoy**: lo que pide atención y las tareas (``panel_parcela._hoy``).
- **Sensores**: las tarjetas de sensor y el histórico del elegido (``_tarjetas`` y ``_grafica``).
- **Predicción**: cuánto de la finca vigilan los de suelo (idea #57) y las 24 h de cada sensor.
- **Riego y agua**: el porqué del consejo (humedad, lluvia, depósitos), el horario por zonas y los
  depósitos con su reparto (``_agua``). El consejo en sí ya está en la barra de riego del centro de mando.
- **Economía**: ingresos, gastos (el agua aparte) y saldo por periodo; desglose, movimientos y «+ Apuntar».

Las secciones que ya tenía el panel llegan como argumentos de :func:`datos_finca` (así este
módulo no importa ``panel_parcela``, que es quien lo usa).

En la cabecera, «Descargar lecturas» (CSV o para Excel, ``GET /api/parcels/{id}/export.csv``).
Al cambiar de sección, ``rx.match`` monta nodos nuevos y las tarjetas vuelven a entrar en cascada
(``assets/app/datos.css``); las cifras con ``data-cuenta`` cuentan desde 0 (``assets/proto/cuenta.js``).
Estado: :class:`DatosFincaState`. Plan y decisiones: ``docs/dashboard-datos.md``.
"""

from __future__ import annotations

import reflex as rx

from demeter.state.datos_finca import DatosFincaState as S
from demeter.state.datos_finca_vista import ALTO, ANCHO, CATEGORIAS, PERIODOS

# (clave, etiqueta, trazos del icono 24×24)
RIEL = (
    ("hoy", "Hoy", ("M5 12.5l4.5 4.5L19 7.5",)),
    ("sensores", "Sensores", ("M3 12h4l2.5-6 5 12 2.5-6h4",)),
    ("prediccion", "Predicción", ("M4 17l5.5-5.5 4 4L20 9", "M15 9h5v5")),
    ("riego", "Riego", ("M12 3.5c3.2 3.8 5.5 6.6 5.5 9.5a5.5 5.5 0 01-11 0c0-2.9 2.3-5.7 5.5-9.5z",)),
    ("economia", "Economía", ("M17 6.8a6.2 6.2 0 1 0 0 10.4", "M4.5 10.5h8.5M4.5 13.5h8.5")),
)


def _cabecera(titulo: str, *derecha: rx.Component) -> rx.Component:
    """La misma cabecera mono con raya de tinta que las secciones de siempre del panel."""
    return rx.el.div(rx.el.h3(titulo), *derecha, class_name="sec__h")


def _icono(trazos: tuple[str, ...]) -> rx.Component:
    return rx.el.svg(*[rx.el.svg.path(d=d) for d in trazos], view_box="0 0 24 24", class_name="df__ic", aria_hidden="true")


def _cifra(valor, clase: str = "df-cifra") -> rx.Component:
    """Una cifra grande que cuenta desde 0 al aparecer o al cambiar (``cuenta.js`` lee ``data-cuenta``)."""
    return rx.el.p(valor, class_name=clase, data_cuenta=valor)


def _nota(texto: str) -> rx.Component:
    return rx.el.p(texto, class_name="df-nota")


# ---------------------------------------------------------------- riel


def _boton(clave: str, etiqueta: str, trazos: tuple[str, ...]) -> rx.Component:
    activo = S.seccion == clave
    return rx.el.button(
        _icono(trazos),
        rx.el.span(etiqueta, class_name="df__lbl"),
        type="button",
        role="tab",
        id=f"df-tab-{clave}",
        aria_selected=activo,
        aria_controls="df-vista",
        on_click=S.elegir_seccion(clave),
        class_name="df__b",
    )


def _riel() -> rx.Component:
    return rx.el.nav(
        rx.el.span(class_name="df__marca", aria_hidden="true"),
        *[_boton(*b) for b in RIEL],
        role="tablist",
        aria_orientation="vertical",
        aria_label="Datos de la finca",
        class_name="df__riel",
        style={"--i": S.indice},
    )


# ---------------------------------------------------------------- riego


def _factor(f) -> rx.Component:
    return rx.el.div(rx.el.p(f["k"], class_name="kick"), _cifra(f["v"]), class_name="df-tile")


def _zona(z) -> rx.Component:
    return rx.el.tr(
        rx.el.td(z["nombre"]), rx.el.td(z["hora"], class_name="mono"), rx.el.td(z["litros"], class_name="mono"),
        rx.el.td(z["duracion"], class_name="mono"), rx.el.td(z["razon"], class_name="df-razon"),
    )


def _tabla(cabeceras: tuple[str, ...], filas, fila) -> rx.Component:
    return rx.el.div(
        rx.el.table(
            rx.el.thead(rx.el.tr(*[rx.el.th(t) for t in cabeceras])),
            rx.el.tbody(rx.foreach(filas, fila)),
            class_name="df-tabla",
        ),
        class_name="df-tabla__caja",
    )


def _riego(agua: rx.Component) -> rx.Component:
    r = S.riego
    zonas = r["zonas"].to(list[dict[str, str]])
    return rx.cond(
        r["hay"].to(bool),
        rx.el.div(
            _cabecera("Riego de hoy", rx.el.span(r["agua"], class_name="dt-sec__dato")),
            rx.el.div(rx.foreach(r["factores"].to(list[dict[str, str]]), _factor), class_name="df-tiles"),
            rx.el.div(
                rx.el.p("Horario por zonas", class_name="kick"),
                rx.cond(
                    zonas.length() > 0,
                    _tabla(("Zona", "Empieza", "Litros", "Dura", "Por qué"), zonas, _zona),
                    rx.el.p("Hoy no toca regar ninguna zona.", class_name="df-nota"),
                ),
                class_name="df-card",
            ),
            _nota("Estimación con la humedad del suelo, la previsión del tiempo y el agua de los depósitos. Horas de la finca."),
            agua,
            class_name="df-sec",
        ),
        rx.el.div(_cabecera("Riego de hoy"), rx.el.p(r["resumen"], class_name="dt-vacio__txt"), agua, class_name="df-sec"),
    )


# ---------------------------------------------------------------- sensores


def _resumen_24h() -> rx.Component:
    """#177: mín/media/máx de las últimas 24 h por tipo de sensor, con la hora del mín y del máx."""
    return rx.cond(
        S.resumen,
        rx.el.section(
            _cabecera("Últimas 24 h"),
            _tabla(("Sensor", "Mínimo", "Media", "Máximo"), S.resumen, lambda f: rx.el.tr(
                rx.el.td(f["tipo"]),
                rx.el.td(f["min"], rx.el.small(" a las ", f["min_hora"])),
                rx.el.td(f["media"]),
                rx.el.td(f["max"], rx.el.small(" a las ", f["max_hora"])),
            )),
            class_name="df-resumen",
            aria_label="Resumen de las últimas 24 horas",
        ),
    )


def _cobertura() -> rx.Component:
    c = S.cobertura
    return rx.cond(
        c["hay"].to(bool),
        rx.el.div(
            rx.el.div(
                rx.el.p("Sensores de suelo", class_name="kick"),
                rx.el.div(rx.el.span("Ahora"), rx.el.b(c["antes"], class_name="mono", data_cuenta=c["antes"]), class_name="df-cob__fila"),
                rx.el.div(rx.el.i(style={"width": c["ancho_antes"]}), class_name="df-barra"),
                rx.el.div(rx.el.span("Con los propuestos"), rx.el.b(c["despues"], class_name="mono", data_cuenta=c["despues"]),
                          class_name="df-cob__fila"),
                rx.el.div(rx.el.i(style={"width": c["ancho_despues"]}), class_name="df-barra df-barra--ok"),
            ),
            rx.el.p(c["texto"], class_name="df-txt"),
            class_name="df-card df-cob",
        ),
    )


def _grafica(g) -> rx.Component:
    svg = rx.el.svg(
        rx.el.path(d=g["banda"], class_name="df-g__banda"),
        rx.cond(g["y_alto"].to(float) >= 0,
                rx.el.line(x1="0", x2=str(ANCHO), y1=g["y_alto"], y2=g["y_alto"], class_name="df-g__umbral")),
        rx.cond(g["y_bajo"].to(float) >= 0,
                rx.el.line(x1="0", x2=str(ANCHO), y1=g["y_bajo"], y2=g["y_bajo"], class_name="df-g__umbral")),
        rx.el.path(d=g["linea"], class_name="df-g__linea"),
        rx.cond(g["cruce_x"].to(float) >= 0,
                rx.el.circle(cx=g["cruce_x"], cy=g["cruce_y"], r="4", class_name="df-g__cruce")),
        view_box=f"0 0 {ANCHO:g} {ALTO:g}", preserve_aspect_ratio="none", class_name="df-g__svg",
        role="img", aria_label="Predicción de las próximas 24 horas",
    )
    return rx.el.article(
        rx.el.div(
            rx.el.div(rx.el.b(g["nombre"]), rx.el.small(rx.cond(g["descripcion"].to(str) != "", g["descripcion"].to(str) + " · " + g["id"].to(str), g["id"]), class_name="mono")),
            rx.cond(g["tendencia"].to(str) != "",
                    rx.el.span(g["flecha"], " ", g["tendencia"], class_name="df-g__tend")),
            class_name="df-g__h",
        ),
        rx.cond(
            g["hay"].to(bool),
            rx.fragment(
                svg,
                rx.el.div(rx.el.span(g["desde"], " · ", g["ahora"]), rx.el.span(g["hasta"], " · ", g["dentro_24h"]),
                          class_name="df-g__eje mono"),
            ),
        ),
        rx.el.p(g["aviso"], class_name="df-g__aviso"),
        class_name="df-card df-g df-tono--" + g["tono"].to(str),
    )


def _prediccion() -> rx.Component:
    return rx.el.div(
        _cabecera("Próximas 24 horas"),
        _cobertura(),
        rx.cond(
            S.graficas.length() > 0,
            rx.el.div(rx.foreach(S.graficas, _grafica), class_name="df-graficas"),
            rx.el.p("Esta parcela no tiene sensores activos.", class_name="dt-vacio__txt"),
        ),
        _nota("La línea es lo más probable y la sombra, el margen de error (80 %). "
              "Las líneas finas son los límites del sensor."),
        class_name="df-sec",
    )


# ---------------------------------------------------------------- economía


def _categoria(c) -> rx.Component:
    return rx.el.li(
        rx.el.span(c["nombre"]), rx.el.b(c["importe"], class_name="mono"),
        rx.el.div(rx.el.i(style={"width": c["ancho"]}), class_name="df-barra df-barra--" + c["tipo"].to(str)),
        class_name="df-cat",
    )


def _movimiento(m) -> rx.Component:
    return rx.el.tr(
        rx.el.td(m["fecha"], class_name="mono"), rx.el.td(m["concepto"]), rx.el.td(m["categoria"]),
        rx.el.td(m["importe"], class_name="mono df-imp df-imp--" + m["tipo"].to(str)),
    )


def _formulario() -> rx.Component:
    def campo(etiqueta, control):
        return rx.el.label(rx.el.span(etiqueta), control, class_name="df-campo")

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
                         class_name="pill pill--s pill--ink"),
            rx.el.button("Cancelar", type="button", on_click=S.alternar_apuntar, class_name="pill pill--s"),
            class_name="df-form__botones",
        ),
        on_submit=S.apuntar, reset_on_submit=True, class_name="df-card df-form",
    )


def _kpi(titulo: str, valor, *extra, tono=None) -> rx.Component:
    clase = "df-tile" if tono is None else "df-tile df-tono--" + tono.to(str)
    return rx.el.div(rx.el.p(titulo, class_name="kick"), _cifra(valor), *extra, class_name=clase)


def _consejo(c) -> rx.Component:
    return rx.el.li(rx.el.b(c["titulo"]), rx.el.span(c["texto"]), class_name="df-consejo df-consejo--" + c["tono"].to(str))


def _recomendaciones() -> rx.Component:
    """Qué conviene hacer: agua, sensores y dinero juntos (``vista.recomendaciones``)."""
    return rx.cond(
        S.consejos.length() > 0,
        rx.el.div(
            rx.el.p("Recomendaciones", class_name="kick"),
            rx.el.ul(rx.foreach(S.consejos.to(list[dict[str, str]]), _consejo), class_name="df-consejos"),
            class_name="df-card df-recom",
        ),
    )


def _economia() -> rx.Component:
    e = S.economia
    a = S.agua_estimada
    return rx.el.div(
        _cabecera(
            "Economía",
            rx.el.div(
                *[rx.el.button(t, type="button", on_click=S.set_periodo(k), aria_pressed=S.periodo == k,
                               class_name="df-seg__b") for k, t in PERIODOS.items()],
                class_name="df-seg", role="group", aria_label="Periodo",
            ),
            rx.cond(S.puede_apuntar,
                    rx.el.button("+ Apuntar", type="button", on_click=S.alternar_apuntar, class_name="pill pill--s df-apuntar")),
        ),
        rx.cond(S.apuntando, _formulario()),
        _recomendaciones(),
        rx.el.div(
            _kpi("Ingresos", e["ingresos"]),
            _kpi("Gastos", e["gastos"], rx.el.small("Agua: ", e["agua"], " ", e["agua_pct"], class_name="df-nota")),
            _kpi("Saldo", e["saldo"], tono=e["tono_saldo"]),
            class_name="df-tiles df-tiles--3",
        ),
        rx.el.p("Agua estimada: ", a["texto"], " (precio de referencia ", a["precio"], ", orientativo)", class_name="df-nota"),
        rx.cond(
            e["vacio"].to(str) != "",
            rx.el.p(e["vacio"], class_name="dt-vacio__txt"),
            rx.el.div(
                rx.el.ul(rx.foreach(e["categorias"].to(list[dict[str, str]]), _categoria), class_name="df-card df-cats"),
                rx.el.div(
                    _tabla(("Fecha", "Concepto", "Categoría", "Importe"), e["movimientos"].to(list[dict[str, str]]), _movimiento),
                    class_name="df-card df-movs",
                ),
                class_name="df-eco",
            ),
        ),
        class_name="df-sec",
    )


# ---------------------------------------------------------------- bloque


def datos_finca(hoy: rx.Component, sensores: rx.Component, agua: rx.Component) -> rx.Component:
    """El bloque entero (cabecera con «Descargar lecturas», riel y la sección elegida).

    ``hoy``, ``sensores`` y ``agua`` son las secciones de siempre del panel (``panel_parcela``).
    """
    return rx.el.section(
        rx.el.header(
            rx.el.div(
                rx.el.h2("Datos de la finca", class_name="df__titulo"),
                rx.el.p("Lo de hoy, los sensores, lo que viene, el riego y las cuentas.", class_name="df__sub"),
            ),
            rx.el.div(
                rx.el.button("Descargar lecturas ↓", type="button", on_click=S.descargar("csv"), class_name="pill pill--s pill--ink",
                             title="Todas las lecturas de la última semana, en CSV"),
                rx.el.button("Para Excel", type="button", on_click=S.descargar("excel"), class_name="pill pill--s",
                             title="El mismo CSV, con punto y coma y coma decimal"),
                class_name="df__acciones",
            ),
            class_name="df__cab",
        ),
        rx.cond(S.error != "", rx.el.p(S.error, class_name="cu-err", role="alert")),
        rx.cond(S.aviso != "", rx.el.p(S.aviso, class_name="cu-ok", role="status")),
        rx.el.div(
            _riel(),
            rx.el.div(
                rx.cond(
                    S.cargando,
                    rx.el.p("Calculando…", class_name="dt-vacio__txt", role="status"),
                    rx.match(
                        S.seccion,
                        ("sensores", rx.el.div(_resumen_24h(), sensores, class_name="df-sec")),
                        ("prediccion", _prediccion()),
                        ("riego", _riego(agua)),
                        ("economia", _economia()),
                        rx.el.div(hoy, class_name="df-sec"),
                    ),
                ),
                id="df-vista",
                role="tabpanel",
                aria_labelledby="df-tab-" + S.seccion,
                class_name="df__vista",
            ),
            class_name="df__caja glass",
        ),
        id="datos",
        class_name="sec df",
    )
