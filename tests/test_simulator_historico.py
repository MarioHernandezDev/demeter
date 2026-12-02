"""Pruebas del histórico de 30 días (B5, issue #16). Ninguna usa la red ni la API.

Las del generador no tocan la base de datos; las de carga usan una base de datos en memoria
sembrada con el seed de verdad (los 14 sensores).
"""

from datetime import datetime, timedelta, timezone
from statistics import mean, pstdev

import pytest
from sqlmodel import Session, SQLModel, select

from demeter.api.ranges import out_of_range
from demeter.db import conexion, repositorio, seed
from demeter.db.seed import SENSORS, THRESHOLDS
from demeter.models import Alert, Sensor, SensorData
from demeter.services import history
from simulator import historico
from simulator.historico import Dia, ajustar, cargar, generar, tiempo_de_cada_dia

FIN = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
MINUTO = timedelta(minutes=1)
TIPO = {codigo: tipo for codigo, _finca, tipo, _desc in SENSORS}
CODIGOS = list(TIPO)


def _por_sensor(lecturas):
    """``{código: [(hora, valor), ...]}`` a partir de lo que sale del generador."""
    resultado: dict[str, list] = {}
    for codigo, hora, valor in lecturas:
        resultado.setdefault(codigo, []).append((hora, valor))
    return resultado


# ---------------------------------------------------------------------------------------
# El generador
# ---------------------------------------------------------------------------------------


def test_genera_una_lectura_por_minuto_y_sensor_y_termina_en_fin():
    por_sensor = _por_sensor(generar(dias=2, fin=FIN))
    assert list(por_sensor) == CODIGOS  # los 14 del seed, en su orden
    for serie in por_sensor.values():
        horas = [hora for hora, _valor in serie]
        assert len(serie) == 2 * 24 * 60
        assert horas[-1] == FIN and horas[0] == FIN - (2 * 24 * 60 - 1) * MINUTO
        assert all(b - a == MINUTO for a, b in zip(horas, horas[1:]))  # sin huecos ni repetidas
        assert all(hora.tzinfo is not None and hora.second == 0 for hora in horas)


def test_el_fin_se_redondea_al_minuto_y_se_pasa_a_utc():
    madrid = timezone(timedelta(hours=1))
    fin = datetime(2026, 12, 1, 13, 0, 42, 999, tzinfo=madrid)  # 12:00:42 UTC
    ultima = list(generar(dias=1, fin=fin, sensores=["t001"]))[-1]
    assert ultima[1] == FIN and ultima[1].utcoffset() == timedelta(0)


def test_sin_fin_termina_ahora():
    antes = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    ultima = list(generar(dias=1, sensores=["t001"]))[-1][1]
    assert antes <= ultima <= datetime.now(timezone.utc)


def test_con_la_misma_semilla_sale_lo_mismo_y_con_otra_no():
    def serie(semilla):
        return list(generar(dias=3, fin=FIN, semilla=semilla, sensores=["t001", "h001", "l001"]))

    assert serie(7) == serie(7)
    assert serie(7) != serie(8)


def test_se_pueden_elegir_sensores_y_un_sensor_que_no_es_del_seed_falla_enseguida():
    assert set(_por_sensor(generar(dias=1, fin=FIN, sensores=["h001", "t001"]))) == {"t001", "h001"}
    with pytest.raises(ValueError, match="zzz"):
        generar(dias=1, fin=FIN, sensores=["zzz"])  # sin tener que recorrer el resultado


@pytest.mark.parametrize("dias", [0, -1, historico.MAX_DIAS + 1])
def test_los_dias_fuera_de_rango_fallan_enseguida(dias):
    with pytest.raises(ValueError):
        generar(dias=dias, fin=FIN)


def test_es_un_generador_y_no_construye_la_lista_entera():
    lecturas = generar(dias=30, fin=FIN)
    primera = next(lecturas)
    assert primera[0] == "t001" and not isinstance(lecturas, list)


# ---------------------------------------------------------------------------------------
# Lo importante: es historia NORMAL, sin una sola alerta
# ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("semilla", [historico.SEMILLA_POR_DEFECTO, 1, 2, 3])
def test_los_30_dias_de_los_14_sensores_no_cruzan_ningun_umbral_ni_rango_fisico(semilla):
    """Si un solo valor saliera de los umbrales del seed, sería una alerta falsa en la demo (la
    última lectura del histórico decide el color de la tarjeta), y la gráfica de 30 días lo
    delataría. Son 604.800 lecturas por semilla."""
    total = 0
    for codigo, _hora, valor in generar(dias=30, fin=FIN, semilla=semilla):
        bajo, alto = THRESHOLDS[TIPO[codigo]]
        assert bajo is None or valor > bajo, (codigo, valor)
        assert alto is None or valor < alto, (codigo, valor)
        assert out_of_range(TIPO[codigo], valor) is None, (codigo, valor)
        total += 1
    assert total == 14 * 30 * 24 * 60


