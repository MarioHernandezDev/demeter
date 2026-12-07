"""Pruebas de la pantalla de login con Demetreo (C3, issue #30).

Comprueban lo que no se puede romper al retocar el diseño: los campos que lee
``AuthState.login``, el aviso de error accesible y que existen los archivos que carga.
"""

from pathlib import Path

import pytest

from demeter.pages import login as pagina

ASSETS = Path(__file__).resolve().parent.parent / "assets"


@pytest.fixture(scope="module")
def html() -> str:
    return str(pagina.login())


def test_los_campos_son_los_que_lee_auth_state(html):
    # AuthState.login lee form_data["username"] y form_data["password"].
    assert 'name:"username"' in html
    assert 'name:"password"' in html
    assert "current-password" in html


def test_el_error_se_anuncia_a_los_lectores_de_pantalla(html):
    assert "pl4-err" in html
    assert "alert" in html


def test_demetreo_y_el_fondo_son_decorativos(html):
    # El SVG, el bocadillo y el lienzo del fondo no deben leerse en voz alta.
    assert html.count("aria-hidden") >= 3


def test_existen_los_archivos_que_carga_la_pagina():
    for ruta in ("login/login.css", "login/fondo.js", "login/demetreo.js", "proto/proto.css"):
        assert (ASSETS / ruta).is_file(), ruta
    for n in range(1, pagina.FOTOGRAMAS + 1):
        assert (ASSETS / "login" / "img" / f"demetreo-{n}.webp").is_file()


def test_el_svg_tiene_las_piezas_que_mueve_el_script():
    svg = pagina.SVG_DEMETREO.read_text(encoding="utf-8")
    js = (ASSETS / "login" / "demetreo.js").read_text(encoding="utf-8")
    for pieza in ("av-svg", "av-bounce", "av-mouth", "pupil", "eyebrow-left", "eyebrow-right"):
        assert pieza in svg, pieza
        assert pieza in js, pieza
    # Las manos las mueve el CSS con las clases que pone el script.
    css = (ASSETS / "login" / "login.css").read_text(encoding="utf-8")
    assert "avocado-arm-left" in svg and "avocado-state-cover" in css and "avocado-state-cover" in js


def test_volver_del_login_conserva_la_consulta_de_la_pagina_pedida():
    from demeter.state.auth import ir_al_login

    assert ir_al_login("/unirse", {"codigo": "AB 1"}) == "/login?next=/unirse%3Fcodigo%3DAB%2B1"
    assert ir_al_login("/ajustes", {}) == "/login?next=/ajustes"


def test_hay_una_ruta_para_cerrar_sesion_desde_las_plantillas():
    import demeter.demeter  # noqa: F401  (registra las páginas igual que «reflex run»)
    from reflex_base.registry import RegistrationContext

    paginas = {kw.get("route"): kw for _, kw in RegistrationContext.ensure_context().decorated_pages}
    assert "/salir" in paginas
    # «Mi cuenta» enlaza a /salir (la maqueta de Ajustes que lo hacía ya no existe).
    cuenta = (pagina.SVG_DEMETREO.parent.parent / "pages" / "cuenta.py").read_text(encoding="utf-8")
    assert 'href="/salir"' in cuenta


def test_la_barra_de_la_portada_no_tiene_anclas_rotas():
    from demeter.components.layout import ANCLAS_PORTADA

    portada = (pagina.SVG_DEMETREO.parent.parent / "pages" / "plantillas" / "inicio.html").read_text(encoding="utf-8")
    for href, _ in ANCLAS_PORTADA:
        if href.startswith("#"):
            assert f'id="{href[1:]}"' in portada, href


def test_la_portada_tiene_las_secciones_finales_y_la_barra_no_apunta_a_localhost():
    from demeter.components.layout import ANCLAS_PORTADA

    portada = (pagina.SVG_DEMETREO.parent.parent / "pages" / "plantillas" / "inicio.html").read_text(encoding="utf-8")
    assert "Aquí sigue la landing" not in portada
    assert 'id="api"' in portada and 'id="preguntas"' in portada
    assert not any("localhost:8000" in href for href, _ in ANCLAS_PORTADA)


