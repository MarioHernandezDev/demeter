"""«Editar finca» (editor de fincas, fase 3): reglas que no necesitan servidor."""
import pytest

from demeter.api import schemas as s
from demeter.api.geo import offset, polygon_area_m2
from demeter.state.editar_finca import (
    CATALOGO, EditarFincaState, elemento_en, movido, nuevo, posicion, texto_fallo,
)

LAT, LON = 36.74, -3.59


def _arbol(dx=0.0, dy=0.0, cultivo="mango"):
    return {"type": "tree", "subtype": cultivo, "height_m": None,
            "geometry": {"type": "Point", "coordinates": offset(LAT, LON, dx, dy)}}


def test_el_catalogo_tiene_los_arboles_y_las_zonas():
    assert {"tree:aguacate", "tree:mango", "tree:cítricos", "zone:arboles", "zone:invernadero"} <= set(CATALOGO)


def test_una_zona_nueva_es_un_cuadrado_de_20_m_valido_para_la_api():
    z = nuevo("zone:invernadero", LON, LAT, "aguacate")
    assert z["type"] == "zone" and z["crop"] == "tomate"  # el aguacate no encaja en invernadero
    assert polygon_area_m2(s.Polygon(**z["geometry"])) == pytest.approx(400, rel=1e-3)
    assert nuevo("tree:aguacate", LON, LAT, "")["geometry"]["coordinates"] == [LON, LAT]
    assert nuevo("cohete:x", LON, LAT, "") is None


def test_tocar_elige_el_arbol_cercano_y_si_no_la_zona():
    zona = nuevo("zone:arboles", LON, LAT, "mango")
    els = [zona, _arbol(5, 0), _arbol(1, 0)]
    assert elemento_en(els, *offset(LAT, LON, 1.5, 0)) == 2  # el más cercano de los dos
    assert elemento_en(els, *offset(LAT, LON, -5, 5)) == 0  # dentro de la zona, lejos de los árboles
    assert elemento_en(els, *offset(LAT, LON, 50, 50)) == -1


def test_mover_lleva_el_punto_y_traslada_la_zona_entera():
    assert movido(_arbol(), 1.0, 2.0)["geometry"]["coordinates"] == [1.0, 2.0]
    zona = nuevo("zone:cultivo", LON, LAT, "")
    destino = offset(LAT, LON, 30, 0)
    m = movido(zona, *destino)
    assert posicion(m) == pytest.approx(destino, abs=1e-6)
    assert polygon_area_m2(s.Polygon(**m["geometry"])) == pytest.approx(400, rel=1e-2)


def test_el_fallo_dice_que_paso_fallo_y_que_quedo_guardado():
    t = texto_fallo("las zonas", "500", ["los árboles"])
    assert "las zonas" in t and "Ya quedó guardado: los árboles" in t
    assert "No se ha guardado nada" in texto_fallo("los árboles", "sin conexión", [])


@pytest.fixture
def ed():
    st = EditarFincaState(_reflex_internal_init=True)
    st.cultivo = "mango"
    return st


def test_poner_elegir_mover_y_borrar(ed):
    E = EditarFincaState
    E.elegir_tarjeta.fn(ed, "tree:olivo")
    E.suelo.fn(ed, {"lon": LON, "lat": LAT})
    assert ed.n_arboles == 1 and ed.elementos[0]["subtype"] == "olivo" and ed.cambios
    E.suelo.fn(ed, {"lon": LON, "lat": LAT})  # encima del mismo: no se duplica
    assert ed.n_arboles == 1
    E.elegir_tarjeta.fn(ed, "tree:olivo")  # otra vez la misma tarjeta: se suelta
    assert ed.tarjeta == ""
    E.suelo.fn(ed, {"lon": LON, "lat": LAT})
    assert ed.elegido == 0 and ed.marca == [LON, LAT] and "olivo" in ed.elegido_txt
    E.mover.fn(ed)
    destino = offset(LAT, LON, 10, 0)
    E.suelo.fn(ed, {"lon": destino[0], "lat": destino[1]})
    assert ed.elementos[0]["geometry"]["coordinates"] == destino and not ed.moviendo
    E.borrar.fn(ed)
    assert ed.elementos == [] and ed.elegido == -1


