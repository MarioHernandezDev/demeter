"""«Pregúntale a Demetreo»: la caja de chat del árbol de decisiones (ver ``demeter/services/chatbot.py``).

No hay campo de texto: se contesta pulsando botones, así no hay preguntas que Demetreo no entienda.
Estilos en ``assets/app/insights.css`` (prefijo ``.dm-chat``). Estado: ``ChatbotState``.
"""

import reflex as rx

from demeter.state.chatbot_state import ChatbotState as C


def _burbuja(m) -> rx.Component:
    es_demetreo = m["quien"].to(str) == "demetreo"
    return rx.el.li(
        rx.el.p(m["texto"]),
        rx.cond(
            m["pasos"].to(list[str]).length() > 0,
            rx.el.ol(rx.foreach(m["pasos"].to(list[str]), lambda p: rx.el.li(p)), class_name="dm-chat__pasos"),
        ),
        rx.cond(m["enlace_ruta"].to(str) != "",
                rx.el.a(m["enlace_texto"], " →", href=m["enlace_ruta"], class_name="dm-chat__enlace")),
        class_name=rx.cond(es_demetreo, "dm-chat__b dm-chat__b--demetreo", "dm-chat__b dm-chat__b--tu"),
        data_animo=m["animo"],
    )


def chatbot() -> rx.Component:
    """La sección completa, lista para poner en una página con ``layout()``."""
    return rx.el.section(
        rx.el.div(
            rx.el.h3("Pregúntale a Demetreo"),
            rx.el.button("Empezar de nuevo", type="button", on_click=C.reiniciar),
            class_name="sec__h",
        ),
        rx.el.div(
            rx.el.ol(rx.foreach(C.mensajes_al_reves, _burbuja), class_name="dm-chat__log", aria_live="polite"),
            rx.cond(C.pensando, rx.el.p("Demetreo está mirando los datos…", class_name="dm-chat__pensando",
                                        role="status")),
            rx.el.div(
                rx.foreach(C.botones, lambda o: rx.el.button(
                    o["texto"], type="button", on_click=C.elegir(o["destino"], o["texto"]), class_name="pill pill--s",
                )),
                class_name="dm-chat__opciones", role="group", aria_label="Respuestas",
            ),
            class_name="dm-chat glass",
        ),
        rx.el.p("Demetreo no es una inteligencia artificial: responde con un árbol de preguntas y los datos de tu finca.",
                class_name="in-nota"),
        class_name="sec",
    )
