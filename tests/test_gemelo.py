"""Motor del gemelo digital (``demeter.gemelo``) y ``/api/gemelo/*``, sin red.

Las descargas del IGN se sustituyen por el terreno sintético de :mod:`gemelo_sintetico`: una
ladera con muros cada 6 m. Cada prueba tiene sus propias carpetas (caché, MDT02, modelo).
"""

from __future__ import annotations

import base64
import os
import subprocess
import sys
from pathlib import Path
from urllib.error import URLError

import numpy as np
import pytest
from fastapi.testclient import TestClient

from tests import gemelo_sintetico as g
from demeter.api.app import api
from demeter.gemelo import cache, deteccion, mdt_fino, modelo, servicio

RAIZ = Path(__file__).resolve().parents[1]
client = TestClient(api)


@pytest.fixture
def motor(monkeypatch, tmp_path):
    """Motor aislado: carpetas temporales y el IGN sustituido por el terreno sintético.

    ``motor.red`` cuenta las descargas «de verdad» (las que no salen de la caché)."""
    monkeypatch.setenv("DEMETER_GEMELO_DIR", str(tmp_path / "gemelo"))
    monkeypatch.delenv("DEMETER_GEMELO_CACHE", raising=False)
    monkeypatch.delenv("DEMETER_GEMELO_SIN_CACHE", raising=False)
    monkeypatch.setattr(deteccion, "_PARAMS_FILE", tmp_path / "params.json")
    monkeypatch.setattr(modelo, "MODELO_PATH", tmp_path / "modelo_rf.joblib")
    monkeypatch.setattr(mdt_fino, "CARPETA", tmp_path / "mdt02")

    class Red:
        orto = 0
        mdt = 0

    def orto(*a, **k):
        Red.orto += 1
        return g.ortofoto(*a, **k)

    def mdt(*a):
        Red.mdt += 1
        return g.mdt5(*a)

    monkeypatch.setattr(deteccion, "_ortho_red", orto)
    monkeypatch.setattr(deteccion, "_mdt_red", mdt)
    Red.tmp = tmp_path
    return Red


@pytest.fixture
def con_mdt02(motor):
    g.escribir_mdt02(motor.tmp / "mdt02")
    return motor


def utm_medio_y(coords) -> float:
    return float(np.mean([p[1] for p in servicio.a_utm(coords)]))


# ---------------------------------------------------------------------------------- coordenadas
def test_ida_y_vuelta_lonlat_utm_al_centimetro():
    pts = [[-3.53, 36.7585], [-3.5, 36.8], [-4.1, 37.2]]
    vuelta = servicio.a_lonlat(servicio.a_utm(pts))
    for a, b in zip(pts, vuelta):
        assert a == pytest.approx(b, abs=1e-7)  # ~1 cm
    x, y = servicio.a_utm([[-3.53, 36.7585]])[0]
    assert 440_000 < x < 460_000 and 4_060_000 < y < 4_075_000  # Motril en UTM 30N


def test_zona_con_margen_y_contorno_en_utm():
    bbox, poly = servicio.zona(g.rectangulo(90, 70))
    assert len(poly) == 4  # sin el punto de cierre
    assert bbox[2] - bbox[0] == pytest.approx(90 + 2 * servicio.MARGEN_M, abs=0.05)
    assert bbox[3] - bbox[1] == pytest.approx(70 + 2 * servicio.MARGEN_M, abs=0.05)


def test_zona_demasiado_grande():
    with pytest.raises(servicio.ZonaGrande, match="450"):
        servicio.zona(g.rectangulo(500, 100))


@pytest.mark.parametrize("malo", [
    {"type": "Point", "coordinates": [0, 0]},
    {"type": "Polygon", "coordinates": [[[-3.5, 36.7], [-3.49, 36.7], [-3.5, 36.7]]]},
])
def test_contornos_no_validos(malo):
    with pytest.raises(ValueError):
        servicio.zona(malo)


def test_caja_lonlat_valida_el_orden():
    with pytest.raises(ValueError):
        servicio.caja_lonlat(36.8, -3.5, 36.7, -3.4)


