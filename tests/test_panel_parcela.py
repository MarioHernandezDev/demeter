"""El panel de una parcela vive en /dashboard?parcela=ID y /parcelas/[id] solo redirige."""

from pathlib import Path

import reflex as rx

from demeter.pages.dashboard import dashboard
from demeter.pages.parcela import parcela
from demeter.state.parcela import ParcelaState

RAIZ = Path(__file__).resolve().parent.parent


def test_el_panel_ya_no_es_la_maqueta():
    assert not (RAIZ / "demeter" / "pages" / "plantillas" / "panel.html").exists()
    html = str(dashboard())
    assert "app.js" not in html and "twin.js" not in html
    assert "/app/parcela.css" in html


def test_el_enlace_antiguo_redirige_al_panel():
    assert "Abriendo el panel" in str(parcela())
    assert isinstance(ParcelaState.ir_al_panel, rx.event.EventHandler)
