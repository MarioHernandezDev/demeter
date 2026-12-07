"""``/ajustes``: «Márgenes de los sensores» (C5, issue #32).

Requiere sesión. Por cada sensor de la finca elegida enseña su estado y su última lectura, una barra con el
margen y lo que midió el sensor esta semana, y los dos campos «Mínimo» y «Máximo» para cambiarlo. Todo sale de la
API a través de :class:`~demeter.state.ajustes.AjustesState`; cambiar un margen es ``PATCH /api/sensors/{id}``.

- **Quién puede cambiarlos**: quien es admin o técnico de la finca elegida (``puede_editar`` de ``/api/parcels``). Quien solo lee lo ve todo, pero los campos
  son de solo lectura y no hay botones: solo una nota discreta que lo explica.
- **La barra** (``aj-barra``): la banda es el margen; la barra de debajo es el rango de la semana (verde la parte
  que habría quedado dentro, terracota la que habría saltado); el punto es la última lectura. Se mueve mientras se
  escribe y se puede **arrastrar cada extremo** (``assets/ajustes/ajustes.js``). Los campos siguen siendo la fuente
  de verdad: arrastrar solo los rellena, y los extremos también se mueven con las flechas del teclado.
- Lo que antes tenía la maqueta del prototipo (cuenta, exportar CSV, API) ya vive en otras pantallas:
  «Mi cuenta» (``/cuenta``), «Usuarios» (``/usuarios``) y la documentación de la API (``/docs``). Aquí quedan solo
  tres enlaces breves.

Tipografía y colores: los de la app (``demeter/theme.py``, variables ``--dm-*``); las superficies, radios y sombras
siguen el sistema de «Parcelas» (``assets/parcelas/parcelas.css``). La hoja propia es ``assets/ajustes/ajustes.css``.
"""

from __future__ import annotations

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout, volver
from demeter.state.ajustes import AjustesState as S
from demeter.state.ajustes_vista import FILTROS
from demeter.state.auth import AuthState
from demeter.despliegue import ruta

HOJA = ruta("/ajustes/ajustes.css")
SCRIPT = ruta("/ajustes/ajustes.js")
DOCS_API = f"{rx.config.get_config().api_url}/docs"  # la documentación de la API vive en el backend

AYUDA = (
    "El margen es el intervalo en el que un sensor está bien: si una lectura se sale de él, salta una alerta. "
    "Lo que cambies se aplica desde la siguiente lectura y no toca las alertas anteriores."
)
NOTA_LECTOR = "No puedes editar esta finca: solo un técnico o un admin de ella puede cambiar los márgenes."
NOTA_ESTIMACION = (
    "El porcentaje de lecturas fuera se estima con el mínimo, la media y el máximo de cada hora de la semana, "
    "no con cada lectura suelta."
)

CARGA_ESQUELETOS = 3  # tarjetas fantasma mientras llegan los sensores

# «¿Cómo funciona?» en tres pasos (#172): lo justo para usar la pantalla sin saber qué es un margen.
PASOS = (
    ("Elige la finca", "Arriba salen sus sensores. Los que necesitan atención van primero."),
    ("Ajusta el mínimo y el máximo", "Escribe los números o arrastra los extremos de la barra. "
                                     "«Usar recomendado» pone valores de partida para la Costa Tropical."),
    ("Pulsa Guardar", "Desde la siguiente lectura, si el sensor se sale de ese margen, salta una alerta."),
)


# ------------------------------------------------------------------------------------------ piezas
def _ic(nombre: str) -> rx.Component:
    """Icono de trazo de 1,5 px (24×24, ``currentColor``), decorativo."""
    trazos = {
        "check": rx.el.svg.path(d="M5 12.5l4.5 4.5L19 7.5", pathLength="1", class_name="aj-ic__trazo"),
        "candado": rx.fragment(
            rx.el.svg.rect(x="5", y="10.5", width="14", height="9.5", rx="2.5"),
            rx.el.svg.path(d="M8.5 10.5V8a3.5 3.5 0 017 0v2.5"),
        ),
        "flecha": rx.el.svg.path(d="M7 17L17 7M9 7h8v8"),
        "buscar": rx.fragment(rx.el.svg.circle(cx="11", cy="11", r="6.5"), rx.el.svg.path(d="M16 16l4 4")),
        "varita": rx.el.svg.path(d="M5 19L15 9M14 4v3M19 9h-3M17.5 5.5l-2 2"),
    }
    return rx.el.svg(trazos[nombre], view_box="0 0 24 24", class_name="aj-ic", aria_hidden="true")


