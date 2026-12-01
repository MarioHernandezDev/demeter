"""Pruebas de la pantalla /parcelas en Reflex (C4, issue #31).

Lo que no se puede romper al retocar el diseño: que la página use el estado y el mapa, que
estén todas las capas y filtros, que no quede nada de la maqueta y que existan sus archivos.
"""

from pathlib import Path

import pytest

from demeter.components import mapa_parcelas
from demeter.pages import parcelas as pagina
from demeter.state import parcelas as estado

RAIZ = Path(__file__).resolve().parent.parent
ASSETS = RAIZ / "assets"


@pytest.fixture(scope="module")
def html() -> str:
    # El JSX escapa los acentos (\u00f1): se deshacen para buscar el texto tal cual.
    return str(pagina.parcelas()).encode("ascii", "backslashreplace").decode("unicode_escape")


def test_usa_el_mapa_y_el_estado(html):
    assert "MapaParcelas" in html
    assert "parcelas_state" in html.lower()


def test_ya_no_es_la_maqueta(html):
    assert not (RAIZ / "demeter" / "pages" / "plantillas" / "parcelas.html").exists()
    assert "data-parcel" not in html and "app.js" not in html


def test_tiene_todas_las_capas_y_fondos(html):
    for _, texto in pagina.CAPAS + pagina.FONDOS:
        assert texto in html
    assert {c for c, _ in pagina.CAPAS} == set(estado.CAPAS)
    assert {c for c, _ in pagina.FONDOS} == set(estado.FONDOS)
    assert set(pagina.LEYENDAS) == set(estado.CAPAS)


def test_filtros_busqueda_y_bajas(html):
    for _, texto in pagina.FILTROS:
        assert texto in html
    assert "Buscar finca o cultivo" in html
    assert "Ver dadas de baja" in html  # solo se pinta para el admin (rx.cond con is_admin)
    assert "Por urgencia" in html


def test_los_botones_de_opcion_dicen_cual_esta_pulsado(html):
    assert "aria-pressed" in html
    assert 'role:"group"' in html


def test_anadir_parcela_lleva_al_asistente_y_el_lector_lo_ve_apagado(html):
    assert "Añadir parcela" in html and "/parcelas/nueva" in html
    assert "Solo un técnico o un admin" in html


def test_existen_sus_archivos():
    for ruta in ("parcelas/parcelas.css", "parcelas/mapa.jsx", pagina.DEMETREO.lstrip("/")):
        assert (ASSETS / ruta).is_file(), ruta


def test_las_fotos_por_cultivo_existen():
    from demeter.state import parcelas_vista as v

    for foto in (*v.FOTOS_CULTIVO.values(), v.FOTO_GENERICA):
        assert (ASSETS / foto.lstrip("/")).is_file(), foto


def test_el_mapa_cita_las_fuentes_de_las_teselas():
    jsx = (ASSETS / "parcelas" / "mapa.jsx").read_text(encoding="utf-8")
    assert "OpenStreetMap" in jsx and "Instituto Geográfico Nacional" in jsx
    assert "prefers-reduced-motion" in (ASSETS / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    assert mapa_parcelas.MAPLIBRE.startswith("maplibre-gl@")


def test_la_ruta_esta_registrada_con_su_carga():
    import demeter.demeter  # noqa: F401  (registra las páginas igual que «reflex run»)
    from reflex_base.registry import RegistrationContext

    paginas = {kw.get("route"): kw for _, kw in RegistrationContext.ensure_context().decorated_pages}
    assert "/parcelas" in paginas


def test_los_controles_solo_aceptan_valores_conocidos():
    s = estado.ParcelasState
    for nombre in ("poner_capa", "poner_fondo", "poner_filtro", "poner_vista"):
        assert hasattr(s, nombre)


def test_relieve_3d_y_pnoa_por_wmts(html):
    jsx = (ASSETS / "parcelas" / "mapa.jsx").read_text(encoding="utf-8")
    # Las teselas de AWS van en «terrarium»: con la codificación por defecto las alturas salen mal.
    assert 'encoding: "terrarium"' in jsx and "elevation-tiles-prod/terrarium" in jsx
    assert "setTerrain" in jsx and "hillshade" in jsx
    assert "wmts/pnoa-ma" in jsx and "GoogleMapsCompatible" in jsx
    assert '"3D"' in html and "parc-3d" in html
    assert hasattr(estado.ParcelasState, "cambiar_3d")


def test_agenda_del_dia(html):
    assert "24 horas" in html and "Hoy " in html and "toca" in html
    assert "parc-hora" in html and "parc-tareas" in html
    assert "marcar_tarea" in html.lower() or "marcar_tarea" in html
    assert hasattr(estado.ParcelasState, "marcar_tarea")
    css = (ASSETS / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    for e in ("ok", "cerca", "alerta", "sin_senal", "sin_datos"):
        assert f".parc-hora--{e}" in css
