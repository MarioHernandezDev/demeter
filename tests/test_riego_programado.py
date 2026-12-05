"""Riego programado: crear, listar, marcar hecho o cancelar, y las reglas (horas, solapes, estados)."""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from demeter.api import routes
from demeter.api.app import api
from demeter.api.geo import rectangle
from demeter.db import repositorio as repo
from tests.conftest import al_grupo_demo
from demeter.services import riegos

client = TestClient(api)


@pytest.fixture(autouse=True, params=["bd", "memoria"])
def almacen_limpio(request, monkeypatch, api_db):
    """Cada prueba, con una BD nueva, y **las dos veces**: una con el almacén de verdad (la tabla
    ``irrigations``) y otra con el de memoria. Las reglas viven en la API, así que deben dar lo mismo con
    cualquiera de los dos."""
    store = repo.DbIrrigationStore() if request.param == "bd" else riegos.InMemoryIrrigationStore()
    monkeypatch.setattr(routes, "_irrigation_store", store)
    monkeypatch.setattr(routes, "WS_POLL_SECONDS", 0.05)


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def en(minutos):
    return (datetime.now(timezone.utc) + timedelta(minutes=minutos)).isoformat()


def programar(inicio=60, minutos=30, zona=None, parcela=3, role="tecnico"):
    body = {"start_at": en(inicio), "minutes": minutos, **({"zone_id": zona} if zona else {})}
    return client.post(f"/api/parcels/{parcela}/irrigations", json=body, headers=auth(role))


def hacer_zona(nombre="Tomates", parcela=3, tipo="crop"):
    body = {"name": nombre, "type": tipo, "crop": "tomate" if tipo == "crop" else None,
            "boundary": rectangle(36.7, -3.4, 100, 10).model_dump()}
    return client.post(f"/api/parcels/{parcela}/zones", json=body, headers=auth()).json()["id"]


# ---------------------------------------------------------------- programar


def test_programar_un_riego():
    r = programar(inicio=60, minutos=45)
    assert r.status_code == 201
    p = r.json()
    assert p["id"] == 1 and p["parcel_id"] == 3 and p["zone_id"] is None and p["minutes"] == 45
    assert p["status"] == "programado" and p["is_due"] is False
    assert p["created_by"] == client.get("/api/auth/me", headers=auth("tecnico")).json()["id"]
    assert p["closed_at"] is None and p["closed_by"] is None and p["created_at"]


def test_programar_en_una_zona_de_cultivo():
    zid = hacer_zona()
    assert programar(zona=zid).json()["zone_id"] == zid


def test_zona_que_no_existe_no_es_de_cultivo_o_es_de_otra_parcela_da_404():
    camino = hacer_zona("Camino", tipo="no_crop")
    otra = hacer_zona("Mango", parcela=1)
    for zid in (9999, camino, otra):
        assert programar(zona=zid).status_code == 404


@pytest.mark.parametrize("cuerpo", [
    {"minutes": 30}, {"start_at": "mañana", "minutes": 30}, {"start_at": "2099-01-01T00:00:00Z"},
    {"start_at": "2099-01-01T00:00:00Z", "minutes": 0}, {"start_at": "2099-01-01T00:00:00Z", "minutes": -5},
    {"start_at": "2099-01-01T00:00:00Z", "minutes": 721}, {"start_at": "2099-01-01T00:00:00Z", "minutes": "x"},
])
def test_datos_mal_formados_422(cuerpo):
    assert client.post("/api/parcels/3/irrigations", json=cuerpo, headers=auth("tecnico")).status_code == 422


def test_la_hora_no_puede_haber_pasado_ni_estar_a_mas_de_30_dias():
    assert programar(inicio=-60).status_code == 422
    assert programar(inicio=-3).status_code == 201  # un margen de 5 min por relojes atrasados
    assert programar(inicio=60 * 24 * 31).status_code == 422
    assert programar(inicio=60 * 24 * 29, minutos=10).status_code == 201


def test_una_hora_sin_zona_horaria_se_toma_como_utc():
    sin_zona = (datetime.now(timezone.utc) + timedelta(hours=2)).replace(tzinfo=None).isoformat()
    r = client.post("/api/parcels/3/irrigations", json={"start_at": sin_zona, "minutes": 10}, headers=auth("tecnico"))
    assert r.status_code == 201 and r.json()["start_at"].startswith(sin_zona[:19])


