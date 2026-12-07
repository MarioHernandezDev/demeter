"""``/parcelas/nueva``: asistente «Añadir parcela» (fase 1 del gemelo digital).

Mapa a pantalla completa con la ortofoto y, a la derecha (abajo en el móvil), un panel con los
pasos: **Datos** (nombre, municipio, cultivo y agua), **Cómo** (sobre el mapa o a mano),
**Contorno** (el mapa se centra en el municipio; al seguir → ``POST /api/parcels``), **Bancales**,
**3D** y **Listo** (``docs/plan-editor-finca.md``, fase 1).

Solo admin y técnico pueden entrar (el lector vuelve a ``/parcelas``).
"""

from __future__ import annotations

import reflex as rx

from demeter.components import prototipo
from demeter.components.editor_contorno import editor_contorno
from demeter.components.gemelo3d import gemelo3d
from demeter.components.guia import boton_ayuda, guia
from demeter.components.layout import layout
from demeter.pages.parcelas import FUENTES
from demeter.pages.parcelas import HOJA as HOJA_PARCELAS
from demeter.state.auth import AuthState
from demeter.state.parcela_nueva import CULTIVOS, PASOS, TITULOS
from demeter.state.guia import GuiaState as G
from demeter.state.parcela_nueva import ParcelaNuevaState as S
from demeter.despliegue import ruta

HOJA = ruta("/gemelo/nueva.css")
DEMETREO = ruta("/login/img/demetreo-1.webp")  # la mascota, como en /parcelas


def _icono(d: str, tam: int = 18) -> rx.Component:
    return rx.html(
        f'<svg width="{tam}" height="{tam}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
        f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{d}</svg>'
    )


CHECK = '<path d="m5 12 5 5 9-10"/>'
FLECHA = '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/>'
ATRAS = '<path d="M19 12H5"/><path d="m11 6-6 6 6 6"/>'
CUBO = '<path d="m12 2 9 5v10l-9 5-9-5V7z"/><path d="m3 7 9 5 9-5"/><path d="M12 12v10"/>'
LAPIZ = '<path d="M4 20h4L19 9l-4-4L4 16z"/><path d="m14 6 4 4"/>'
LLENAR = '<path d="M4 4h16v16H4z"/><path d="M8 8h.01M12 8h.01M16 8h.01M8 12h.01M12 12h.01M16 12h.01M8 16h.01M12 16h.01M16 16h.01"/>'
CERRAR = '<path d="M6 6l12 12M18 6 6 18"/>'
BRILLO = '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z"/><path d="M19 15l.8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8z"/>'


# ---------------------------------------------------------------------------------------- piezas
def _pasos() -> rx.Component:
    def paso(i: int, clave: str) -> rx.Component:
        hecho = S.indice > i
        actual = S.indice == i
        return rx.el.li(
            rx.el.span(rx.cond(hecho, _icono(CHECK, 14), str(i + 1)), class_name="pn-pasos__num"),
            rx.el.span(TITULOS[clave], class_name="pn-pasos__txt"),
            class_name=rx.cond(actual, "is-actual", rx.cond(hecho, "is-hecho", "")),
            aria_current=rx.cond(actual, "step", None),
        )

    return rx.el.ol(*[paso(i, k) for i, k in enumerate(PASOS)], class_name="pn-pasos", aria_label="Pasos", data_foco="pasos")


def _acciones(*botones: rx.Component) -> rx.Component:
    return rx.el.div(*botones, class_name="pn-acciones", data_foco="acciones")


def _atras(paso: str) -> rx.Component:
    return rx.el.button(_icono(ATRAS), "Atrás", type="button", on_click=S.ir(paso), class_name="pn-btn pn-btn--linea")


def _kbd(tecla: str, texto: str) -> rx.Component:
    return rx.el.li(rx.el.kbd(tecla), texto)


def _como() -> rx.Component:
    return rx.fragment(
        rx.el.p("Paso 2 de 6", class_name="pn-eyebrow"),
        rx.el.h2("Ahora, crea la finca"),
        rx.el.p(
            "Falta marcar su borde. Puedes dibujarlo sobre la foto aérea o, si no la ves bien, "
            "escribir sus medidas.",
            class_name="pn-texto",
        ),
        rx.el.div(
            rx.el.button(
                rx.el.b("Sobre el mapa"), rx.el.small("Toca cada esquina sobre la ortofoto de ", S.lugar),
                type="button", on_click=S.elegir_modo(False), class_name="pn-agua__opcion",
            ),
            rx.el.button(
                rx.el.b("Manualmente"), rx.el.small("Escribe ancho, largo y giro; o una forma en L"),
                type="button", on_click=S.elegir_modo(True), class_name="pn-agua__opcion",
            ),
            class_name="pn-agua__opciones", role="group", aria_label="Cómo crear la finca", data_foco="como",
        ),
        _acciones(_atras("datos")),
    )


