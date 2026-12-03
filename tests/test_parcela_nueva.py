"""Reglas del asistente «Añadir parcela» que no necesitan servidor."""
import math

import pytest

from demeter.api import schemas as s
from demeter.api.geo import rectangle
from demeter.state.parcela_nueva import (
    CON_PARCELA, PASOS, UMBRAL_DUDA, aplicar_ajuste, cuerpo, cuerpo_terreno, cultivo_final, faltan, formato_area, muros_de_deteccion,
    ParcelaNuevaState, muros_guardados, por_revisar,
)


def test_cultivo_final_usa_el_texto_libre_con_otro():
    assert cultivo_final("mango", "kiwi") == "mango"
    assert cultivo_final("otro", "  kiwi ") == "kiwi"
    assert cultivo_final("otro", "") == ""


def test_faltan_dice_lo_que_falta_en_una_frase():
    assert faltan("A", "B", "C") == ""
    assert faltan("", "B", "C") == "Falta el nombre"
    assert faltan(" ", "", "C") == "Falta el nombre y el municipio o paraje"
    assert faltan("", "", "") == "Falta el nombre, el municipio o paraje y el cultivo"


def test_el_cuerpo_cumple_el_esquema_de_la_api():
    boundary = rectangle(36.75, -3.53, 100, 60).model_dump()
    b = cuerpo("  Huerta ", "Motril", "aguacate", boundary)
    p = s.ParcelCreate(**b)
    assert p.name == "Huerta" and p.boundary is not None


def test_formato_area():
    assert formato_area(9600) == "9.600 m²"
    assert formato_area(18200) == "1,82 ha"
    assert formato_area(20000) == "2 ha"


# ---------------------------------------------------------------- paso «Bancales» (fase 3)
LINEA = [[-3.53, 36.75], [-3.529, 36.75]]


def test_los_bancales_van_entre_datos_y_listo():
    assert PASOS.index("datos") < PASOS.index("bancales") < PASOS.index("listo")


# ---------------------------------------------------------------- orden: datos primero (editor de fincas, fase 1)
@pytest.fixture
def asistente():
    return ParcelaNuevaState(_reflex_internal_init=True)


def _ir(st, paso):
    ParcelaNuevaState.ir.fn(st, paso)
    return st.paso


def test_se_empieza_por_los_datos_y_el_mapa_va_despues():
    assert PASOS[:3] == ("datos", "como", "contorno") and "ubicar" not in PASOS
    assert ParcelaNuevaState(_reflex_internal_init=True).paso == "datos"


def test_sin_datos_completos_no_se_pasa_a_como_ni_al_mapa(asistente):
    asistente.nombre, asistente.lugar = "Huerta", "Motril"
    assert _ir(asistente, "como") == "datos" and _ir(asistente, "contorno") == "datos"
    asistente.cultivo = "mango"
    assert _ir(asistente, "como") == "como" and _ir(asistente, "contorno") == "contorno"
    assert _ir(asistente, "datos") == "datos"  # atrás siempre se puede


def test_sin_parcela_creada_no_se_salta_a_bancales(asistente):
    asistente.nombre, asistente.lugar, asistente.cultivo = "Huerta", "Motril", "mango"
    assert _ir(asistente, "bancales") == "datos"


def test_con_la_parcela_creada_no_se_vuelve_a_datos_ni_al_contorno(asistente):
    asistente.creada_id, asistente.paso = 7, "bancales"
    for paso in ("datos", "como", "contorno"):
        assert _ir(asistente, paso) == "bancales"


def test_dibujar_el_contorno_de_una_parcela_existente_no_pide_datos(asistente):
    asistente.contorno_de, asistente.paso = 7, "contorno"
    assert _ir(asistente, "datos") == "contorno" and _ir(asistente, "como") == "contorno"


