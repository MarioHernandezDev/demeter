"""«Añadir parcela» de ``/parcelas`` (C7, issue #31): botón de la barra de mando, panel del formulario y aviso.

El panel flota a la derecha en el escritorio y es una hoja inferior en el móvil (≤ 760 px); sus estilos
están en ``assets/parcelas/alta.css``. El estado y los eventos son los de :class:`ParcelasState`
(``alta_*``, ``abrir_alta``, ``crear_parcela``…) y la lógica de validar y llamar a la API, la de
:mod:`demeter.state.alta_parcela`. Con el panel abierto el mapa está en «modo colocar»: un clic fija
la chincheta y rellena latitud y longitud (``colocar_en_mapa``).

Accesibilidad: etiquetas reales, error por campo enlazado con ``aria-describedby`` y ``aria-invalid``,
error general con ``role="alert"``, foco al primer campo al abrir y de vuelta al botón al cerrar
(lo hacen los eventos), Enter envía (es un ``<form>``) y Escape cierra (lo registra la página).
"""

from __future__ import annotations

import reflex as rx

from demeter.state.parcelas import ParcelasState as S

HOJA_ALTA = "/parcelas/alta.css"
MSG_SOLO_LECTURA = "Solo un técnico o un administrador puede añadir parcelas."

# Iconos de trazo (24×24, 1,5 px, ``currentColor``), igual que los de la página.
_TRAZOS = {
    "mas": "M12 5v14M5 12h14",
    "x": "M6 6l12 12M18 6L6 18",
    "pin": "M12 21s-6.5-6-6.5-11a6.5 6.5 0 0113 0c0 5-6.5 11-6.5 11z",
}


def _ic(nombre: str) -> rx.Component:
    extra = [rx.el.svg.circle(cx="12", cy="10", r="2.2")] if nombre == "pin" else []
    return rx.el.svg(rx.el.svg.path(d=_TRAZOS[nombre]), *extra, view_box="0 0 24 24", class_name="parc-ic", aria_hidden="true")


def boton_anadir() -> rx.Component:
    """«Añadir parcela» de la barra de mando: activo para técnico y admin; para un lector, desactivado y explicado."""
    return rx.fragment(
        rx.el.button(
            _ic("mas"),
            rx.el.span("Añadir parcela", class_name="parc-btn__t"),
            type="button",
            id="parc-anadir",
            disabled=~S.puede_crear,
            on_click=S.abrir_alta,
            aria_label="Añadir parcela",
            aria_expanded=rx.cond(S.alta_abierta, "true", "false"),
            aria_controls="parc-alta",
            aria_describedby=rx.cond(S.puede_crear, "", "parc-anadir-nota"),
            title=rx.cond(S.puede_crear, "Añadir una parcela nueva", MSG_SOLO_LECTURA),
            class_name="parc-btn parc-btn--acento parc-btn--anadir",
        ),
        rx.cond(S.puede_crear, rx.fragment(), rx.el.span(MSG_SOLO_LECTURA, id="parc-anadir-nota", class_name="parc-vh")),
    )


def _error(campo: str) -> rx.Component:
    """Error en línea de un campo (aparece con una pequeña entrada; no cambia el alto hasta que hace falta)."""
    return rx.cond(
        S.alta_errores.contains(campo),
        rx.el.p(S.alta_errores[campo], id=f"alta-{campo}-err", class_name="parc-fld__err"),
    )


def _invalido(campo: str):
    return rx.cond(S.alta_errores.contains(campo), "true", "false")


def _campo(etiqueta: str, campo: str, id_: str, **props) -> rx.Component:
    """Etiqueta + ``input`` sin controlar (el valor se lee al enviar) + su error. ``key`` lo renueva al limpiar."""
    return rx.el.div(
        rx.el.label(etiqueta, html_for=id_, class_name="parc-fld__l"),
        rx.el.input(
            id=id_,
            name=campo,
            key=S.alta_gen.to_string() + id_,
            default_value=getattr(S, f"alta_{campo}"),
            on_blur=lambda v: S.poner_alta_campo(campo, v),
            aria_invalid=_invalido(campo),
            aria_describedby=rx.cond(S.alta_errores.contains(campo), f"alta-{campo}-err", ""),
            autocomplete="off",
            enter_key_hint="next",
            class_name="parc-fld__in",
            **props,
        ),
        _error(campo),
        class_name="parc-fld",
    )


def _coordenada(etiqueta: str, campo: str, id_: str, ejemplo: str) -> rx.Component:
    return rx.el.div(
        rx.el.label(etiqueta, html_for=id_, class_name="parc-fld__l"),
        rx.el.input(
            id=id_,
            name=campo,
            key=S.alta_gen.to_string() + id_,
            default_value=S.alta_lat if campo == "lat" else S.alta_lon,
            on_blur=lambda v: S.poner_alta_coord(campo, v),
            placeholder=ejemplo,
            inputmode="decimal",
            autocomplete="off",
            aria_invalid=_invalido("coords"),
            aria_describedby=rx.cond(S.alta_errores.contains("coords"), "alta-coords-err", "alta-coords-hint"),
            class_name="parc-fld__in parc-fld__in--mono",
        ),
        class_name="parc-fld",
    )