def test_pasar_todos_los_arboles_al_cultivo_de_la_tarjeta(ed):
    E = EditarFincaState
    ed.elementos = [_arbol(0, 0, "mango"), _arbol(5, 0, "olivo"), nuevo("zone:cultivo", LON, LAT, "")]
    E.elegir_tarjeta.fn(ed, "tree:aguacate")
    assert ed.cultivo_tarjeta == "aguacate"
    E.cultivo_a_todos.fn(ed)
    assert [e["subtype"] for e in ed.elementos if e["type"] == "tree"] == ["aguacate", "aguacate"]
    assert ed.elementos[2]["subtype"] == "cultivo" and ed.cambios  # la zona no cambia
    E.elegir_tarjeta.fn(ed, "zone:cultivo")
    assert ed.cultivo_tarjeta == ""


# ---------------------------------------------------------------- riego y depósitos (fase 5)
from demeter.state.editar_finca import conexion, plan_depositos  # noqa: E402


def _tocar(st, dx, dy):
    lon, lat = offset(LAT, LON, dx, dy)
    EditarFincaState.suelo.fn(st, {"lon": lon, "lat": lat})


def test_trazar_una_tuberia_que_se_engancha_al_deposito_y_deshacer(ed):
    E = EditarFincaState
    E.elegir_tarjeta.fn(ed, "tank")
    _tocar(ed, 0, 0)
    assert ed.elementos[0]["type"] == "tank" and ed.elementos[0]["name"] == "Depósito 1"
    E.elegir_tarjeta.fn(ed, "pipe:principal")
    _tocar(ed, 5, 0)  # a 5 m del depósito: se engancha a él
    assert ed.n_tuberias == 0 and ed.marca == [LON, LAT]  # un solo punto aún no es una línea
    _tocar(ed, 30, 0)
    _tocar(ed, 30, 20)
    pipe = ed.elementos[1]
    assert pipe["geometry"]["coordinates"][0] == [LON, LAT] and len(pipe["geometry"]["coordinates"]) == 3
    assert conexion(pipe, ed.elementos) == "Depósito 1"
    E.terminar_linea.fn(ed)
    _tocar(ed, 60, 0)  # tras terminar, el siguiente toque empieza otra línea
    assert ed.n_tuberias == 1 and ed.primer_punto
    E.deshacer.fn(ed)  # quita el último punto de la tubería
    assert len(ed.elementos[1]["geometry"]["coordinates"]) == 2
    E.deshacer.fn(ed)
    E.deshacer.fn(ed)
    assert ed.elementos == [] and ed.historial == []
    E.deshacer.fn(ed)  # sin nada que deshacer no pasa nada


def test_elegir_una_tuberia_y_cambiar_los_litros_de_un_deposito(ed):
    E = EditarFincaState
    E.elegir_tarjeta.fn(ed, "pipe:lateral")
    _tocar(ed, 0, 50)
    _tocar(ed, 40, 50)
    E.elegir_tarjeta.fn(ed, "tank")
    _tocar(ed, 0, 0)
    E.soltar.fn(ed)
    _tocar(ed, 20, 51)  # a 1 m de la manguera
    assert ed.elegido_tipo == "pipe" and "sin conectar" in ed.elegido_txt
    _tocar(ed, 2, 1)
    assert ed.elegido_tipo == "tank"
    E.poner_litros.fn(ed, "50.000")
    assert ed.elementos[ed.elegido]["capacity_l"] == 50000 and ed.litros_elegido == "50000"
    E.poner_litros.fn(ed, "mucho")  # no se toca
    assert ed.elementos[ed.elegido]["capacity_l"] == 50000


def test_plan_de_depositos_altas_cambios_y_bajas():
    guardados = {"1": {"name": "Aljibe", "capacity_l": 20000.0, "latitude": LAT, "longitude": LON},
                 "2": {"name": "Balsa", "capacity_l": 90000.0, "latitude": LAT, "longitude": LON}}
    els = [{"type": "tank", "id": 1, "name": "Aljibe", "capacity_l": 30000.0, "geometry": {"type": "Point", "coordinates": [LON, LAT]}},
           {"type": "tank", "id": None, "name": "Depósito 3", "capacity_l": 20000.0, "geometry": {"type": "Point", "coordinates": [LON, LAT]}},
           _arbol()]
    plan = plan_depositos(els, guardados)
    assert plan["cambios"] == [(1, {"capacity_l": 30000.0})]
    assert [i for i, _ in plan["nuevos"]] == [1] and plan["nuevos"][0][1]["latitude"] == LAT
    assert plan["quitados"] == [2]
    s.TankCreate(**plan["nuevos"][0][1])  # el cuerpo vale para la API