# ---------------------------------------------------------------------------------------
# Y que no se vea falsa: los días tienen que diferenciarse
# ---------------------------------------------------------------------------------------


def _medias_por_dia(serie):
    por_dia: dict = {}
    for hora, valor in serie:
        por_dia.setdefault(hora.date(), []).append(valor)
    # Solo los días completos (el primero y el último no suelen serlo).
    return [mean(v) for v in por_dia.values() if len(v) == 24 * 60]


def test_la_temperatura_media_cambia_de_un_dia_a_otro():
    medias = _medias_por_dia(_por_sensor(generar(dias=30, fin=FIN))["t001"])
    assert len(medias) >= 28
    assert max(medias) - min(medias) > 2.0  # hay días claramente más cálidos que otros
    assert pstdev(medias) > 0.7


def test_hay_dias_despejados_y_dias_nublados():
    serie = _por_sensor(generar(dias=30, fin=FIN))["l001"]
    picos: dict = {}
    for hora, valor in serie:
        picos[hora.date()] = max(picos.get(hora.date(), 0.0), valor)
    completos = sorted(picos.values())[1:-1]
    assert completos[0] < 45 < 55 < completos[-1]  # nublados (pico bajo) y despejados (pico alto)


def test_la_humedad_del_suelo_baja_y_se_riega_varias_veces_en_30_dias():
    valores = [v for _h, v in _por_sensor(generar(dias=30, fin=FIN))["h001"]]
    saltos = sum(1 for a, b in zip(valores, valores[1:]) if b - a > 10)  # un riego sube de golpe
    assert saltos >= 5
    assert max(valores) - min(valores) > 15


def test_el_deposito_se_rellena_en_30_dias():
    valores = [v for _h, v in _por_sensor(generar(dias=30, fin=FIN))["d001"]]
    assert sum(1 for a, b in zip(valores, valores[1:]) if b - a > 20) >= 1  # relleno de golpe


# ---------------------------------------------------------------------------------------
# El tiempo de cada día
# ---------------------------------------------------------------------------------------


def test_el_tiempo_es_reproducible_y_depende_de_la_semilla():
    assert tiempo_de_cada_dia(40, 1) == tiempo_de_cada_dia(40, 1)
    assert tiempo_de_cada_dia(40, 1) != tiempo_de_cada_dia(40, 2)


def test_el_tiempo_respeta_los_limites_en_miles_de_dias():
    dias = tiempo_de_cada_dia(5000, 3)
    minimo, maximo = historico.DESVIO_TEMPERATURA
    assert all(minimo <= d.temperatura <= maximo for d in dias)
    assert all(0.35 <= d.luz <= 1.0 for d in dias)
    nublados = sum(d.lluvia for d in dias) / len(dias)
    assert 0.15 < nublados < 0.25  # ~20 %
    assert all((d.luz < 0.7) == d.lluvia for d in dias)  # nublado y lluvia van juntos


def test_una_racha_calida_dura_varios_dias():
    """La temperatura se parece a la del día anterior: no salta al azar de un día a otro."""
    dias = tiempo_de_cada_dia(5000, 3)
    cambios = [abs(b.temperatura - a.temperatura) for a, b in zip(dias, dias[1:])]
    rango = historico.DESVIO_TEMPERATURA[1] - historico.DESVIO_TEMPERATURA[0]
    assert mean(cambios) < rango / 3


def test_ajustar_cada_tipo():
    calido = Dia(temperatura=2.0, luz=0.5, lluvia=False)
    assert ajustar("temperatura", 20.0, calido) == 22.0
    assert ajustar("luminosidad", 60.0, calido) == 30.0
    assert ajustar("humedad_ambiente", 60.0, calido) == 57.6  # más cálido = más seco
    assert ajustar("humedad_suelo", 40.0, calido) == 40.0  # estos dos no se tocan
    assert ajustar("nivel_deposito", 70.0, calido) == 70.0


def test_la_humedad_del_aire_nunca_sale_de_0_a_100():
    assert ajustar("humedad_ambiente", 99.0, Dia(-1.5, 1.0, False)) == 100.0
    assert ajustar("humedad_ambiente", 1.0, Dia(3.5, 1.0, False)) == 0.0


