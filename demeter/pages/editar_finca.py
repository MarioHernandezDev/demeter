"""``/parcelas/finca?id=ID``: «Editar finca» (editor de fincas, fases 3 a 6, #141 a #144).

El 3D de la finca a la izquierda (``vista3d.jsx``) y, a la derecha, el catálogo de lo que se puede
añadir: árboles, zonas, riego, depósitos y sensores. Se elige una tarjeta y se toca el terreno; tocar algo
ya puesto lo elige para moverlo o borrarlo. «Ajustar en 2D» abre el editor del mapa para afinar.
Usa la maqueta y las clases del asistente (``/gemelo/nueva.css``). El pie del panel deja libre la
esquina de abajo a la derecha, donde se abre el chatbot de Demetreo.
"""

from __future__ import annotations

import reflex as rx

from demeter.components import prototipo
from demeter.components.gemelo3d import gemelo3d
from demeter.components.layout import layout
from demeter.pages.parcela_nueva import CHECK, HOJA, _icono
from demeter.pages.parcelas import FUENTES, GUIA_TECLAS, _ic
from demeter.pages.parcelas import HOJA as HOJA_PARCELAS
from demeter.services.catalogo_finca import CATEGORIAS
from demeter.state.auth import AuthState
from demeter.state.editar_finca import EditarFincaState as S
from demeter.state.editar_finca import GuiaFincaState as G

HOJA_FINCA = "/gemelo/finca.css"


def _tarjeta(t: rx.Var) -> rx.Component:
    activo = t["activo"] != ""
    return rx.el.button(
        rx.html(t["icono"], class_name="ef-tarjeta__dibujo"),
        rx.el.span(
            rx.el.b(t["titulo"]),
            rx.el.small(rx.cond(activo, t["texto"], t["fase"])),
            class_name="ef-tarjeta__txt",
        ),
        type="button", on_click=S.elegir_tarjeta(t["clave"]), disabled=~activo,
        title=rx.cond(activo, t["texto"], "Llega con la " + t["fase"].to(str).lower()),
        aria_pressed=rx.cond(S.tarjeta == t["clave"], "true", "false"), class_name="ef-tarjeta",
    )


def _grupo(nombre: str) -> rx.Component:
    return rx.el.section(
        rx.el.h3(nombre),
        rx.el.div(rx.foreach(S.catalogo, lambda t: rx.cond(t["grupo"] == nombre, _tarjeta(t))), class_name="ef-tarjetas"),
        rx.cond(
            (nombre == "Plantación") & (S.cultivo_tarjeta != "") & (S.n_arboles > 0),
            rx.el.button("Pasar todos los árboles a ", S.cultivo_tarjeta, type="button", on_click=S.cultivo_a_todos,
                         class_name="pn-btn pn-btn--linea pn-btn--mini ef-todos"),
        ),
        class_name="ef-grupo",
    )


def _medida_inv(campo: str, rotulo: str, unidad: str) -> rx.Component:
    return rx.el.label(
        rx.el.span(rotulo),
        rx.el.input(default_value=S.medidas[campo], key=S.elegido.to_string() + campo + S.medidas[campo],
                    on_blur=lambda v: S.poner_invernadero(campo, v), input_mode="decimal",
                    aria_label=f"{rotulo} del invernadero"),
        rx.el.small(unidad),
        class_name="pn-medida",
    )


def _invernadero() -> rx.Component:
    """Tipo y medidas del invernadero elegido: el rectángulo se rehace en el mismo sitio."""
    return rx.fragment(
        rx.el.select(
            rx.el.option("Multitúnel", value="multitunel"), rx.el.option("Raspa y amagado", value="raspa"),
            rx.el.option("Plano (parral)", value="plano"),
            value=S.medidas["tipo"], on_change=S.tipo_invernadero, aria_label="Tipo de invernadero", class_name="ef-select",
        ),
        rx.el.div(
            _medida_inv("ancho", "Ancho", "m"), _medida_inv("largo", "Largo", "m"),
            _medida_inv("giro", "Giro", "°"), _medida_inv("altura", "Alto", "m"),
            class_name="ef-medidas",
        ),
    )


