"""``/usuarios``: gestión de usuarios para administradores (rol, baja, eliminar, crear, enlace de contraseña).

Pantalla de la app, con el aspecto del panel y de «Mi cuenta» (``assets/app/usuarios.css`` sobre ``cuenta.css``).
Toda la lógica está en ``UsuariosState``. Solo la ve un admin: el estado redirige al resto, y la API responde 403
a quien lo intente por otro camino.
"""

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout, volver
from demeter.pages.cuenta import SIN_AUTORRELLENO
from demeter.state.cuenta import PASSWORD_MAX, PASSWORD_MIN
from demeter.state.usuarios import ROL_ETIQUETA, ROLES, UsuariosState as S
from demeter.despliegue import ruta

AYUDA_ROLES = (
    ("Administrador", "gestiona las cuentas de la plataforma (esta página)"),
    ("Técnico y lector", "solo son una etiqueta: no cambian lo que la persona puede hacer"),
)


def _opciones_rol(todos: bool = False) -> list[rx.Component]:
    base = [rx.el.option(ROL_ETIQUETA[r], value=r) for r in ROLES]
    return [rx.el.option("Todos los roles", value="todos"), *base] if todos else base


def _chip(texto: str, clase: str = "") -> rx.Component:
    return rx.el.span(texto, class_name=f"us-chip {clase}".strip())


# ---------------------------------------------------------------- una fila

def _confirmacion(u, accion: str, texto: str, boton: str, al_confirmar) -> rx.Component:
    """«¿Seguro? [Sí, …] [Cancelar]» dentro de la fila."""
    return rx.cond(
        S.confirmar == accion + ":" + u["id"],
        rx.el.div(
            rx.el.span(texto, class_name="us-conf__t"),
            rx.el.button(boton, type="button", on_click=al_confirmar, disabled=S.ocupado,
                         class_name="pill pill--s cu-btn--peligro"),
            rx.el.button("Cancelar", type="button", on_click=S.cancelar, class_name="pill pill--s"),
            class_name="us-conf", role="alertdialog",
        ),
    )


def _fila(u) -> rx.Component:
    es_yo = u["yo"] == "1"
    de_baja = u["activo"] == "0"
    return rx.el.li(
        rx.el.div(
            rx.el.div(
                rx.el.strong(u["username"]),
                rx.cond(es_yo, _chip("Tú")),
                rx.cond(de_baja, _chip("De baja", "us-chip--baja")),
                rx.cond(u["solicita"] == "1", _chip("Pide ser técnico", "us-chip--pide")),
                class_name="us-nombre",
            ),
            rx.el.div(
                rx.el.span(u["email"]),
                rx.cond(u["verificado"] == "1", _chip("verificado"), _chip("sin verificar", "us-chip--aviso")),
                class_name="us-correo",
            ),
            class_name="us-info",
        ),
        rx.el.div(
            rx.el.label("Rol", html_for="rol-" + u["id"], class_name="sr-only"),
            rx.el.select(
                *_opciones_rol(), id="rol-" + u["id"], value=u["role"], disabled=es_yo | S.ocupado,
                on_change=S.cambiar_rol(u["id"]), class_name="us-rol",
                title=rx.cond(es_yo, "No puedes cambiar tu propio rol", ""),
            ),
            class_name="us-rolbox",
        ),
        rx.el.div(
            rx.cond(
                u["solicita"] == "1",
                rx.fragment(
                    rx.el.button("Aprobar como técnico", type="button", on_click=S.aprobar_solicitud(u["id"]),
                                 disabled=S.ocupado, class_name="pill pill--s pill--ink"),
                    rx.el.button("Descartar", type="button", on_click=S.descartar_solicitud(u["id"]),
                                 disabled=S.ocupado, class_name="pill pill--s"),
                ),
            ),
            rx.cond(
                ~de_baja,
                rx.el.button("Enviar enlace de contraseña", type="button", on_click=S.enviar_enlace(u["id"]),
                             disabled=S.ocupado, class_name="pill pill--s"),
            ),
            rx.cond(
                de_baja,
                rx.el.button("Reactivar", type="button", on_click=S.alternar_baja(u["id"], False),
                             disabled=S.ocupado, class_name="pill pill--s"),
                rx.cond(
                    ~es_yo,
                    rx.el.button("Dar de baja", type="button", on_click=S.pedir("baja:" + u["id"]),
                                 disabled=S.ocupado, class_name="pill pill--s"),
                ),
            ),
            rx.cond(
                ~es_yo,
                rx.el.button("Eliminar", type="button", on_click=S.pedir("del:" + u["id"]),
                             disabled=S.ocupado, class_name="pill pill--s us-eliminar"),
            ),
            class_name="us-acc",
        ),
        _confirmacion(u, "baja", "Dejará de poder entrar (se puede reactivar).", "Sí, dar de baja",
                      S.alternar_baja(u["id"], True)),
        _confirmacion(u, "del", "Se borra para siempre y no se puede deshacer.", "Sí, eliminar",
                      S.eliminar(u["id"])),
        class_name="us-fila" + "",
    )


# ---------------------------------------------------------------- nuevo usuario y filtros

def _campo(etiqueta: str, id_: str, nombre: str, tipo: str = "text", auto: str = "off") -> rx.Component:
    return rx.el.div(
        rx.el.label(etiqueta, html_for=id_),
        rx.el.input(id=id_, name=nombre, type=tipo, auto_complete=auto, spell_check=False, auto_capitalize="none",
                    custom_attrs=SIN_AUTORRELLENO),
        class_name="cu-field",
    )


