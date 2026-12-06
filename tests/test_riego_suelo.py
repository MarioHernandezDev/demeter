"""El tipo de suelo en el consejo y en el simulador de riego (issue #128).

Con umbrales 25–60 % se riega por debajo de: arcilloso 28,5 %, franco 30,25 % y arenoso 33,75 %.
"""

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.services.irrigation import SUELOS, suelo
from demeter.services.riego_simulacion import simulate
from tests.test_irrigation import consejo, deposito
from tests.test_irrigation import suelo as sensor_suelo
from tests.test_riego_simulacion import zona

# ---------------------------------------------------------------- recomendador


def test_franco_es_el_calculo_de_siempre():
    assert consejo(soil_type="franco") == consejo()
    assert consejo(soil_type="volcanico") == consejo()  # uno desconocido cuenta como franco
    assert suelo(None).nombre == suelo("").nombre == "franco"


def test_arena_riega_antes_y_arcilla_espera_mas():
    # Al 32 %: la arena ya pide agua; el franco y la arcilla, no.
    al_32 = [sensor_suelo("h1", 32.0)]
    assert consejo(sensores=al_32, soil_type="arenoso").action == "irrigate"
    assert consejo(sensores=al_32, soil_type="franco").action == "wait"
    # Al 29 %: el franco riega; la arcilla todavía aguanta.
    al_29 = [sensor_suelo("h1", 29.0)]
    assert consejo(sensores=al_29, soil_type="franco").action == "irrigate"
    assert consejo(sensores=al_29, soil_type="arcilloso").action == "wait"


def test_con_el_mismo_suelo_seco_la_arena_pide_mas_agua_que_la_arcilla():
    litros = {t: consejo(soil_type=t).total_liters for t in SUELOS}
    assert litros["arenoso"] > litros["franco"] > litros["arcilloso"] > 0
    assert litros["arenoso"] == pytest.approx(litros["franco"] * SUELOS["arenoso"].dosis, rel=0.01)


def test_el_resumen_explica_el_suelo_y_los_factores_lo_dicen():
    arena = consejo(soil_type="arenoso")
    assert "arenoso" in arena.summary and arena.factors.soil_type == "arenoso"
    franco = consejo(soil_type="franco")
    assert "Suelo" not in franco.summary and franco.factors.soil_type == "franco"


def test_con_agua_de_red_el_suelo_cuenta_y_no_limita_el_deposito():
    """La issue pide que las fincas con agua de red sigan sin limitarse por el depósito."""
    poco = [deposito(100)]
    red = consejo(depositos=poco, agua_red=True, soil_type="arenoso")
    assert red.action == "irrigate" and red.enough_water and red.total_liters > 100
    assert red.total_liters == pytest.approx(consejo(depositos=[deposito(20000)], soil_type="arenoso").total_liters)
    assert consejo(depositos=poco, soil_type="arenoso").total_liters <= 100  # con depósito, sí se recorta


# ---------------------------------------------------------------- simulador

BASE = dict(minutes=60, area_m2=1000, moisture_before=20, threshold_low=25, threshold_high=60,
            available_l=50000, capacity_l=50000, flow_l_min=300)


def test_simulador_la_arena_sube_menos_la_humedad():
    sube = {t: simulate(**BASE, soil_type=t).moisture_gain_pct for t in SUELOS}
    assert sube["arenoso"] < sube["arcilloso"] < sube["franco"]
    assert simulate(**BASE, soil_type="franco").moisture_gain_pct == simulate(**BASE).moisture_gain_pct


def test_simulador_en_arena_sugiere_mas_minutos():
    minutos = {t: simulate(**BASE, soil_type=t).suggested_minutes for t in SUELOS}
    assert minutos["arenoso"] > minutos["franco"]
    assert simulate(**BASE, soil_type="arenoso").efficiency == SUELOS["arenoso"].eficiencia


# ---------------------------------------------------------------- API

client = TestClient(api)


def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.mark.usefixtures("api_db")
def test_api_tipo_de_suelo_por_defecto_franco_y_se_puede_cambiar():
    assert client.get("/api/parcels/1", headers=auth("lector")).json()["soil_type"] == "franco"
    r = client.patch("/api/parcels/1/soil-type", json={"soil_type": "arenoso"}, headers=auth())
    assert r.status_code == 200, r.text
    assert r.json()["soil_type"] == "arenoso"
    assert client.get("/api/parcels/1", headers=auth("lector")).json()["soil_type"] == "arenoso"
    assert client.patch("/api/parcels/1/soil-type", json={"soil_type": "turba"}, headers=auth()).status_code == 422
    assert client.patch("/api/parcels/1/soil-type", json={"soil_type": "franco"}, headers=auth("lector")).status_code == 403
    assert client.patch("/api/parcels/9999/soil-type", json={"soil_type": "franco"}, headers=auth()).status_code == 404


@pytest.mark.usefixtures("api_db")
def test_api_el_simulador_usa_el_suelo_de_la_finca():
    zona()  # una zona de cultivo en la finca 3 (sin ella no hay nada que simular)
    cuerpo = {"minutes": 30}
    franco = client.post("/api/parcels/3/irrigation/simulate", json=cuerpo, headers=auth()).json()
    client.patch("/api/parcels/3/soil-type", json={"soil_type": "arenoso"}, headers=auth())
    arena = client.post("/api/parcels/3/irrigation/simulate", json=cuerpo, headers=auth()).json()
    assert arena["assumptions"]["efficiency"] == SUELOS["arenoso"].eficiencia
    assert arena["moisture_gain_pct"] < franco["moisture_gain_pct"]
