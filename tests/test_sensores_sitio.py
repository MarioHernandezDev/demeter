"""Fase 9c: dónde poner los sensores (algoritmo en metros, con relieve sintético)."""

import math

import numpy as np
import pytest

from demeter.gemelo import sensores_sitio as ss

X0, Y0 = 450_000.0, 4_066_000.0


def rect(x, y, w, h):
    return np.array([[x, y], [x + w, y], [x + w, y + h], [x, y + h]], float)


def ladera(pendiente=0.25, w=400, h=400, cs=5.0, hondo=None):
    """MDT de una ladera que sube hacia el norte (``pendiente`` m/m), opcionalmente con una hondonada."""
    filas, cols = int(h / cs), int(w / cs)
    ys = Y0 - 50 + (filas - 0.5 - np.arange(filas)) * cs  # de norte a sur
    xs = X0 - 50 + (np.arange(cols) + 0.5) * cs
    gx, gy = np.meshgrid(xs, ys)
    z = 100 + pendiente * (gy - Y0)
    if hondo is not None:
        hx, hy = hondo
        z = z - 4.0 * np.exp(-((gx - hx) ** 2 + (gy - hy) ** 2) / (2 * 12.0 ** 2))
    return ss.Relieve(z, X0 - 50, Y0 - 50 + h, cs)


# ---------------------------------------------------------------- geometría
def test_dentro_y_distancia_al_borde():
    a = rect(0, 0, 10, 10)
    px, py = np.array([5, 15, 0.5]), np.array([5, 5, 5])
    assert list(ss.dentro(px, py, a)) == [True, False, True]
    assert np.allclose(ss.dist_borde(px[:1], py[:1], a), [5.0])
    assert ss.area(a) == 100


def test_relieve_cota_pendiente_y_tpi():
    r = ladera(0.25)
    assert r.cota(X0 + 100, Y0 + 100) == pytest.approx(125.0, abs=0.01)
    gx, gy = r.gradiente(X0 + 100, Y0 + 100)
    assert gx == pytest.approx(0.0, abs=1e-6) and gy == pytest.approx(0.25, abs=1e-6)
    h = ladera(0.0, hondo=(X0 + 100, Y0 + 100))
    assert h.tpi(X0 + 100, Y0 + 100) < -1.0  # hondonada: por debajo de lo que la rodea


def test_muestreo_sin_la_franja_del_borde():
    a = rect(X0, Y0, 100, 60)
    mu = ss.muestrear(a, None)
    assert len(mu.x) > 100 and ss.dentro(mu.x, mu.y, a).all()
    assert mu.borde.min() >= ss.BORDE_M - 1e-9
    estrecha = ss.muestrear(rect(X0, Y0, 6, 40), None)  # más estrecha que dos franjas: se queda lo de dentro
    assert len(estrecha.x) >= 1


# ---------------------------------------------------------------- humedad del suelo
def test_numero_de_sectores_por_area_y_desnivel():
    assert ss.n_sectores("arboles", 4000, 0) == 1
    assert ss.n_sectores("arboles", 12000, 0) == 3
    assert ss.n_sectores("cultivo", 12000, 0) == 5
    assert ss.n_sectores("arboles", 4000, 13) == 3  # ladera: parte alta, media y baja
    assert ss.n_sectores("invernadero", 1500, 13) == 1  # dentro de un invernadero no hay ladera
    assert ss.n_sectores("cultivo", 10 ** 7, 0) == ss.MAX_SUELO_POR_ZONA


def test_en_ladera_los_sensores_se_reparten_por_alturas():
    r = ladera(0.25)
    z = ss.Zona("Árboles", "arboles", rect(X0, Y0, 60, 80))  # 4800 m²; sin la franja del borde, ~16 m de desnivel
    props = [p for p in ss.recomendar([z], r) if p.tipo == "humedad_suelo"]
    assert len(props) == 3  # parte baja, media y alta
    cotas = sorted(p.cota_m for p in props)
    assert cotas[-1] - cotas[0] > 10  # uno abajo, otro arriba, no todos a la misma altura
    assert all(ss.dentro(np.array([p.x]), np.array([p.y]), z.anillo)[0] for p in props)
    assert sum(p.representa_m2 for p in props) == pytest.approx(sum(p.representa_m2 for p in props))
    assert any("Parte baja" in p.motivo for p in props) and any("Parte alta" in p.motivo for p in props)


