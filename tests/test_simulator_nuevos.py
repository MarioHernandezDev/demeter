"""Simulador para sensores que no son del seed (simulator/nuevos.py)."""

import pytest

from simulator import nuevos
from simulator.cliente import Respuesta
from simulator.modelos import MODELO_POR_TIPO


def test_el_tipo_se_deduce_de_la_letra_del_codigo():
    modelos = nuevos.crear_modelos_nuevos(["t006", "h006", "l006", "a006", "d006"])
    assert [type(m) for m in modelos] == [
        MODELO_POR_TIPO[t]
        for t in ("temperatura", "humedad_suelo", "luminosidad", "humedad_ambiente", "nivel_deposito")
    ]
    assert [m.codigo for m in modelos] == ["t006", "h006", "l006", "a006", "d006"]


def test_la_letra_p_es_un_sensor_de_ph():
    (modelo,) = nuevos.crear_modelos_nuevos(["p001"])
    assert isinstance(modelo, MODELO_POR_TIPO["ph"])


def test_el_tipo_se_puede_indicar_con_dos_puntos():
    (modelo,) = nuevos.crear_modelos_nuevos(["x900:temperatura"])
    assert modelo.codigo == "x900" and isinstance(modelo, MODELO_POR_TIPO["temperatura"])


@pytest.mark.parametrize("elementos", [["x900"], ["t006:nada"], ["t006", "t006"], [":temperatura"]])
def test_lo_que_no_se_entiende_da_error_claro(elementos):
    with pytest.raises(ValueError):
        nuevos.crear_modelos_nuevos(elementos)


def test_manda_lecturas_a_la_api_para_cada_sensor(monkeypatch, capsys):
    enviadas = []

    def falso_enviar(api_url, api_key, sensor_id, instante, valor, timeout=5.0, bateria=None):
        enviadas.append((api_url, api_key, sensor_id, valor))
        return Respuesta(estado=200)

    monkeypatch.setattr(nuevos, "enviar", falso_enviar)
    codigo = nuevos.main(["h006", "t006", "--rondas", "2", "--intervalo", "0.01", "--api-key", "clave"])
    assert codigo == 0
    assert [e[2] for e in enviadas] == ["h006", "t006", "h006", "t006"]
    assert all(e[1] == "clave" and e[0] == "http://127.0.0.1:8000" for e in enviadas)
    assert "2 sensores nuevos" in capsys.readouterr().out


def test_codigo_desconocido_sale_con_error(capsys):
    assert nuevos.main(["x900", "--rondas", "1"]) == 2
    assert "x900" in capsys.readouterr().err