def _contorno() -> rx.Component:
    return rx.fragment(
        rx.el.p(rx.cond(S.contorno_de > 0, "Contorno", "Paso 3 de 6"), class_name="pn-eyebrow"),
        rx.cond(
            S.manual & (S.contorno_de == 0),
            _medidas(),
            rx.cond(
                S.cambiando_borde,
                rx.fragment(
                    rx.el.h2("Cambia el borde de ", S.contorno_de_nombre),
                    rx.el.p(
                        "Arrastra los puntos hasta la linde nueva; el punto del medio de cada lado crea uno nuevo y Supr lo quita. "
                        "Al guardar se revisan los bancales con el borde nuevo; árboles, zonas y sensores no se tocan.",
                        class_name="pn-texto",
                    ),
                ),
                rx.fragment(
                    rx.el.h2("Dibuja el borde"),
                    rx.el.p(
                        "Toca el mapa en cada esquina de la parcela, siguiendo la linde. "
                        "Cierra tocando el primer punto. Después puedes arrastrar los puntos para afinar.",
                        class_name="pn-texto",
                    ),
                ),
            ),
        ),
        rx.el.div(
            rx.el.div(rx.el.small("Superficie"), rx.el.b(S.area_txt), class_name="pn-dato"),
            rx.el.div(
                rx.el.small("Estado"),
                rx.el.b(rx.cond(S.contorno_valido, "Listo", rx.cond(S.motivo != "", S.motivo, "Sin dibujar"))),
                class_name=rx.cond(S.contorno_valido, "pn-dato is-ok", "pn-dato"),
            ),
            class_name="pn-datos", data_foco="datos",
        ),
        rx.el.details(
            rx.el.summary("Atajos de teclado"),
            rx.el.ul(
                _kbd("Intro", "cerrar el contorno"),
                _kbd("Ctrl Z", "deshacer · Ctrl Y rehacer"),
                _kbd("Supr", "quitar el punto elegido (o clic derecho)"),
                _kbd("Esc", "soltar la selección"),
                class_name="pn-atajos",
            ),
            class_name="pn-plegable", data_foco="atajos",
        ),
        rx.cond(S.error_nombre != "", rx.el.p(S.error_nombre, class_name="pn-error", role="alert")),
        rx.cond(S.error != "", rx.el.p(S.error, class_name="pn-error", role="alert")),
        _acciones(
            rx.cond(S.contorno_de > 0, rx.cond(S.cambiando_borde, rx.el.a(
                "Cancelar", href="/parcelas/finca?id=" + S.contorno_de.to_string(), class_name="pn-btn pn-btn--linea",
            )), _atras("como")),
            rx.cond(S.error_nombre != "", rx.el.button(
                "Cambiar el nombre", type="button", on_click=S.ir("datos"), class_name="pn-btn pn-btn--linea",
            )),
            rx.el.button(
                rx.cond(S.enviando, rx.el.span(class_name="pn-girando", aria_hidden="true"), _icono(CHECK)),
                rx.cond(S.contorno_de > 0, rx.cond(S.enviando, "Guardando…", "Guardar contorno"),
                        rx.cond(S.enviando, "Creando…", "Crear parcela")),
                type="button",
                on_click=rx.cond(S.contorno_de > 0, S.guardar_contorno, S.crear),
                disabled=~S.contorno_valido | S.enviando,
                class_name="pn-btn pn-btn--verde",
            ),
        ),
    )


def _medida(campo: str, texto: str, unidad: str = "m") -> rx.Component:
    return rx.el.label(
        rx.el.span(texto),
        rx.el.input(value=S.medidas[campo], on_change=lambda v: S.poner_medida(campo, v),
                    input_mode="decimal", max_length=8, aria_label=f"{texto} ({unidad})"),
        rx.el.small(unidad),
        class_name="pn-medida",
    )


def _medidas() -> rx.Component:
    """Modo manual (fase 2): la forma se coloca en el centro del mapa, ya centrado en el municipio."""
    return rx.fragment(
        rx.el.h2("Escribe sus medidas"),
        rx.el.p(
            "Mueve el mapa hasta tu finca y pulsa «Poner en el mapa». Al cambiar las medidas se redibuja. "
            "Luego puedes arrastrar las esquinas para afinar.",
            class_name="pn-texto",
        ),
        rx.el.div(
            _opcion_forma("rect", "Rectángulo"),
            _opcion_forma("l", "En L"),
            class_name="pn-chips", role="group", aria_label="Forma de la finca",
        ),
        rx.el.div(
            _medida("ancho", "Ancho (este-oeste)"),
            _medida("largo", "Largo (norte-sur)"),
            _medida("giro", "Giro", "°"),
            rx.cond(S.forma == "l", rx.fragment(
                _medida("hueco_ancho", "Hueco de la L: ancho"),
                _medida("hueco_largo", "Hueco de la L: largo"),
            )),
            class_name="pn-medidas",
        ),
        rx.cond(S.error_forma != "", rx.el.p(S.error_forma, class_name="pn-error", role="alert")),
        rx.el.button(
            rx.cond(S.centro_forma.length() > 0, "Traer al centro del mapa", "Poner en el mapa"),
            type="button", on_click=S.colocar_forma, class_name="pn-btn pn-btn--linea",
        ),
    )


def _opcion_forma(valor: str, texto: str) -> rx.Component:
    return rx.el.button(
        texto, type="button", on_click=S.elegir_forma(valor),
        aria_pressed=rx.cond(S.forma == valor, "true", "false"), class_name="pn-chip",
    )


def _chip(valor: str, texto: str) -> rx.Component:
    return rx.el.button(
        texto,
        type="button",
        on_click=S.elegir_cultivo(valor),
        aria_pressed=rx.cond(S.cultivo == valor, "true", "false"),
        class_name="pn-chip",
    )


