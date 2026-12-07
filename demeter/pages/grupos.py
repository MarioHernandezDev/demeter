"""``/grupos``: mis grupos y crear uno. Toda la lógica está en ``GruposState``.

Reutiliza las hojas de «Usuarios» (lista y chips) y de «Mi cuenta» (tarjetas, campos y mensajes); ``grupos.css`` solo
añade la cabecera del grupo abierto y la separación en bloques (miembros, añadir finca, invitar).
"""

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout, volver
from demeter.despliegue import ruta
from demeter.state.auth import AuthState
from demeter.state.grupos import GruposState as S


def _fila(g) -> rx.Component:
    abierto = S.grupo_id.to_string() == g["id"]
    return rx.el.li(
        rx.el.div(rx.el.strong(g["nombre"]), class_name="us-nombre"),
        rx.el.span(g["rol"], class_name="us-chip"),
        rx.el.div(
            rx.cond(
                abierto,
                rx.el.span("Abierto", class_name="gr-abierto"),
                rx.el.button("Abrir", type="button", on_click=S.abrir(g["id"]), class_name="pill pill--s"),
            ),
            class_name="us-acc",
        ),
        class_name=rx.cond(abierto, "us-fila gr-fila--abierta", "us-fila"),
    )


def _recibida(i) -> rx.Component:
    return rx.el.li(
        rx.el.div(
            rx.el.strong(i["grupo"]),
            rx.el.span(rx.cond(i["de"] != "", "Te invita " + i["de"] + " · ", ""), "como " + i["rol"] +
                       " · caduca el " + i["caduca"], class_name="us-correo"),
            class_name="us-info",
        ),
        rx.el.div(
            rx.el.button("Aceptar", type="button", on_click=S.aceptar_recibida(i["code"]), disabled=S.ocupado,
                         class_name="pill pill--ink pill--s"),
            rx.el.button("Rechazar", type="button", on_click=S.rechazar_recibida(i["id"]), disabled=S.ocupado,
                         class_name="pill pill--s us-eliminar"),
            class_name="us-acc",
        ),
        class_name="us-fila",
    )


def _bloque(titulo: str, ayuda: str, *hijos, **kw) -> rx.Component:
    """Un apartado del grupo abierto: título, una línea que dice para qué sirve y su contenido."""
    return rx.el.div(
        rx.el.div(rx.el.h3(titulo), rx.el.p(ayuda, class_name="cu-help"), class_name="gr-bloque__cab"),
        *hijos,
        class_name="gr-bloque", **kw,
    )


def _confirmacion(m, texto: str, boton: str) -> rx.Component:
    """«¿Seguro? [Sí, …] [Cancelar]» dentro de la fila (como en «Usuarios»)."""
    return rx.cond(
        S.confirmar == "sacar:" + m["user_id"],
        rx.el.div(
            rx.el.span(texto, class_name="us-conf__t"),
            rx.el.button(boton, type="button", on_click=S.sacar(m["user_id"]), disabled=S.ocupado,
                         class_name="pill pill--s cu-btn--peligro"),
            rx.el.button("Cancelar", type="button", on_click=S.cancelar, class_name="pill pill--s"),
            class_name="us-conf", role="alertdialog",
        ),
    )


