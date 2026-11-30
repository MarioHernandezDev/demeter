"""``/dashboard``: maqueta del prototipo dentro de ``layout()`` (C2, issue #29).

Requiere sesión. El contenido es la plantilla ``plantillas/panel.html`` con datos de
ejemplo, salvo la tarjeta «7 días», que ya es un componente con el clima real de la API
(:mod:`demeter.components.clima_panel`). El resto lo irá sustituyendo la rama de esta
pantalla (ver ``demeter/components/prototipo.py``).
"""

import reflex as rx

from demeter.components import prototipo
from demeter.components.clima_panel import tarjeta_7_dias
from demeter.components.layout import layout
from demeter.state.auth import AuthState
from demeter.state.clima_panel import ClimaPanelState

MARCADOR_CLIMA = "<!-- clima-7-dias: la tarjeta la pinta demeter/components/clima_panel.py -->"


@rx.page(route="/dashboard", title="Panel · Demeter", on_load=[AuthState.require_login, ClimaPanelState.cargar])
def dashboard() -> rx.Component:
    return layout(
        prototipo.contenido_con_pieza_en_seccion(
            "panel",
            "cmd",
            MARCADOR_CLIMA,
            tarjeta_7_dias(),
            "app has-tabs p-panel",
            scripts=("twin.js", "app.js", "mascota.js"),
        ),
        activa="/dashboard",
    )