def _datos() -> rx.Component:
    return rx.el.form(
        rx.el.p("Paso 1 de 6", class_name="pn-eyebrow"),
        rx.el.h2("Tu finca"),
        rx.el.p("Primero, cómo se llama y dónde está. El borde lo marcas después.", class_name="pn-texto"),
        rx.el.label(
            rx.el.span("Nombre de la parcela"),
            rx.el.input(
                value=S.nombre, on_change=S.poner_nombre, placeholder="Ej.: Bancal del Pino",
                max_length=100, auto_complete="off", required=True,
                aria_invalid=rx.cond(S.error_nombre != "", "true", "false"),
            ),
            rx.cond(S.error_nombre != "", rx.el.small(S.error_nombre, class_name="pn-campo__error", role="alert")),
            class_name="pn-campo", data_foco="nombre",
        ),
        rx.el.label(
            rx.el.span("Municipio o paraje"),
            rx.el.input(value=S.lugar, on_change=S.escribir_lugar, placeholder="Ej.: Motril", max_length=100, required=True),
            rx.el.small("Centra el mapa al dibujar.", class_name="pn-campo__ayuda"),
            class_name="pn-campo",
        ),
        rx.cond(
            S.grupos_opciones.length() > 1,
            rx.el.label(
                rx.el.span("¿De quién es?"),
                rx.el.select(
                    rx.foreach(S.grupos_opciones, lambda g: rx.el.option(g["nombre"], value=g["id"])),
                    value=S.grupo_elegido, on_change=S.elegir_grupo,
                ),
                class_name="pn-campo",
            ),
        ),
        rx.el.fieldset(
            rx.el.legend("Cultivo principal"),
            rx.el.div(*[_chip(c, c.capitalize()) for c in CULTIVOS], _chip("otro", "Otro…"), class_name="pn-chips"),
            rx.cond(
                S.cultivo == "otro",
                rx.el.input(
                    value=S.cultivo_otro, on_change=S.poner_cultivo_otro, placeholder="¿Qué cultivas?",
                    max_length=60, aria_label="Otro cultivo", auto_focus=True, class_name="pn-otro",
                ),
            ),
            class_name="pn-campo pn-campo--grupo", data_foco="cultivo",
        ),
        rx.el.fieldset(
            rx.el.legend("¿De dónde sale el agua? (opcional)"),
            rx.el.div(
                _opcion_agua("deposito", "Depósito o balsa", "Guardo el agua"),
                _opcion_agua("red", "Agua de red", "Pública o de regantes"),
                class_name="pn-agua__opciones",
            ),
            class_name="pn-campo pn-campo--grupo", data_foco="agua",
        ),
        _acciones(
            rx.el.button(
                "Siguiente", _icono(FLECHA),
                type="submit",
                disabled=S.falta != "",
                title=S.falta,
                class_name="pn-btn pn-btn--verde",
            ),
        ),
        rx.cond(S.falta != "", rx.el.p(S.falta, class_name="pn-falta")),
        on_submit=S.ir("como"),
        prevent_default=True,
        class_name="pn-form",
    )


def _consejo() -> rx.Component:
    """Aviso de Demetreo sobre la detección automática (fase 5): orientativa, y cuándo es mejor a mano."""
    return rx.cond(
        S.consejo["texto"] != "",
        rx.el.div(
            rx.el.img(src=DEMETREO, alt="", class_name="pn-consejo__mascota", aria_hidden="true"),
            rx.el.div(
                rx.el.p(S.consejo["texto"]),
                rx.cond(
                    S.consejo["sin_bancales"] != "",
                    rx.el.button(
                        "No tiene bancales", type="button", on_click=S.sin_bancales, disabled=S.ocupado,
                        class_name="pn-btn pn-btn--linea pn-btn--mini",
                    ),
                ),
                rx.cond(
                    (S.consejo["a_mano"] != "") & S.detectado_ahora,
                    rx.el.button(
                        _icono(LAPIZ), "Dibujar a mano",
                        type="button", on_click=S.dibujar_a_mano, disabled=S.ocupado, class_name="pn-btn pn-btn--linea pn-btn--mini",
                    ),
                ),
                class_name="pn-consejo__bocadillo",
            ),
            class_name="pn-consejo pn-consejo--" + S.consejo["nivel"],
            role=rx.cond(S.consejo["nivel"] == "aviso", "alert", "note"),
        ),
    )


def _bancales() -> rx.Component:
    detectar = rx.el.button(
        rx.cond(S.detectando, rx.el.span(class_name="pn-girando", aria_hidden="true"), _icono(BRILLO)),
        rx.cond(S.detectando, "Detectando…", rx.cond(S.detectado, "Volver a detectar", "Detectar")),
        type="button",
        on_click=S.detectar,
        disabled=S.ocupado,
        class_name=rx.cond(S.detectado, "pn-btn pn-btn--linea", "pn-btn pn-btn--verde"), data_foco="detectar",
    )
    a_mano = rx.el.button(
        _icono(LAPIZ), "Dibujar a mano",
        type="button", on_click=S.dibujar_a_mano, disabled=S.ocupado, class_name="pn-btn pn-btn--linea",
    )
    return rx.fragment(
        rx.el.p("Paso 4 de 6", class_name="pn-eyebrow"),
        _barra_capas(),
        rx.match(
            S.capa,
            ("arboles", _cuerpo_arboles()),
            ("sensores", _cuerpo_sensores()),
            ("zonas", _cuerpo_zonas()),
            _cuerpo_bancales(detectar, a_mano),
        ),
        rx.cond(S.aviso != "", rx.el.p(S.aviso, class_name="pn-error", role="alert")),
        rx.cond(
            S.muros_auto.length() > 0,
            rx.el.label(
                rx.el.input(type="checkbox", checked=S.compartir, on_change=S.set_compartir),
                " Compartir mis correcciones para mejorar el detector de bancales "
                "(se guardan los muros, la ortofoto y el relieve de esta parcela)",
                class_name="pn-falta",
            ),
        ),
        _acciones(
            rx.cond(
                (S.n_muros == 0) & (S.elementos.length() == 0),
                rx.el.button("Saltar", type="button", on_click=S.terminar, disabled=S.ocupado, class_name="pn-btn pn-btn--linea"),
            ),
            rx.el.button(
                rx.cond(S.guardando, rx.el.span(class_name="pn-girando", aria_hidden="true"), _icono(CUBO)),
                rx.cond(S.guardando, "Guardando…", rx.cond(S.guardado, "Ver en 3D", "Guardar y ver en 3D")),
                type="button",
                on_click=S.guardar_y_ver,
                disabled=S.ocupado,
                class_name="pn-btn pn-btn--verde",
            ),
        ),
        rx.cond(
            (S.n_dudosos > 0) & ~S.ocupado,
            rx.el.p("Quedan muros por revisar: puedes guardar igual y corregirlos más adelante.", class_name="pn-falta"),
        ),
    )