def _miembro(m) -> rx.Component:
    es_yo = m["username"] == AuthState.username
    return rx.el.li(
        rx.el.div(
            rx.el.strong(m["username"]),
            rx.cond(m["email"] != "", rx.el.div(rx.el.span(m["email"]), class_name="us-correo")),
            class_name="us-info",
        ),
        rx.cond(
            S.grupo["es_admin"] == "1",
            rx.el.div(
                rx.el.label("Rol de " + m["username"], html_for="mi-" + m["user_id"], class_name="sr-only"),
                rx.el.select(
                    rx.el.option("Admin", value="admin"), rx.el.option("Técnico", value="tecnico"),
                    rx.el.option("Lector", value="lector"),
                    id="mi-" + m["user_id"], value=m["role"], disabled=S.ocupado,
                    on_change=S.cambiar_rol(m["user_id"]), class_name="us-rol",
                ),
                class_name="us-rolbox",
            ),
            rx.el.span(m["rol"], class_name="us-chip"),
        ),
        rx.el.div(
            rx.cond(
                es_yo,
                rx.el.button("Salir del grupo", type="button", on_click=S.pedir("sacar:" + m["user_id"]),
                             disabled=S.ocupado, class_name="pill pill--s us-eliminar"),
                rx.cond(
                    S.grupo["es_admin"] == "1",
                    rx.el.button("Sacar", type="button", on_click=S.pedir("sacar:" + m["user_id"]),
                                 disabled=S.ocupado, class_name="pill pill--s us-eliminar"),
                ),
            ),
            class_name="us-acc",
        ),
        rx.cond(
            es_yo,
            _confirmacion(m, "Dejarás de ver este grupo y sus fincas.", "Sí, salir"),
            _confirmacion(m, "Dejará de ver este grupo y sus fincas.", "Sí, sacar"),
        ),
        class_name="us-fila",
    )


def _finca_del_grupo(f) -> rx.Component:
    return rx.el.li(
        rx.el.div(rx.el.strong(f["nombre"]), class_name="us-nombre"),
        rx.cond(f["cultivo"] != "", rx.el.span(f["cultivo"], class_name="us-chip")),
        rx.el.div(
            rx.el.a("Ver", href="/parcelas/" + f["id"], class_name="pill pill--s"),
            class_name="us-acc",
        ),
        class_name="us-fila",
    )


def _vigente(i) -> rx.Component:
    return rx.el.li(
        rx.el.div(
            rx.el.div(rx.el.span(i["rol"], class_name="us-chip")),
            rx.el.div(
                rx.cond(i["email"] != "", i["email"], "Cualquiera con el enlace"), " · caduca el ", i["caduca"],
                class_name="us-correo",
            ),
            class_name="us-info",
        ),
        rx.el.div(
            rx.el.button("Anular", type="button", on_click=S.anular(i["id"]), disabled=S.ocupado,
                         class_name="pill pill--s us-eliminar"),
            class_name="us-acc",
        ),
        class_name="us-fila",
    )


def _invitar() -> rx.Component:
    """Solo para un admin del grupo: crea un enlace de invitación de un solo uso."""
    return rx.cond(
        S.grupo["es_admin"] == "1",
        _bloque(
            "Invitar a una persona",
            "Escribe el usuario o el correo de alguien que ya tenga cuenta y la invitación le llegará a su pantalla Grupos. "
            "También puedes crear un enlace para repartirlo tú.",
            rx.el.form(
                rx.el.div(
                    rx.el.label("Rol", html_for="gr-rol"),
                    rx.el.select(
                        rx.el.option("Técnico", value="tecnico"), rx.el.option("Lector", value="lector"),
                        rx.el.option("Admin", value="admin"),
                        id="gr-rol", name="role", default_value="tecnico", class_name="us-rol",
                    ),
                    class_name="cu-field",
                ),
                rx.el.div(
                    rx.el.label("Usuario o correo (opcional)", html_for="gr-email"),
                    rx.el.input(id="gr-email", name="email", type="text", auto_complete="off"),
                    class_name="cu-field",
                ),
                rx.el.p("Con usuario o correo, la invitación llega a esa cuenta y solo ella puede aceptarla; sin él, "
                        "es un enlace que sirve una sola vez. Caduca a los 7 días. Admin: gestiona el grupo; Técnico: edita fincas; Lector: solo ve.", class_name="cu-help"),
                rx.el.button(rx.cond(S.ocupado, "Creando…", "Crear invitación"), type="submit", disabled=S.ocupado,
                             class_name="pill pill--ink cu-btn"),
                on_submit=S.invitar, class_name="cu-form", no_validate=True,
            ),
            rx.cond(S.error_invitacion != "", rx.el.p(S.error_invitacion, class_name="cu-err", role="alert")),
            rx.cond(
                S.invitacion.length() > 0,
                rx.el.div(
                    rx.cond(S.invitacion["para"] != "",
                            rx.el.p("Invitación enviada a ", rx.el.strong(S.invitacion["para"]),
                                    ": la verá en su pantalla Grupos.", class_name="us-correo")),
                    rx.el.p("Enlace: ", rx.el.code(S.invitacion["url"]), class_name="us-correo"),
                    rx.el.p("Código: ", rx.el.code(S.invitacion["code"]), class_name="us-correo"),
                    rx.el.button(
                        rx.cond(S.copiado, "Copiado", "Copiar enlace"), type="button", class_name="pill pill--s",
                        on_click=[rx.set_clipboard(S.invitacion["url"]), S.marcar_copiado],
                    ),
                    rx.el.span(rx.cond(S.copiado, "Enlace copiado", ""), class_name="sr-only", role="status",
                               aria_live="polite"),
                    class_name="us-conf",
                ),
            ),
            rx.cond(
                S.invitaciones.length() > 0,
                rx.fragment(
                    rx.el.p("Invitaciones vigentes", class_name="cu-help"),
                    rx.el.ul(rx.foreach(S.invitaciones, _vigente), class_name="us-lista"),
                ),
            ),
        ),
    )


