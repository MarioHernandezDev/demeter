"""Detección de árboles en la ortofoto (fase 7b): copas sintéticas sobre suelo claro, sin red."""

import numpy as np
import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.gemelo import arboles, deteccion, servicio
from tests import gemelo_sintetico as g
from tests.test_gemelo import motor  # noqa: F401  (IGN sintético y carpetas temporales)

client = TestClient(api)
SUELO = (0.62, 0.52, 0.40)
COPA = (0.16, 0.32, 0.12)
PASO_X, PASO_Y = 6.0, 5.0  # marco de los árboles sintéticos (m)
RADIO = 2.0


def finca(x0, y0, x1, y1, px=arboles.PX, camino=True):
    """Ortofoto de suelo claro con una copa cada PASO_X × PASO_Y m (en UTM absolutas) y un camino oscuro."""
    w, h = round((x1 - x0) / px), round((y1 - y0) / px)
    xs = x0 + (np.arange(w) + 0.5) * px
    ys = y1 - (np.arange(h) + 0.5) * px
    X, Y = np.meshgrid(xs, ys)
    rng = np.random.default_rng(3)
    img = np.empty((h, w, 3), np.float32)
    img[:] = SUELO
    img += rng.normal(0, 0.02, img.shape).astype(np.float32)
    dx = (X % PASO_X) - PASO_X / 2
    dy = (Y % PASO_Y) - PASO_Y / 2
    copa = np.hypot(dx, dy) < RADIO
    img[copa] = COPA
    if camino:  # camino de tierra oscura (no verde): no es un árbol
        img[(np.abs(Y - (y0 + y1) / 2) < 1.2)] = (0.36, 0.30, 0.24)
    return np.clip(img, 0, 1)


def centros(x0, y0, x1, y1, margen=RADIO):
    cx = np.arange(np.floor(x0 / PASO_X) - 1, np.ceil(x1 / PASO_X) + 1) * PASO_X + PASO_X / 2
    cy = np.arange(np.floor(y0 / PASO_Y) - 1, np.ceil(y1 / PASO_Y) + 1) * PASO_Y + PASO_Y / 2
    return [(x, y) for x in cx for y in cy if x0 + margen < x < x1 - margen and y0 + margen < y < y1 - margen]


def test_una_copa_un_arbol():
    x0, y0, x1, y1 = g.X, g.Y, g.X + 60, g.Y + 40
    img = finca(x0, y0, x1, y1, camino=False)
    copas = arboles.detectar(img)
    reales = centros(x0, y0, x1, y1)  # copas enteras
    tocan = centros(x0, y0, x1, y1, margen=-RADIO)  # y las que asoman por el borde
    assert len(reales) <= len(copas) <= len(tocan), (len(copas), len(reales), len(tocan))
    reales = tocan
    puntos = [(x0 + (c + 0.5) * arboles.PX, y1 - (f + 0.5) * arboles.PX) for f, c, _ in copas]
    cerca = [min(np.hypot(px - x, py - y) for x, y in reales) for px, py in puntos]
    assert np.median(cerca) < 0.6 and max(cerca) < 2.5  # en el centro de la copa
    assert all(0 < conf <= 1 for _, _, conf in copas)


def test_el_camino_no_cuenta_como_arbol():
    x0, y0, x1, y1 = g.X, g.Y, g.X + 60, g.Y + 40
    copas = arboles.detectar(finca(x0, y0, x1, y1))
    yc = (y0 + y1) / 2
    filas = [y1 - (f + 0.5) * arboles.PX for f, _, _ in copas]
    assert not any(abs(y - yc) < 0.5 for y in filas)


def test_solo_dentro_de_la_mascara():
    x0, y0, x1, y1 = g.X, g.Y, g.X + 60, g.Y + 40
    img = finca(x0, y0, x1, y1, camino=False)
    mascara = np.zeros(img.shape[:2], bool)
    mascara[:, : img.shape[1] // 2] = True  # solo la mitad oeste
    copas = arboles.detectar(img, mascara)
    assert copas and all(c < img.shape[1] // 2 for _, c, _ in copas)


def test_suelo_desnudo_sin_arboles():
    img = np.full((160, 240, 3), SUELO, np.float32)
    assert arboles.detectar(img) == []


def test_separacion_minima():
    x0, y0, x1, y1 = g.X, g.Y, g.X + 60, g.Y + 40
    copas = arboles.detectar(finca(x0, y0, x1, y1, camino=False), separacion_m=8.0)
    pts = np.array([(f, c) for f, c, _ in copas], float) * arboles.PX
    d = np.hypot(*(pts[:, None, :] - pts[None, :, :]).transpose(2, 0, 1))
    np.fill_diagonal(d, np.inf)
    assert d.min() >= 8.0 / 2  # con el filtro de máximos, nunca dos picos dentro de la misma ventana


# ---------------------------------------------------------------------------------- servicio y API
@pytest.fixture
def ortofoto_con_arboles(motor, monkeypatch):  # noqa: F811
    monkeypatch.setattr(deteccion, "_ortho_red", lambda x0, y0, x1, y1, px=0.25: finca(x0, y0, x1, y1, px))
    return motor


def test_servicio_devuelve_lonlat_dentro_del_contorno(ortofoto_con_arboles):
    b = g.rectangulo(60, 40)
    r = servicio.detectar_arboles(b)
    assert len(r["arboles"]) >= 0.8 * len(centros(g.X, g.Y, g.X + 60, g.Y + 40))
    ring = b["coordinates"][0]
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    assert all(min(lons) <= a["coordinates"][0] <= max(lons) and min(lats) <= a["coordinates"][1] <= max(lats) for a in r["arboles"])
    confs = [a["conf"] for a in r["arboles"]]
    assert confs == sorted(confs, reverse=True)  # de más a menos seguros


def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_api_arboles(api_db, ortofoto_con_arboles):
    b = {"boundary": g.rectangulo(60, 40)}
    r = client.post("/api/gemelo/arboles", json=b, headers=auth())
    assert r.status_code == 200, r.text
    assert len(r.json()["arboles"]) > 20
    assert client.post("/api/gemelo/arboles", json=b, headers=auth("lector")).status_code == 200  # solo calcula: vale con sesión
    assert client.post("/api/gemelo/arboles", json={"boundary": g.rectangulo(600, 40)}, headers=auth()).status_code == 422
    assert client.post("/api/gemelo/arboles", json={**b, "separacion_m": 0.5}, headers=auth()).status_code == 422