def _barra_capas() -> rx.Component:
    """Capas del editor de la finca (fase 6) y el conmutador 2D | 3D."""
    def capa(clave: str, texto: str) -> rx.Component:
        return rx.el.button(
            texto, type="button", on_click=S.cambiar_capa(clave), disabled=S.ocupado,
            aria_pressed=rx.cond(S.capa == clave, "true", "false"), class_name="pn-capa", data_foco="capa-" + clave,
        )

    return rx.el.div(
        rx.el.div(
            capa("bancales", "Bancales"), capa("zonas", "Zonas"), capa("arboles", "Árboles"), capa("sensores", "Sensores"),
            class_name="pn-capas", role="group", aria_label="Capas", data_foco="capas",
        ),
        rx.el.button(
            rx.cond(S.previa3d, "2D", "3D"), type="button", on_click=S.alternar_previa3d, disabled=S.ocupado,
            aria_pressed=rx.cond(S.previa3d, "true", "false"), class_name="pn-capa pn-capa--3d", data_foco="capa-3d",
            title=rx.cond(S.previa3d, "Volver al mapa para editar", "Ver en 3D (el terreno guardado con lo que estás poniendo)"),
        ),
        class_name="pn-barra-capas",
    )


def _marco(etiqueta: str, valor, al_cambiar) -> rx.Component:
    return rx.el.label(
        rx.el.span(etiqueta),
        rx.el.div(
            rx.el.input(
                type="number", min="1", max="20", step="0.5", value=valor, on_change=al_cambiar.debounce(300),
                aria_label=etiqueta, inputmode="decimal",
            ),
            rx.el.small("m"),
            class_name="pn-metros",
        ),
        class_name="pn-campo pn-campo--mini",
    )


def _tarjeta_sensor(x: rx.Var) -> rx.Component:
    """Un tipo de la lista de sensores: se elige para «Poner» en el mapa."""
    return rx.el.button(
        rx.el.span(class_name="pn-sensor__punto", style={"background": x["color"]}, aria_hidden="true"),
        rx.el.span(
            rx.el.b(x["nombre"]), rx.el.small(x["para"]),
            rx.el.small(x["unidad"], " · ", x["umbrales"], class_name="pn-sensor__datos"),
            class_name="pn-sensor__txt",
        ),
        rx.cond(x["puestos"].to(int) > 0, rx.el.span(x["puestos"], class_name="pn-sensor__cuenta", title="Puestos en el mapa")),
        type="button", on_click=S.elegir_sensor(x["tipo"]), disabled=x["apagado"].to(bool),
        title=rx.cond(x["apagado"].to(bool), "Con agua de red no hay depósito que medir", ""),
        aria_pressed=rx.cond(S.sensor_tipo == x["tipo"], "true", "false"), class_name="pn-sensor",
    )


def _tarjeta_zona(x: rx.Var) -> rx.Component:
    return rx.el.button(
        rx.el.span(class_name="pn-zona__muestra", style={"background": x["color"]}, aria_hidden="true"),
        rx.el.span(rx.el.b(x["nombre"]), rx.el.small(x["para"]), class_name="pn-sensor__txt"),
        rx.cond(x["n"].to(int) > 0, rx.el.span(rx.el.b(x["n"]), rx.el.small(x["m2"]), class_name="pn-zona__cuenta")),
        type="button", on_click=S.elegir_zona_tipo(x["tipo"]),
        aria_pressed=rx.cond(S.zona_tipo == x["tipo"], "true", "false"), class_name="pn-sensor",
    )


def _cuerpo_zonas() -> rx.Component:
    return rx.fragment(
        rx.el.h2("Dibuja las zonas"),
        rx.el.p(
            "Elige qué hay y rodea la zona en el mapa tocando punto a punto; pulsa Intro (o doble clic) para "
            "cerrarla. Si toda la parcela es lo mismo, pulsa «Toda la parcela». Con «Revisar» la seleccionas y con "
            "«Borrar» la quitas.",
            class_name="pn-texto",
        ),
        rx.el.div(rx.foreach(S.tipos_zona, _tarjeta_zona), class_name="pn-sensores", role="group",
                  aria_label="Tipo de zona"),
        rx.el.div(
            rx.el.small("¿Qué hay plantado? (las zonas que dibujes)"),
            rx.el.div(
                rx.foreach(S.cultivos_zona, lambda c: rx.el.button(
                    c, type="button", on_click=S.elegir_zona_cultivo(c),
                    aria_pressed=rx.cond(S.zona_cultivo == c, "true", "false"), class_name="pn-chip",
                )),
                class_name="pn-chips",
            ),
            class_name="pn-zona-cultivo",
        ),
        rx.cond(
            S.lista_zonas.length() > 0,
            rx.el.div(
                rx.el.small("Tus zonas"),
                rx.foreach(S.lista_zonas, lambda z: rx.el.label(
                    rx.el.span(class_name="pn-zona__muestra", style={"background": z["color"]}, aria_hidden="true"),
                    rx.el.span(z["nombre"], class_name="pn-zona-fila__nombre"),
                    rx.el.select(
                        rx.foreach(z["opciones"].to(list[str]), lambda o: rx.el.option(o, value=o)),
                        value=z["cultivo"], on_change=lambda v: S.cambiar_cultivo_zona(z["i"], v),
                        aria_label="Cultivo de la zona", class_name="pn-zona-fila__cultivo",
                    ),
                    class_name="pn-zona-fila",
                )),
                class_name="pn-zonas-lista",
            ),
        ),
        rx.el.p(
            rx.el.b("Para qué sirven: "), "el riego se calcula por zona y, en «Sensores», "
            "«Recomendar dónde ponerlos» usa cada zona con su relieve para decirte dónde va cada sensor.",
            class_name="pn-nota",
        ),
    )