def _elegido() -> rx.Component:
    return rx.cond(
        S.elegido_txt != "",
        rx.el.div(
            rx.el.b(S.elegido_txt),
            rx.cond(S.elegido_tipo == "tank", rx.el.label(
                rx.el.span("Caben"),
                rx.el.input(default_value=S.litros_elegido, key=S.elegido.to_string() + S.litros_elegido,
                            on_blur=S.poner_litros, input_mode="decimal", aria_label="Litros que caben"),
                rx.el.small("litros"),
                class_name="pn-medida",
            )),
            rx.cond(S.elegido_tipo == "sensor", _sensor()),
            rx.cond(S.elegido_tipo == "greenhouse", _invernadero()),
            rx.cond(S.elegido_tipo == "wall",
                    rx.el.small("Al guardar se rehacen los bancales con los muros nuevos (tarda unos segundos).",
                                class_name="pn-campo__ayuda")),
            rx.cond(S.riego_href != "", rx.el.a(
                "Programar riego en esta zona", href=S.riego_href, class_name="pn-btn pn-btn--verde pn-btn--mini",
                title="Abre el riego del panel con esta zona elegida",
            )),
            rx.cond((S.elegido_tipo == "zone") & (S.riego_href == ""),
                    rx.el.small("Guarda para poder programar su riego", class_name="pn-campo__ayuda")),
            rx.el.div(
                rx.el.button(rx.cond(S.moviendo, "Toca dónde llevarlo…", "Mover"), type="button", on_click=S.mover,
                             aria_pressed=rx.cond(S.moviendo, "true", "false"), class_name="pn-btn pn-btn--linea pn-btn--mini"),
                rx.el.button("Borrar", type="button", on_click=S.borrar, class_name="pn-btn pn-btn--linea pn-btn--mini"),
                rx.el.button("Soltar", type="button", on_click=S.soltar, class_name="pn-btn pn-btn--linea pn-btn--mini"),
                class_name="ef-elegido__botones",
            ),
            class_name="ef-elegido", role="region", aria_label="Elemento elegido",
        ),
    )


def _conectar() -> rx.Component:
    """Cómo manda datos un sensor guardado: su código y una petición de ejemplo, sin la clave de ingesta."""
    return rx.el.details(
        rx.el.summary("Cómo conectarlo"),
        rx.el.pre(rx.el.code(S.ejemplo), class_name="ef-codigo"),
        rx.el.small("La clave de ingesta no se enseña aquí: pídesela a quien administra el servidor.",
                    class_name="pn-campo__ayuda"),
        class_name="ef-conectar",
    )


def _sensor() -> rx.Component:
    """Lo propio de un sensor elegido: sin guardar no tiene código; guardado, umbrales y cómo conectarlo."""
    return rx.cond(
        S.elegido_codigo == "",
        rx.el.small("Su código (h004, t005…) sale al pulsar Guardar", class_name="pn-campo__ayuda"),
        rx.fragment(
            rx.el.form(
                rx.el.label(rx.el.span("Bajo"), rx.el.input(name="bajo", default_value=S.umbral_bajo, input_mode="decimal",
                                                            aria_label="Umbral bajo"), class_name="pn-medida"),
                rx.el.label(rx.el.span("Alto"), rx.el.input(name="alto", default_value=S.umbral_alto, input_mode="decimal",
                                                            aria_label="Umbral alto"), class_name="pn-medida"),
                rx.el.button("Guardar umbrales", type="submit", class_name="pn-btn pn-btn--linea pn-btn--mini"),
                key=S.elegido_codigo + S.umbral_bajo + S.umbral_alto, on_submit=S.guardar_umbrales,
                class_name="ef-umbrales", aria_label="Umbrales del sensor",
            ),
            _conectar(),
            rx.el.a("Ver en el panel", href=S.panel_href, class_name="pn-btn pn-btn--verde pn-btn--mini"),
        ),
    )


def _recien() -> rx.Component:
    """Tras guardar sensores nuevos: sus códigos ya reales y cómo conectarlos (#144)."""
    return rx.cond(S.recien.length() > 0, rx.el.div(
        rx.el.b("Sensores nuevos: ", S.recien_txt),
        rx.el.p("Cada placa manda sus datos con su código. Así, con el primero:", class_name="pn-texto"),
        rx.el.pre(rx.el.code(S.ejemplo), class_name="ef-codigo"),
        rx.el.small("La clave de ingesta no se enseña aquí: pídesela a quien administra el servidor.",
                    class_name="pn-campo__ayuda"),
        rx.el.div(
            rx.el.a("Ver en el panel", href=S.panel_href, class_name="pn-btn pn-btn--verde pn-btn--mini"),
            rx.el.button("Entendido", type="button", on_click=S.cerrar_recien, class_name="pn-btn pn-btn--linea pn-btn--mini"),
            class_name="ef-elegido__botones",
        ),
        class_name="ef-elegido", role="status",
    ))