def test_el_aguacate_y_su_carrera_escalan_con_la_altura_de_la_ventana():
    """La carrera del aguacate salta por encima de su sitio: si la caja crece (botones nuevos) o la ventana es baja,
    subía por detrás de la barra fija y salía cortada. Todo sale de --av y deja hueco arriba para la barra."""
    css = (ASSETS / "login" / "login.css").read_text(encoding="utf-8")
    # el aguacate sale de la altura de la ventana y del alto de la caja: grande donde cabe (hasta 225 px) y más pequeño
    # donde no (mínimo 110 px)
    assert "--av: clamp(110px, calc((100svh - 136px - var(--caja, 460px)) / 1.3), 225px);" in css
    assert "--sube: clamp(0px, calc(var(--holgura) * .6), 42px);" in css  # el panel sube solo si sobra altura
    assert ".pl-login .pl4__runway { width: calc(var(--av) * 1.232); height: calc(var(--av) * 1.452);" in css
    assert "padding-top: calc(var(--barra) + 40px - var(--sube) + var(--av) * .68);" in css  # hueco: barra + salto


def test_las_salidas_del_login_van_en_una_fila():
    """«Crear cuenta» y «¿Has olvidado tu contraseña?» comparten fila para no alargar la caja (y dejar el aguacate grande)."""
    html = str(pagina.login())
    assert "pl4__alt" in html and 'to:"/registro"' in html and 'to:"/recuperar"' in html


def test_cada_pantalla_de_acceso_declara_el_alto_de_su_caja_y_el_css_lo_conoce():
    """El aguacate y la subida del panel se calculan con el alto de la caja de cada pantalla (clase pl-caja-N)."""
    import re

    from demeter.pages import cuenta as paginas

    css = (ASSETS / "login" / "login.css").read_text(encoding="utf-8")
    conocidas = set(re.findall(r"\.pl-caja-(\d+) \{ --caja: \1px; \}", css))
    pantallas = [pagina.login, paginas.registro, paginas.recuperar, paginas.restablecer, paginas.verificar,
                 paginas.confirmar_correo]
    for pantalla in pantallas:
        usadas = set(re.findall(r"pl-caja-(\d+)", str(pantalla())))
        assert usadas and usadas <= conocidas, f"{pantalla.__name__}: {usadas} no está en login.css ({conocidas})"


def test_la_cuenta_de_demo_solo_sale_con_demeter_demo(monkeypatch):
    """«Demo: tecnico / demo1234» y su franja (pl4__dash) solo existen con DEMETER_DEMO=1; apagado no queda ni el contenedor."""
    monkeypatch.delenv("DEMETER_DEMO", raising=False)
    assert pagina.modo_demo() is False
    apagado = str(pagina.login())
    assert "demo1234" not in apagado and "pl4__dash" not in apagado and "pl4__demo" not in apagado
    for valor in ("0", "", "no", "false"):
        monkeypatch.setenv("DEMETER_DEMO", valor)
        assert pagina.modo_demo() is False and "demo1234" not in str(pagina.login())
    for valor in ("1", "true", "SI", " on "):
        monkeypatch.setenv("DEMETER_DEMO", valor)
        encendido = str(pagina.login())
        assert pagina.modo_demo() is True and "Demo: tecnico / demo1234" in encendido and "pl4__dash" in encendido


def test_el_modo_demo_esta_documentado_en_env_example():
    ejemplo = (Path(__file__).resolve().parent.parent / ".env.example").read_text(encoding="utf-8")
    assert "DEMETER_DEMO=1" in ejemplo and "modo demo" in ejemplo.lower()


def test_el_usuario_de_prueba_solo_viene_escrito_en_modo_demo(monkeypatch):
    """Fuera del modo demo el campo Usuario sale vacío; con DEMETER_DEMO=1 trae «tecnico» para ir rápido en la demo."""
    monkeypatch.delenv("DEMETER_DEMO", raising=False)
    assert 'defaultValue:"tecnico"' not in str(pagina.login())
    monkeypatch.setenv("DEMETER_DEMO", "1")
    assert 'defaultValue:"tecnico"' in str(pagina.login())


def test_la_seccion_api_de_la_portada_tiene_pestanas_y_sustituye_la_base():
    from demeter.components import prototipo

    portada = prototipo.plantilla("inicio")
    assert portada.count('role="tab"') == 3 and 'role="tabpanel"' in portada
    html = str(prototipo.contenido_con_centro("inicio", "<!-- @mundos: aquí va el componente Cabina3D (demeter/components/cabina3d.py) -->", pagina.rx.fragment(), ""))
    assert "@API@" not in html and "/api/health" in html
    assert (ASSETS / "proto" / "fin.js").is_file()
    inicio = (pagina.SVG_DEMETREO.parent.parent / "pages" / "inicio.py").read_text(encoding="utf-8")
    assert '"fin.js"' in inicio


def test_las_preguntas_de_la_portada_se_abren_de_una_en_una():
    from demeter.components import prototipo

    portada = prototipo.plantilla("inicio")
    assert portada.count('<details name="faq">') == 6 and "<details>" not in portada