def _recomendacion(x: rx.Var) -> rx.Component:
    return rx.el.li(
        rx.el.div(
            rx.el.span(class_name="pn-sensor__punto", style={"background": x["color"]}, aria_hidden="true"),
            rx.el.b(x["nombre"]),
            rx.cond(
                x["cubierto"].to(bool),
                rx.el.span("Ya lo cubre ", x["ya_hay"], class_name="pn-reco__chip pn-reco__chip--ok"),
                rx.el.span(x["prioridad"], class_name="pn-reco__chip", data_prioridad=x["prioridad"]),
            ),
            class_name="pn-reco__cabeza",
        ),
        rx.el.small(x["zona"], " · ", x["donde"], class_name="pn-reco__donde"),
        rx.el.p(x["motivo"], class_name="pn-reco__motivo"),
        rx.el.small(x["colocacion"], class_name="pn-reco__como"),
        class_name=rx.cond(x["cubierto"].to(bool), "pn-reco pn-reco--cubierto", "pn-reco"),
    )


def _recomendar() -> rx.Component:
    """«Recomendar dónde ponerlos» y la lista de propuestas (fase 9c)."""
    return rx.el.section(
        rx.el.button(
            rx.cond(S.recomendando, "Calculando con el relieve…", "Recomendar dónde ponerlos"),
            type="button", on_click=S.recomendar_sensores, disabled=S.ocupado,
            class_name="pn-btn pn-btn--verde pn-btn--ancho",
        ),
        rx.cond(
            S.n_zonas == 0,
            rx.el.small("Consejo: dibuja antes las zonas (capa «Zonas») para que la recomendación sea más precisa.",
                        class_name="pn-deposito__info"),
        ),
        rx.foreach(S.avisos_recomendacion, lambda a: rx.el.p(a, class_name="pn-nota")),
        rx.cond(
            S.recomendaciones.length() > 0,
            rx.fragment(
                rx.el.ul(rx.foreach(S.recomendaciones_vista, _recomendacion), class_name="pn-recos"),
                rx.el.div(
                    rx.el.button(
                        "Ponerlos en el mapa (", S.n_recomendados_nuevos, ")", type="button",
                        on_click=S.poner_recomendados, disabled=S.n_recomendados_nuevos == 0,
                        class_name="pn-btn pn-btn--verde",
                    ),
                    rx.el.button("Cerrar", type="button", on_click=S.cerrar_recomendaciones, class_name="pn-btn pn-btn--linea"),
                    class_name="pn-agua__pie",
                ),
            ),
        ),
        class_name="pn-recomendar",
    )


def _opcion_agua(valor: str, titulo: str, texto: str) -> rx.Component:
    return rx.el.button(
        rx.el.b(titulo), rx.el.small(texto),
        type="button", on_click=S.elegir_origen_agua(valor),
        aria_pressed=rx.cond(S.origen_agua == valor, "true", "false"), class_name="pn-agua__opcion",
    )


def _opcion_suelo(valor: str, titulo: str, texto: str) -> rx.Component:
    return rx.el.button(
        rx.el.b(titulo), rx.el.small(texto),
        type="button", on_click=S.elegir_tipo_suelo(valor),
        aria_pressed=rx.cond(S.tipo_suelo == valor, "true", "false"), class_name="pn-agua__opcion",
    )


def _suelo() -> rx.Component:
    """«¿Cómo es el suelo?» (issue #128): cambia cuándo y cuánto aconseja regar Demeter."""
    return rx.el.section(
        rx.el.h3("¿Cómo es el suelo de la finca?"),
        rx.el.div(
            _opcion_suelo("arenoso", "Arenoso", "Suelto, el agua se va enseguida"),
            _opcion_suelo("franco", "Franco", "Equilibrado. Si no lo sabes, deja este"),
            _opcion_suelo("arcilloso", "Arcilloso", "Pesado, se encharca y tarda en secarse"),
            class_name="pn-agua__opciones pn-agua__opciones--3", role="group", aria_label="Tipo de suelo",
        ),
        rx.el.p(
            "En suelo arenoso Demeter aconseja regar antes y algo más; en arcilloso, esperar más y regar menos.",
            class_name="pn-nota",
        ),
        class_name="pn-agua",
    )


def _fila_deposito(x: rx.Var) -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.input(value=x["name"], on_change=lambda v: S.cambiar_deposito(x["i"], "name", v),
                        placeholder="Nombre (Balsa, Aljibe…)", aria_label="Nombre del depósito",
                        class_name="pn-deposito__nombre", max_length=60),
            rx.el.button("×", type="button", on_click=S.quitar_deposito(x["i"]), class_name="pn-deposito__quitar",
                         title="Quitar este depósito", aria_label="Quitar este depósito"),
            class_name="pn-deposito__cabeza",
        ),
        rx.el.label(
            rx.el.span("Tamaño"),
            rx.el.input(value=x["litros"], on_change=lambda v: S.cambiar_deposito(x["i"], "litros", v),
                        placeholder="20000", input_mode="decimal", aria_label="Litros que caben",
                        aria_invalid=rx.cond(x["error"].to(bool), "true", "false"), class_name="pn-deposito__litros"),
            rx.el.span("litros"),
            class_name="pn-deposito__tamano",
        ),
        rx.el.small(rx.cond(x["error"].to(bool), "Escribe solo el número de litros, p. ej. 20000", x["tamano"]),
                    class_name=rx.cond(x["error"].to(bool), "pn-deposito__aviso", "pn-deposito__info")),
        rx.el.small(x["sensor"], class_name=rx.cond(x["con_sensor"].to(bool), "pn-deposito__ok", "pn-deposito__info")),
        class_name="pn-deposito",
    )


