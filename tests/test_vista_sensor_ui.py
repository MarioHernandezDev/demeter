"""Pruebas de la interfaz de la «vista desde el sensor» de /parcelas (#31): que mapa.jsx, mapa.css y la página
conserven la vista, sus teclas, reducir movimiento y la restauración. Buscan nombres, no estilos.
Los datos de cada sensor están en tests/test_vista_sensor.py."""

import re
from pathlib import Path

from demeter.pages import parcelas as pagina

PARCELAS = Path(__file__).resolve().parent.parent / "assets" / "parcelas"
JSX = (PARCELAS / "mapa.jsx").read_text(encoding="utf-8")
CSS = (PARCELAS / "mapa.css").read_text(encoding="utf-8")


def test_el_mapa_tiene_la_vista_desde_el_sensor():
    for pieza in ("function posicionesSensores", "function crearSensor", "pm-hoja", "pm-miga", "Ver desde dentro",
                  "VISTA_SENSOR_PITCH", "easeTo", "setSky", "setTerrain"):
        assert pieza in JSX, pieza
    # El cromo de React se aparta con WAAPI (animate/cancel), no con clases ni estilos.
    assert ".animate(" in JSX and "anim?.cancel()" in JSX


def test_teclas_y_restauracion_de_las_interacciones():
    for tecla in ("Escape", "ArrowLeft", "ArrowRight"):
        assert tecla in JSX, tecla
    assert re.search(r'window\.addEventListener\("keydown",\s*\w+,\s*true\)', JSX)  # en captura
    for i in ("dragPan", "keyboard", "scrollZoom", "touchZoomRotate"):
        assert f"{i}.disable()" in JSX and f"{i}.isEnabled()" in JSX and f"{i}.enable()" in JSX, i


def test_reducir_movimiento_va_por_quieto():
    assert 'const quieto = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches' in JSX
    assert "quieto() || !dur) { map.jumpTo(cam)" in JSX and "quieto() || giroRaf.current" in JSX


def test_el_css_tiene_la_vista_y_la_apaga_con_reducir_movimiento():
    for clase in (".pm-sen", ".pm-hoja", ".pm-miga", ".pm__cine"):
        assert clase in CSS, clase
    reducido = CSS.rsplit("prefers-reduced-motion: reduce", 1)[1]  # el último bloque es el de la vista
    for clase in (".pm-sen", ".pm-hoja", ".pm-miga", ".pm__cine"):
        assert clase in reducido, f"{clase} fuera de prefers-reduced-motion"


def test_demetreo_no_se_pinta_con_una_finca_elegida():
    html = str(pagina.parcelas())
    i = html.find('className:"parc-demetreo"')
    assert i > 0
    # Justo antes hay `seleccionada !== 0 ? fragmento vacío : …`.
    assert re.search(r"seleccionada\w*\?\.valueOf\?\.\(\) !== 0.*?\?\(jsx\(Fragment,\{\},\)\):", html[max(0, i - 700):i], re.S)