def _txt(valor) -> rx.Var:
    """Un valor de la fila (que llega como ``Any``) tratado como texto."""
    return valor.to(str)


def _campo(f, lado: str, etiqueta: str) -> rx.Component:
    """«Mínimo» o «Máximo»: etiqueta, número y unidad. Acepta coma decimal; vacío = sin límite."""
    ident = f"aj-{lado}-"
    error = _txt(f["err_" + lado]) != ""
    return rx.el.div(
        rx.el.label(etiqueta, html_for=ident + _txt(f["id"])),
        rx.el.div(
            rx.el.input(
                id=ident + _txt(f["id"]),
                type="text",
                input_mode="decimal",
                value=_txt(f[lado + "_txt"]),
                on_change=S.poner_campo(f["id"], lado),
                placeholder="sin límite",
                read_only=~S.puede_editar,
                disabled=_txt(f["fase"]) == "guardando",
                auto_complete="off",
                spell_check=False,
                aria_invalid=rx.cond(error | (_txt(f["err_orden"]) != ""), "true", "false"),
                aria_describedby="aj-e-" + _txt(f["id"]),
            ),
            rx.el.span(_txt(f["unidad"]), class_name="aj-un"),
            class_name="aj-in",
        ),
        class_name="aj-campo",
    )


def _asa(f, lado: str, etiqueta: str) -> rx.Component:
    """El extremo arrastrable de la banda (``role="slider"``). El script lo mueve; los campos mandan."""
    sin_limite = f["sin_" + lado].to(bool)
    return rx.el.button(
        type="button",
        role="slider",
        class_name=f"aj-asa aj-asa--{lado}",
        style={"--x": f["b0" if lado == "min" else "b1"]},
        data_lado=lado,
        data_sensor=_txt(f["id"]),
        data_val="",
        aria_label=etiqueta + " del margen",
        aria_valuemin=_txt(f["d0"]),
        aria_valuemax=_txt(f["d1"]),
        aria_valuenow=_txt(f["vn_" + lado]),
        aria_valuetext=_txt(f["vt_" + lado]),
        data_vacia=rx.cond(sin_limite, "1", "0"),
    )


def _barra(f) -> rx.Component:
    """La banda del margen sobre lo que midió el sensor esta semana. ``role="img"`` con el resumen en texto."""
    capas = rx.el.div(
        rx.el.span(class_name="aj-riel"),
        rx.el.span(class_name="aj-banda"),
        rx.el.span(class_name="aj-sem aj-sem--fuera"),
        rx.el.span(class_name="aj-sem aj-sem--dentro"),
        rx.el.span(class_name="aj-media"),
        rx.el.span(class_name="aj-ahora"),
        class_name="aj-capas",
        role="img",
        aria_label=_txt(f["etiqueta"]),
    )
    return rx.el.div(
        rx.el.div(
            capas,
            rx.cond(S.puede_editar, rx.fragment(_asa(f, "min", "Mínimo"), _asa(f, "max", "Máximo"))),
            class_name="aj-carril",
            style={
                "--b0": f["b0"], "--b1": f["b1"], "--s0": f["s0"], "--s1": f["s1"], "--i0": f["i0"], "--i1": f["i1"],
                "--m": f["media"], "--u": f["ahora"],
            },
            data_sensor=_txt(f["id"]),
            data_d0=_txt(f["d0"]),
            data_d1=_txt(f["d1"]),
            data_paso=_txt(f["paso"]),
            data_sin_min=rx.cond(f["sin_min"].to(bool), "1", "0"),
            data_sin_max=rx.cond(f["sin_max"].to(bool), "1", "0"),
            data_semana=rx.cond(f["hay_semana"].to(bool), "1", "0"),
            data_ahora=rx.cond(f["ahora"].to(float) >= 0, "1", "0"),
        ),
        class_name="aj-barra",
    )


def _campo_nombre(f) -> rx.Component:
    """«Nombre» del sensor (#227): el que sale en los chips y en el titular. Vacío = el nombre del tipo."""
    ident = "aj-nombre-" + _txt(f["id"])
    return rx.el.div(
        rx.el.label("Nombre", html_for=ident),
        rx.el.div(
            rx.el.input(
                id=ident, type="text", value=_txt(f["nombre_txt"]), on_change=S.poner_campo(f["id"], "nombre"),
                max_length=100, placeholder="p. ej. Bancal 1 norte", auto_complete="off",
                disabled=_txt(f["fase"]) == "guardando",
            ),
            class_name="aj-in",
        ),
        class_name="aj-campo",
    )


