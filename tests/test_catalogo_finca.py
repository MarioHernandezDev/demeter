"""Catálogo de la finca (editor de fincas, fase 4): un solo fichero de datos."""
import re
import xml.etree.ElementTree as ET

from demeter.api import schemas as s
from demeter.services import catalogo_finca as cf
from demeter.services import sensores_catalogo
from demeter.state.parcela_nueva import CULTIVOS_ZONA, TIPOS_ELEMENTOS, TIPOS_ZONA


def test_estan_todos_los_elementos_de_la_issue():
    claves = set(cf.POR_CLAVE)
    assert {f"tree:{c}" for c in CULTIVOS_ZONA["arboles"]} <= claves
    assert {f"zone:{t}" for t in TIPOS_ZONA} <= claves
    assert {"pipe:principal", "pipe:lateral", "tank", "wall", "path"} <= claves
    assert {f"sensor:{t}" for t in sensores_catalogo.CATALOGO} <= claves
    assert {f"greenhouse:{t}" for t in cf.INVERNADEROS} <= claves
    assert len(claves) == len(cf.ELEMENTOS)  # sin claves repetidas


def test_cada_elemento_tiene_sus_datos_y_un_svg_valido():
    for e in cf.ELEMENTOS:
        assert e["categoria"] in cf.CATEGORIAS and e["nombre"] and e["descripcion"] and e["tipo_api"]
        assert e["activo"] or e["fase"], e["clave"]  # lo que aún no se coloca dice cuándo llega
        ET.fromstring(e["icono"])  # el dibujito es SVG bien formado
        assert not re.search(r"<script|on\w+=", e["icono"])  # va con rx.html: solo dibujo


def test_los_tipos_de_api_existen():
    tipos_elemento = set(s.TerrainElement.model_fields["type"].annotation.__args__)
    for e in cf.ELEMENTOS:
        if e["tipo_api"] not in ("zone", "tank", "sensor"):  # esos van por /zonas, /water y /sensors
            assert e["tipo_api"] in tipos_elemento, e["clave"]
    assert {"tree", "greenhouse", "pipe"} == set(TIPOS_ELEMENTOS)


def test_solo_se_activa_lo_que_ya_sabe_colocar_editar_finca():
    activos = {e["clave"] for e in cf.ELEMENTOS if e["activo"]}
    assert activos == ({f"tree:{c}" for c in CULTIVOS_ZONA["arboles"]} | {f"zone:{t}" for t in TIPOS_ZONA}
                       | {"pipe:principal", "pipe:lateral", "tank"} | {f"sensor:{t}" for t in sensores_catalogo.CATALOGO})
