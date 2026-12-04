"""«Datos de la finca» en el panel (#122): el riel elige solo secciones que existen y el panel lo pinta."""

from types import SimpleNamespace

from demeter.state.datos_finca import SECCIONES, DatosFincaState


def _estado(seccion="riego"):
    return SimpleNamespace(seccion=seccion)


def test_elegir_seccion_solo_acepta_las_del_riel():
    e = _estado()
    DatosFincaState.elegir_seccion.fn(e, "economia")
    assert e.seccion == "economia"
    DatosFincaState.elegir_seccion.fn(e, "insights")  # una que no existe no cambia nada
    assert e.seccion == "economia"


def test_indice_mueve_la_pastilla_a_la_seccion_activa():
    indice = DatosFincaState.computed_vars["indice"].fget
    assert [indice(_estado(s)) for s in SECCIONES] == [0, 1, 2, 3, 4]
    assert indice(_estado("rara")) == 0


def test_el_panel_pinta_el_bloque_bajo_el_gemelo_y_no_enlaza_a_insights():
    from demeter.components.panel_parcela import panel

    html = str(panel())
    assert "tablist" in html and "df__riel" in html and "Descargar lecturas" in html
    assert html.index("cmd cm") < html.index("df__caja")  # el bloque va después del centro de mando
    # y lo de siempre (hoy, sensores, histórico, agua) va dentro del bloque, no suelto debajo
    for clase in ("dt-hoy", "dt-sens", "dt-graf", "dt-agua"):
        assert html.index("df__caja") < html.index(clase), clase
    assert "/insights" not in html