def _agua() -> rx.Component:
    """«¿De dónde sale el agua?»: depósito o balsa (con su tamaño) o agua de red, sin depósito."""
    return rx.el.section(
        rx.el.h3("¿De dónde sale el agua de riego?"),
        rx.el.div(
            _opcion_agua("deposito", "Depósito o balsa", "Guardo el agua: quiero saber cuántos litros quedan"),
            _opcion_agua("red", "Agua de red", "Pública o de la comunidad de regantes, sin depósito"),
            class_name="pn-agua__opciones", role="group", aria_label="Origen del agua",
        ),
        rx.cond(
            S.origen_agua == "deposito",
            rx.fragment(
                rx.el.div(rx.foreach(S.depositos_vista, _fila_deposito), class_name="pn-depositos"),
                rx.el.div(
                    rx.el.button("+ Añadir depósito", type="button", on_click=S.anadir_deposito, class_name="pn-btn pn-btn--linea"),
                    rx.cond(S.depositos.length() > 0, rx.el.small("Caben ", S.capacidad_total, class_name="pn-deposito__info")),
                    class_name="pn-agua__pie",
                ),
            ),
            rx.el.p(
                "Con agua de red no hace falta sensor de nivel: el riego no se limita por agua guardada. "
                "Revisa tu turno o el contador antes de regar.",
                class_name="pn-nota",
            ),
        ),
        class_name="pn-agua",
    )


def _cuerpo_sensores() -> rx.Component:
    return rx.fragment(
        rx.el.h2("Pon los sensores"),
        rx.el.p(
            "Elige el tipo en la lista y toca el mapa donde está (o donde lo vas a poner). Con «Revisar» lo "
            "arrastras y con «Borrar» lo quitas.",
            class_name="pn-texto",
        ),
        _recomendar(),
        _agua(),
        _suelo(),
        rx.el.div(rx.foreach(S.catalogo_sensores, _tarjeta_sensor), class_name="pn-sensores", role="group",
                  aria_label="Lista de sensores"),
        rx.el.div(
            rx.el.div(rx.el.small("Sensores"), rx.el.b(S.n_sensores), class_name="pn-dato"),
            class_name="pn-datos",
        ),
        rx.el.p(
            rx.el.b("Al guardar: "), "los nuevos se dan de alta con su código (h004, t005…) para conectarlos; "
            "los que muevas se actualizan y los que quites se dan de baja, sin perder sus lecturas.",
            class_name="pn-nota",
        ),
    )


def _chip_arbol(valor: str, texto: str) -> rx.Component:
    return rx.el.button(
        texto, type="button", on_click=S.elegir_cultivo_arboles(valor),
        aria_pressed=rx.cond(S.cultivo_parcela == valor, "true", "false"), class_name="pn-chip",
    )


def _cuerpo_arboles() -> rx.Component:
    return rx.fragment(
        rx.el.h2("Pon los árboles"),
        rx.el.p(
            "Lo más rápido: «Detectar en la ortofoto» si la finca ya está plantada, o «Rellenar» todos los "
            "bancales con tu marco de plantación. Después revisa: con «Revisar» los arrastras y con «Borrar» los "
            "quitas. También puedes poner filas o árboles sueltos.",
            class_name="pn-texto",
        ),
        rx.el.div(
            rx.el.button(
                rx.cond(S.buscando_arboles, rx.el.span(class_name="pn-girando", aria_hidden="true"), _icono(BRILLO)),
                rx.cond(S.buscando_arboles, rx.cond(S.paso_arboles != "", S.paso_arboles + "…", "Buscando copas…"), "Detectar en la ortofoto"),
                type="button", on_click=S.detectar_arboles, disabled=S.ocupado, class_name="pn-btn pn-btn--verde",
                title="Busca las copas de los árboles en la foto aérea y pone uno en cada una",
            ),
            rx.el.button(
                _icono(LLENAR), rx.cond(S.bancales_anillos.length() > 0, "Rellenar todos los bancales", "Rellenar la finca"),
                type="button", on_click=S.rellenar_todos, disabled=S.ocupado, class_name="pn-btn pn-btn--linea",
                title="Planta todos los bancales con el marco de plantación de una vez",
            ),
            class_name="pn-dos",
        ),
        rx.el.div(
            rx.el.div(rx.el.small("Árboles"), rx.el.b(S.n_arboles), class_name="pn-dato"),
            rx.el.div(rx.el.small("Densidad"), rx.el.b(S.densidad), class_name="pn-dato"),
            class_name="pn-datos",
        ),
        rx.el.fieldset(
            rx.el.legend("Marco de plantación"),
            rx.el.div(
                _marco("Entre árboles", S.marco_entre, S.poner_marco_entre),
                _marco("Entre filas (calle)", S.marco_calle, S.poner_marco_calle),
                class_name="pn-dos",
            ),
            class_name="pn-campo pn-campo--grupo",
        ),
        rx.el.fieldset(
            rx.el.legend("Cultivo de los árboles nuevos"),
            rx.el.div(*[_chip_arbol(c, c.capitalize()) for c in CULTIVOS], class_name="pn-chips"),
            rx.cond(
                S.n_arboles > 0,
                rx.el.button(
                    "Poner este cultivo a todos los árboles", type="button", on_click=S.cultivo_a_todos, disabled=S.ocupado,
                    class_name="pn-btn pn-btn--linea pn-btn--mini",
                ),
            ),
            class_name="pn-campo pn-campo--grupo",
        ),
        rx.cond(
            S.bancales_anillos.length() == 0,
            rx.el.p("Sin bancales guardados, «Rellenar» llena la finca entera. Guarda los muros para rellenar bancal a bancal.",
                    class_name="pn-nota"),
        ),
        rx.el.details(
            rx.el.summary("Atajos de teclado"),
            rx.el.ul(
                _kbd("V · P · F · R · B", "revisar · poner · fila · rellenar · borrar"),
                _kbd("Intro", "terminar la fila"),
                _kbd("Supr", "quitar el árbol elegido"),
                _kbd("Ctrl Z", "deshacer · Ctrl Y rehacer"),
                class_name="pn-atajos",
            ),
            class_name="pn-plegable",
        ),
    )