def alta_panel() -> rx.Component:
    """El panel «Nueva *parcela*» (siempre en la página; se muestra con ``alta_abierta``)."""
    pin_puesto = S.alta_pin.length() > 0
    return rx.el.aside(
        rx.el.div(
            rx.el.h2("Nueva ", rx.el.em("parcela"), id="parc-alta-titulo"),
            rx.el.button(
                _ic("x"), type="button", aria_label="Cancelar y cerrar", title="Cancelar (Esc)", on_click=S.cerrar_alta, class_name="parc-icono parc-alta__x"
            ),
            class_name="parc-alta__cab",
        ),
        rx.el.form(
            _campo("Nombre", "nombre", "alta-nombre", placeholder="p. ej. Finca El Cortijo", max_length=100, required=True),
            rx.el.div(
                _campo("Municipio", "municipio", "alta-municipio", placeholder="Motril", max_length=100, required=True),
                rx.el.div(
                    _campo("Cultivo", "cultivo", "alta-cultivo", placeholder="Aguacate", max_length=60, required=True, list="alta-cultivos"),
                    # Los cultivos que ya hay en las fincas, para escribir menos y no duplicar «Aguacate» y «aguacate».
                    rx.el.datalist(rx.foreach(S.cultivos, lambda c: rx.el.option(value=c)), id="alta-cultivos"),
                    class_name="parc-alta__celda",
                ),
                class_name="parc-alta__fila",
            ),
            rx.el.fieldset(
                rx.el.legend(
                    _ic("pin"),
                    rx.el.span(
                        rx.cond(
                            pin_puesto,
                            "Posición fijada · puedes editarla",
                            rx.cond(S.alta_colocando, "Haz clic en el mapa para situar la finca", "Pendiente: sitúa la finca en el mapa"),
                        ),
                        id="alta-coords-hint",
                    ),
                ),
                rx.el.div(
                    _coordenada("Latitud", "lat", "alta-lat", "36,7412"),
                    _coordenada("Longitud", "lon", "alta-lon", "-3,5210"),
                    class_name="parc-alta__fila",
                ),
                _error("coords"),
                rx.el.button(
                    rx.cond(S.alta_colocando, "Haz clic en el mapa…", rx.cond(pin_puesto, "Mover en el mapa", "Situar en el mapa")),
                    type="button",
                    on_click=S.alternar_colocar,
                    aria_pressed=rx.cond(S.alta_colocando, "true", "false"),
                    class_name="parc-btn parc-btn--linea parc-btn--sm parc-alta__situar",
                ),
                class_name="parc-alta__coords",
            ),
            rx.cond(S.alta_error != "", rx.el.p(S.alta_error, role="alert", class_name="parc-alta__error")),
            rx.el.div(
                rx.el.button("Cancelar", type="button", on_click=S.cerrar_alta, class_name="parc-btn parc-btn--linea"),
                rx.el.button(
                    rx.cond(S.alta_enviando, rx.fragment(rx.el.i(class_name="parc-alta__rueda", aria_hidden="true"), "Creando…"), "Crear parcela"),
                    type="submit",
                    id="alta-crear",
                    disabled=S.alta_enviando,
                    aria_busy=rx.cond(S.alta_enviando, "true", "false"),
                    class_name="parc-btn parc-btn--tinta",
                ),
                class_name="parc-alta__pie",
            ),
            on_submit=S.crear_parcela,
            no_validate=True,  # los errores los dice la propia pantalla, en español y junto a cada campo
            class_name="parc-alta__form",
        ),
        id="parc-alta",
        role="dialog",
        aria_labelledby="parc-alta-titulo",
        aria_hidden=rx.cond(S.alta_abierta, "false", "true"),
        class_name=rx.cond(S.alta_abierta, "parc-alta parc-surf is-abierto", "parc-alta parc-surf"),
    )


def aviso_alta() -> rx.Component:
    """Aviso de éxito («Parcela creada»), abajo en el centro; se apaga solo a los pocos segundos."""
    return rx.cond(
        S.aviso != "",
        rx.el.div(
            rx.el.svg(rx.el.svg.path(d="M5 12.5l4.5 4.5L19 7.5"), view_box="0 0 24 24", class_name="parc-ic", aria_hidden="true"),
            rx.el.span(S.aviso),
            rx.el.button(_ic("x"), type="button", aria_label="Cerrar el aviso", on_click=S.cerrar_aviso, class_name="parc-aviso__x"),
            role="status",
            class_name="parc-aviso",
        ),
    )
