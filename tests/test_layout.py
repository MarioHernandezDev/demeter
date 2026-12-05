"""Pruebas del layout, el tema y las rutas (C2, issue #29)."""

import pytest
import reflex as rx

from demeter import theme
from demeter.components import prototipo, tema
from demeter.components.layout import SECCIONES, layout
from demeter.state.auth import HOME_AFTER_LOGIN, LOGIN_ROUTE, PUBLIC_ROUTES, destino_panel

PRIVADAS = ["dashboard", "parcelas", "alertas", "ajustes"]
PUBLICAS = ["inicio", "login", "no_encontrada"]


@pytest.fixture(scope="module")
def paginas():
    import demeter.pages as p

    return {n: str(getattr(getattr(p, n), n)()) for n in PRIVADAS + PUBLICAS}


# ---------------------------------------------------------------- tema


def test_cada_color_tiene_su_variable_css():
    css = theme.css_global()
    for nombre, valor in theme.COLORES.items():
        assert f"--dm-{nombre.replace('_', '-')}: {valor};" in css


def test_la_paleta_coincide_con_la_del_prototipo():
    # Las hojas del prototipo y theme.py tienen que decir lo mismo hasta que se unifiquen.
    proto = (prototipo.PLANTILLAS.parent.parent.parent / "assets" / "proto" / "proto.css").read_text()
    app = (prototipo.PLANTILLAS.parent.parent.parent / "assets" / "proto" / "app.css").read_text()
    assert f"--ink: {theme.COLORES['tinta']}" in proto
    for clave, var in (("acento", "--warn"), ("tinta_suave", "--muted"), ("papel", "--paper"), ("sin_senal", "--off")):
        assert f"{var}: {theme.COLORES[clave]}" in app


# ---------------------------------------------------------------- layout


def test_todas_las_paginas_usan_layout(paginas):
    for nombre, html in paginas.items():
        assert "dm-shell" in html, f"{nombre} no usa layout()"


def test_el_chat_de_demetreo_solo_se_monta_en_panel_parcelas_y_alertas():
    for ruta in ("/dashboard", "/parcelas", "/alertas"):
        assert "dm-chatfab" in str(layout(rx.el.p("x"), activa=ruta)), ruta
    for ruta in ("/ajustes", "/cuenta", "/usuarios"):
        assert "dm-chatfab" not in str(layout(rx.el.p("x"), activa=ruta)), ruta
    for barra in ("portada", "acceso"):
        assert "dm-chatfab" not in str(layout(rx.el.p("x"), activa="/dashboard", barra=barra))


def test_las_privadas_tienen_navegacion_y_pestanas(paginas):
    for nombre in PRIVADAS:
        html = paginas[nombre]
        assert "bar__nav" in html and '"tabs"' in html, nombre
        for s in SECCIONES:
            assert s.ruta in html


def test_las_publicas_no_tienen_pestanas(paginas):
    for nombre in PUBLICAS:
        assert '"tabs"' not in paginas[nombre], nombre


def test_la_barra_solo_tiene_iconos_y_el_logo_lleva_a_parcelas():
    """Panel y Parcelas ya no están en la barra (se entra por /parcelas y al panel eligiendo una parcela); Grupos, Alertas y Ajustes son iconos."""
    assert [(s.ruta, s.icono) for s in SECCIONES] == [("/grupos", "users"), ("/alertas", "bell"), ("/ajustes", "settings")]
    html = str(layout(rx.el.p("x"), activa="/alertas"))
    assert 'href:"/dashboard"' not in html and "bar__marca--negro" in html and "bar__marca--blanco" in html


def test_la_seccion_activa_lleva_aria_current():
    html = str(layout(rx.el.p("x"), activa="/alertas"))
    # Dos enlaces activos: el de la barra y el de la pestaña móvil.
    assert html.count('"page"') == 2


def test_todas_las_paginas_tienen_el_boton_de_tema(paginas):
    for nombre, html in paginas.items():
        assert "bar__tema" in html and "data-tema" in html, nombre