# ---------------------------------------------------------------------------------- detección
def test_detecta_los_muros_del_terreno(motor):
    r = servicio.detectar(g.rectangulo(90, 70))
    esperadas = g.lineas_y(g.Y + 1, g.Y + 69)  # las de dentro (las del borde pueden salir o no)
    ys = sorted(utm_medio_y(m["coordinates"]) for m in r["muros"])
    assert len(esperadas) <= len(ys) <= len(esperadas) + 2
    for y in esperadas:  # cada muro real tiene uno detectado a menos de 1 m
        assert min(abs(y - d) for d in ys) < 1.0, y
    for m in r["muros"]:  # paralelos a las curvas de nivel y de lado a lado
        u = servicio.a_utm(m["coordinates"])
        assert max(p[1] for p in u) - min(p[1] for p in u) < 1.0
        assert max(p[0] for p in u) - min(p[0] for p in u) > 80
        assert 0 <= m["conf"] <= 1
    assert r["fuente"] == "orto" and r["modelo"] is None


def test_la_segunda_deteccion_sale_de_la_cache(motor):
    b = g.rectangulo(60, 40)
    primera = servicio.detectar(b)
    assert (motor.orto, motor.mdt) == (1, 1)
    segunda = servicio.detectar(b)
    assert (motor.orto, motor.mdt) == (1, 1)  # sin volver a «descargar»
    assert primera["muros"] == segunda["muros"]
    nombres = sorted(p.name.split("-")[0] for p in (motor.tmp / "gemelo" / "cache").iterdir())
    assert nombres == ["mdt", "orto"]


def test_sin_cache_siempre_descarga(motor, monkeypatch):
    monkeypatch.setenv("DEMETER_GEMELO_SIN_CACHE", "1")
    b = g.rectangulo(40, 30)
    servicio.detectar(b)
    servicio.detectar(b)
    assert motor.orto == 2
    assert not (motor.tmp / "gemelo" / "cache").exists()


def test_la_cache_se_poda_por_lo_mas_antiguo(motor):
    d = motor.tmp / "gemelo" / "cache"
    d.mkdir(parents=True)
    for i in range(4):
        p = d / f"orto-{i}.png"
        p.write_bytes(b"x" * 400_000)
        os.utime(p, (1_000 + i, 1_000 + i))
    assert cache.podar(max_mb=1.0) == 2  # 1,6 MB → quedan 2 de 400 kB
    assert sorted(p.name for p in d.iterdir()) == ["orto-2.png", "orto-3.png"]


def test_un_fichero_de_cache_danado_se_vuelve_a_descargar(motor):
    b = g.rectangulo(40, 30)
    servicio.detectar(b)
    for p in (motor.tmp / "gemelo" / "cache").iterdir():
        p.write_bytes(b"roto")
    servicio.detectar(b)
    assert (motor.orto, motor.mdt) == (2, 2)


def test_el_ign_caido_es_un_error_propio(motor, monkeypatch):
    def caido(*a, **k):
        raise URLError("502 Bad Gateway")

    monkeypatch.setattr(deteccion, "_ortho_red", caido)
    with pytest.raises(servicio.ServicioIGN, match="IGN"):
        servicio.detectar(g.rectangulo(40, 30))


def test_ocupado_cuando_no_quedan_turnos(motor, monkeypatch):
    import threading

    monkeypatch.setattr(servicio, "_turnos", threading.BoundedSemaphore(1))
    servicio._turnos.acquire()
    try:
        with pytest.raises(servicio.Ocupado):
            with servicio._Turno(espera_s=0.05):
                pass
    finally:
        servicio._turnos.release()


# ---------------------------------------------------------------------------------- relieve fino
def test_capacidades_sin_y_con_mdt02(motor):
    bbox = servicio.zona(g.rectangulo())[0]
    assert servicio.capacidades(bbox) == {"mdt02": False, "modelo": None, "lado_max_m": servicio.LADO_MAX_M, "pendiente_pct": 25.0}
    g.escribir_mdt02(motor.tmp / "mdt02")
    assert servicio.capacidades(bbox)["mdt02"] is True


def test_sin_mdt02_el_relieve_no_esta(motor):
    b = g.rectangulo()
    with pytest.raises(servicio.SinRelieve):
        servicio.detectar(b, "relieve")
    with pytest.raises(servicio.SinRelieve):
        servicio.ajustar(b, [b["coordinates"][0][:2]])
    with pytest.raises(servicio.SinRelieve):
        servicio.relieve_png(*g.caja(b))


