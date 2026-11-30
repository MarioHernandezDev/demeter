"""``/parcelas/[parcela_id]``: enlace antiguo al panel de una parcela.

El panel vive en ``/dashboard?parcela=ID`` (decisión del equipo); esta ruta solo redirige
para que no se rompan los enlaces que ya se hayan compartido.
"""

import reflex as rx

from demeter.state.parcela import ParcelaState


@rx.page(route="/parcelas/[parcela_id]", title="Parcela · Demeter", on_load=ParcelaState.ir_al_panel)
def parcela() -> rx.Component:
    return rx.el.p("Abriendo el panel…", style={"padding": "120px 24px"})