def test_permisos_parcela_inexistente_y_de_baja():
    body = {"start_at": en(60), "minutes": 30}
    assert client.post("/api/parcels/3/irrigations", json=body).status_code == 401
    assert client.post("/api/parcels/3/irrigations", json=body, headers=auth("lector")).status_code == 403
    assert programar(parcela=99).status_code == 404
    client.patch("/api/parcels/3", json={"is_active": False}, headers=auth())
    assert programar(role="tecnico").status_code == 404
    assert programar(role="admin").status_code == 409  # el admin la ve, pero está de baja: no se edita


# ---------------------------------------------------------------- solapes


def test_dos_riegos_que_se_pisan_dan_409_y_dicen_con_cual():
    assert programar(inicio=60, minutos=30).status_code == 201
    r = programar(inicio=75, minutos=30)  # empieza a mitad del primero
    assert r.status_code == 409 and "#1" in r.json()["detail"]
    assert programar(inicio=30, minutos=45).status_code == 409  # acaba a mitad del primero
    assert programar(inicio=70, minutos=5).status_code == 409  # cae dentro
    assert programar(inicio=50, minutos=60).status_code == 409  # lo envuelve


def test_uno_justo_despues_o_justo_antes_no_se_pisa():
    programar(inicio=60, minutos=30)
    assert programar(inicio=91, minutos=30).status_code == 201  # empieza justo después de que acabe el otro
    assert programar(inicio=29, minutos=30).status_code == 201  # acaba justo antes de que empiece el otro


def test_zonas_distintas_no_se_pisan_pero_la_parcela_entera_se_pisa_con_todas():
    a, b = hacer_zona("A"), hacer_zona("B")
    assert programar(inicio=60, zona=a).status_code == 201
    assert programar(inicio=60, zona=b).status_code == 201  # otra zona, a la vez: vale
    assert programar(inicio=60, zona=a).status_code == 409  # la misma zona
    assert programar(inicio=60, zona=None).status_code == 409  # toda la parcela choca con las zonas


def test_un_riego_cancelado_o_hecho_ya_no_cuenta_para_los_solapes():
    pid = programar(inicio=60, minutos=30).json()["id"]
    client.patch(f"/api/irrigations/{pid}", json={"status": "cancelado"}, headers=auth("tecnico"))
    assert programar(inicio=60, minutos=30).status_code == 201


def test_las_parcelas_no_se_mezclan():
    programar(inicio=60, parcela=3)
    assert programar(inicio=60, parcela=1).status_code == 201


# ---------------------------------------------------------------- listar


def test_listar_por_hora_de_inicio_con_total_y_filtro_de_estado():
    programar(inicio=300)
    programar(inicio=100)
    programar(inicio=200)
    r = client.get("/api/parcels/3/irrigations", headers=auth("lector"))
    assert [p["id"] for p in r.json()] == [2, 3, 1] and r.headers["X-Total-Count"] == "3"
    client.patch("/api/irrigations/2", json={"status": "cancelado"}, headers=auth("tecnico"))
    r = client.get("/api/parcels/3/irrigations?status=programado", headers=auth("lector"))
    assert [p["id"] for p in r.json()] == [3, 1] and r.headers["X-Total-Count"] == "2"
    assert [p["id"] for p in client.get("/api/parcels/3/irrigations?status=cancelado", headers=auth()).json()] == [2]
    assert client.get("/api/parcels/3/irrigations?status=otro", headers=auth()).status_code == 422


def test_paginar():
    for i in range(5):
        programar(inicio=100 + i * 100)
    r = client.get("/api/parcels/3/irrigations?limit=2&offset=3", headers=auth())
    assert [p["id"] for p in r.json()] == [4, 5] and r.headers["X-Total-Count"] == "5"
    assert client.get("/api/parcels/3/irrigations?limit=0", headers=auth()).status_code == 422
    assert client.get("/api/parcels/3/irrigations?offset=-1", headers=auth()).status_code == 422