def test_en_arboles_va_a_60_cm_del_tronco_ladera_abajo():
    r = ladera(0.25)
    z = ss.Zona("Aguacates", "arboles", rect(X0, Y0, 40, 40))
    arboles = [(X0 + 5 + 6 * i, Y0 + 5 + 6 * j) for i in range(6) for j in range(6)]
    p = next(p for p in ss.recomendar([z], r, arboles=arboles) if p.tipo == "humedad_suelo")
    dist = min(math.hypot(p.x - ax, p.y - ay) for ax, ay in arboles)
    assert dist == pytest.approx(ss.DIST_TRONCO_M, abs=1e-6)
    tx, ty = min(arboles, key=lambda a: math.hypot(p.x - a[0], p.y - a[1]))
    assert p.y < ty  # la ladera sube al norte: ladera abajo es al sur
    assert "60 cm del tronco" in p.motivo and "30 cm" in p.colocacion


def test_un_sensor_que_ya_hay_cubre_su_sector():
    z = ss.Zona("Huerta", "cultivo", rect(X0, Y0, 40, 40))
    sin = [p for p in ss.recomendar([z]) if p.tipo == "humedad_suelo"]
    assert len(sin) == 1 and sin[0].ya_hay is None
    con = [p for p in ss.recomendar([z], sensores=[("humedad_suelo", "h007", X0 + 20, Y0 + 20)]) if p.tipo == "humedad_suelo"]
    assert con[0].ya_hay == "h007"


def test_es_determinista():
    r = ladera(0.25)
    z = ss.Zona("Árboles", "arboles", rect(X0, Y0, 120, 90))
    a = [(p.tipo, p.x, p.y) for p in ss.recomendar([z], r)]
    b = [(p.tipo, p.x, p.y) for p in ss.recomendar([z], r)]
    assert a == b


# ---------------------------------------------------------------- aire, invernadero y depósito
def test_temperatura_en_la_hondonada_y_prioridad_por_helada():
    hx, hy = X0 + 70, Y0 + 30
    r = ladera(0.0, hondo=(hx, hy))
    z = ss.Zona("Mangos", "arboles", rect(X0, Y0, 120, 80), cultivo="mango")
    t = next(p for p in ss.recomendar([z], r) if p.tipo == "temperatura")
    assert math.hypot(t.x - hx, t.y - hy) < 8
    assert t.prioridad == "alta" and "hiela" in t.motivo
    olivos = ss.Zona("Olivos", "arboles", rect(X0, Y0, 120, 80), cultivo="olivo")
    assert next(p for p in ss.recomendar([olivos], r) if p.tipo == "temperatura").prioridad == "media"


def test_segunda_temperatura_con_mucho_desnivel():
    r = ladera(0.25)
    z = ss.Zona("Ladera", "arboles", rect(X0, Y0, 60, 120))  # 30 m de desnivel
    ts = [p for p in ss.recomendar([z], r) if p.tipo == "temperatura"]
    assert len(ts) == 2 and abs(ts[0].cota_m - ts[1].cota_m) > 15


def test_invernadero_estacion_en_el_punto_mas_lejos_de_las_paredes():
    z = ss.Zona("Invernadero 1", "invernadero", rect(X0, Y0, 60, 20))
    props = ss.recomendar([z])
    tipos = sorted(p.tipo for p in props)
    assert tipos == ["humedad_ambiente", "humedad_suelo", "luminosidad", "temperatura"]
    t = next(p for p in props if p.tipo == "temperatura")
    assert abs(t.y - (Y0 + 10)) <= 1.5 and 5 < t.x - X0 < 55  # en el eje largo, lejos de las paredes
    con = ss.recomendar([z], sensores=[("temperatura", "t009", X0 + 2, Y0 + 2)])
    assert next(p for p in con if p.tipo == "temperatura").ya_hay == "t009"


def test_deposito_sin_sensor_y_zonas_vacias():
    props = ss.recomendar([], depositos=[("Balsa", X0, Y0)])
    assert [(p.tipo, p.zona, p.prioridad) for p in props] == [("nivel_deposito", "Balsa", "alta")]


def test_tipo_por_cultivo():
    assert ss.tipo_por_cultivo("Aguacate") == "arboles"
    assert ss.tipo_por_cultivo("hortalizas") == "cultivo"
    assert ss.tipo_por_cultivo(None) == "cultivo"