def test_muros_de_deteccion_tienen_id_origen_y_descartan_los_cortos():
    r = {"muros": [{"coordinates": LINEA, "conf": 0.9}, {"coordinates": LINEA[:1], "conf": 1}, {"coordinates": LINEA, "conf": 0.4}]}
    m = muros_de_deteccion(r)
    assert [x["id"] for x in m] == ["a0", "a2"]
    assert all(x["origen"] == "auto" and x["revisado"] is False for x in m)
    assert muros_de_deteccion({}) == []


def test_por_revisar_cuenta_solo_los_dudosos_sin_revisar():
    muros = [
        {"id": "a", "origen": "auto", "conf": UMBRAL_DUDA - 0.01, "revisado": False},
        {"id": "b", "origen": "auto", "conf": UMBRAL_DUDA - 0.2, "revisado": True},
        {"id": "c", "origen": "auto", "conf": UMBRAL_DUDA, "revisado": False},
        {"id": "d", "origen": "manual", "conf": 0.1, "revisado": False},
    ]
    assert por_revisar(muros) == 1


def test_aplicar_ajuste_solo_cambia_los_que_se_movieron():
    muros = [
        {"id": "a", "coordinates": LINEA, "origen": "auto", "conf": 0.5, "revisado": False},
        {"id": "b", "coordinates": LINEA, "origen": "manual", "conf": 1, "revisado": True},
        {"id": "c", "coordinates": LINEA, "origen": "auto", "conf": 0.9, "revisado": False},
    ]
    nueva = [[-3.53, 36.7501], [-3.529, 36.7501]]
    r = {"muros": [{"coordinates": nueva, "movido_m": 1.2}, {"coordinates": LINEA, "movido_m": 0.0}]}
    salida = aplicar_ajuste(muros, ["a", "b"], r)
    assert salida[0]["coordinates"] == nueva and salida[0]["origen"] == "ajustado" and salida[0]["revisado"] is True
    assert salida[1] == muros[1]  # sin escalón cerca: no se toca
    assert salida[2] == muros[2]  # no se pidió
    assert por_revisar(salida) == 0


def test_send_admite_un_timeout_propio(monkeypatch):
    import asyncio

    from demeter.state import api

    visto = {}

    class Resp:
        status_code = 200
        content = b"{}"

        def json(self):
            return {}

    async def pedir(method, path, token, **kwargs):
        visto.update(kwargs)
        return Resp()

    monkeypatch.setattr(api, "_pedir", pedir)
    asyncio.run(api.send("POST", "/x", "t", {"a": 1}, timeout=120))
    assert visto == {"json": {"a": 1}, "timeout": 120}
    visto.clear()
    asyncio.run(api.send("POST", "/x", "t", {"a": 1}))
    assert visto == {"json": {"a": 1}}


# ---------------------------------------------------------------- paso «Gemelo 3D» (fase 4)
def test_el_3d_va_entre_bancales_y_listo_y_necesita_la_parcela():
    assert PASOS.index("bancales") < PASOS.index("gemelo") < PASOS.index("listo")
    assert set(CON_PARCELA) == {"bancales", "gemelo", "listo"}


def test_cuerpo_terreno_limpia_origen_y_muros_cortos():
    muros = [
        {"id": "a0", "coordinates": LINEA, "origen": "auto", "conf": 0.4, "revisado": False},
        {"id": "m1", "coordinates": LINEA, "origen": "raro"},
        {"id": "m2", "coordinates": LINEA[:1], "origen": "manual"},
    ]
    alturas = [{"punto": [-3.53, 36.75], "cota_m": "2.5"}, {"punto": None, "cota_m": 1}]
    c = cuerpo_terreno(muros, alturas)
    assert c == {
        "muros": [{"coordinates": LINEA, "origen": "auto"}, {"coordinates": LINEA, "origen": "manual"}],
        "alturas": [{"punto": [-3.53, 36.75], "cota_m": 2.5}],
    }


def test_muros_guardados_vuelven_al_editor_revisados():
    m = muros_guardados({"muros": [{"coordinates": LINEA, "origen": "ajustado", "altura_m": 1.4}]})
    assert m == [{"id": "g0", "coordinates": LINEA, "conf": 1.0, "origen": "ajustado", "revisado": True}]
    assert muros_guardados({}) == []