def test_listar_exige_sesion_y_respeta_parcelas_de_baja():
    assert client.get("/api/parcels/3/irrigations").status_code == 401
    assert client.get("/api/parcels/99/irrigations", headers=auth()).status_code == 404
    programar()
    client.patch("/api/parcels/3", json={"is_active": False}, headers=auth())
    assert client.get("/api/parcels/3/irrigations", headers=auth("lector")).status_code == 404
    assert len(client.get("/api/parcels/3/irrigations", headers=auth("admin")).json()) == 1


def test_is_due_es_cierto_cuando_ya_es_la_hora_y_sigue_programado():
    programar(inicio=-2, minutos=10)  # empezó hace 2 min (dentro del margen)
    programar(inicio=120, minutos=10)
    due = {p["id"]: p["is_due"] for p in client.get("/api/parcels/3/irrigations", headers=auth()).json()}
    assert due == {1: True, 2: False}
    client.patch("/api/irrigations/1", json={"status": "hecho"}, headers=auth("tecnico"))
    assert client.get("/api/parcels/3/irrigations?status=hecho", headers=auth()).json()[0]["is_due"] is False


# ---------------------------------------------------------------- cerrar


def test_marcar_hecho_cuando_ya_es_la_hora_guarda_quien_y_cuando():
    programar(inicio=-2)
    r = client.patch("/api/irrigations/1", json={"status": "hecho"}, headers=auth("admin"))
    assert r.status_code == 200
    p = r.json()
    assert p["status"] == "hecho" and p["closed_at"] and p["closed_by"] == client.get("/api/auth/me", headers=auth()).json()["id"]


def test_no_se_puede_marcar_hecho_antes_de_la_hora_pero_si_cancelar():
    programar(inicio=120)
    assert client.patch("/api/irrigations/1", json={"status": "hecho"}, headers=auth("tecnico")).status_code == 409
    assert client.get("/api/parcels/3/irrigations", headers=auth()).json()[0]["status"] == "programado"
    assert client.patch("/api/irrigations/1", json={"status": "cancelado"}, headers=auth("tecnico")).json()["status"] == "cancelado"


def test_un_riego_cerrado_no_se_reabre_ni_se_cierra_otra_vez():
    programar(inicio=-2)
    client.patch("/api/irrigations/1", json={"status": "hecho"}, headers=auth("tecnico"))
    for estado in ("hecho", "cancelado"):
        r = client.patch("/api/irrigations/1", json={"status": estado}, headers=auth("tecnico"))
        assert r.status_code == 409 and "hecho" in r.json()["detail"]


def test_cerrar_permisos_404_y_estados_invalidos():
    programar(inicio=-2)
    assert client.patch("/api/irrigations/1", json={"status": "hecho"}).status_code == 401
    assert client.patch("/api/irrigations/1", json={"status": "hecho"}, headers=auth("lector")).status_code == 403
    assert client.patch("/api/irrigations/99", json={"status": "hecho"}, headers=auth()).status_code == 404
    for malo in ({"status": "programado"}, {"status": "borrado"}, {}):
        assert client.patch("/api/irrigations/1", json=malo, headers=auth()).status_code == 422


def test_no_se_cierra_un_riego_de_una_parcela_de_baja():
    programar(inicio=-2)
    client.patch("/api/parcels/3", json={"is_active": False}, headers=auth())
    assert client.patch("/api/irrigations/1", json={"status": "hecho"}, headers=auth("tecnico")).status_code == 404
    assert client.patch("/api/irrigations/1", json={"status": "hecho"}, headers=auth("admin")).status_code == 409


# ---------------------------------------------------------------- avisos por WebSocket


def ws(parcela=3, role="lector"):
    tok = auth(role)["Authorization"].split()[1]
    return client.websocket_connect(f"/api/ws/parcels/{parcela}?token={tok}")


def test_programar_y_cerrar_avisan_a_quien_escucha_la_parcela():
    with ws(3) as c, ws(1) as otra:
        c.receive_json(), otra.receive_json()
        programar(inicio=-2)
        creado = c.receive_json()
        assert creado["type"] == "irrigation" and creado["parcel_id"] == 3
        assert creado["data"]["status"] == "programado" and creado["data"]["is_due"] is True
        client.patch("/api/irrigations/1", json={"status": "hecho"}, headers=auth("tecnico"))
        cerrado = c.receive_json()
        assert cerrado["type"] == "irrigation" and cerrado["data"]["status"] == "hecho"
        otra.send_text("ping")
        assert otra.receive_json() == {"type": "pong"}  # la otra parcela no recibió nada


