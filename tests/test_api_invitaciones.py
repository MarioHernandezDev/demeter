"""Invitaciones a un grupo: un admin del grupo reparte un código de un solo uso y quien lo acepta entra con ese rol."""

from datetime import datetime, timedelta, timezone

import bcrypt
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from demeter.api import security
from demeter.api.app import api
from demeter.db import conexion, repositorio as repo
from demeter.models import GroupInvitation
from tests.test_api_aislamiento import _auth, _cuenta, mundo  # noqa: F401  (fixture: Ana lectora y Beto admin de «Cooperativa»)

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)
_HASH = bcrypt.hashpw(b"demo1234", bcrypt.gensalt(rounds=4)).decode("ascii")


def _invitar(mundo, quien="beto", **cuerpo):
    return client.post(f"/api/groups/{mundo['grupo']}/invitations", json=cuerpo, headers=_auth(quien))


def _aceptar(codigo, quien):
    return client.post("/api/invitations/accept", json={"code": codigo}, headers=_auth(quien))


def test_un_admin_invita_y_quien_acepta_entra_con_ese_rol(mundo):
    _cuenta("diego")
    r = _invitar(mundo, role="lector")
    assert r.status_code == 201
    inv = r.json()
    assert inv["role"] == "lector" and inv["code"] in inv["url"] and len(inv["code"]) >= 20
    a = _aceptar(inv["code"], "diego")
    assert a.status_code == 200 and a.json()["mi_rol"] == "lector"
    assert "diego" in [m["username"] for m in a.json()["members"]]
    assert client.get(f"/api/parcels/{mundo['comun']}", headers=_auth("diego")).json()["mi_rol"] == "lector"


def test_el_codigo_vale_una_sola_vez(mundo):
    _cuenta("diego")
    _cuenta("elena")
    codigo = _invitar(mundo).json()["code"]
    assert _aceptar(codigo, "diego").status_code == 200
    assert _aceptar(codigo, "elena").status_code == 404
    assert client.get(f"/api/groups/{mundo['grupo']}/invitations", headers=_auth("beto")).json() == []


def test_solo_un_admin_del_grupo_invita_lista_y_anula(mundo):
    assert _invitar(mundo, quien="ana").status_code == 403  # lectora
    _cuenta("curioso")
    assert _invitar(mundo, quien="curioso").status_code == 404  # no es miembro
    inv = _invitar(mundo).json()
    assert client.get(f"/api/groups/{mundo['grupo']}/invitations", headers=_auth("ana")).status_code == 403
    assert [i["id"] for i in client.get(f"/api/groups/{mundo['grupo']}/invitations", headers=_auth("beto")).json()] == [inv["id"]]
    assert client.delete(f"/api/groups/{mundo['grupo']}/invitations/{inv['id']}", headers=_auth("ana")).status_code == 403
    assert client.delete(f"/api/groups/{mundo['grupo']}/invitations/{inv['id']}", headers=_auth("beto")).status_code == 204
    assert _aceptar(inv["code"], "curioso").status_code == 404  # anulada
    assert client.delete(f"/api/groups/{mundo['grupo']}/invitations/{inv['id']}", headers=_auth("beto")).status_code == 404


def test_una_invitacion_atada_a_un_correo_solo_la_acepta_esa_cuenta(mundo):
    _cuenta("diego")
    _cuenta("elena")
    inv = _invitar(mundo, role="tecnico", email="Diego@Example.com").json()
    assert inv["email"] == "diego@example.com"
    assert _aceptar(inv["code"], "elena").status_code == 404  # otro correo: no se dice por qué
    assert _aceptar(inv["code"], "diego").status_code == 200


def test_caducada_codigo_inventado_y_ya_miembro(mundo):
    _cuenta("diego")
    inv = _invitar(mundo).json()
    with Session(conexion.get_engine()) as s:
        fila = s.get(GroupInvitation, inv["id"])
        fila.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        s.add(fila)
        s.commit()
    assert _aceptar(inv["code"], "diego").status_code == 404
    assert _aceptar("inventado", "diego").status_code == 404
    nueva = _invitar(mundo).json()
    assert _aceptar(nueva["code"], "ana").status_code == 409  # Ana ya está
    assert _aceptar(nueva["code"], "diego").status_code == 200  # y la invitación no se gastó