# ---------------------------------------------------------------- aviso de la detección (fase 5)
from demeter.api.geo import rectangle  # noqa: E402
from demeter.state.parcela_nueva import LADO_DETECTOR_M, consejo_deteccion, lado_m  # noqa: E402


def test_lado_del_contorno():
    assert lado_m(rectangle(36.75, -3.53, 300, 120).model_dump()) == pytest.approx(300, abs=2)
    assert lado_m({}) == 0


def test_antes_de_detectar_avisa_de_que_es_orientativa_y_ofrece_dibujar():
    c = consejo_deteccion(False, 0, 0, 120)
    assert c["nivel"] == "info" and c["a_mano"] and "orientativa" in c["texto"]


def test_parcela_demasiado_grande_recomienda_a_mano_aunque_se_haya_detectado():
    for detectado in (False, True):
        c = consejo_deteccion(detectado, 10, 0, LADO_DETECTOR_M + 1)
        assert c["nivel"] == "aviso" and c["a_mano"] and str(LADO_DETECTOR_M) in c["texto"]


def test_sin_muros_detectados_recomienda_a_mano():
    c = consejo_deteccion(True, 0, 0, 120)
    assert c["nivel"] == "aviso" and c["a_mano"] and "No he encontrado" in c["texto"]


def test_muchos_dudosos_recomienda_revisar_o_dibujar():
    c = consejo_deteccion(True, 10, 4, 120)
    assert c["nivel"] == "aviso" and c["a_mano"] and "4 de 10" in c["texto"]
    assert consejo_deteccion(True, 10, 3, 120)["nivel"] == "info"  # 30 % justo: aún vale


def test_buena_deteccion_solo_recuerda_revisar():
    c = consejo_deteccion(True, 20, 1, 120)
    assert c["nivel"] == "info" and not c["a_mano"]


# ---------------------------------------------------------------- editor por capas (fase 6)
from demeter.state.parcela_nueva import CAPAS_EDITOR, cuerpo_elementos  # noqa: E402


def test_capas_del_editor():
    assert CAPAS_EDITOR[0] == "bancales" and "arboles" in CAPAS_EDITOR


def test_cuerpo_elementos_solo_tipos_editables_y_sus_campos():
    punto = {"type": "Point", "coordinates": [-3.53, 36.75]}
    c = cuerpo_elementos([
        {"type": "tree", "subtype": "mango", "height_m": 4, "geometry": punto, "sel": True},
        {"type": "wall", "geometry": {"type": "LineString", "coordinates": LINEA}},
        {"type": "tree", "geometry": None},
    ])
    assert c == {"elementos": [{"type": "tree", "subtype": "mango", "height_m": 4, "geometry": punto}]}


# ---------------------------------------------------------------- parcela llana (fase 5b)
from demeter.state.parcela_nueva import LLANO_PCT  # noqa: E402


def test_parcela_llana_avisa_de_que_quiza_no_tiene_bancales():
    c = consejo_deteccion(False, 0, 0, 120, pendiente=2.0)
    assert c["nivel"] == "aviso" and c["sin_bancales"] and not c["a_mano"]
    assert "casi plana" in c["texto"] and "2,0 %" in c["texto"]


def test_con_pendiente_o_sin_saberla_no_avisa_de_llano():
    assert not consejo_deteccion(False, 0, 0, 120, pendiente=LLANO_PCT).get("sin_bancales")
    assert not consejo_deteccion(False, 0, 0, 120, pendiente=None).get("sin_bancales")
    assert not consejo_deteccion(False, 0, 0, 120).get("sin_bancales")


def test_en_llano_tras_detectar_vuelven_los_avisos_normales():
    assert consejo_deteccion(True, 0, 0, 120, pendiente=1.0)["texto"].startswith("No he encontrado")