# Demetreo en el hueco de la guía, como en /parcelas: lo dibuja mascota.js (window.demeterMascota) y cambia de
# cara con data-animo. Se mira solo el contenedor de la guía, que está siempre montado.
GUIA_MASCOTA = """(() => {
  const caja = document.querySelector('.ef-guia');
  if (!caja || caja.__mascota) return; caja.__mascota = true;
  let svg = null;
  const mirar = () => {
    const M = window.demeterMascota, g = caja.querySelector('.parc-guia');
    const host = g && g.querySelector('[data-mascot-guia]');
    if (!M) return;
    if (host && !host.firstChild) svg = M.dibujar(host, g.dataset.animo || 'ok', 'senal');
    else if (svg && g) M.animo(svg, g.dataset.animo || 'ok');
    else if (svg && !g) { M.soltar(svg); svg = null; }
  };
  new MutationObserver(mirar).observe(caja, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-animo'] });
  setTimeout(mirar, 600); // mascota.js puede cargar después
})();"""


def _guia() -> rx.Component:
    """La guía de Demetreo de /parcelas (mismo bocadillo, misma mascota y mismas teclas: ← → y Esc)."""
    g = G.actual
    return rx.el.div(
        rx.cond(G.paso >= 0, rx.el.section(
            rx.el.div(
                rx.el.div(
                    rx.el.span(g["etiqueta"], class_name="parc-guia__etq"),
                    rx.el.button(_ic("x"), type="button", on_click=G.terminar, data_guia_boton="fin",
                                 aria_label="Terminar la guía", class_name="parc-icono parc-guia__x"),
                    class_name="parc-guia__cab",
                ),
                rx.el.div(
                    rx.el.h2(g["titulo"], class_name="parc-guia__nombre"),
                    rx.el.p(g["texto"], class_name="parc-guia__texto"),
                    class_name="parc-guia__cuerpo", aria_live="polite",
                ),
                rx.el.div(
                    rx.el.ol(rx.foreach(G.puntos, lambda c: rx.el.li(class_name=c)), class_name="parc-guia__puntos",
                             aria_hidden="true"),
                    rx.el.button(_ic("izq"), type="button", on_click=G.anterior, disabled=G.paso == 0,
                                 data_guia_boton="ant", aria_label="Anterior", class_name="parc-icono parc-guia__ant"),
                    rx.el.button(rx.el.span(rx.cond(g["ultimo"] != "", "Empezar", "Siguiente")), _ic("flecha"),
                                 type="button", on_click=G.siguiente, data_guia_boton="sig",
                                 class_name="parc-btn parc-btn--acento parc-btn--sm"),
                    class_name="parc-guia__pie",
                ),
                class_name="parc-guia__bocadillo",
            ),
            rx.el.div(class_name="parc-guia__demetreo", data_mascot_guia="", aria_hidden="true"),
            role="dialog", aria_label="Guía de Demetreo", tab_index=-1, data_animo=g["animo"],
            class_name="parc-guia parc-surf",
        )),
        rx.el.div(hidden=True, on_mount=[rx.call_script(GUIA_TECLAS), rx.call_script(GUIA_MASCOTA)]),
        data_guia=rx.cond(G.paso >= 0, "1", ""),  # mascota.js no saca otro Demetreo con avisos mientras tanto
        class_name="ef-guia",
    )