def test_el_iman_pega_los_muros_a_la_arista_del_escalon(con_mdt02):
    b = g.rectangulo()
    escalones = g.lineas_y(g.Y + 8, g.Y + 62)
    torcidos = [servicio.a_lonlat([[g.X + 5, y - 1.2], [g.X + 85, y - 1.2]]) for y in escalones]
    r = servicio.ajustar(b, torcidos)
    assert r["sin_escalon"] == 0 and len(r["muros"]) == len(escalones)
    for y, m in zip(escalones, r["muros"]):
        nueva = utm_medio_y(m["coordinates"])
        # la arista superior está justo encima del escalón (la plataforma de arriba empieza ahí)
        assert y - 0.25 <= nueva <= y + 1.75, (y, nueva)
        assert m["movido_m"] > 1


def test_deteccion_solo_con_el_relieve(con_mdt02):
    r = servicio.detectar(g.rectangulo(), "relieve")
    assert r["fuente"] == "relieve" and len(r["muros"]) >= 9


def test_capa_de_escalones_es_un_png(con_mdt02):
    png = servicio.relieve_png(*g.caja(g.rectangulo()))
    assert png[:8] == b"\x89PNG\r\n\x1a\n"


# ---------------------------------------------------------------------------------- 3D
def test_rejilla_mdt_de_5_m_sin_mdt02(motor):
    r = servicio.rejilla_mdt(*g.caja(g.rectangulo()))
    z = np.frombuffer(base64.b64decode(r["datos"]), "<f4").reshape(r["alto"], r["ancho"])
    assert r["fuente"] == "MDT05" and r["celda_m"] == 5.0 and r["epsg"] == 25830
    assert z[0].mean() > z[-1].mean()  # la ladera sube hacia el norte (primera fila = norte)
    assert r["min"] == pytest.approx(float(z.min())) and r["max"] == pytest.approx(float(z.max()))


def test_rejilla_mdt_usa_el_mdt02_si_lo_hay(con_mdt02):
    r = servicio.rejilla_mdt(*g.caja(g.rectangulo()))
    assert r["fuente"] == "MDT02" and r["celda_m"] == 1.0
    assert con_mdt02.mdt == 0  # no hace falta pedir el de 5 m


def test_ortofoto_jpeg_del_ancho_pedido(motor):
    from PIL import Image
    import io

    jpg = servicio.ortofoto_jpeg(*g.caja(g.rectangulo()), ancho=300)
    im = Image.open(io.BytesIO(jpg))
    assert im.format == "JPEG" and abs(im.size[0] - 300) <= 1