# ---------------------------------------------------------------- capa Árboles (fase 7)
from demeter.state.parcela_nueva import anillos_bancales, con_cultivo, densidad_txt, metros  # noqa: E402


def test_metros_del_marco():
    assert metros("4,5", 4) == 4.5 and metros("6", 4) == 6.0
    assert metros("0.2", 4) == 1.0 and metros("80", 4) == 20.0  # acotado
    assert metros("", 4) == 4 and metros(None, 6) == 6  # vacío o raro: se queda como estaba


def test_anillos_de_los_bancales():
    anillo = [[-3.53, 36.75], [-3.52, 36.75], [-3.52, 36.76], [-3.53, 36.75]]
    gem = {"bancales": [{"contorno": {"coordinates": [anillo]}}, {"contorno": {"coordinates": [anillo[:2]]}}, {}]}
    assert anillos_bancales(gem) == [anillo]
    assert anillos_bancales({}) == []


def test_densidad():
    assert densidad_txt(250, 10_000) == "250 /ha"
    assert densidad_txt(33, 2_000) == "165 /ha"
    assert densidad_txt(0, 10_000) == "—" and densidad_txt(10, 0) == "—"


def test_cultivo_a_todos_solo_toca_arboles():
    tubo = {"type": "pipe", "subtype": "principal"}
    assert con_cultivo([{"type": "tree", "subtype": "mango"}, tubo], "olivo") == [{"type": "tree", "subtype": "olivo"}, tubo]


# ---------------------------------------------------------------- árboles sin ir uno a uno (fase 7b)
from demeter.state.parcela_nueva import anadir_arboles  # noqa: E402

LAT0, LON0 = 36.75, -3.53
DLON_M = 1 / (111_320 * math.cos(math.radians(LAT0)))  # grados de longitud por metro


def _arbol(dx_m):
    return {"type": "tree", "subtype": "mango", "height_m": None, "geometry": {"type": "Point", "coordinates": [LON0 + dx_m * DLON_M, LAT0]}}


def test_anadir_arboles_sin_repetir_los_que_hay():
    hay = [_arbol(0)]
    puntos = [[LON0 + 0.5 * DLON_M, LAT0], [LON0 + 4 * DLON_M, LAT0], [LON0 + 4.6 * DLON_M, LAT0], [LON0 + 9 * DLON_M, LAT0]]
    nueva, n = anadir_arboles(hay, puntos, "aguacate")
    assert n == 2  # 0,5 m de uno que ya hay y 0,6 m del recién puesto: fuera
    assert [e["subtype"] for e in nueva] == ["mango", "aguacate", "aguacate"]
    assert anadir_arboles(hay, [], "aguacate") == (hay, 0)


def test_anadir_arboles_no_toca_otros_elementos():
    tubo = {"type": "pipe", "geometry": {"type": "LineString", "coordinates": [[LON0, LAT0], [LON0 + 0.001, LAT0]]}}
    nueva, n = anadir_arboles([tubo], [[LON0, LAT0]], "")
    assert n == 1 and nueva[0] == tubo and nueva[1]["subtype"] is None


# ---------------------------------------------------------------- sensores a mano (fase 9)
from demeter.state.parcela_nueva import plan_sensores, sensores_como_elementos  # noqa: E402


def _sensor(codigo, lon, lat, tipo="humedad_suelo"):
    e = {"type": "sensor", "subtype": tipo, "geometry": {"type": "Point", "coordinates": [lon, lat]}}
    return {**e, "id": codigo} if codigo else e


def test_sensores_de_la_api_al_editor():
    api = [{"id": "h001", "type": "humedad_suelo", "latitude": 36.7, "longitude": -3.5, "is_active": True},
           {"id": "t001", "type": "temperatura", "latitude": None, "longitude": None, "is_active": True},
           {"id": "a001", "type": "humedad_ambiente", "latitude": 36.7, "longitude": -3.5, "is_active": False}]
    assert sensores_como_elementos(api) == [_sensor("h001", -3.5, 36.7) | {"height_m": None}]


