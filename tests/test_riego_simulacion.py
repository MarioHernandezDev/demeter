"""Simulador de riego: el cálculo (a mano, con números que se pueden comprobar) y la ruta."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.api.geo import rectangle
from demeter.services.irrigation import DEFAULT_FLOW_L_MIN
from demeter.services.riego_simulacion import (
    APPLICATION_EFFICIENCY,
    MAX_MINUTES,
    SENSOR_LAYER_MM,
    simulate,
)


def sim(**cambios):
    base = dict(minutes=10, area_m2=1000, moisture_before=20, threshold_low=25, threshold_high=60,
                available_l=50000, capacity_l=50000, flow_l_min=300)
    return simulate(**{**base, **cambios})


# ---------------------------------------------------------------- el cálculo, a mano


def test_litros_milimetros_y_humedad_que_sube():
    r = sim()
    assert r.liters == 3000 and r.mm == 3.0  # 10 min × 300 L/min; 3000 L / 1000 m²
    # 3 mm × 0,9 / 300 mm × 100 = 0,9 puntos
    assert r.moisture_gain_pct == pytest.approx(3.0 * APPLICATION_EFFICIENCY / SENSOR_LAYER_MM * 100, abs=0.05)
    assert r.moisture_after_pct == pytest.approx(20.9, abs=0.05)
    assert r.moisture_before_pct == 20


def test_la_humedad_comoda_y_los_minutos_para_llegar():
    # objetivo = 25 + 0,6 × (60 - 25) = 46. Faltan 26 puntos = 26/100 × 300 / 0,9 = 86,67 mm
    # = 86 667 L en 1000 m² = 288,9 min a 300 L/min → 289
    r = sim()
    assert r.target_pct == 46.0 and r.suggested_minutes == 289
    llegando = sim(minutes=289)
    assert llegando.moisture_after_pct == pytest.approx(46.0, abs=0.3)


def test_si_ya_esta_por_encima_de_lo_comodo_no_hacen_falta_minutos():
    assert sim(moisture_before=50).suggested_minutes == 0


def test_mas_minutos_mas_litros_y_mas_humedad_nunca_menos():
    previos = None
    for minutos in (1, 5, 30, 120, 600):
        r = sim(minutes=minutos)
        if previos:
            assert r.liters > previos.liters and r.moisture_after_pct >= previos.moisture_after_pct
        previos = r


def test_la_humedad_no_pasa_de_100_y_avisa_de_saturacion():
    r = sim(minutes=600, area_m2=100)
    assert r.moisture_after_pct == 100.0
    assert any("saturación" in w for w in r.warnings) and any("regando de más" in w for w in r.warnings)


def test_avisa_si_se_pasa_del_maximo_del_sensor():
    r = sim(minutes=400, area_m2=1000)  # 120 mm → +36 puntos: 20 → 56... y con 500 min pasa de 60
    assert not any("regando de más" in w for w in r.warnings)
    assert any("regando de más" in w for w in sim(minutes=500, area_m2=1000).warnings)


def test_el_agua_que_queda_y_si_alcanza():
    r = sim(minutes=100, available_l=50000, capacity_l=50000)  # 30 000 L
    assert r.enough_water and r.tank_after_l == 20000 and r.tank_after_pct == 40.0
    corto = sim(minutes=100, available_l=10000, capacity_l=50000)
    assert not corto.enough_water and corto.tank_after_l == 0 and any("No hay agua" in w for w in corto.warnings)


def test_sin_lectura_de_humedad_solo_se_calcula_el_agua():
    r = sim(moisture_before=None)
    assert r.liters == 3000 and r.moisture_after_pct is None and r.suggested_minutes is None
    assert any("Sin lectura" in w for w in r.warnings)


def test_sin_umbrales_no_hay_objetivo_pero_si_humedad_estimada():
    r = sim(threshold_low=None, threshold_high=None)
    assert r.target_pct is None and r.suggested_minutes is None and r.moisture_after_pct is not None


def test_otro_caudal_y_datos_imposibles():
    assert sim(flow_l_min=100).liters == 1000
    for malo in (dict(minutes=0), dict(minutes=-5), dict(minutes=MAX_MINUTES + 1), dict(area_m2=0),
                 dict(area_m2=-3), dict(flow_l_min=0)):
        with pytest.raises(ValueError):
            sim(**malo)


def test_sin_capacidad_de_deposito_no_hay_porcentaje():
    assert sim(capacity_l=0, available_l=0).tank_after_pct is None


# ---------------------------------------------------------------- la ruta

client = TestClient(api)
KEY = {"X-API-Key": "demo-ingest-key"}


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def post_lectura(sensor, value):
    when = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    assert client.post(f"/api/sensors/{sensor}/data", json={"value": value, "timestamp": when}, headers=KEY).status_code == 200


def zona(nombre="Tomates", ancho=100, alto=10, tipo="crop"):
    body = {"name": nombre, "type": tipo, "crop": "tomate" if tipo == "crop" else None,
            "boundary": rectangle(36.7, -3.4, ancho, alto).model_dump()}
    r = client.post("/api/parcels/3/zones", json=body, headers=auth())
    assert r.status_code == 201
    return r.json()["id"]


def simular(**body):
    return client.post("/api/parcels/3/irrigation/simulate", json=body, headers=auth("lector"))


@pytest.fixture
def finca(api_db):
    """Finca 3 con una zona de 1000 m², su sensor de suelo dentro, y el depósito al 80 %."""
    zid = zona()
    client.patch("/api/sensors/h003", json={"latitude": 36.7, "longitude": -3.4}, headers=auth("tecnico"))
    post_lectura("h003", 20)
    post_lectura("d003", 80)
    return zid


def test_la_ruta_simula_con_datos_reales_de_la_finca(finca):
    r = simular(minutes=10, zone_id=finca)
    assert r.status_code == 200
    d = r.json()
    assert d["liters"] == 3000 and d["mm"] == 3.0 and d["area_m2"] == pytest.approx(1000, rel=0.02)
    assert d["zone_name"] == "Tomates" and d["zone_id"] == finca
    assert d["moisture_before_pct"] == 20 and d["moisture_after_pct"] > 20
    assert d["available_l"] == 24000 and d["tank_after_l"] == 21000 and d["enough_water"] is True
    assert d["estimate"] is True and d["assumptions"]["flow_l_min"] == DEFAULT_FLOW_L_MIN
    assert d["target_pct"] == 46.0 and d["suggested_minutes"] > 0


def test_sin_zona_se_simulan_todas_las_de_cultivo_y_no_cuenta_la_que_no_es_de_cultivo(finca):
    zona("Otra", ancho=100, alto=10)
    zona("Camino", ancho=50, alto=50, tipo="no_crop")
    d = simular(minutes=10).json()
    assert d["zone_id"] is None and d["zone_name"] == "Todas las zonas de cultivo"
    assert d["area_m2"] == pytest.approx(2000, rel=0.02) and d["mm"] == pytest.approx(1.5, abs=0.05)


def test_otro_caudal(finca):
    assert simular(minutes=10, flow_l_min=100).json()["liters"] == 1000


def test_errores_de_entrada(finca):
    assert simular(minutes=0).status_code == 422
    assert simular(minutes=-1).status_code == 422
    assert simular(minutes=721).status_code == 422
    assert simular(minutes=10, flow_l_min=0).status_code == 422
    assert simular(minutes="mucho").status_code == 422
    assert simular().status_code == 422
    assert client.post("/api/parcels/3/irrigation/simulate", content='{"minutes": NaN}',
                       headers={**auth("lector"), "Content-Type": "application/json"}).status_code == 422
    assert simular(minutes=10, zone_id=9999).status_code == 404
    # una zona que no es de cultivo no se riega
    camino = zona("Camino", tipo="no_crop")
    assert simular(minutes=10, zone_id=camino).status_code == 404


def test_una_zona_de_otra_parcela_no_vale(finca):
    otra = client.post("/api/parcels/1/zones", json={"name": "Z", "type": "crop", "crop": "mango",
                       "boundary": rectangle(36.7, -3.4, 50, 50).model_dump()}, headers=auth()).json()["id"]
    assert simular(minutes=10, zone_id=otra).status_code == 404


def test_sin_zonas_de_cultivo_dice_que_no_hay_nada_que_regar(api_db):
    r = simular(minutes=10)
    assert r.status_code == 422 and "zonas de cultivo" in r.json()["detail"]


def test_sin_lecturas_se_calcula_el_agua_y_avisa(api_db):
    zona()
    d = simular(minutes=10).json()
    assert d["liters"] == 3000 and d["moisture_after_pct"] is None
    assert d["available_l"] == 0 and d["enough_water"] is False
    assert any("Sin lectura" in w for w in d["warnings"])


def test_permisos_y_parcelas(api_db):
    zona()
    assert client.post("/api/parcels/3/irrigation/simulate", json={"minutes": 5}).status_code == 401
    for rol in ("lector", "tecnico", "admin"):  # calcular no cambia nada: lo puede usar cualquiera con sesión
        assert client.post("/api/parcels/3/irrigation/simulate", json={"minutes": 5}, headers=auth(rol)).status_code == 200
    assert client.post("/api/parcels/99/irrigation/simulate", json={"minutes": 5}, headers=auth()).status_code == 404
    client.patch("/api/parcels/3", json={"is_active": False}, headers=auth())
    assert simular(minutes=5).status_code == 404
    assert client.post("/api/parcels/3/irrigation/simulate", json={"minutes": 5}, headers=auth("admin")).status_code == 200


def test_simular_no_guarda_nada(finca):
    antes = client.get("/api/parcels/3/water", headers=auth()).json()
    simular(minutes=600, zone_id=finca)
    assert client.get("/api/parcels/3/water", headers=auth()).json() == antes