def test_el_tema_y_la_carga_van_en_el_head_y_sus_archivos_existen():
    assets = prototipo.PLANTILLAS.parent.parent.parent / "assets"
    cabeza = " ".join(str(c) for c in tema.cabeza())
    for ruta in (tema.HOJA, tema.SCRIPT, "/proto/carga.css", "/proto/carga.js", "/proto/img/carga/aguacate-frente.svg"):
        assert ruta in cabeza
        assert (assets / ruta.lstrip("/")).is_file(), ruta


def test_el_head_envia_el_origen_como_referer_para_los_mosaicos_del_mapa():
    # El nginx del servidor manda Referrer-Policy: same-origin y OpenStreetMap bloquea sin Referer.
    cabeza = " ".join(str(c) for c in tema.cabeza())
    assert "referrer" in cabeza and "strict-origin-when-cross-origin" in cabeza


def test_la_paleta_oscura_cubre_las_variables_del_prototipo():
    css = (prototipo.PLANTILLAS.parent.parent.parent / "assets" / "proto" / "tema.css").read_text()
    oscuro = css[css.index("html.dark {") :]
    for var in ("--ink", "--paper", "--muted", "--warn", "--off", "--dm-tinta", "--dm-papel", "--dm-sin-senal"):
        assert f"{var}:" in oscuro, var


def test_cada_pagina_del_prototipo_tiene_su_plantilla():
    # /parcelas y /dashboard ya no son maqueta: están hechas con componentes Reflex
    # (tests/test_parcelas.py y tests/test_panel_parcela.py), y /ajustes y /alertas también
    # (tests/test_ajustes.py y tests/test_alertas_pagina.py).
    for nombre in ("inicio", "no_encontrada"):
        html = prototipo.plantilla(nombre)
        assert "<main" in html
        # Los enlaces ya apuntan a las rutas de Reflex, no a los .html del prototipo.
        assert ".html" not in html


def test_contenido_con_centro_mete_el_componente_en_el_marcador(monkeypatch):
    monkeypatch.setattr(prototipo, "plantilla", lambda _: '<main id="top"><p>antes</p><!-- @x --><p>despues</p></main>')
    html = str(prototipo.contenido_con_centro("x", "<!-- @x -->", rx.el.span("centro"), ""))
    assert html.index("antes") < html.index("centro") < html.index("despues")
    assert "@x" not in html


def test_contenido_con_centro_avisa_si_falta_el_marcador_o_el_main(monkeypatch):
    monkeypatch.setattr(prototipo, "plantilla", lambda _: '<main id="top"><p>sin marcador</p></main>')
    with pytest.raises(ValueError, match="marcador"):
        prototipo.contenido_con_centro("x", "<!-- @x -->", rx.el.span(), "")
    monkeypatch.setattr(prototipo, "plantilla", lambda _: "<div><!-- @x --></div>")
    with pytest.raises(ValueError, match="main"):
        prototipo.contenido_con_centro("x", "<!-- @x -->", rx.el.span(), "")


def test_la_portada_lleva_la_cabina_3d_y_el_gemelo(paginas):
    from demeter.components.cabina3d import mundos
    from demeter.pages.inicio import MARCADOR_MUNDOS

    assert MARCADOR_MUNDOS in prototipo.plantilla("inicio")
    html = paginas["inicio"]
    assert "Cabina3D" in html and "data-ss-card" in html
    # los scripts van en el on_mount, que no sale en el HTML: se miran en el código de la página
    import inspect

    import demeter.pages.inicio as inicio

    assert '"scroll-split.js"' in inspect.getsource(inicio)
    # la sierra en líneas de la primera visita: el script y sus trazos en la plantilla
    assert '"sierra.js"' in inspect.getsource(inicio) and 'class="sierra"' in prototipo.plantilla("inicio")
    assets = prototipo.PLANTILLAS.parent.parent.parent / "assets"
    ids = [m["id"] for m in mundos()]
    assert ids == ["medir", "avisar", "regar", "gemelo"]
    for m in mundos():
        assert (assets / m["img"].lstrip("/")).is_file(), m["img"]