# ---------------------------------------------------------------------------------- API
def auth(role="tecnico"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def api_motor(api_db, motor):
    return motor


def caja_q(b):
    s, w, n, e = g.caja(b)
    return {"s": s, "w": w, "n": n, "e": e}


def test_api_detectar(api_motor):
    r = client.post("/api/gemelo/detectar", json={"boundary": g.rectangulo()}, headers=auth())
    assert r.status_code == 200, r.text
    j = r.json()
    assert len(j["muros"]) >= 10 and j["fuente"] == "orto"
    assert all(len(m["coordinates"]) >= 2 for m in j["muros"])


def test_api_detectar_permisos(api_motor):
    b = {"boundary": g.rectangulo(30, 30)}
    assert client.post("/api/gemelo/detectar", json=b).status_code == 401
    # solo calculan (no guardan nada): vale cualquier cuenta con sesión, también un lector
    assert client.post("/api/gemelo/detectar", json=b, headers=auth("lector")).status_code != 403
    assert client.post("/api/gemelo/ajustar", json={**b, "muros": []}, headers=auth("lector")).status_code != 403


def test_api_detectar_errores(api_motor, monkeypatch):
    h = auth()
    grande = client.post("/api/gemelo/detectar", json={"boundary": g.rectangulo(600, 50)}, headers=h)
    assert grande.status_code == 422 and "450" in grande.json()["detail"]
    sin = client.post("/api/gemelo/detectar", json={"boundary": g.rectangulo(), "fuente": "relieve"}, headers=h)
    assert sin.status_code == 409
    mala = client.post("/api/gemelo/detectar", json={"boundary": g.rectangulo(), "fuente": "lidar"}, headers=h)
    assert mala.status_code == 422

    def caido(*a, **k):
        raise URLError("502")

    monkeypatch.setattr(deteccion, "_ortho_red", caido)
    assert client.post("/api/gemelo/detectar", json={"boundary": g.rectangulo(20, 20)}, headers=h).status_code == 502

    def ocupado(*a, **k):
        raise servicio.Ocupado("ocupado")

    monkeypatch.setattr(servicio, "detectar", ocupado)
    assert client.post("/api/gemelo/detectar", json={"boundary": g.rectangulo(20, 20)}, headers=h).status_code == 503


def test_api_ajustar(api_motor):
    b = g.rectangulo()
    muro = servicio.a_lonlat([[g.X + 5, g.Y + 21], [g.X + 85, g.Y + 21]])
    h = auth()
    assert client.post("/api/gemelo/ajustar", json={"boundary": b, "muros": [muro]}, headers=h).status_code == 409
    assert client.post("/api/gemelo/ajustar", json={"boundary": b, "muros": [[muro[0]]]}, headers=h).status_code == 422
    g.escribir_mdt02(api_motor.tmp / "mdt02")
    r = client.post("/api/gemelo/ajustar", json={"boundary": b, "muros": [muro]}, headers=h)
    assert r.status_code == 200 and len(r.json()["muros"]) == 1


def test_api_lecturas_para_cualquier_usuario(api_motor):
    q = caja_q(g.rectangulo())
    h = auth("lector")
    cap = client.get("/api/gemelo/capacidades", params=q, headers=h)
    assert cap.status_code == 200 and cap.json()["mdt02"] is False
    orto = client.get("/api/gemelo/ortofoto", params={**q, "ancho": 256}, headers=h)
    assert orto.status_code == 200 and orto.headers["content-type"] == "image/jpeg"
    assert client.get("/api/gemelo/mdt", params=q, headers=h).json()["fuente"] == "MDT05"
    assert client.get("/api/gemelo/relieve", params=q, headers=h).status_code == 404
    assert client.get("/api/gemelo/capacidades", params=q).status_code == 401


def test_api_caja_no_valida(api_motor):
    q = caja_q(g.rectangulo())
    q["s"], q["n"] = q["n"], q["s"]
    assert client.get("/api/gemelo/capacidades", params=q, headers=auth()).status_code == 422
    lejos = {"s": 36.7, "w": -3.6, "n": 36.8, "e": -3.5}  # ~10 km
    assert client.get("/api/gemelo/ortofoto", params=lejos, headers=auth()).status_code == 422


# ---------------------------------------------------------------------------------- demo
def test_la_demo_usa_el_motor_del_paquete():
    """Los módulos de ``demo/gemelo`` son enlaces al paquete y apuntan a las carpetas de la demo.

    En otro proceso: el enlace fija variables de entorno que no deben llegar al resto de pruebas."""
    codigo = (
        "import sys; sys.path.insert(0, 'demo/gemelo');"
        "import bancales_cv, relieve, dataset_io, modelo, mdt_fino;"
        "from demeter.gemelo import deteccion, dataset;"
        "assert bancales_cv is deteccion and dataset_io is dataset and relieve.cv is deteccion;"
        "assert mdt_fino.CARPETA.parent.name == 'gemelo' and mdt_fino.CARPETA.parent.parent.name == 'demo';"
        "assert dataset_io.DATASET.name == 'dataset' and modelo.MODELO_PATH.name == 'modelo_rf.joblib';"
        "print('ok')"
    )
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("DEMETER_")}
    r = subprocess.run([sys.executable, "-c", codigo], cwd=RAIZ, capture_output=True, text=True, env=entorno, timeout=120)
    assert r.returncode == 0 and r.stdout.strip() == "ok", r.stderr


# ---------------------------------------------------------------------------------- parcela llana (fase 5b)
def test_pendiente_media_de_la_ladera(motor):
    bbox = servicio.zona(g.rectangulo())[0]
    assert servicio.pendiente_media(bbox) == pytest.approx(25.0, abs=0.5)  # el MDT sintético sube un 25 %


def test_pendiente_media_de_una_parcela_llana(motor, monkeypatch):
    def llano(x0, y0, x1, y1):
        z, xll, yll, cs = g.mdt5(x0, y0, x1, y1)
        return np.full_like(z, 120.0), xll, yll, cs

    monkeypatch.setattr(deteccion, "_mdt_red", llano)
    assert servicio.pendiente_media(servicio.zona(g.rectangulo())[0]) == 0.0


def test_sin_ign_la_pendiente_es_none(motor, monkeypatch):
    def caido(*a):
        raise URLError("502")

    monkeypatch.setattr(deteccion, "_mdt_red", caido)
    assert servicio.pendiente_media(servicio.zona(g.rectangulo())[0]) is None