def _nuevo() -> rx.Component:
    formulario = rx.el.form(
        _campo("Usuario", "nu-username", "username", auto="off"),
        _campo("Correo", "nu-email", "email", "email", "off"),
        _campo("Contraseña inicial", "nu-password", "password", "password", "new-password"),
        rx.el.div(
            rx.el.label("Rol", html_for="nu-role"),
            rx.el.select(*_opciones_rol(), id="nu-role", name="role", default_value="lector", class_name="us-rol"),
            class_name="cu-field",
        ),
        rx.el.p(
            f"La contraseña tiene de {PASSWORD_MIN} a {PASSWORD_MAX} caracteres. La cuenta sale con el correo ya "
            "verificado; avisa a la persona de que puede cambiar la contraseña desde «Mi cuenta» o pedir un enlace.",
            class_name="cu-help",
        ),
        rx.el.div(
            rx.el.button(rx.cond(S.ocupado, "Creando…", "Crear usuario"), type="submit", disabled=S.ocupado,
                         class_name="pill pill--ink cu-btn"),
            rx.el.button("Cancelar", type="button", on_click=S.alternar_creando, class_name="pill"),
            class_name="us-botones",
        ),
        on_submit=S.crear, class_name="cu-form", no_validate=True,
    )
    return rx.cond(S.creando, rx.el.section(rx.el.h2("Nuevo usuario"), formulario, class_name="cu-card"))


def _filtros() -> rx.Component:
    return rx.el.div(
        rx.el.div(
            rx.el.label("Buscar", html_for="us-q", class_name="sr-only"),
            rx.el.input(id="us-q", type="search", value=S.q, on_change=S.set_q, placeholder="Buscar por nombre o correo",
                        auto_complete="off", spell_check=False),
            class_name="us-buscar",
        ),
        rx.el.label("Rol", html_for="us-rol", class_name="sr-only"),
        rx.el.select(*_opciones_rol(todos=True), id="us-rol", value=S.filtro_rol, on_change=S.set_filtro_rol,
                     class_name="us-rol"),
        rx.el.label("Estado", html_for="us-estado", class_name="sr-only"),
        rx.el.select(
            rx.el.option("Todos los estados", value="todos"), rx.el.option("Activos", value="activos"),
            rx.el.option("De baja", value="bajas"),
            id="us-estado", value=S.filtro_estado, on_change=S.set_filtro_estado, class_name="us-rol",
        ),
        rx.cond(S.hay_filtro, rx.el.button("Quitar filtros", type="button", on_click=S.limpiar_filtros,
                                           class_name="pill pill--s")),
        class_name="us-filtros",
    )


# ---------------------------------------------------------------- la página

def _contenido() -> rx.Component:
    return rx.fragment(
        volver(),  # como Mi cuenta y Ajustes: las tres salen al mapa (#231)
        rx.el.header(
            rx.el.div(
                rx.el.h1("Usuarios"),
                rx.el.p("Quién puede entrar y qué puede hacer cada persona.", class_name="pd-cab__lugar"),
            ),
            rx.el.div(
                rx.el.span(rx.el.i(), S.resumen, class_name="pd-estado", role="status"),
                rx.cond(
                    S.pendientes > 0,
                    rx.el.button(
                        rx.el.i(), S.pendientes, rx.cond(S.pendientes == 1, " pide ser técnico", " piden ser técnico"),
                        type="button", on_click=S.alternar_solicitudes, aria_pressed=S.solo_solicitudes,
                        title="Ver solo estas solicitudes", class_name="pd-estado warn us-pendientes",
                    ),
                ),
                rx.el.button("+ Nuevo usuario", type="button", on_click=S.alternar_creando, class_name="pill pill--ink"),
                class_name="pd-cab__meta",
            ),
            class_name="pd-cab",
        ),
        rx.el.div(
            rx.cond(S.error != "", rx.el.p(S.error, class_name="cu-err", role="alert")),
            rx.cond(S.aviso != "", rx.el.p(S.aviso, class_name="cu-ok", role="status")),
            class_name="cu-msg",
        ),
        _nuevo(),
        rx.el.section(
            _filtros(),
            rx.cond(
                S.cargando,
                rx.el.p("Cargando usuarios…", class_name="cu-help"),
                rx.cond(
                    S.visibles.length() > 0,
                    rx.el.ul(rx.foreach(S.visibles, _fila), class_name="us-lista"),
                    rx.el.p("Ningún usuario coincide con los filtros.", class_name="cu-help"),
                ),
            ),
            class_name="cu-card",
        ),
        rx.el.section(
            rx.el.h2("Roles de cuenta y roles de finca"),
            rx.el.dl(
                *[rx.fragment(rx.el.dt(r), rx.el.dd(d)) for r, d in AYUDA_ROLES],
                class_name="us-roles",
            ),
            rx.el.p("Lo que cada persona puede hacer en una finca depende de su rol en ella o en su grupo: administrador "
                    "(todo, incluido invitar), técnico (edita el terreno y los umbrales, marca alertas y programa riegos) "
                    "o lector (solo ve). Quien crea una finca es su administrador.", class_name="cu-help"),
            rx.el.p("Toda cuenta nueva empieza con la etiqueta lector. Al cambiar un rol, vale al instante: no hace falta "
                    "que la persona vuelva a entrar.", class_name="cu-help"),
            class_name="cu-card",
        ),
    )


@rx.page(route="/usuarios", title="Usuarios · Demeter", on_load=S.cargar)
def usuarios() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=ruta("/app/parcela.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/cuenta.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/usuarios.css")),
        rx.el.main(
            rx.el.section(rx.el.div(_contenido(), class_name="page__in pd cu"), class_name="page page--top"),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-usuarios datos-reales", scripts=("mascota.js",)),
        activa="/usuarios",
    )