def _anadir_finca() -> rx.Component:
    """Solo para admin y técnico del grupo: pasarle una de mis fincas personales (sin vuelta atrás)."""
    return rx.cond(
        S.grupo["puede_fincas"] == "1",
        _bloque(
            "Añadir una finca al grupo",
            "Pasa una de tus fincas personales al grupo para que la vean sus miembros.",
            rx.cond(
                S.candidatas.length() > 0,
                rx.el.div(
                    rx.el.div(
                        rx.el.label("Finca", html_for="gr-finca"),
                        rx.el.select(
                            rx.foreach(S.candidatas, lambda c: rx.el.option(c["nombre"], value=c["id"])),
                            id="gr-finca", value=S.finca_elegida, disabled=S.ocupado, on_change=S.elegir_finca,
                            class_name="us-rol",
                        ),
                        class_name="cu-field",
                    ),
                    rx.el.p("Cada miembro la verá con su rol del grupo. No se puede deshacer.", class_name="cu-help"),
                    rx.el.button("Añadir al grupo", type="button", on_click=S.pedir("pasar"), disabled=S.ocupado,
                                 class_name="pill pill--ink cu-btn"),
                    rx.cond(
                        S.confirmar == "pasar",
                        rx.el.div(
                            rx.el.span("¿Seguro? La finca pasará al grupo y no se puede deshacer.", class_name="us-conf__t"),
                            rx.el.button("Sí, añadir", type="button", on_click=S.pasar_finca, disabled=S.ocupado,
                                         class_name="pill pill--s cu-btn--peligro"),
                            rx.el.button("Cancelar", type="button", on_click=S.cancelar, class_name="pill pill--s"),
                            class_name="us-conf", role="alertdialog",
                        ),
                    ),
                    class_name="cu-form",
                ),
                rx.el.p("No tienes fincas personales que añadir: las que ya son de un grupo no se pueden mover.", class_name="cu-help"),
            ),
            rx.cond(S.error_finca != "", rx.el.p(S.error_finca, class_name="cu-err", role="alert")),
            rx.el.p(S.aviso_finca, class_name="cu-help", role="status", aria_live="polite"),
        ),
    )