def test_plan_sensores_altas_movidos_y_bajas():
    guardados = {"h001": [-3.5, 36.7], "h002": [-3.51, 36.71], "t001": [-3.52, 36.72]}
    elementos = [
        {"type": "tree", "geometry": {"type": "Point", "coordinates": [-3.5, 36.7]}},
        _sensor("h001", -3.5, 36.7),  # igual: nada
        _sensor("h002", -3.515, 36.71),  # movido
        _sensor(None, -3.53, 36.73, "temperatura"),  # nuevo
    ]
    assert plan_sensores(elementos, guardados) == {"nuevos": [3], "movidos": [("h002", -3.515, 36.71)], "quitados": ["t001"]}
    assert plan_sensores([], {}) == {"nuevos": [], "movidos": [], "quitados": []}


# ---------------------------------------------------------------- fase 9b: origen del agua y depósitos
from demeter.state.parcela_nueva import deposito_de, litros_de, plan_depositos, texto_litros  # noqa: E402


@pytest.mark.parametrize("texto,litros", [
    ("20000", 20000), ("20.000", 20000), ("20 000", 20000), ("1.500,5", 1500.5), (" 750 ", 750),
    ("", None), ("0", None), ("-5", None), ("mucho", None), (None, None),
])
def test_litros_de_lo_que_se_escribe(texto, litros):
    assert litros_de(texto) == litros


def test_texto_litros():
    assert texto_litros(20000) == "20.000 L · 20 m³"
    assert texto_litros(750) == "750 L"
    assert texto_litros(1_250_000) == "1.250.000 L · 1.250 m³"
    assert texto_litros(2500) == "2.500 L · 2,5 m³"
    assert texto_litros(12_345_678) == "12.345.678 L · 12.346 m³"


def test_deposito_de_la_api():
    assert deposito_de({"id": 3, "name": "Balsa", "capacity_l": 50000.0, "level_sensor_id": "d001"}) == {
        "id": 3, "name": "Balsa", "litros": "50000", "level_sensor_id": "d001"}


def test_plan_depositos_enlaza_crea_cambia_y_quita():
    nivel = {"d001": [-3.5, 36.7], "d004": [-3.6, 36.8]}
    guardados = {
        "1": {"name": "Balsa", "capacity_l": 50000.0, "level_sensor_id": "d001", "latitude": 36.7, "longitude": -3.5},
        "2": {"name": "Viejo", "capacity_l": 1000.0, "level_sensor_id": None, "latitude": None, "longitude": None},
    }
    depositos = [
        {"id": 1, "name": "Balsa", "litros": "50000", "level_sensor_id": "d001"},   # igual: nada
        {"id": None, "name": "", "litros": "20.000", "level_sensor_id": None},       # nuevo: se enlaza a d004
        {"id": None, "name": "Aljibe", "litros": "", "level_sensor_id": None},       # sin tamaño: no se toca
    ]
    plan = plan_depositos(depositos, guardados, nivel)
    assert plan["nuevos"] == [(1, {"name": "Depósito 2", "capacity_l": 20000.0, "level_sensor_id": "d004",
                                    "longitude": -3.6, "latitude": 36.8})]
    assert plan["cambios"] == [] and plan["quitados"] == [2] and plan["invalidos"] == [2]


def test_plan_depositos_sensor_quitado_y_tamano_cambiado():
    guardados = {"1": {"name": "Balsa", "capacity_l": 50000.0, "level_sensor_id": "d001", "latitude": 36.7, "longitude": -3.5}}
    plan = plan_depositos([{"id": 1, "name": "Balsa", "litros": "60000", "level_sensor_id": "d001"}], guardados, {})
    assert plan["cambios"] == [(1, {"capacity_l": 60000.0, "level_sensor_id": None})]


