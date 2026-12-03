"""La página de Alertas (``/alertas``, issue #172): datos reales, accesible y con el diseño de Ajustes."""

from pathlib import Path

import pytest

from demeter.pages import alertas as pagina

RAIZ = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def html():
    return str(pagina.alertas()).encode("ascii", "backslashreplace").decode("unicode_escape")


def test_ya_no_es_la_maqueta_y_usa_el_estado(html):
    assert not (RAIZ / "demeter" / "pages" / "plantillas" / "alertas.html").exists()
    assert "data-alerts" not in html and "app.js" not in html
    assert "alertas_state" in html.lower()


def test_tiene_todo_lo_que_se_explica(html):
    for texto in ("Avisos de", "Cambiar márgenes", "sin ver", "activas ahora", "Sin ver", "Activas", "Resueltas",
                  "Todas", "Finca", "Tipo", "Marcar todas como vistas", "Marcar como vista", "¿Qué hago?",
                  "Ver en el panel", "Reintentar", "se resuelve sola"):
        assert texto in html, texto


def test_es_accesible(html):
    assert 'aria-live' in html or "polite" in html  # anuncios tras marcar
    assert "aria-pressed" in html.replace("_", "-") or "aria_pressed" in html  # filtros que dicen cuál está puesto
    assert "aria-expanded" in html.replace("_", "-") or "aria_expanded" in html  # «¿Qué hago?» abre y cierra
    for ident in ("avs-finca", "avs-tipo"):  # cada desplegable con su <label for=…>
        assert html.count(ident) >= 2, ident


def test_el_css_sigue_el_tema_y_no_choca_con_el_prototipo():
    css = (RAIZ / "assets" / "alertas" / "alertas.css").read_text(encoding="utf-8")
    assert "html.dark .avs" in css and "prefers-reduced-motion" in css and "transition: all" not in css
    assert "min-height: 44px" in css  # objetivos táctiles
    assert ".al {" not in css and ".al-" not in css  # .al es del CSS del prototipo
