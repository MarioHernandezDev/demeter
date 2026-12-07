"""La portada lleva escrita la Parcela por defecto para dibujar el hero (sin pedirla a la API)."""

import json

from demeter.components.prototipo import finca_portada, plantilla


def test_finca_portada_es_json_con_lo_que_dibuja_el_hero():
    texto = finca_portada()
    assert "</" not in texto  # no puede cerrar el <script> donde va
    d = json.loads(texto)
    assert len(d["arboles"]["puntos"]) == 222
    assert len(d["sensores"]) == 5
    assert d["deposito"]["litros"] == 40000


def test_plantilla_de_inicio_tiene_el_hueco_de_la_finca():
    assert '<script type="application/json" id="finca-demo">@FINCA@</script>' in plantilla("inicio")
