"""«Pregúntale a Demetreo»: la caja de chat del árbol de decisiones (ver ``demeter/services/chatbot.py``).

No hay campo de texto: se contesta pulsando botones, así no hay preguntas que Demetreo no entienda.
Estilos en ``assets/app/chatbot.css`` (prefijo ``.dm-chat``). Estado: ``ChatbotState``.

``chat_flotante()`` es el botón de Demetreo y su panel, que ``layout()`` monta solo en /dashboard, /parcelas y /alertas.
"""

import reflex as rx

from demeter.state.chatbot_state import ChatbotState as C
from demeter.despliegue import ruta

# Rutas donde ``layout()`` monta el chat flotante.
RUTAS_CHAT = ("/dashboard", "/parcelas", "/alertas")
DEMETREO = ruta("/proto/img/carga/aguacate-frente.svg")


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


def _pastilla_finca(f) -> rx.Component:
    return rx.el.button(
        f["nombre"], type="button", on_click=C.cambiar_finca(f["id"].to(int)), class_name="pill pill--s",
        aria_pressed=rx.cond(f["id"].to(int) == C.pid, "true", "false"), data_activa=rx.cond(f["id"].to(int) == C.pid, "1", "0"),
    )


def chatbot(flotante: bool = False) -> rx.Component:
    """La sección completa, lista para poner en una página con ``layout()`` o dentro del panel flotante."""
    return rx.el.section(
        rx.el.div(
            rx.el.h3("Pregúntale a ", rx.el.em("Demetreo", class_name="serif")),
            rx.el.button("Empezar de nuevo", type="button", on_click=C.reiniciar),
            *([rx.el.button("×", type="button", id="dm-chat-cerrar", on_click=C.cerrar, class_name="dm-chat__x",
                            aria_label="Cerrar el chat")] if flotante else []),
            class_name="sec__h",
        ),
        rx.cond(C.fincas.length() > 1, rx.el.div(
            rx.foreach(C.fincas, _pastilla_finca), class_name="dm-chat__fincas", role="group", aria_label="Finca",
        )),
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
        class_name="sec dm-chat-sec",
        on_mount=C.cargar_fincas,  # al montarse (al abrir el panel) elige la finca
    )


def chat_flotante() -> rx.Component:
    """Botón redondo de Demetreo (abajo a la derecha) y el panel del chat. El contenido solo existe con el panel abierto."""
    return rx.fragment(
        rx.el.button(
            rx.el.img(src=DEMETREO, alt="", aria_hidden="true", draggable=False),
            type="button", id="dm-chat-fab", class_name="dm-chatfab", on_click=C.alternar,
            aria_label="Pregúntale a Demetreo", aria_expanded=rx.cond(C.abierto, "true", "false"),
            aria_controls="dm-chat-panel",
        ),
        rx.el.div(
            rx.cond(C.abierto, rx.fragment(rx.window_event_listener(on_key_down=C.tecla), chatbot(flotante=True))),
            id="dm-chat-panel", class_name="dm-chatpanel", role="dialog", aria_label="Pregúntale a Demetreo",
            data_abierto=rx.cond(C.abierto, "1", "0"),
        ),
    )