def _acciones(f) -> rx.Component:
    """Guardar, Restablecer y lo que dice la API. Solo para quien puede editar."""
    guardando = _txt(f["fase"]) == "guardando"
    # «Guardar» y su pista solo en la tarjeta que se está tocando: en todas a la vez se repetían (#229).
    activa = f["cambiado"].to(bool) | (_txt(f["fase"]) != "")
    return rx.el.div(
        rx.cond(
            activa,
            rx.el.button(
                rx.cond(guardando, "Guardando…", "Guardar"),
                type="submit",
                disabled=~f["puede_guardar"].to(bool) | guardando,
                class_name="aj-btn aj-btn--tinta",
            ),
        ),
        rx.cond(
            f["cambiado"].to(bool) & ~guardando,
            rx.el.button("Restablecer", type="button", on_click=S.restablecer(f["id"]), class_name="aj-btn aj-btn--linea"),
        ),
        rx.cond(
            (_txt(f["rec_txt"]) != "") & ~f["es_recomendado"].to(bool) & ~guardando,
            rx.el.button(_ic("varita"), "Usar recomendado (", _txt(f["rec_txt"]), ")", type="button",
                         on_click=S.usar_recomendado(f["id"]), class_name="aj-btn aj-btn--suave"),
        ),
        # Región «viva» siempre presente: el lector de pantalla anuncia el cambio de texto («Guardado»).
        rx.el.p(
            rx.cond(
                _txt(f["fase"]) == "guardado",
                rx.fragment(_ic("check"), rx.el.span("Guardado")),
            ),
            role="status",
            class_name="aj-guardado",
        ),
        rx.cond(activa & (_txt(f["pista"]) != ""), rx.el.p(_txt(f["pista"]), class_name="aj-pista")),
        class_name="aj-acc",
    )


def _tarjeta(f) -> rx.Component:
    ident = "aj-n-" + _txt(f["id"])
    problema = _txt(f["error"]) != ""
    return rx.el.li(
        rx.el.article(
            rx.el.header(
                rx.el.div(
                    rx.el.h3(_txt(f["nombre"]), id=ident),
                    rx.el.p(
                        rx.cond(_txt(f["tipo"]) != "", rx.el.span(_txt(f["tipo"]), class_name="aj-tipo")),
                        rx.el.code(_txt(f["id"]), class_name="aj-cod"),
                        class_name="aj-s__sub",
                    ),
                    class_name="aj-s__nom",
                ),
                rx.el.div(
                    rx.el.span(rx.el.i(aria_hidden="true"), _txt(f["estado_txt"]), class_name="aj-est aj-est--" + _txt(f["estado"])),
                    rx.el.p(
                        rx.el.b(_txt(f["valor"])),
                        rx.cond(_txt(f["hace"]) != "", rx.el.small(_txt(f["hace"]))),
                        class_name="aj-s__valor",
                    ),
                    rx.cond(_txt(f["estado_detalle"]) != "", rx.el.small(_txt(f["estado_detalle"]), class_name="aj-s__det")),
                    class_name="aj-s__ahora",
                ),
                class_name="aj-s__cab",
            ),
            _barra(f),
            rx.el.form(
                rx.cond(S.puede_editar, _campo_nombre(f)),
                rx.el.div(_campo(f, "min", "Mínimo"), _campo(f, "max", "Máximo"), class_name="aj-campos"),
                rx.el.p(_txt(f["error"]), id="aj-e-" + _txt(f["id"]), class_name="aj-err"),
                rx.cond(S.puede_editar, _acciones(f)),
                rx.cond(
                    _txt(f["fase"]) == "error",
                    rx.el.p(_txt(f["texto"]), role="alert", class_name="aj-err aj-err--api"),
                ),
                on_submit=lambda _datos: S.guardar(f["id"]),
                class_name="aj-form",
                no_validate=True,
            ),
            rx.el.div(
                rx.el.p(_txt(f["frase"]), class_name="aj-frase aj-frase--" + _txt(f["tono"])),
                rx.cond(_txt(f["antes"]) != "", rx.el.p(_txt(f["antes"]), class_name="aj-aparte")),
                rx.el.p(_txt(f["resumen"]), class_name="aj-aparte"),
                class_name="aj-lectura",
            ),
            aria_labelledby=ident,
            class_name="aj-s__in",
        ),
        class_name="aj-s",
        data_estado=_txt(f["estado"]),
        key=_txt(f["id"]),
    )