def _detalle() -> rx.Component:
    return rx.cond(
        S.grupo_id > 0,
        rx.el.section(
            rx.cond(
                S.error_grupo != "",
                rx.el.p(S.error_grupo, class_name="cu-err", role="alert"),
                rx.fragment(
                    rx.el.div(
                        rx.el.div(
                            rx.el.h2("Grupo"),
                            rx.el.div(rx.el.strong(S.grupo["nombre"]), rx.el.span(S.grupo["rol"], class_name="us-chip"),
                                      class_name="gr-titulo"),
                            class_name="gr-cab__t",
                        ),
                        rx.el.button("Cerrar", type="button", on_click=S.cerrar, class_name="pill pill--s"),
                        class_name="gr-cab",
                    ),
                    _bloque(
                        "Miembros",
                        "Quién está en el grupo y qué puede hacer.",
                        rx.el.ul(rx.foreach(S.miembros, _miembro), class_name="us-lista"),
                        rx.cond(S.error_miembros != "", rx.el.p(S.error_miembros, class_name="cu-err", role="alert")),
                    ),
                    _bloque(
                        "Fincas del grupo",
                        "Las fincas que ya son del grupo y que ven todos sus miembros.",
                        rx.cond(
                            S.fincas_grupo.length() > 0,
                            rx.el.ul(rx.foreach(S.fincas_grupo, _finca_del_grupo), class_name="us-lista"),
                            rx.el.p("Este grupo aún no tiene fincas.", class_name="cu-help"),
                        ),
                    ),
                    _anadir_finca(),
                    _invitar(),
                ),
            ),
            rx.cond(S.error_grupo != "", rx.el.button("Cerrar", type="button", on_click=S.cerrar, class_name="pill pill--s")),
            class_name="cu-card gr-detalle",
        ),
    )


def _crear() -> rx.Component:
    return rx.el.div(
        rx.el.h3("Crear un grupo nuevo"),
        rx.el.form(
            rx.el.div(
                rx.el.label("Nombre del grupo", html_for="gr-nombre"),
                rx.el.input(id="gr-nombre", name="nombre", type="text", max_length=100, auto_complete="off"),
                class_name="cu-field",
            ),
            rx.el.button(rx.cond(S.ocupado, "Creando…", "Crear grupo"), type="submit", disabled=S.ocupado,
                         class_name="pill pill--ink cu-btn"),
            on_submit=S.crear, reset_on_submit=True, class_name="cu-form gr-crear", no_validate=True,
        ),
        class_name="gr-bloque",
    )


def _contenido() -> rx.Component:
    return rx.fragment(
        volver(),
        rx.el.header(
            rx.el.div(
                rx.el.h1("Grupos"),
                rx.el.p("Con quién compartes fincas y qué puedes hacer en cada grupo.", class_name="pd-cab__lugar"),
            ),
            class_name="pd-cab",
        ),
        rx.cond(S.error != "", rx.el.div(rx.el.p(S.error, class_name="cu-err", role="alert"), class_name="cu-msg")),
        rx.cond(
            S.recibidas.length() > 0,
            rx.el.section(
                rx.el.h2("Invitaciones recibidas"),
                rx.el.p("Te han invitado a estos grupos. Demeter no envía correos: las invitaciones llegan aquí.",
                        class_name="cu-help"),
                rx.el.ul(rx.foreach(S.recibidas, _recibida), class_name="us-lista", role="status"),
                class_name="cu-card",
            ),
        ),
        rx.el.section(
            rx.el.h2("Mis grupos"),
            rx.cond(
                S.cargando,
                rx.el.p("Cargando grupos…", class_name="cu-help"),
                rx.cond(
                    S.grupos.length() > 0,
                    rx.el.ul(rx.foreach(S.grupos, _fila), class_name="us-lista"),
                    rx.el.p("Aún no estás en ningún grupo. Crea uno o pide a alguien que te invite.", class_name="cu-help"),
                ),
            ),
            _crear(),
            class_name="cu-card",
        ),
        _detalle(),
    )


@rx.page(route="/grupos", title="Grupos · Demeter", on_load=[AuthState.require_login, S.cargar])
def grupos() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=ruta("/app/parcela.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/cuenta.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/usuarios.css")),
        rx.el.link(rel="stylesheet", href=ruta("/app/grupos.css")),
        rx.el.main(
            rx.el.section(rx.el.div(_contenido(), class_name="page__in pd cu"), class_name="page page--top"),
            id="top",
        ),
        prototipo.preparar("app has-tabs p-grupos datos-reales", scripts=("mascota.js",)),
        activa="/grupos",
    )