# ---------------------------------------------------------------- el almacén en sí


def test_el_almacen_en_memoria_cumple_la_interfaz_y_no_comparte_objetos():
    store = riegos.InMemoryIrrigationStore()
    t0 = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)
    a = store.create(1, None, t0, 30, created_by=7)
    b = store.create(1, 5, t0 - timedelta(hours=1), 10, created_by=7)
    assert (a.id, b.id) == (1, 2) and a.status == "programado"
    plans, total = store.list(1)
    assert [p.id for p in plans] == [2, 1] and total == 2
    assert store.list(2) == ([], 0) and store.get(99) is None and store.close(99, "hecho", t0, 7) is None
    a.minutes = 999  # tocar la copia que devolvió no cambia lo guardado
    assert store.get(1).minutes == 30
    closed = store.close(1, "cancelado", t0, 8)
    assert closed.status == "cancelado" and closed.closed_by == 8 and store.list(1, status="programado")[1] == 1


def test_overlapping_con_intervalos_semiabiertos():
    store = riegos.InMemoryIrrigationStore()
    t0 = datetime(2026, 12, 1, 6, 0, tzinfo=timezone.utc)
    p = store.create(1, 5, t0, 30, created_by=1)
    assert riegos.ends_at(p) == t0 + timedelta(minutes=30)
    assert riegos.overlapping([p], 5, t0 + timedelta(minutes=30), 10) == []  # justo al acabar
    assert riegos.overlapping([p], 5, t0 - timedelta(minutes=10), 10) == []  # justo antes de empezar
    assert riegos.overlapping([p], 5, t0 + timedelta(minutes=29), 10) == [p]
    assert riegos.overlapping([p], 6, t0, 30) == []  # otra zona
    assert riegos.overlapping([p], None, t0, 30) == [p]  # toda la parcela


# ---------------------------------------------------------------- con la tabla de verdad


def test_el_almacen_por_defecto_de_la_api_es_el_de_la_base_de_datos():
    import inspect

    # los fixtures lo cambian en cada prueba: se mira lo que dice el código del módulo
    assert "_irrigation_store: riegos.IrrigationStore = repo.DbIrrigationStore()" in inspect.getsource(routes)


def test_quien_programo_un_riego_no_se_puede_eliminar_pero_si_dar_de_baja(almacen_limpio):
    if not isinstance(routes._irrigation_store, repo.DbIrrigationStore):
        pytest.skip("solo con la tabla: el almacén de memoria no impide borrar usuarios")
    body = {"username": "regante", "email": "regante@correo.es", "password": "una-clave-larga", "role": "tecnico"}
    assert client.post("/api/users", json=body, headers=auth()).status_code == 201
    al_grupo_demo(username="regante")
    tok = client.post("/api/auth/login", json={"username": "regante", "password": "una-clave-larga"}).json()["access_token"]
    plan = client.post("/api/parcels/3/irrigations", json={"start_at": en(60), "minutes": 30},
                       headers={"Authorization": f"Bearer {tok}"})
    assert plan.status_code == 201
    uid = next(u["id"] for u in client.get("/api/users", headers=auth()).json() if u["username"] == "regante")
    r = client.delete(f"/api/users/{uid}", headers=auth())
    assert r.status_code == 409 and "riego" in r.json()["detail"] and "baja" in r.json()["detail"]
    assert client.patch(f"/api/users/{uid}", json={"is_active": False}, headers=auth()).status_code == 200  # la baja sí
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tok}"}).status_code == 401
    assert client.get("/api/parcels/3/irrigations", headers=auth()).json()[0]["created_by"] == uid  # el riego sigue ahí


def test_si_el_usuario_o_la_parcela_desaparecen_a_mitad_el_guardado_da_404(monkeypatch, almacen_limpio):
    if not isinstance(routes._irrigation_store, repo.DbIrrigationStore):
        pytest.skip("solo la tabla lanza NotFoundError")

    def falla(*args, **kwargs):
        raise repo.NotFoundError("La zona 9 no existe en la parcela 3")

    monkeypatch.setattr(routes._irrigation_store, "create", falla)
    r = programar()
    assert r.status_code == 404 and "zona 9" in r.json()["detail"]
