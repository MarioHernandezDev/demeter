"""Centro de mando del panel: pines de sensores, plano 2D y tarjeta de riego (``panel_vista.py``)."""

from datetime import datetime, timedelta, timezone

from demeter.state import panel_vista as cm
from demeter.state.parcela_vista import TarjetaSensor

CUADRADO = {"type": "Polygon", "coordinates": [[[-3.531, 36.758], [-3.529, 36.758], [-3.529, 36.760], [-3.531, 36.760], [-3.531, 36.758]]]}


def _tarjeta(id_, valor="19", unidad="%", clase="warn"):
    return TarjetaSensor(id=id_, nombre="Humedad del suelo", descripcion="Bancal 3", valor=valor, unidad=unidad,
                         estado="LOW", etiqueta="Bajo", clase=clase, hora="11:02", margen="25–60 %")


def test_pines_juntan_sitio_y_valor():
    snaps = [{"sensor": {"id": "h001", "longitude": -3.53, "latitude": 36.759}}]
    out = cm.pines(snaps, [_tarjeta("h001"), _tarjeta("t001", valor="—")])
    assert out[0] == {"id": "h001", "nombre": "Humedad del suelo", "valor": "19 %", "clase": "warn", "lon": -3.53, "lat": 36.759,
                      "bateria": "", "bateria_baja": False}
    assert out[1]["lon"] is None and out[1]["valor"] == "—"


def test_plano_sin_contorno():
    assert cm.plano(None, [], [])["hay"] is False


def test_plano_coloca_el_contorno_y_los_sensores_en_la_caja():
    sensores = [{"id": "h001", "lon": -3.530, "lat": 36.759}, {"id": "x", "lon": None, "lat": None}]
    p = cm.plano(CUADRADO, [{"coordinates": [[-3.531, 36.759], [-3.529, 36.759]]}], sensores)
    assert p["hay"]
    xs = [float(par.split(",")[0]) for par in p["contorno"].split()]
    ys = [float(par.split(",")[1]) for par in p["contorno"].split()]
    assert min(xs) >= cm.MARGEN - 1 and max(xs) <= cm.ANCHO - cm.MARGEN + 1
    assert min(ys) >= cm.MARGEN - 1 and max(ys) <= cm.ALTO - cm.MARGEN + 1
    # el sensor del centro cae en el centro; el que no tiene sitio no se pinta
    assert [x["id"] for x in p["pines"]] == ["h001"]
    assert p["pines"][0]["left"] == "50.00%" and p["pines"][0]["top"] == "50.00%"
    assert len(p["muros"]) == 1 and p["escala_txt"].endswith(" m")


def test_plano_norte_arriba():
    p = cm.plano(CUADRADO, [], [{"id": "n", "lon": -3.530, "lat": 36.7599}])
    assert float(p["pines"][0]["top"].rstrip("%")) < 50


def test_riego_sin_consejo():
    r = cm.riego(None)
    assert r["hay"] is False and r["minutos"] == cm.MINUTOS_POR_DEFECTO


def test_riego_con_zona():
    ahora = datetime(2026, 12, 1, 9, 48, tzinfo=timezone.utc)
    advice = {
        "action": "irrigate", "summary": "Regar 2.400 L", "enough_water": True,
        "factors": {"soil_moisture_pct": 19, "rain_probability_pct": 0, "tank_level_pct": 68},
        "zones": [{"zone_id": 3, "zone_name": "Bancal 3", "liters": 2400, "duration_min": 25,
                   "start_at": (ahora + timedelta(hours=1, minutes=12)).isoformat()}],
    }
    r = cm.riego(advice, ahora)
    assert r["kick"] == "Riego · Bancal 3 · faltan 1 h 12 min para las 12:00"  # hora de Madrid
    assert r["litros"] == "2.400" and r["minutos"] == 25 and r["caudal"] == 96
    assert r["suelo"] == "19 %" and r["deposito"] == "68 %" and r["accion"] == "Regar"


def test_riego_con_la_zona_pedida_desde_editar_finca():
    advice = {"action": "irrigate", "zones": [{"zone_id": 3, "zone_name": "Bancal 3", "duration_min": 25},
                                              {"zone_id": 7, "zone_name": "Olivos", "duration_min": 10}]}
    assert cm.riego(advice, zona=7)["zona_id"] == 7 and "Olivos" in cm.riego(advice, zona=7)["kick"]
    assert cm.riego(advice, zona=9)["zona_id"] == 9  # el consejo no la trae: se programa en ella igual
    assert cm.riego(advice)["zona_id"] == 3
