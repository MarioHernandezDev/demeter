"""Gemelo de una parcela (fase 4): bancales a partir de los muros, guardado y escena 3D. Sin red.

Terreno sintético de :mod:`tests.gemelo_sintetico`: ladera que sube al norte (25 %) con muros cada
6 m, así que entre bancales vecinos hay 1,5 m.
"""

from __future__ import annotations

import base64

import numpy as np
import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.gemelo import regiones, servicio
from tests import gemelo_sintetico as g
from tests.conftest import al_grupo_demo
from tests.test_gemelo import motor  # noqa: F401  (fixture: IGN sintético y carpetas temporales)

client = TestClient(api)
X, Y = g.X, g.Y
POLY = [[X, Y], [X + 90, Y], [X + 90, Y + 70], [X, Y + 70]]
LINEAS = g.lineas_y(Y + 1, Y + 69)


def muros_utm(margen=2.0):
    return [[[X + margen, y], [X + 90 - margen, y]] for y in LINEAS]


def dem():
    return g.mdt5(X - 40, Y - 40, X + 130, Y + 110)


# ---------------------------------------------------------------------------------- motor
def test_los_muros_parten_la_finca_en_bancales_escalonados():
    gem = regiones.construir(POLY, muros_utm(), dem())
    assert len(gem.bancales) == len(LINEAS) + 1
    cotas = sorted(b.cota_m for b in gem.bancales)
    assert cotas[0] == 0
    saltos = np.diff(cotas)
    assert np.allclose(saltos[1:-1], 1.5, atol=0.05)  # 6 m de bancal × 25 % de pendiente
    assert gem.desnivel_m == pytest.approx(cotas[-1])
    assert all(1.2 <= h <= 1.8 for h in gem.alturas_muros)


def test_los_muros_cortos_se_prolongan_hasta_el_borde():
    # los muros acaban a 10 m del borde: sin prolongarlos no separarían nada
    gem = regiones.construir(POLY, muros_utm(margen=10), dem())
    assert len(gem.bancales) == len(LINEAS) + 1


def test_sin_muros_la_finca_es_un_solo_bancal():
    gem = regiones.construir(POLY, [], dem())
    assert len(gem.bancales) == 1
    assert gem.bancales[0].area_m2 == pytest.approx(90 * 70, rel=0.03)
    assert gem.alturas_muros == []


def test_poligonos_cerrados_y_punto_dentro():
    gem = regiones.construir(POLY, muros_utm(), dem())
    for b in gem.bancales:
        assert b.anillo_utm[0] == b.anillo_utm[-1] and len(b.anillo_utm) >= 4
        x, y = b.punto_utm
        rej = gem.rejilla
        c, r = round((x - rej.x0) / rej.res), round((rej.y1 - y) / rej.res)
        assert gem.etiquetas[r, c] == b.indice


def test_cota_fijada_a_mano():
    abajo = (X + 45, LINEAS[0] - 2)
    gem = regiones.construir(POLY, muros_utm(), dem(), alturas=[(*abajo, 9.0)])
    fijado = [b for b in gem.bancales if b.manual]
    assert len(fijado) == 1 and fijado[0].cota_m == 9.0


def test_superficie_plataformas_y_muros_verticales():
    gem = regiones.construir(POLY, muros_utm(), dem())
    z, et = gem.z, gem.etiquetas
    for b in gem.bancales:  # cada plataforma es plana
        assert np.allclose(z[et == b.indice], b.cota_m)
    muro = (et < 0) & gem.mascara
    assert muro.any() and np.isfinite(z[muro]).all()


# ---------------------------------------------------------------------------------- API
def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def parcela(api_db, motor):  # noqa: F811
    r = client.post("/api/parcels", headers=auth(),
                    json={"name": "Gemelo", "location": "Motril", "crop": "aguacate", "boundary": g.rectangulo(90, 70)})
    assert r.status_code == 201, r.text
    al_grupo_demo(r.json()["id"])  # que la vean también el técnico y el lector
    return r.json()["id"]


def cuerpo(alturas=None):
    return {
        "muros": [{"coordinates": servicio.a_lonlat(m), "origen": "auto"} for m in muros_utm()],
        "alturas": alturas or [],
    }


def test_guardar_terreno_y_leerlo(parcela):
    r = client.put(f"/api/parcels/{parcela}/terreno", json=cuerpo(), headers=auth())
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["muros"]) == len(LINEAS) and len(j["bancales"]) == len(LINEAS) + 1
    assert j["desnivel_m"] > 15
    assert all(m["origen"] == "auto" and m["altura_m"] > 1 for m in j["muros"])
    # guardado como elementos del terreno
    tipos = [e["type"] for e in client.get(f"/api/parcels/{parcela}/terrain", headers=auth("lector")).json()["elements"]]
    assert tipos.count("wall") == len(LINEAS) and tipos.count("terrace") == len(LINEAS) + 1
    leido = client.get(f"/api/parcels/{parcela}/gemelo", headers=auth("lector")).json()
    assert len(leido["muros"]) == len(LINEAS) and len(leido["bancales"]) == len(LINEAS) + 1
    assert leido["desnivel_m"] == pytest.approx(j["desnivel_m"], abs=0.01)


