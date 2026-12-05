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


def test_toda_la_parcela_es_una_zona_sin_redibujar(ed):
    from demeter.api.geo import forma_medidas

    E = EditarFincaState
    ed.boundary = forma_medidas(LAT, LON, 40, 30).model_dump()
    E.zona_entera.fn(ed)  # sin tarjeta de zona no hace nada
    assert ed.elementos == [] and ed.zona_tarjeta == ""
    E.elegir_tarjeta.fn(ed, "zone:invernadero")
    assert ed.zona_tarjeta == "invernadero"
    E.zona_entera.fn(ed)
    z = ed.elementos[0]
    assert z["type"] == "zone" and z["subtype"] == "invernadero" and ed.cambios
    assert z["geometry"]["coordinates"] == ed.boundary["coordinates"]
    assert polygon_area_m2(s.Polygon(**z["geometry"])) == pytest.approx(1200, rel=0.02)
    E.zona_entera.fn(ed)  # otra vez: no se duplica
    assert len(ed.elementos) == 1
    E.deshacer.fn(ed)
    assert ed.elementos == []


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


# ---------------------------------------------------------------- sensores (fase 6)
from demeter.state.editar_finca import ejemplo_ingesta, etiquetas, sensores_vivos, umbral  # noqa: E402
from demeter.state.parcela_nueva import plan_sensores  # noqa: E402


def test_poner_un_sensor_no_lo_crea_hasta_guardar(ed):
    E = EditarFincaState
    E.elegir_tarjeta.fn(ed, "sensor:humedad_suelo")
    _tocar(ed, 0, 0)
    s = ed.elementos[0]
    assert s["type"] == "sensor" and s["subtype"] == "humedad_suelo" and s["id"] is None and ed.n_sensores == 1
    assert plan_sensores(ed.elementos, {})["nuevos"] == [0]  # Guardar hará el POST
    E.soltar.fn(ed)
    _tocar(ed, 1, 0)  # tocarlo lo elige; sin código aún
    assert ed.elegido_tipo == "sensor" and ed.elegido_codigo == "" and "sin guardar" in ed.elegido_txt
    assert ed.pines == [{"id": "nuevo-0", "nombre": ed.pines[0]["nombre"], "valor": "Sin guardar", "clase": "wait",
                         "lon": LON, "lat": LAT}]
    E.soltar.fn(ed)
    E.elegir_sensor.fn(ed, "nuevo-0")  # tocar su etiqueta en el 3D también lo elige
    assert ed.elegido == 0


def _dash(valor, estado):
    return {"parcel": {"id": 1, "name": "F", "location": "", "crop": "mango"},
            "sensors": [{"sensor": {"id": "h004", "parcel_id": 1, "type": "humedad_suelo", "unit": "%",
                                    "threshold_low": 20.0, "threshold_high": None},
                         "last": {"sensor_id": "h004", "timestamp": "2026-12-01T10:00:00Z", "value": valor},
                         "status": estado}]}


def test_el_sensor_guardado_enseña_su_valor_estado_y_como_conectarlo(ed):
    vivos = sensores_vivos(_dash(12.0, "LOW"))
    assert vivos["h004"]["clase"] == "warn" and vivos["h004"]["bajo"] == "20,0" and vivos["h004"]["alto"] == ""
    assert sensores_vivos({"nada": 1}) == {}
    ed.vivos = vivos
    ed.elementos = [{"type": "sensor", "subtype": "humedad_suelo", "id": "h004", "height_m": None,
                     "geometry": {"type": "Point", "coordinates": [LON, LAT]}}]
    assert etiquetas(ed.elementos, vivos)[0]["clase"] == "warn"
    assert etiquetas(ed.elementos, vivos)[0]["bateria_baja"] is False  # sin batería en la lectura, nada (#179)
    con_pila = _dash(12.0, "LOW")
    con_pila["sensors"][0]["last"]["battery"] = 9
    pin = etiquetas(ed.elementos, sensores_vivos(con_pila))[0]
    assert (pin["bateria"], pin["bateria_baja"]) == ("9 %", True)
    EditarFincaState.elegir_sensor.fn(ed, "h004")
    assert ed.elegido_codigo == "h004" and ed.umbral_bajo == "20,0" and "sensor=h004" in ed.panel_href
    assert "/api/sensors/h004/data" in ed.ejemplo and "TU_CLAVE_DE_INGESTA" in ed.ejemplo
    assert "demo-ingest-key" not in ejemplo_ingesta("http://x", "h004")  # la clave nunca sale


def test_umbral_acepta_coma_y_vacio():
    assert umbral("18,5") == 18.5 and umbral(" ") is None
    with pytest.raises(ValueError):
        umbral("alto")