def _panel() -> rx.Component:
    return rx.el.aside(
        rx.el.button(
            rx.el.span(class_name="ef-cajon__asa", aria_hidden="true"),
            rx.cond(S.cajon, "Ver el 3D", "Ver todo el catálogo"),
            type="button", on_click=S.alternar_cajon, aria_expanded=rx.cond(S.cajon, "true", "false"),
            class_name="ef-cajon",
        ),
        rx.el.div(
            rx.el.h1("Editar ", rx.el.em("finca")),
            rx.el.button(_icono('<circle cx="12" cy="12" r="9"/><path d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01"/>'),
                         type="button", on_click=G.empezar, class_name="pn-cerrar ef-guia-btn",
                         aria_label="Ayuda: Demetreo explica esta pantalla", title="Ayuda"),
            rx.el.a(_icono('<path d="M6 6l12 12M18 6 6 18"/>'), href="/parcelas", class_name="pn-cerrar",
                    aria_label="Volver a parcelas", title="Volver a parcelas"),
            class_name="pn-panel__cab",
        ),
        rx.el.div(
            rx.el.p(S.nombre, class_name="pn-eyebrow"),
            rx.el.p(S.ayuda, class_name="pn-texto", role="status"),
            rx.el.a("Cambiar el borde", href="/parcelas/nueva?contorno=" + S.pid.to_string(),
                    class_name="pn-btn pn-btn--linea pn-btn--mini ef-borde",
                    title="Mueve la linde de la finca en el mapa (guarda antes lo de aquí)"),
            rx.cond(S.es_linea, rx.el.button("Terminar línea", type="button", on_click=S.terminar_linea,
                                             class_name="pn-btn pn-btn--linea pn-btn--mini")),
            rx.el.div(
                rx.el.div(rx.el.small("Árboles"), rx.el.b(S.n_arboles), class_name="pn-dato"),
                rx.el.div(rx.el.small("Zonas"), rx.el.b(S.n_zonas), class_name="pn-dato"),
                rx.el.div(rx.el.small("Tuberías"), rx.el.b(S.n_tuberias), class_name="pn-dato"),
                rx.el.div(rx.el.small("Sensores"), rx.el.b(S.n_sensores), class_name="pn-dato"),
                class_name="pn-datos",
            ),
            rx.cond(S.fuera > 0, rx.el.p(
                S.fuera, " cosas quedan fuera del borde de la finca: muévelas dentro o bórralas antes de guardar.",
                class_name="pn-error", role="alert",
            )),
            rx.foreach(S.avisos, lambda t: rx.el.p(t, ": revisa si es lo que quieres.", class_name="pn-aviso ef-aviso",
                                                   role="status")),
            _recien(),
            _elegido(),
            *[_grupo(c) for c in CATEGORIAS[:3]],
            rx.el.section(
                rx.el.h3("Sensores"),
                rx.el.button(
                    rx.cond(S.recomendando, "Calculando…", "Recomendar dónde ponerlos"), type="button",
                    on_click=S.recomendar, disabled=S.recomendando, class_name="pn-btn pn-btn--linea pn-btn--mini",
                    title="Propone sitios según el relieve, las zonas y lo que ya hay; luego se revisan y se guardan",
                ),
                rx.el.div(rx.foreach(S.catalogo, lambda t: rx.cond(t["grupo"] == "Sensores", _tarjeta(t))),
                          class_name="ef-tarjetas"),
                class_name="ef-grupo",
            ),
            *[_grupo(c) for c in CATEGORIAS[4:]],
            rx.cond(S.fallo != "", rx.el.div(
                rx.el.p(S.fallo),
                rx.el.button("Reintentar", type="button", on_click=S.guardar, class_name="pn-btn pn-btn--linea pn-btn--mini"),
                class_name="pn-error ef-fallo", role="alert",
            )),
            class_name="pn-panel__cuerpo",
        ),
        rx.el.div(
            rx.el.button("Deshacer", type="button", on_click=S.deshacer, disabled=S.historial.length() == 0,
                         class_name="pn-btn pn-btn--linea", title="Vuelve atrás el último cambio"),
            rx.el.a("Ajustar en 2D", href="/parcelas/nueva?editar=" + S.pid.to_string(), class_name="pn-btn pn-btn--linea",
                    title="Abre el editor del mapa para afinar (guarda antes lo de aquí)"),
            rx.el.button(
                rx.cond(S.guardando, rx.el.span(class_name="pn-girando", aria_hidden="true"), _icono(CHECK)),
                rx.cond(S.guardando, "Guardando…", rx.cond(S.cambios, "Guardar", "Guardado")),
                type="button", on_click=S.guardar, disabled=S.guardando | ~S.cambios, class_name="pn-btn pn-btn--verde",
            ),
            class_name="pn-acciones ef-pie",
        ),
        class_name=rx.cond(S.cajon, "pn-panel ef-panel is-abierto", "pn-panel ef-panel"),
        aria_label="Catálogo de la finca",
    )


@rx.page(route="/parcelas/finca", title="Editar finca · Demeter", on_load=[AuthState.require_login, S.al_entrar, G.al_entrar])
def editar_finca() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=FUENTES),
        rx.el.link(rel="stylesheet", href=HOJA),
        rx.el.link(rel="stylesheet", href=HOJA_PARCELAS),  # el bocadillo de la guía de Demetreo
        rx.el.link(rel="stylesheet", href=HOJA_FINCA),
        rx.el.main(
            rx.el.div(
                rx.cond(
                    S.pid > 0,
                    gemelo3d(
                        objetos=S.elementos, api=S.api_url, token=AuthState.token, parcela=S.pid, version=S.version3d,
                        on_suelo=S.suelo, colocar=(S.tarjeta != "") | S.moviendo, marca=S.marca,
                        sensores=S.pines, sel=S.elegido_codigo, on_sensor=S.elegir_sensor, on_alturas=S.poner_alturas,
                        on_caducada=AuthState.sesion_caducada,
                    ),
                ),
                class_name="pn-mapa",
            ),
            _panel(),
            _guia(),
            class_name="pn pn--gemelo ef",
        ),
        prototipo.preparar("app p-nueva p-finca", niebla=False, scripts=("mascota.js",)),
        activa="/parcelas",
    )
