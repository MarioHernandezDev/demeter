"""Fase 5 del gemelo: compartir correcciones (``POST /api/parcels/{id}/gemelo/ejemplos``) y modelos versionados."""

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from demeter.api.app import api
from demeter.api.gemelo_parcela import MuroGuardar, correcciones
from demeter.db import conexion
from demeter.gemelo import dataset, rutas
from demeter.models import GemeloExample, Task

pytestmark = pytest.mark.usefixtures("datos_ejemplo")
client = TestClient(api)


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def contorno(pid=1):
    return client.get(f"/api/parcels/{pid}", headers=auth()).json()["boundary"]["coordinates"][0]


def cuerpo(consentimiento=True):
    a, b, c = contorno()[:3]
    return {
        "consentimiento": consentimiento, "modelo": "v2",
        "muros_auto": [{"coordinates": [a, b], "conf": .9}, {"coordinates": [b, c], "conf": .4}],
        "muros": [{"coordinates": [a, b], "origen": "auto"}, {"coordinates": [a, c], "origen": "manual"}],
    }


def test_correcciones_cuenta_anadidos_y_borrados():
    m = lambda o: MuroGuardar(coordinates=[[0, 0], [1, 1]], origen=o)  # noqa: E731
    assert correcciones(3, [m("auto"), m("ajustado"), m("manual")]) == (1, 1)
    assert correcciones(0, [m("manual")]) == (1, 0)


def test_sin_consentimiento_422():
    assert client.post("/api/parcels/1/gemelo/ejemplos", json=cuerpo(False), headers=auth()).status_code == 422


def test_sin_ign_se_guardan_las_cifras(monkeypatch):
    def sin_red(_req):
        raise OSError("IGN caído")
    monkeypatch.setattr(dataset, "guardar_ejemplo", sin_red)
    r = client.post("/api/parcels/1/gemelo/ejemplos", json=cuerpo(), headers=auth())
    assert r.status_code == 201, r.text
    d = r.json()
    assert (d["guardado_en_disco"], d["muros_anadidos"], d["muros_borrados"]) == (False, 1, 1)
    with Session(conexion.get_engine()) as s:
        row = s.exec(select(GemeloExample).where(GemeloExample.id == d["id"])).one()
    assert (row.model_version, row.walls_auto, row.walls_final, row.folder) == ("v2", 2, 2, None)


def test_con_ejemplos_y_tareas_la_parcela_se_puede_borrar(monkeypatch):
    monkeypatch.setattr(dataset, "guardar_ejemplo", lambda _r: {"id": "x"})
    assert client.post("/api/parcels/1/gemelo/ejemplos", json=cuerpo(), headers=auth()).status_code == 201
    with Session(conexion.get_engine()) as s:
        s.add(Task(parcel_id=1, title="Podar", due_on=__import__("datetime").date.today(), created_by=1))
        s.commit()
    nombre = client.get("/api/parcels/1", headers=auth()).json()["name"]
    r = client.request("DELETE", "/api/parcels/1", json={"confirm": nombre}, headers=auth())
    assert r.status_code == 204, r.text


def test_modelo_versionado(tmp_path, monkeypatch):
    monkeypatch.setenv("DEMETER_GEMELO_DIR", str(tmp_path))
    monkeypatch.delenv("DEMETER_GEMELO_MODELO", raising=False)
    assert rutas.modelo() == tmp_path / "modelos" / "modelo_rf.joblib"
    (tmp_path / "modelos").mkdir()
    (tmp_path / "modelos" / "activo").write_text("v3\n", encoding="utf-8")
    assert rutas.modelo() == tmp_path / "modelos" / "v3" / "modelo_rf.joblib"