def test_avisa_de_lo_que_queda_fuera_del_borde():
    from demeter.api.geo import forma_medidas
    from demeter.state.editar_finca import fuera_del_borde

    borde = forma_medidas(LAT, LON, 40, 40).model_dump()
    dentro, en_linde, fuera = _arbol(0, 0), _arbol(30, 0), _arbol(60, 0)  # la API deja ~20 m de margen
    tubo = {"type": "pipe", "geometry": {"type": "LineString", "coordinates": [offset(LAT, LON, 0, 0), offset(LAT, LON, 70, 0)]}}
    muro = {"type": "wall", "geometry": {"type": "LineString", "coordinates": [offset(LAT, LON, 0, 0), offset(LAT, LON, 90, 0)]}}
    assert fuera_del_borde([dentro, en_linde, fuera, tubo, muro], borde) == 2  # el árbol y la tubería; el muro no cuenta
    assert fuera_del_borde([fuera], {}) == 0  # sin borde no se avisa


# ---------------------------------------------------------------- construcciones (fase 3b)
from demeter.state.editar_finca import (  # noqa: E402
    avisos_pisa, invernadero_con, medidas_de, muros_clave, muros_como_elementos, pisa,
)
from demeter.state.parcela_nueva import cuerpo_elementos  # noqa: E402


def test_un_invernadero_se_pone_se_elige_y_cambia_de_medidas(ed):
    E = EditarFincaState
    E.elegir_tarjeta.fn(ed, "greenhouse:raspa")
    _tocar(ed, 0, 0)
    inv = ed.elementos[0]
    assert inv["type"] == "greenhouse" and inv["subtype"] == "raspa" and inv["height_m"] == 4
    assert medidas_de(inv) == pytest.approx({"ancho": 30, "largo": 20, "giro": 0, "altura": 4}, abs=0.2)
    E.soltar.fn(ed)
    _tocar(ed, 5, 5)  # dentro del invernadero: lo elige
    assert ed.elegido_tipo == "greenhouse" and ed.medidas["tipo"] == "raspa" and "600 m²" in ed.elegido_txt
    E.poner_invernadero.fn(ed, "giro", "30")
    E.poner_invernadero.fn(ed, "altura", "5,5")
    E.poner_invernadero.fn(ed, "ancho", "9000")  # fuera de límites: no se toca
    m = medidas_de(ed.elementos[0])
    assert m["giro"] == pytest.approx(30, abs=0.2) and m["ancho"] == pytest.approx(30, abs=0.2) and m["altura"] == 5.5
    assert polygon_area_m2(s.Polygon(**ed.elementos[0]["geometry"])) == pytest.approx(600, rel=1e-2)
    E.tipo_invernadero.fn(ed, "plano")
    assert ed.elementos[0]["subtype"] == "plano"
    E.deshacer.fn(ed)
    assert ed.elementos[0]["subtype"] == "raspa"
    s.ElementCreate(**cuerpo_elementos(ed.elementos, ("greenhouse",))["elementos"][0])  # vale para la API


def test_camino_y_muro_se_trazan_y_el_muro_cambia_los_bancales(ed):
    E = EditarFincaState
    ed.elementos = muros_como_elementos({"muros": [{"coordinates": [offset(LAT, LON, -20, 10), offset(LAT, LON, 20, 10)],
                                                     "origen": "auto", "altura_m": 1.2}]})
    ed.muros_antes = muros_clave(ed.elementos)
    E.elegir_tarjeta.fn(ed, "path")
    _tocar(ed, 0, 0)
    _tocar(ed, 0, 30)  # cruza el muro
    E.terminar_linea.fn(ed)
    camino = ed.elementos[1]
    assert camino["type"] == "path" and camino["subtype"] is None and len(camino["geometry"]["coordinates"]) == 2
    assert muros_clave(ed.elementos) == ed.muros_antes  # un camino no rehace los bancales
    assert ed.avisos == ["Un camino cruza 1 muro de bancal"]
    E.elegir_tarjeta.fn(ed, "wall")
    _tocar(ed, -20, -10)
    _tocar(ed, 20, -10)
    assert ed.elementos[2]["type"] == "wall" and ed.elementos[2]["subtype"] == "manual"
    assert muros_clave(ed.elementos) != ed.muros_antes  # Guardar llamará a PUT /terreno
    assert "path" in cuerpo_elementos(ed.elementos, ("tree", "greenhouse", "pipe", "path"))["elementos"][0]["type"]
    assert all(e["type"] != "wall" for e in cuerpo_elementos(ed.elementos, ("tree", "greenhouse", "pipe", "path"))["elementos"])


def test_aviso_si_una_construccion_pisa_arboles():
    inv = nuevo("greenhouse:multitunel", LON, LAT, "")
    arboles = [_arbol(0, 0), _arbol(5, 5), _arbol(40, 0)]
    assert pisa(inv, [inv, *arboles]) == {"arboles": 2, "muros": 0}
    assert avisos_pisa([inv, *arboles]) == ["Un invernadero pisa 2 árboles"]
    assert avisos_pisa(arboles) == []
    assert invernadero_con(inv, "altura", 6)["height_m"] == 6