def _cuerpo_bancales(detectar: rx.Component, a_mano: rx.Component) -> rx.Component:
    return rx.fragment(
        rx.el.h2("Marca los bancales"),
        rx.el.p(
            rx.cond(
                S.detectado,
                "Revisa los muros sobre la ortofoto. Los amarillos son dudosos: tócalos para confirmarlos o "
                "borrarlos, y dibuja los que falten.",
                "Marca el borde de arriba de cada bancal. Puedo buscarlos yo en la ortofoto y el relieve del IGN, "
                "o puedes dibujarlos tú directamente sobre el mapa.",
            ),
            class_name="pn-texto",
        ),
        _consejo(),
        rx.cond(
            S.confirmar_llano,
            rx.el.div(
                rx.el.p(rx.el.b("¿Seguro que tiene bancales? "), "En una parcela tan llana el detector suele encontrar "
                        "muros que no existen."),
                rx.el.div(
                    rx.el.button("Sí, detectar", type="button", on_click=S.detectar_igualmente, disabled=S.ocupado,
                                 class_name="pn-btn pn-btn--linea"),
                    rx.el.button("No tiene bancales", type="button", on_click=S.sin_bancales, disabled=S.ocupado,
                                 class_name="pn-btn pn-btn--verde"),
                    class_name="pn-dos",
                ),
                class_name="pn-pendiente", role="alertdialog", aria_label="Confirmar la detección",
            ),
        ),
        rx.el.div(detectar, rx.cond(~S.detectado_ahora, a_mano), class_name="pn-dos"),
        rx.el.div(
            rx.el.div(rx.el.small("Muros"), rx.el.b(S.n_muros), class_name="pn-dato"),
            rx.el.div(
                rx.el.small("Por revisar"),
                rx.el.b(S.n_dudosos),
                class_name=rx.cond(S.n_dudosos > 0, "pn-dato is-duda", rx.cond(S.n_muros > 0, "pn-dato is-ok", "pn-dato")),
            ),
            rx.el.div(rx.el.small("Metros de muro"), rx.el.b(S.metros_muro), class_name="pn-dato"),
            class_name="pn-datos pn-datos--3", data_foco="datos",
        ),
        rx.cond(
            S.hay_mdt02,
            rx.el.p(
                rx.el.b("Relieve fino disponible. "),
                "Usa el imán para pegar los muros al escalón real del terreno (LiDAR del IGN, 2 m).",
                class_name="pn-nota",
            ),
        ),
        rx.el.details(
            rx.el.summary("Atajos de teclado"),
            rx.el.ul(
                _kbd("V · D · B", "revisar · dibujar · borrar"),
                _kbd("N", "siguiente muro por revisar"),
                _kbd("C", "el muro elegido es correcto"),
                _kbd("Supr", "borrar el muro elegido"),
                _kbd("Intro", "terminar el muro que dibujas"),
                _kbd("Ctrl Z", "deshacer · Ctrl Y rehacer"),
                rx.cond(S.hay_mdt02, _kbd("M", "imán al relieve")),
                class_name="pn-atajos",
            ),
            class_name="pn-plegable",
        ),
    )


def _gemelo() -> rx.Component:
    return rx.fragment(
        rx.el.p("Paso 5 de 6", class_name="pn-eyebrow"),
        rx.el.h2("Tu gemelo digital"),
        rx.el.p(
            "Así queda la finca con sus bancales a la altura real del terreno (relieve del IGN). "
            "Gira la vista y toca un bancal para ajustar su cota si no coincide con la realidad.",
            class_name="pn-texto",
        ),
        rx.el.div(
            rx.el.div(rx.el.small("Bancales"), rx.el.b(S.n_bancales), class_name="pn-dato"),
            rx.el.div(rx.el.small("Desnivel"), rx.el.b(S.desnivel_txt), class_name="pn-dato"),
            rx.el.div(rx.el.small("Muros"), rx.el.b(S.n_muros), class_name="pn-dato"),
            class_name="pn-datos pn-datos--3", data_foco="datos",
        ),
        rx.cond(S.aviso != "", rx.el.p(S.aviso, class_name="pn-error", role="alert")),
        rx.cond(
            S.cambios_alturas > 0,
            rx.el.div(
                rx.el.p(rx.el.b("Has cambiado cotas. "), "Guárdalas para que queden en la parcela."),
                rx.el.button(
                    rx.cond(S.guardando, rx.el.span(class_name="pn-girando", aria_hidden="true"), _icono(CHECK)),
                    rx.cond(S.guardando, "Guardando…", "Guardar cotas"),
                    type="button", on_click=S.guardar_alturas, disabled=S.ocupado,
                    class_name="pn-btn pn-btn--verde pn-btn--ancho",
                ),
                class_name="pn-pendiente",
            ),
        ),
        rx.el.details(
            rx.el.summary("Cómo moverse"),
            rx.el.ul(
                _kbd("Arrastrar", "girar la vista"),
                _kbd("Rueda", "acercar y alejar (pellizco en el móvil)"),
                _kbd("Clic dcho.", "desplazar"),
                _kbd("↑ ↓", "subir o bajar 10 cm el bancal elegido"),
                class_name="pn-atajos",
            ),
            class_name="pn-plegable",
        ),
        _acciones(
            _atras("bancales"),
            rx.el.button(
                "Terminar", _icono(FLECHA),
                type="button", on_click=S.terminar, disabled=S.ocupado, class_name="pn-btn pn-btn--verde",
            ),
        ),
        rx.cond(
            (S.cambios_alturas > 0) & ~S.ocupado,
            rx.el.p("Si terminas sin guardar, las cotas cambiadas no se guardan.", class_name="pn-falta"),
        ),
    )


