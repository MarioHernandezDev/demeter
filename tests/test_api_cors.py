"""CORS opcional: una web servida desde otro origen (la app del móvil como PWA) puede llamar a la API.

Se prueba sobre una API de mentira para no depender del entorno: la real solo lo activa con
``DEMETER_CORS_ORIGINS``.
"""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from demeter.api.app import activar_cors, api, origenes_cors

ORIGEN = "http://10.42.0.1:8080"


def _api_de_prueba(valor):
    app = FastAPI()

    @app.post("/api/sensors/{sensor_id}/data")
    def ingesta(sensor_id: str):
        return {"ok": True}

    return app, activar_cors(app, valor)


def _preflight(client, origen=ORIGEN):
    return client.options(
        "/api/sensors/h001/data",
        headers={
            "Origin": origen,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "x-api-key,content-type",
        },
    )


def test_la_lista_se_lee_con_comas_espacios_y_barras():
    assert origenes_cors(None) == [] and origenes_cors("") == [] and origenes_cors(" , ") == []
    assert origenes_cors(" http://a.es/ , http://b.es:8080 ") == ["http://a.es", "http://b.es:8080"]
    assert origenes_cors("*") == ["*"]


def test_sin_variable_no_se_activa_y_el_navegador_no_recibe_permiso():
    app, activado = _api_de_prueba(None)
    assert activado is False
    r = _preflight(TestClient(app))
    assert "access-control-allow-origin" not in r.headers


def test_la_api_real_no_trae_cors_por_defecto(monkeypatch):
    # el entorno de pruebas no define DEMETER_CORS_ORIGINS: la API real no debe responder a un origen ajeno
    r = _preflight(TestClient(api))
    assert "access-control-allow-origin" not in r.headers


def test_con_la_variable_el_origen_permitido_puede_mandar_la_clave_de_ingesta():
    app, activado = _api_de_prueba(ORIGEN)
    assert activado is True
    c = TestClient(app)
    r = _preflight(c)
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == ORIGEN
    assert "x-api-key" in r.headers["access-control-allow-headers"].lower()
    # y la respuesta real también lleva la cabecera, o el navegador la descartaría
    r = c.post("/api/sensors/h001/data", headers={"Origin": ORIGEN})
    assert r.headers["access-control-allow-origin"] == ORIGEN


def test_un_origen_que_no_esta_en_la_lista_no_recibe_permiso():
    app, _ = _api_de_prueba(ORIGEN)
    r = _preflight(TestClient(app), origen="http://otra-web.example")
    assert "access-control-allow-origin" not in r.headers


def test_no_se_permiten_credenciales():
    app, _ = _api_de_prueba("*")
    r = _preflight(TestClient(app), origen="http://cualquiera.example")
    assert r.headers["access-control-allow-origin"] == "*"
    assert "access-control-allow-credentials" not in r.headers
