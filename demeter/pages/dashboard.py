"""``/dashboard?parcela=ID``: el panel de una parcela.

Requiere sesión. «Abrir panel» de ``/parcelas`` trae aquí con ``?parcela=``; sin él se vuelve a
``/parcelas`` (al panel solo se entra eligiendo una parcela). El contenido es :func:`panel_parcela.panel`, con
datos de la API (:class:`ParcelaState`), la tarjeta «7 días» (:class:`ClimaPanelState`) y, bajo el
gemelo, «Datos de la finca» (:class:`DatosFincaState`, lo que antes era ``/insights``).
La maqueta ``plantillas/panel.html`` ya no se usa aquí.
"""

import reflex as rx

from demeter.components.layout import layout
from demeter.components.panel_parcela import panel
from demeter.state.auth import AuthState
from demeter.state.clima_panel import ClimaPanelState
from demeter.state.datos_finca import DatosFincaState
from demeter.state.parcela import ParcelaState


@rx.page(
    route="/dashboard",
    title="Panel · Demeter",
    on_load=[AuthState.require_login, ParcelaState.cargar, ClimaPanelState.cargar, DatosFincaState.cargar],
)
def dashboard() -> rx.Component:
    return layout(panel(), activa="/dashboard")
