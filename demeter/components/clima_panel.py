"""Tarjeta «7 días» del Panel (``aside.fc``), con el clima real de :class:`ClimaPanelState`.

Usa las mismas clases que la maqueta (``.fc`` en ``assets/proto/app.css``), así que se ve igual
que antes pero con los datos de la API.
"""

import reflex as rx

from demeter.state.clima_panel import ClimaPanelState

# TODO(C5): el depósito sigue siendo de ejemplo; saldrá de ``GET /api/parcels/{id}/water``.
DEPOSITO_EJEMPLO = (
    '<p class="fc__water mono"><span>Depósito norte</span><b>68 %</b>'
    '<span class="fc__bar"><i style="width:68%"></i></span><small>41 m³ · 9 días de riego</small></p>'
)
# Los bloques de HTML que mete Reflex van en un <div>: «contents» hace que no cuente en la rejilla.
_SIN_CAJA = {"display": "contents"}


def _dia(d: rx.Var) -> rx.Component:
    return rx.el.li(
        rx.el.span(d["dia"]),
        rx.html(d["icono"], style=_SIN_CAJA),
        rx.el.b(d["max"]),
        rx.el.small(d["min"]),
        rx.el.em(d["lluvia"]),
        class_name=d["clase"],
        title=d["descripcion"],
    )


def _mensaje(texto) -> rx.Component:
    return rx.el.p(texto, class_name="mono", style={"margin": 0, "fontSize": "12px", "color": "var(--muted)"})


def tarjeta_7_dias(con_deposito: bool = True, *extra: rx.Component) -> rx.Component:
    """``aside.fc``: los 7 días, o «Clima no disponible» si la API no tiene clima.

    ``con_deposito=False`` quita el depósito de ejemplo (el panel de parcela pinta el agua real
    con ``GET /api/parcels/{id}/water``); ``extra`` va al final de la tarjeta (los depósitos reales)."""
    return rx.el.aside(
        rx.el.p(ClimaPanelState.titulo, class_name="kick"),
        rx.match(
            ClimaPanelState.estado,
            ("ok", rx.el.ul(rx.foreach(ClimaPanelState.dias, _dia))),
            ("sin_clima", _mensaje("Clima no disponible")),
            _mensaje("Cargando el clima…"),
        ),
        rx.cond(ClimaPanelState.aviso != "", _mensaje(ClimaPanelState.aviso)),
        *([rx.html(DEPOSITO_EJEMPLO, style=_SIN_CAJA)] if con_deposito else []),
        *extra,
        class_name="fc glass",
        aria_label=ClimaPanelState.etiqueta,
    )
