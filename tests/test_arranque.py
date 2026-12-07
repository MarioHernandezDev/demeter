"""Arranque automático de la demo en local (``demeter/db/arranque.py``)."""

import threading

import pytest

from demeter.db import arranque, reset_demo


def test_en_las_pruebas_nunca_se_arranca_nada(monkeypatch):
    monkeypatch.setenv("DEMETER_DEMO", "1")
    assert arranque.arrancar_demo() is None  # pytest está cargado: no se toca ninguna base de datos


def test_sin_modo_demo_no_se_arranca_nada(monkeypatch):
    monkeypatch.setattr(arranque, "_en_pruebas", lambda: False)
    monkeypatch.setenv("DEMETER_DEMO", "0")
    assert arranque.arrancar_demo() is None


def test_con_modo_demo_lanza_un_hilo_una_sola_vez(monkeypatch, tmp_path):
    llamadas = []
    monkeypatch.setattr(arranque, "_en_pruebas", lambda: False)
    monkeypatch.setattr(arranque, "_hilo", lambda: llamadas.append(1))
    monkeypatch.setenv("DEMETER_DEMO", "1")
    monkeypatch.setenv("DEMETER_ARRANQUE_CANDADO", str(tmp_path / "candado"))
    hilo = arranque.arrancar_demo()
    assert isinstance(hilo, threading.Thread)
    hilo.join(5)
    assert llamadas == [1]
    assert arranque.arrancar_demo() is None  # un reinicio inmediato del backend no lo repite


def test_la_base_vacia_se_prepara_en_orden(monkeypatch):
    pasos = []
    monkeypatch.setattr(arranque, "base_vacia", lambda: True)
    monkeypatch.setattr(reset_demo, "migrate_database", lambda: pasos.append("migrar"))
    monkeypatch.setattr(reset_demo, "seed_database", lambda: pasos.append("seed") or {})
    monkeypatch.setattr(reset_demo, "historico_database", lambda d: pasos.append(f"historico {d}") or 0)
    monkeypatch.setattr(reset_demo, "parcela_por_defecto_database", lambda d: pasos.append(f"parcela {d}"))
    assert arranque.preparar_demo() is True
    assert pasos == ["migrar", "seed", "historico 7", "parcela 7"]


def test_una_base_con_usuarios_no_se_toca(monkeypatch):
    monkeypatch.setattr(arranque, "base_vacia", lambda: False)
    monkeypatch.setattr(reset_demo, "migrate_database", lambda: pytest.fail("no debe migrar"))
    assert arranque.preparar_demo() is False


def test_base_vacia_con_usuarios_y_sin_tablas(api_db, monkeypatch):
    assert arranque.base_vacia() is False  # la base de pruebas ya trae los usuarios del seed
    from sqlalchemy.exc import OperationalError

    def sin_tablas():
        raise OperationalError("select", {}, Exception("no such table: users"))

    monkeypatch.setattr("demeter.db.conexion.open_session", sin_tablas)
    assert arranque.base_vacia() is True  # una base sin migrar cuenta como vacía


def test_sin_la_parcela_por_defecto_no_hay_sensores_que_simular(api_db):
    assert arranque.sensores_de_la_parcela() == []


@pytest.mark.parametrize("valor,esperado", [("1", True), ("true", True), ("SI", True), ("0", False), ("", False)])
def test_los_interruptores_del_entorno(monkeypatch, valor, esperado):
    monkeypatch.setenv("DEMETER_SIMULADOR", valor)
    assert arranque._activo("DEMETER_SIMULADOR") is esperado


def test_parar_simuladores_termina_los_procesos(monkeypatch):
    class Falso:
        terminado = False

        def poll(self):
            return None

        def terminate(self):
            self.terminado = True

    p = Falso()
    arranque._procesos.append(p)
    arranque.parar_simuladores()
    assert p.terminado and not arranque._procesos


def test_la_app_del_movil_se_sirve_con_el_servidor_web_de_python(monkeypatch):
    lanzados = []
    monkeypatch.setattr(arranque.subprocess, "Popen", lambda cmd, **kw: lanzados.append(cmd) or object())
    monkeypatch.setenv("DEMETER_MOVIL_PUERTO", "8099")
    antes = len(arranque._procesos)
    assert arranque.lanzar_app_movil() is True
    assert lanzados[0][1:4] == ["-m", "http.server", "8099"] and lanzados[0][-1].endswith("movil")
    del arranque._procesos[antes:]  # no dejar procesos falsos para las demás pruebas


def test_el_hilo_lanza_la_app_del_movil_solo_si_se_pide(monkeypatch):
    llamadas = []
    monkeypatch.setattr(arranque, "lanzar_app_movil", lambda: llamadas.append("movil"))
    monkeypatch.setattr(arranque, "preparar_demo", lambda: False)
    monkeypatch.setenv("DEMETER_SIMULADOR", "0")
    monkeypatch.setenv("DEMETER_MOVIL", "0")
    arranque._hilo()
    assert llamadas == []
    monkeypatch.setenv("DEMETER_MOVIL", "1")
    arranque._hilo()
    assert llamadas == ["movil"]