def _esqueleto() -> rx.Component:
    return rx.el.li(
        rx.el.div(
            rx.el.span(class_name="aj-sk aj-sk--t"),
            rx.el.span(class_name="aj-sk aj-sk--s"),
            rx.el.span(class_name="aj-sk aj-sk--barra"),
            rx.el.div(rx.el.span(class_name="aj-sk aj-sk--campo"), rx.el.span(class_name="aj-sk aj-sk--campo"), class_name="aj-campos"),
            class_name="aj-s__in",
        ),
        class_name="aj-s aj-s--sk",
        aria_hidden="true",
    )


def _selector() -> rx.Component:
    """Un botón por finca activa (``aria-pressed`` marca la elegida)."""
    return rx.el.div(
        rx.foreach(
            S.parcelas,
            lambda p: rx.el.button(
                p["nombre"],
                key=p["id"],
                type="button",
                aria_pressed=rx.cond(S.parcela_id.to_string() == p["id"], "true", "false"),
                on_click=S.elegir_parcela(p["id"]),
                title=p["lugar"],
                class_name="aj-finca",
            ),
        ),
        role="group",
        aria_label="Finca",
        class_name="aj-fincas",
    )


def _leyenda() -> rx.Component:
    return rx.el.ul(
        rx.el.li(rx.el.i(class_name="aj-ley aj-ley--banda"), "Margen"),
        rx.el.li(rx.el.i(class_name="aj-ley aj-ley--dentro"), "Esta semana, dentro"),
        rx.el.li(rx.el.i(class_name="aj-ley aj-ley--fuera"), "Esta semana, fuera"),
        rx.el.li(rx.el.i(class_name="aj-ley aj-ley--ahora"), "Última lectura"),
        class_name="aj-leyenda",
        aria_label="Cómo leer la barra",
    )


def _secciones() -> rx.Component:
    """Las secciones de Ajustes como pestañas: se ve dónde estás y qué más hay (antes eran pastillas sueltas)."""
    return rx.el.nav(
        rx.el.a("Márgenes de los sensores", href="/ajustes", aria_current="page", class_name="aj-sec"),
        rx.el.a("Mi cuenta", href="/cuenta", class_name="aj-sec"),
        rx.cond(AuthState.is_admin, rx.el.a("Usuarios", href="/usuarios", class_name="aj-sec")),
        rx.el.a("API", _ic("flecha"), href=DOCS_API, target="_blank", rel="noopener", class_name="aj-sec",
                title="Documentación de la API (se abre en otra pestaña)"),
        class_name="aj-secciones",
        aria_label="Secciones de ajustes",
    )


def _como_funciona() -> rx.Component:
    """Tres pasos plegables. Abierto la primera vez que se entra, para quien nunca ha cambiado un margen."""
    return rx.el.details(
        rx.el.summary("¿Cómo funciona?"),
        rx.el.ol(
            *[rx.el.li(rx.el.b(t), rx.el.span(d)) for t, d in PASOS],
            class_name="aj-pasos",
        ),
        class_name="aj-como",
    )


def _herramientas() -> rx.Component:
    """Filtro (todos / necesitan atención / en margen) y búsqueda por nombre o código."""
    def boton(clave: str, texto: str):
        cuenta = {"atencion": S.n_atencion, "ok": S.n_ok}.get(clave)
        numero = [rx.el.span(cuenta.to_string(), class_name="aj-filtro__n")] if cuenta is not None else []
        return rx.el.button(texto, *numero, type="button", on_click=S.poner_filtro(clave),
                            aria_pressed=rx.cond(S.filtro == clave, "true", "false"), class_name="aj-filtro")

    return rx.el.div(
        rx.el.div(*[boton(k, t) for k, t in FILTROS.items()], role="group", aria_label="Qué sensores ver",
                  class_name="aj-filtros"),
        rx.el.div(
            rx.el.label("Buscar sensor", html_for="aj-q", class_name="aj-sr"),
            _ic("buscar"),
            rx.el.input(id="aj-q", type="search", value=S.q, on_change=S.poner_q, placeholder="Buscar por nombre o código",
                        auto_complete="off", spell_check=False),
            class_name="aj-buscar",
        ),
        class_name="aj-herr",
    )


def _pendientes() -> rx.Component:
    """Barra fija abajo cuando hay cambios sin guardar: guardar todo o descartar sin buscar tarjeta a tarjeta.
    ``data-aj-pendientes`` hace que ``ajustes.js`` avise antes de salir de la página."""
    return rx.cond(
        S.puede_editar & (S.pendientes > 0),
        rx.el.div(
            rx.el.p(S.frase_pendientes, role="status"),
            rx.el.div(
                rx.el.button("Descartar", type="button", on_click=S.descartar_todo, class_name="aj-btn aj-btn--linea"),
                rx.el.button("Guardar todo", type="button", on_click=S.guardar_todo, class_name="aj-btn aj-btn--tinta"),
                class_name="aj-pend__acc",
            ),
            class_name="aj-pend",
            data_aj_pendientes="1",
            role="region",
            aria_label="Cambios sin guardar",
        ),
    )