def test_ningun_script_de_la_portada_tira_de_cdn_para_three():
    proto = prototipo.PLANTILLAS.parent.parent.parent / "assets" / "proto"
    for js in ("scroll-split.js", "intro.js", "twin.js"):
        assert "cdn.jsdelivr.net/npm/three" not in (proto / js).read_text(encoding="utf-8"), js


def test_al_cambiar_de_pagina_se_quita_la_mascota_de_la_anterior():
    js = prototipo._arranque("p-login", False, ())
    assert "footer.mf, .mpeek" in js and ".remove()" in js


# ---------------------------------------------------------------- rutas


def test_la_app_registra_todas_las_rutas():
    import demeter.demeter  # noqa: F401  (importa las páginas igual que «reflex run»)
    from reflex_base.registry import RegistrationContext

    rutas = {kw.get("route") for _, kw in RegistrationContext.ensure_context().decorated_pages}
    assert {"/", "/login", "/dashboard", "/parcelas", "/alertas", "/ajustes", "404"} <= rutas


def test_solo_son_publicas_la_portada_el_login_y_las_pantallas_de_cuenta():
    """Las de cuenta se abren sin sesión: registrarse, recuperar la contraseña y los enlaces de los correos."""
    assert PUBLIC_ROUTES == {"/", LOGIN_ROUTE, "/registro", "/recuperar", "/restablecer", "/verificar",
                             "/confirmar-correo"}


@pytest.mark.parametrize(
    ("con_sesion", "esperado"),
    [(True, HOME_AFTER_LOGIN), (False, f"{LOGIN_ROUTE}?next={HOME_AFTER_LOGIN}")],
)
def test_ver_el_panel_lleva_al_panel_o_al_login(con_sesion, esperado):
    assert destino_panel(con_sesion) == esperado


def test_el_contador_de_alertas_es_una_pastilla_legible():
    """El `[data-unread]` sigue ahí (los scripts del prototipo lo actualizan) y su CSS lo pinta como pastilla de 18 px."""
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "assets" / "proto" / "app.css").read_text(encoding="utf-8")
    bloque = css[css.index(".bar__nav b, .tabs b {"):]
    bloque = bloque[: bloque.index("}")]
    for pieza in ("min-width: 18px", "height: 18px", "padding: 0 6px", "border-radius: 99px", "background: var(--warn)", "Geist Mono", "600 11.5px"):
        assert pieza in bloque
    assert ".bar__nav b:empty, .tabs b:empty { display: none; }" in css  # con 0 no se ve
    assert "data_unread" in (Path(__file__).resolve().parent.parent / "demeter" / "components" / "layout.py").read_text(encoding="utf-8")


def test_la_404_dice_pagina_y_solo_dice_parcela_si_la_direccion_es_de_una_parcela():
    from pathlib import Path

    raiz = Path(__file__).resolve().parent.parent
    html = (raiz / "demeter" / "pages" / "plantillas" / "no_encontrada.html").read_text(encoding="utf-8")
    assert '<h1 class="h" data-404-titulo>Esta página <em>no existe.</em></h1>' in html
    js = (raiz / "assets" / "proto" / "mascota.js").read_text(encoding="utf-8")
    assert "/\\/parcelas\\/.+/" in js and "has(\"parcela\")" in js and "Esta parcela " in js


def test_en_tableta_la_barra_con_sesion_cabe_aunque_salga_usuarios():
    """De 761 a 1000 px la barra aprieta el espaciado y del usuario deja solo la inicial (C6, #34)."""
    from pathlib import Path

    css = (Path(__file__).resolve().parent.parent / "assets" / "proto" / "app.css").read_text(encoding="utf-8")
    bloque = css.split("@media (min-width: 761px) and (max-width: 1000px)", 1)[1].split("\n}\n", 1)[0]
    assert "body.app .bar__user { font-size: 0" in bloque
    assert "body.app .bar__nav a { padding: 0 8px" in bloque


