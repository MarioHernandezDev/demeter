"""Detección de árboles en segundo plano: ``job_id``, estado y WebSocket de progreso."""

import time

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.gemelo import servicio

pytestmark = pytest.mark.usefixtures("datos_ejemplo")
client = TestClient(api)
CONTORNO = {"type": "Polygon", "coordinates": [[[-3.69, 36.73], [-3.689, 36.73], [-3.689, 36.731], [-3.69, 36.731], [-3.69, 36.73]]]}


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return r.json()["access_token"]


def esperar(job, token):
    for _ in range(100):
        t = client.get(f"/api/gemelo/trabajos/{job}", headers={"Authorization": f"Bearer {token}"}).json()
        if t["estado"] != "en_curso":
            return t
        time.sleep(0.02)
    raise AssertionError("no terminó")


def test_lanza_avisa_del_progreso_y_termina(monkeypatch):
    def falso(boundary, sep, progreso):
        progreso("Buscando las copas", 0.6)
        return {"arboles": [{"coordinates": [-3.6895, 36.7305], "conf": 0.8}], "segundos": 0.1}
    monkeypatch.setattr(servicio, "detectar_arboles", falso)
    token = auth()
    r = client.post("/api/gemelo/arboles/trabajos", json={"boundary": CONTORNO}, headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 202, r.text
    job = r.json()["job_id"]
    t = esperar(job, token)
    assert t["estado"] == "listo" and t["progreso"] == 1 and len(t["resultado"]["arboles"]) == 1
    # otra persona no lo ve
    assert client.get(f"/api/gemelo/trabajos/{job}", headers={"Authorization": f"Bearer {auth('tecnico')}"}).status_code == 404
    with client.websocket_connect(f"/api/gemelo/trabajos/{job}/ws?token={token}") as ws:
        assert ws.receive_json()["estado"] == "listo"


def test_un_error_del_ign_llega_como_texto(monkeypatch):
    def caido(boundary, sep, progreso):
        raise servicio.ServicioIGN("El IGN no responde")
    monkeypatch.setattr(servicio, "detectar_arboles", caido)
    token = auth()
    job = client.post("/api/gemelo/arboles/trabajos", json={"boundary": CONTORNO}, headers={"Authorization": f"Bearer {token}"}).json()["job_id"]
    t = esperar(job, token)
    assert (t["estado"], t["error"]) == ("error", "El IGN no responde")