def _lista() -> rx.Component:
    return rx.el.div(
        _leyenda(),
        rx.cond(
            S.visibles.length() > 0,
            rx.el.ul(
                rx.foreach(S.visibles, _tarjeta),
                class_name=rx.cond(S.cargando_finca, "aj-lista is-cargando", "aj-lista"),
                aria_busy=S.cargando_finca,
            ),
            rx.el.div(
                rx.el.p("Ningún sensor coincide", class_name="aj-vacio__t"),
                rx.el.p("Prueba con otro nombre o quita el filtro.", class_name="aj-vacio__s"),
                rx.el.button("Ver todos los sensores", type="button", on_click=S.limpiar_busqueda,
                             class_name="aj-btn aj-btn--linea"),
                class_name="aj-vacio",
            ),
        ),
    )


def _contenido() -> rx.Component:
    return rx.fragment(
        rx.el.header(
            rx.el.div(
                volver(),
                rx.el.p("Ajustes", class_name="aj-kick"),
                rx.el.h1("Márgenes de ", rx.el.em("los sensores")),
                rx.el.p(AYUDA, class_name="aj-ayuda"),
                class_name="aj-cab__t",
            ),
            class_name="aj-cab",
        ),
        _secciones(),
        _como_funciona(),
        rx.cond(
            ~S.cargando & ~S.puede_editar,
            rx.el.p(_ic("candado"), NOTA_LECTOR, class_name="aj-nota", role="note"),
        ),
        rx.cond(
            S.error != "",
            rx.el.div(
                rx.el.p(S.error, role="alert"),
                rx.el.button("Reintentar", type="button", on_click=S.reintentar, class_name="aj-btn aj-btn--linea"),
                class_name="aj-aviso",
            ),
        ),
        rx.cond(
            S.cargando,
            rx.el.ul(*[_esqueleto() for _ in range(CARGA_ESQUELETOS)], class_name="aj-lista", aria_label="Cargando sensores", aria_busy="true"),
            rx.cond(
                S.hay_parcelas,
                rx.el.div(
                    rx.el.div(_selector(), rx.el.p(S.resumen, class_name="aj-resumen", role="status"), class_name="aj-barra-fincas"),
                    rx.cond(S.hay_sensores, _herramientas()),
                    rx.cond(
                        S.hay_sensores | S.cargando_finca,
                        _lista(),
                        rx.cond(
                            S.error == "",
                            rx.el.div(
                                rx.el.p("No hay sensores en esta parcela", class_name="aj-vacio__t"),
                                rx.el.p("Cuando se dé de alta un sensor en la finca, aparecerá aquí con su margen.", class_name="aj-vacio__s"),
                                class_name="aj-vacio",
                            ),
                        ),
                    ),
                    class_name="aj-cuerpo",
                ),
                rx.cond(
                    S.error == "",
                    rx.el.div(
                        rx.el.p("Todavía no hay parcelas", class_name="aj-vacio__t"),
                        rx.el.p(rx.el.a("Añade la primera desde Parcelas", href="/parcelas"), " y sus sensores saldrán aquí.", class_name="aj-vacio__s"),
                        class_name="aj-vacio",
                    ),
                ),
            ),
        ),
        rx.el.p(NOTA_ESTIMACION, class_name="aj-pie"),
        rx.el.div(
            rx.el.p("Demetreo vuelve a enseñarte la pantalla de parcelas", class_name="aj-pie"),
            rx.el.a("Ver la bienvenida", href="/parcelas?bienvenida=1", class_name="aj-btn aj-btn--linea"),
            class_name="aj-acc",
        ),
        _pendientes(),
    )


@rx.page(route="/ajustes", title="Márgenes de los sensores · Demeter", on_load=[AuthState.require_login, S.cargar])
def ajustes() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=HOJA),
        rx.el.main(
            rx.el.section(rx.el.div(_contenido(), class_name="page__in aj"), class_name="page page--top"),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-ajustes datos-reales", scripts=("mascota.js",)),
        # Carga el arrastre de los extremos (se registra una sola vez por pestaña).
        rx.el.div(hidden=True, on_mount=rx.call_script(f"import('{SCRIPT}?v=2').catch(() => {{}});")),
        activa="/ajustes",
    )