def test_al_cambiar_de_pestana_las_hojas_ya_estan_y_no_sale_la_pantalla_de_carga():
    """Todas las hojas de las pantallas van en el <head> (app.css apagada hasta entrar en la app) y carga.js, al
    navegar, usa la barra fina (dm-navegando) en vez de la pantalla completa del aguacate."""
    from pathlib import Path

    from demeter.components import tema

    cabeza = " ".join(str(c) for c in tema.cabeza())
    for hoja in ("/parcelas/parcelas.css", "/app/cuenta.css", "/login/login.css", "/proto/mascota.css"):
        assert hoja in tema.HOJAS_PANTALLAS and hoja in cabeza
    assert 'media:"not all"' in cabeza and "dm-app-css" in cabeza
    js = (Path(__file__).resolve().parent.parent / "assets" / "proto" / "carga.js").read_text(encoding="utf-8")
    assert "dm-navegando" in js and "dm-entra" in js and "dm-app-css" in js


def test_las_secciones_cambian_con_view_transition_y_la_pastilla_se_desliza():
    """Los enlaces de la barra y de las pestañas cambian de página dentro de una View Transition (React Router) y
    carga.css la coreografía: pastilla activa que viaja, barra quieta y página nueva que entra nítida."""
    from pathlib import Path

    import reflex as rx

    from demeter.components.layout import layout

    html = str(layout(rx.el.p("x"), activa="/parcelas"))
    assert html.count("viewTransition:true") >= 6  # 3 secciones en la barra + 3 en las pestañas
    css = (Path(__file__).resolve().parent.parent / "assets" / "proto" / "carga.css").read_text(encoding="utf-8")
    assert "view-transition-name: dm-activa" in css and "html.dm-vt::view-transition-new(root)" in css
    assert "prefers-reduced-motion" in css


def test_la_barra_de_la_app_lleva_su_estilo_en_el_html_y_se_lee_antes_de_que_arranque_el_script():
    """Las clases del <body> (`app has-tabs`) las pone un script al montarse la página. Hasta entonces, o si el script
    tarda o el servidor no responde, el menú salía en blanco sobre gris claro. La barra lleva ahora `bar--app` en el
    propio HTML y su tinta no depende del <body>."""
    from pathlib import Path

    app = str(layout(barra="app"))
    assert "bar bar--app" in app
    assert "bar--app" not in str(layout(barra="portada")) and "bar--app" not in str(layout(barra="acceso"))

    css = (Path(__file__).resolve().parent.parent / "assets" / "proto" / "tema.css").read_text(encoding="utf-8")
    assert ".bar.bar--app { color: var(--ink); }" in css
    assert ".bar.bar--app .bar__nav a { color: var(--ink);" in css
    assert ".bar.bar--app .bar__cta--ghost { background: transparent; color: var(--ink);" in css  # «Salir»
    # y en oscuro, el enlace de la página actual lleva texto oscuro sobre su fondo claro
    assert 'html.dark .bar.bar--app .bar__nav a[aria-current="page"] { background: var(--ink); color: #12181a;' in css


def test_volver_al_mapa_en_cada_vista_salvo_el_mapa(paginas):
    for nombre in ("alertas", "ajustes"):
        assert "dm-volver" in paginas[nombre], nombre
    assert "cm-volver" in paginas["dashboard"]  # en el panel, botón flotante sobre el gemelo
    assert "dm-volver" not in paginas["parcelas"]
    assert "dm-volver" not in str(layout(rx.el.p("x")))  # la barra no lo lleva


def test_la_barra_de_la_portada_tiene_menu_movil_con_los_mismos_enlaces():
    """En móvil .bar__nav se oculta; el <details> .bar__menu repite los 5 enlaces y el botón dice «Ver el panel»."""
    from demeter.components.layout import ANCLAS_PORTADA

    html = str(layout(barra="portada"))
    assert "bar__menu" in html and "removeAttribute('open')" in html
    for href, _ in ANCLAS_PORTADA:
        assert html.count(href) >= 2  # una en la barra y otra en el menú
    assert "bar__cta-extra" in html