# ---------------------------------------------------------------------------------------
# Guardado en la base de datos
# ---------------------------------------------------------------------------------------


@pytest.fixture
def sembrada(monkeypatch):
    """Base de datos en memoria con el seed de verdad (14 sensores) y sin ninguna lectura."""
    engine = conexion.make_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(conexion, "_engine", engine)
    monkeypatch.setattr(seed, "hash_password", lambda _password: "x")  # bcrypt es lento a propósito
    with Session(engine) as session:
        seed.seed(session)
        session.commit()
    return engine


def _contar(engine) -> int:
    with Session(engine) as session:
        return len(session.exec(select(SensorData.id)).all())


def test_cargar_guarda_todo_y_deja_los_sensores_con_senal(sembrada):
    assert cargar(dias=2, fin=FIN) == 14 * 2 * 24 * 60
    assert _contar(sembrada) == 14 * 2880
    with Session(sembrada) as session:
        assert {s.last_seen_at.replace(tzinfo=timezone.utc) for s in session.exec(select(Sensor))} == {FIN}
        assert session.exec(select(Alert)).all() == []  # es historia: ninguna alerta
    for codigo in CODIGOS:
        assert repositorio.last_reading(codigo).timestamp == FIN


def test_cargar_dos_veces_no_duplica_nada(sembrada):
    cargar(dias=1, fin=FIN)
    assert cargar(dias=1, fin=FIN) == 0
    assert _contar(sembrada) == 14 * 1440


def test_las_lecturas_cargadas_salen_en_el_historico_agregado(sembrada):
    cargar(dias=8, fin=FIN, sensores=["t001"])
    _desde, hasta, _paso, tramos = history.aggregate("t001", "7d", now=FIN)
    assert hasta == FIN
    assert abs(sum(t.count for t in tramos) - 7 * 1440) <= 1  # la semana entera, sin huecos
    assert len(tramos) in (168, 169)  # un tramo por hora


def test_cargar_en_una_base_sin_sembrar_dice_que_falta_el_seed(monkeypatch):
    engine = conexion.make_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(conexion, "_engine", engine)
    with pytest.raises(repositorio.NotFoundError):
        cargar(dias=1, fin=FIN)
    assert _contar(engine) == 0


# ---------------------------------------------------------------------------------------
# Línea de órdenes
# ---------------------------------------------------------------------------------------


def test_main_carga_y_cuenta_en_castellano(sembrada, capsys):
    assert historico.main(["--dias", "1", "--sensores", "t001,h001"]) == 0
    assert "Guardadas 2.880 lecturas de 1 día." in capsys.readouterr().out
    assert _contar(sembrada) == 2880


def test_main_en_plural_y_con_miles(sembrada, capsys):
    assert historico.main(["--dias", "2", "--sensores", "t001"]) == 0
    assert "Guardadas 2.880 lecturas de 2 días." in capsys.readouterr().out


def test_main_no_carga_encima_de_lecturas_que_ya_hay(sembrada, capsys):
    repositorio.save_reading("t001", FIN, 20.0)
    assert historico.main(["--dias", "1"]) == 1
    error = capsys.readouterr().err
    assert "reset_demo --historico" in error and "--forzar" in error
    assert _contar(sembrada) == 1  # no se tocó nada


def test_main_con_forzar_carga_igualmente_y_conserva_lo_que_habia(sembrada):
    ahora = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    repositorio.save_reading("t001", ahora, 99.0)
    assert historico.main(["--dias", "1", "--sensores", "t001", "--forzar"]) == 0
    with Session(sembrada) as session:
        existente = session.exec(select(SensorData).where(SensorData.recorded_at == ahora)).one()
    assert existente.value == 99.0  # la lectura que ya estaba no se pisa


def test_main_con_un_sensor_mal_escrito_avisa_y_no_carga(sembrada, capsys):
    assert historico.main(["--sensores", "t001,zzz"]) == 2
    assert "zzz" in capsys.readouterr().err
    assert _contar(sembrada) == 0


def test_main_en_una_base_sin_sembrar_sugiere_reset_demo(monkeypatch, capsys):
    engine = conexion.make_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(conexion, "_engine", engine)
    assert historico.main(["--dias", "1", "--sensores", "t001"]) == 1
    assert "reset_demo" in capsys.readouterr().err


@pytest.mark.parametrize("dias", ["0", "-3", str(historico.MAX_DIAS + 1)])
def test_main_rechaza_dias_imposibles(dias, capsys):
    with pytest.raises(SystemExit) as salida:
        historico.main(["--dias", dias])
    assert salida.value.code == 2
    assert "--dias" in capsys.readouterr().err