# ---------------------------------------------------------------- fase 9c: zonas y recomendación
from demeter.state.parcela_nueva import (  # noqa: E402
    cuerpo_recomendar, cuerpo_zonas, nombres_zonas, sensores_recomendados, zonas_como_elementos,
)

_POL = {"type": "Polygon", "coordinates": [[[-3.5, 36.7], [-3.4999, 36.7], [-3.4999, 36.7001], [-3.5, 36.7]]]}


def test_zonas_de_la_api_al_editor_y_vuelta():
    els = zonas_como_elementos([
        {"id": 3, "name": "Bancal grande", "kind": None, "crop": "aguacate", "boundary": _POL},
        {"id": 4, "name": "Túnel", "kind": "invernadero", "crop": "tomate", "boundary": _POL},
    ])
    assert [(e["type"], e["subtype"], e["id"]) for e in els] == [("zone", "arboles", 3), ("zone", "invernadero", 4)]
    guardadas = {"3": {"name": "Bancal grande", "crop": "aguacate"}, "4": {"name": "Túnel", "crop": "tomate"}}
    nueva = {"type": "zone", "subtype": "invernadero", "geometry": _POL}
    cuerpo = cuerpo_zonas([*els, nueva, {"type": "tree", "geometry": {}}], guardadas, "aguacate")["zonas"]
    assert [(z.get("id"), z["name"], z["kind"], z["crop"]) for z in cuerpo] == [
        (3, "Bancal grande", "arboles", "aguacate"), (4, "Túnel", "invernadero", "tomate"),
        (None, "Invernadero 1", "invernadero", "tomate")]


def test_nombres_de_zonas_nuevas_sin_repetir():
    guardadas = {"1": {"name": "Árboles 1"}}
    els = [{"type": "zone", "subtype": "arboles", "id": 1}, {"type": "zone", "subtype": "arboles"},
           {"type": "zone", "subtype": "cultivo"}]
    assert nombres_zonas(els, guardadas) == ["Árboles 1", "Árboles 2", "Cultivo 1"]


def test_cuerpo_recomendar_con_lo_del_editor():
    els = [
        {"type": "zone", "subtype": "arboles", "geometry": _POL},
        {"type": "tree", "geometry": {"type": "Point", "coordinates": [-3.49995, 36.70005]}},
        {"type": "sensor", "subtype": "temperatura", "id": "t004", "geometry": {"type": "Point", "coordinates": [-3.5, 36.7]}},
    ]
    deps = {"2": {"name": "Balsa", "level_sensor_id": None, "latitude": 36.7, "longitude": -3.5},
            "3": {"name": "Con sensor", "level_sensor_id": "d001", "latitude": 36.7, "longitude": -3.5}}
    b = cuerpo_recomendar(_POL, "mango", els, {}, deps)
    assert b["zonas"][0]["tipo"] == "arboles" and b["zonas"][0]["nombre"] == "Árboles 1"
    assert b["arboles"] == [[-3.49995, 36.70005]]
    assert b["sensores"] == [{"tipo": "temperatura", "codigo": "t004", "lon": -3.5, "lat": 36.7}]
    assert b["depositos"] == [{"nombre": "Balsa", "lon": -3.5, "lat": 36.7}]


def test_poner_los_recomendados_sin_repetir_ni_los_cubiertos():
    puesto = {"type": "sensor", "subtype": "humedad_suelo", "geometry": {"type": "Point", "coordinates": [-3.5, 36.7]}}
    recs = [
        {"tipo": "humedad_suelo", "coordinates": [-3.5, 36.700003]},     # a 0,3 m del que ya está: no
        {"tipo": "humedad_suelo", "coordinates": [-3.5, 36.7001]},       # a 11 m: sí
        {"tipo": "temperatura", "coordinates": [-3.5, 36.7], "ya_hay": "t004"},  # ya cubierto: no
        {"tipo": "temperatura", "coordinates": [-3.5, 36.7]},           # otro tipo en el mismo sitio: sí
    ]
    nuevos = sensores_recomendados(recs, [puesto])
    assert [(e["subtype"], e["geometry"]["coordinates"]) for e in nuevos] == [
        ("humedad_suelo", [-3.5, 36.7001]), ("temperatura", [-3.5, 36.7])]