def test_guardar_otra_vez_sustituye_el_gemelo(parcela):
    client.put(f"/api/parcels/{parcela}/terreno", json=cuerpo(), headers=auth())
    r = client.put(f"/api/parcels/{parcela}/terreno", json={"muros": []}, headers=auth())
    assert r.status_code == 200 and len(r.json()["bancales"]) == 1
    tipos = [e["type"] for e in client.get(f"/api/parcels/{parcela}/terrain", headers=auth()).json()["elements"]]
    assert tipos.count("wall") == 0 and tipos.count("terrace") == 1


def test_la_cota_a_mano_se_conserva_en_la_escena(parcela):
    j = client.put(f"/api/parcels/{parcela}/terreno", json=cuerpo(), headers=auth()).json()
    abajo = min(j["bancales"], key=lambda b: b["cota_m"])
    r = client.put(f"/api/parcels/{parcela}/terreno", json=cuerpo([{"punto": abajo["punto"], "cota_m": 7.5}]), headers=auth())
    assert [b["cota_m"] for b in r.json()["bancales"] if b["manual"]] == [7.5]
    esc = client.get(f"/api/parcels/{parcela}/gemelo/escena", headers=auth("lector")).json()
    assert [b["cota_m"] for b in esc["bancales"] if b["manual"]] == [7.5]


def test_escena_para_el_3d(parcela):
    client.put(f"/api/parcels/{parcela}/terreno", json=cuerpo(), headers=auth())
    e = client.get(f"/api/parcels/{parcela}/gemelo/escena", headers=auth("lector")).json()
    z = np.frombuffer(base64.b64decode(e["z"]), "<f4").reshape(e["ny"], e["nx"])
    et = np.frombuffer(base64.b64decode(e["etiquetas"]), "<i2").reshape(e["ny"], e["nx"])
    dentro = np.frombuffer(base64.b64decode(e["dentro"]), "u1").reshape(e["ny"], e["nx"])
    assert len(e["bancales"]) == len(LINEAS) + 1 and e["epsg"] == 25830
    assert set(np.unique(et)) == set(range(-1, len(LINEAS) + 1))
    assert dentro.sum() > 0 and z.max() == pytest.approx(e["zmax"])
    assert z[et == 0].mean() > z[et == len(LINEAS)].mean() or z[et == 0].mean() < z[et == len(LINEAS)].mean()


def test_escena_sin_gemelo_guardado_es_un_bancal(parcela):
    e = client.get(f"/api/parcels/{parcela}/gemelo/escena", headers=auth()).json()
    assert len(e["bancales"]) == 1


def test_ortofoto_de_la_escena(parcela):
    r = client.get(f"/api/parcels/{parcela}/gemelo/ortofoto", params={"ancho": 256}, headers=auth("lector"))
    assert r.status_code == 200 and r.headers["content-type"] == "image/jpeg"


def test_permisos_y_errores(parcela):
    assert client.put(f"/api/parcels/{parcela}/terreno", json=cuerpo(), headers=auth("lector")).status_code == 403
    assert client.put(f"/api/parcels/{parcela}/terreno", json=cuerpo()).status_code == 401
    assert client.put("/api/parcels/9999/terreno", json=cuerpo(), headers=auth()).status_code == 404
    corto = {"muros": [{"coordinates": [[-3.5, 36.7]]}]}
    assert client.put(f"/api/parcels/{parcela}/terreno", json=corto, headers=auth()).status_code == 422
    mala_cota = cuerpo([{"punto": [-3.5, 36.7], "cota_m": -1}])
    assert client.put(f"/api/parcels/{parcela}/terreno", json=mala_cota, headers=auth()).status_code == 422
    sin = client.post("/api/parcels", headers=auth(),
                      json={"name": "Sin contorno", "location": "Motril", "crop": "mango", "latitude": 36.75, "longitude": -3.53}).json()
    assert client.put(f"/api/parcels/{sin['id']}/terreno", json=cuerpo(), headers=auth()).status_code == 422
    assert client.get(f"/api/parcels/{sin['id']}/gemelo/escena", headers=auth()).status_code == 422
    assert client.get(f"/api/parcels/{sin['id']}/gemelo", headers=auth()).json() == {"muros": [], "bancales": [], "desnivel_m": 0.0}


def test_parcela_de_baja_no_se_edita(parcela):
    assert client.patch(f"/api/parcels/{parcela}", json={"is_active": False}, headers=auth("admin")).status_code == 200
    assert client.put(f"/api/parcels/{parcela}/terreno", json=cuerpo(), headers=auth("admin")).status_code == 409