def test_sin_sesion_401_y_rol_invalido_422(mundo):
    assert client.post("/api/invitations/accept", json={"code": "x"}).status_code == 401
    assert _invitar(mundo, role="dueño").status_code == 422
    assert _invitar(mundo, email="sin-arroba").status_code == 422


def test_borrar_a_quien_invito_no_se_bloquea():
    _cuenta("carla")
    tomas = _cuenta("tomas")
    g = client.post("/api/groups", json={"name": "De Carla"}, headers=_auth("carla")).json()["id"]
    repo.add_member(g, tomas.id, "admin")
    assert client.post(f"/api/groups/{g}/invitations", json={}, headers=_auth("tomas")).status_code == 201
    assert repo.remove_member(g, tomas.id) is True
    assert repo.delete_user(tomas.id) is True  # sus invitaciones se van con él
    assert client.get(f"/api/groups/{g}/invitations", headers=_auth("carla")).json() == []


def test_si_se_borra_a_quien_la_acepto_el_codigo_no_vuelve_a_valer(mundo):
    _cuenta("diego")
    _cuenta("elena")
    codigo = _invitar(mundo).json()["code"]
    assert _aceptar(codigo, "diego").status_code == 200
    diego = repo.get_user_by_username("diego").id
    assert repo.remove_member(mundo["grupo"], diego) is True
    assert repo.delete_user(diego) is True  # accepted_by queda vacío (SET NULL)
    assert _aceptar(codigo, "elena").status_code == 404
    assert client.get(f"/api/groups/{mundo['grupo']}/invitations", headers=_auth("beto")).json() == []


# --- Bandeja de invitaciones: como no hay SMTP, la invitación llega a la pantalla Grupos de quien la recibe ---

def _bandeja(quien):
    return client.get("/api/invitations", headers=_auth(quien))


def test_la_invitacion_con_correo_llega_a_la_bandeja_y_se_acepta_desde_ahi(mundo):
    _cuenta("diego")
    assert _bandeja("diego").json() == []
    _invitar(mundo, role="lector", email="diego@example.com")
    recibidas = _bandeja("diego").json()
    assert len(recibidas) == 1
    assert recibidas[0]["group_name"] == "Cooperativa" and recibidas[0]["role"] == "lector"
    assert recibidas[0]["invited_by"] == "beto"
    assert _aceptar(recibidas[0]["code"], "diego").status_code == 200
    assert _bandeja("diego").json() == []  # ya no está pendiente


def test_se_puede_invitar_por_usuario_y_llega_a_esa_cuenta(mundo):
    _cuenta("diego")
    _cuenta("elena")
    assert _invitar(mundo, username="diego").status_code == 201
    assert len(_bandeja("diego").json()) == 1
    assert _bandeja("elena").json() == []  # solo le llega a quien se invitó
    assert _invitar(mundo, username="nadie").status_code == 404


def test_rechazar_la_quita_de_la_bandeja_y_el_codigo_deja_de_valer(mundo):
    _cuenta("diego")
    _cuenta("elena")
    inv = _invitar(mundo, email="diego@example.com").json()
    assert client.post(f"/api/invitations/{inv['id']}/decline", headers=_auth("elena")).status_code == 404  # no es suya
    assert client.post(f"/api/invitations/{inv['id']}/decline", headers=_auth("diego")).status_code == 204
    assert _bandeja("diego").json() == []
    assert _aceptar(inv["code"], "diego").status_code == 404


def test_una_invitacion_solo_con_enlace_no_aparece_en_ninguna_bandeja(mundo):
    _cuenta("diego")
    _invitar(mundo)
    assert _bandeja("diego").json() == []
    assert client.get("/api/invitations").status_code == 401