# ---------------------------------------------------------------- cultivo de cada zona
from demeter.state.parcela_nueva import CULTIVOS_ZONA, cultivo_por_defecto  # noqa: E402


def test_cultivo_por_defecto_de_una_zona():
    assert cultivo_por_defecto("arboles", "olivo") == "olivo"  # el de la parcela, si encaja
    assert cultivo_por_defecto("arboles", "hortalizas") == "aguacate"  # si no, el primero del tipo
    assert cultivo_por_defecto("invernadero") == CULTIVOS_ZONA["invernadero"][0]


def test_la_zona_guarda_el_cultivo_elegido():
    olivar = {"type": "zone", "subtype": "arboles", "crop": "olivo", "geometry": _POL}
    sin = {"type": "zone", "subtype": "arboles", "geometry": _POL}
    zonas = cuerpo_zonas([olivar, sin], {}, "mango")["zonas"]
    assert [z["crop"] for z in zonas] == ["olivo", "mango"]
    assert zonas_como_elementos([{"id": 1, "kind": "arboles", "crop": "olivo", "boundary": _POL}])[0]["crop"] == "olivo"


# ---------------------------------------------------------------- modo manual (editor de fincas, fase 2)
def test_manual_pone_la_forma_en_el_centro_del_mapa_y_redibuja_al_cambiar(asistente):
    E = ParcelaNuevaState
    E.poner_medida.fn(asistente, "ancho", "80")
    assert asistente.forma_mapa == []  # hasta «Poner en el mapa» no se dibuja nada
    E.poner_vista.fn(asistente, {"zoom": 13, "centro": [-3.59, 36.74]})
    E.colocar_forma.fn(asistente)
    assert len(asistente.forma_mapa) == 4 and asistente.version_forma == 1
    E.elegir_forma.fn(asistente, "l")
    assert len(asistente.forma_mapa) == 6 and asistente.version_forma == 2


def test_manual_con_medidas_malas_avisa_y_no_toca_la_forma(asistente):
    E = ParcelaNuevaState
    E.poner_vista.fn(asistente, {"zoom": 13, "centro": [-3.59, 36.74]})
    E.colocar_forma.fn(asistente)
    for campo, valor in (("ancho", "abc"), ("largo", "0"), ("ancho", "9000")):
        antes = asistente.version_forma
        E.poner_medida.fn(asistente, campo, valor)
        assert asistente.error_forma and asistente.version_forma == antes
        E.poner_medida.fn(asistente, campo, "100")
    assert asistente.error_forma == ""


# ---------------------------------------------------------------- «Cambiar el borde» (fase 7)
import asyncio  # noqa: E402

from demeter.state import api  # noqa: E402
def test_cambiar_el_borde_pone_el_contorno_guardado_para_moverlo(asistente, monkeypatch):
    anillo = [[-3.5, 36.7], [-3.4, 36.7], [-3.4, 36.8], [-3.5, 36.7]]

    async def get(path, token, params=None):
        return {"id": 9, "name": "Finca", "location": "Motril", "boundary": {"type": "Polygon", "coordinates": [anillo]}}

    class Auth:
        token = "t"

    async def get_state(self, cls):
        return Auth()

    monkeypatch.setattr(api, "get", get)
    monkeypatch.setattr(ParcelaNuevaState, "get_state", get_state)
    antes = asistente.version_forma
    asyncio.run(ParcelaNuevaState.cargar_borde.fn(asistente, 9))
    assert asistente.contorno_de == 9 and asistente.cambiando_borde and asistente.paso == "contorno"
    assert asistente.forma_mapa == anillo[:-1] and asistente.version_forma == antes + 1
    ParcelaNuevaState.ir.fn(asistente, "datos")  # solo se cambia el borde
    assert asistente.paso == "contorno"