def _listo() -> rx.Component:
    return rx.fragment(
        rx.el.div(_icono(CHECK, 30), class_name="pn-hecho", aria_hidden="true"),
        rx.el.h2(
            rx.cond(
                S.editando,
                rx.fragment("Gemelo de «", S.creada_nombre, "» al día"),
                rx.fragment("«", S.creada_nombre, "» ya está en tus parcelas"),
            )
        ),
        rx.el.p(
            rx.fragment(
                "Superficie: ", rx.el.b(S.creada_area_txt),
                rx.cond(S.n_muros > 0, rx.fragment(" · ", rx.el.b(S.n_muros), " muros de bancal")),
                ".",
            ),
            class_name="pn-texto",
        ),
        rx.cond(
            S.guardado,
            rx.el.div(
                rx.el.span("Guardado", class_name="pn-pronto__tag"),
                rx.el.b("Gemelo digital"),
                rx.el.p(
                    rx.fragment(
                        S.n_bancales, " bancales · desnivel ", S.desnivel_txt,
                        ". Puedes cambiarlo cuando quieras con «Editar gemelo» en el panel de la parcela.",
                    ),
                ),
                class_name="pn-pronto",
            ),
            rx.el.div(
                rx.el.span("Sin gemelo", class_name="pn-pronto__tag"),
                rx.el.b("Gemelo digital"),
                rx.el.p("Puedes hacerlo más adelante con «Editar gemelo» en el panel de la parcela."),
                class_name="pn-pronto",
            ),
        ),
        _acciones(
            rx.cond(
                ~S.editando,
                rx.el.button("Añadir otra", type="button", on_click=S.otra, class_name="pn-btn pn-btn--linea"),
            ),
            rx.el.a(
                "Abrir el panel", _icono(FLECHA),
                href="/dashboard?parcela=" + S.creada_id.to_string(),
                class_name=rx.cond(S.guardado, "pn-btn pn-btn--linea", "pn-btn pn-btn--verde"),
            ),
            rx.cond(S.guardado, rx.el.a(
                "Equipar tu finca", _icono(FLECHA),
                href="/parcelas/finca?id=" + S.creada_id.to_string(),
                class_name="pn-btn pn-btn--verde", title="Árboles y zonas sobre el 3D",
            )),
        ),
    )


def _panel() -> rx.Component:
    return rx.el.aside(
        rx.el.div(
            rx.el.h1(rx.cond(
                S.editando, rx.fragment("Editar ", rx.el.em("gemelo")),
                rx.cond(S.contorno_de > 0, rx.fragment("Contorno de ", rx.el.em(S.contorno_de_nombre)),
                        rx.fragment("Nueva ", rx.el.em("parcela"))),
            )),
            boton_ayuda(S.paso),
            rx.el.a(_icono(CERRAR), href="/parcelas", class_name="pn-cerrar", aria_label="Cancelar y volver a parcelas", title="Volver a parcelas"),
            class_name="pn-panel__cab",
        ),
        _pasos(),
        rx.el.div(
            rx.match(
                S.paso,
                ("como", _como()), ("contorno", _contorno()), ("bancales", _bancales()), ("gemelo", _gemelo()),
                ("listo", _listo()),
                _datos(),
            ),
            rx.el.div(hidden=True, on_mount=G.al_ver(S.paso)),  # el cuerpo se rehace en cada paso (key): su guía
            class_name="pn-panel__cuerpo",
            key=S.paso,
        ),
        class_name="pn-panel",
        aria_label="Asistente para añadir una parcela",
    )


@rx.page(
    route="/parcelas/nueva",
    title="Nueva parcela · Demeter",
    on_load=[AuthState.require_login, S.al_entrar, S.cargar_grupos],
)
def parcela_nueva() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=FUENTES),
        rx.el.link(rel="stylesheet", href=HOJA),
        rx.el.link(rel="stylesheet", href=HOJA_PARCELAS),  # el bocadillo de la guía de Demetreo
        rx.el.main(
            rx.el.div(
                editor_contorno(
                    paso=S.paso,
                    on_contorno=S.poner_contorno,
                    on_vista=S.poner_vista,
                    lugar=S.lugar,
                    forma=S.forma_mapa,
                    version_forma=S.version_forma,
                    contorno=S.boundary,
                    parcela=S.creada_id,
                    muros=S.muros_entrada,
                    actuales=S.muros,
                    version=S.version,
                    iman=S.hay_mdt02,
                    ocupado=S.ocupado,
                    detectando=S.detectando,
                    dibujar=S.dibujar_pedido,
                    capa=S.capa,
                    elementos=S.elementos_entrada,
                    elementos_actuales=S.elementos,
                    version_elementos=S.version_elementos,
                    defecto_elemento=S.defecto_elemento,
                    on_elementos=S.poner_elementos,
                    marco_plantacion=S.marco_plantacion,
                    zonas=S.bancales_anillos,
                    rellenar_todo=S.rellenar_todo_pedido,
                    on_muros=S.poner_muros,
                    on_iman=S.iman,
                ),
                rx.cond(
                    (S.paso == "gemelo") | ((S.paso == "bancales") & S.previa3d),
                    gemelo3d(
                        objetos=S.elementos,
                        api=S.api_url,
                        token=AuthState.token,
                        parcela=S.creada_id,
                        version=S.version3d,
                        on_alturas=S.poner_alturas,
                        on_resumen=S.poner_resumen,
                        on_caducada=AuthState.sesion_caducada,
                    ),
                ),
                class_name="pn-mapa", data_foco="mapa",
            ),
            _panel(),
            guia(),
            class_name=f"pn pn--{S.paso}",
        ),
        prototipo.preparar("app p-nueva", niebla=False, scripts=("mascota.js",)),
        activa="/parcelas",
    )
