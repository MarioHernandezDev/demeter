"""Pruebas de ``--excluir`` del simulador (issue #148): repartir los sensores con otra fuente, como
la app del móvil. Ninguna usa la red de verdad.
"""

import pytest

from demeter.db.seed import PARCELS, SENSORS
from simulator import __main__ as simulador
from simulator.__main__ import (
    VARIABLE_EXCLUIR, _opciones, crear_modelos, main, resolver_exclusiones,
)
from simulator.cliente import Respuesta

FINCA_1, FINCA_2, FINCA_3 = (nombre for nombre, *_resto in PARCELS)
TODOS = [codigo for codigo, *_resto in SENSORS]
DE_FINCA = {f: [c for c, de, *_ in SENSORS if de == f] for f in (FINCA_1, FINCA_2, FINCA_3)}


def _codigos(modelos):
    return [m.codigo for m in modelos]


# ---------------------------------------------------------------------------------------
# resolver_exclusiones: de lo que escribe la persona a códigos del seed
# ---------------------------------------------------------------------------------------


def test_sin_texto_no_se_excluye_nada():
    assert resolver_exclusiones(None) == []
    assert resolver_exclusiones("") == []
    assert resolver_exclusiones(" , ,") == []  # solo comas y espacios


def test_un_codigo_excluye_ese_sensor():
    assert resolver_exclusiones("t001") == ["t001"]


def test_varios_codigos_salen_en_el_orden_del_seed_y_sin_repetir():
    assert resolver_exclusiones(" h002 , t001,t001") == ["t001", "h002"]


def test_una_finca_excluye_todos_sus_sensores():
    assert resolver_exclusiones("costa") == DE_FINCA[FINCA_1]
    assert resolver_exclusiones("Finca La Costa") == DE_FINCA[FINCA_1]  # nombre completo
    assert resolver_exclusiones("RÍO") == DE_FINCA[FINCA_2]  # sin tildes ni mayúsculas


def test_fincas_y_codigos_se_pueden_mezclar():
    assert resolver_exclusiones("vega,t001") == ["t001"] + DE_FINCA[FINCA_3]


def test_un_sensor_en_su_finca_y_suelto_no_se_repite():
    assert resolver_exclusiones("costa,t001") == DE_FINCA[FINCA_1]


def test_algo_desconocido_se_rechaza_y_dice_que_usar():
    with pytest.raises(ValueError) as error:
        resolver_exclusiones("t001,t999,invernadero")
    mensaje = str(error.value)
    assert "t999" in mensaje and "invernadero" in mensaje
    assert "t001" not in mensaje.split("Usa")[0]  # lo válido no se acusa
    assert FINCA_2 in mensaje  # y lista las fincas que hay


def test_un_sensor_del_editor_que_no_esta_en_el_seed_se_rechaza():
    """El simulador nunca emite sensores de fincas creadas desde el editor: excluirlos no haría
    nada y probablemente es una errata (o una confusión), así que se avisa."""
    with pytest.raises(ValueError, match="h004"):
        resolver_exclusiones("h004")


def test_un_trozo_que_encaja_con_varias_fincas_es_ambiguo():
    with pytest.raises(ValueError, match="varias"):
        resolver_exclusiones("de")  # «Huerta del Río» y «Vega de Motril»


# ---------------------------------------------------------------------------------------
# crear_modelos con excluir
# ---------------------------------------------------------------------------------------


def test_sin_excluir_salen_todos_como_antes():
    assert _codigos(crear_modelos()) == TODOS
    assert _codigos(crear_modelos(excluir=[])) == TODOS
    assert _codigos(crear_modelos(excluir=None)) == TODOS


def test_excluir_quita_justo_esos_y_conserva_el_orden():
    modelos = crear_modelos(excluir=["t001", "d003"])
    assert _codigos(modelos) == [c for c in TODOS if c not in ("t001", "d003")]


def test_excluir_una_finca_entera_deja_solo_las_otras():
    modelos = crear_modelos(excluir=resolver_exclusiones("costa"))
    assert _codigos(modelos) == DE_FINCA[FINCA_2] + DE_FINCA[FINCA_3]


def test_con_sensores_primero_se_elige_y_luego_se_quita():
    modelos = crear_modelos(["t001", "h001", "t002"], excluir=["h001"])
    assert _codigos(modelos) == ["t001", "t002"]


def test_un_sensor_elegido_y_excluido_a_la_vez_se_excluye():
    assert _codigos(crear_modelos(["t001", "h001"], excluir=["t001"])) == ["h001"]


def test_si_no_queda_ningun_sensor_es_un_error():
    with pytest.raises(ValueError, match="ningún sensor"):
        crear_modelos(excluir=TODOS)
    with pytest.raises(ValueError, match="ningún sensor"):
        crear_modelos(["t001"], excluir=["t001"])


def test_los_modelos_de_los_sensores_que_quedan_no_cambian_al_excluir_otros():
    """Excluir no debe alterar lo que simula el resto: con la misma semilla, el mismo sensor da la
    misma serie con o sin exclusiones (si no, el reparto cambiaría las gráficas de lo que sí se simula)."""
    from datetime import datetime, timedelta, timezone

    t0 = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)

    def serie(modelos):
        modelo = next(m for m in modelos if m.codigo == "t002")
        return [modelo.avanzar(t0 + timedelta(minutes=i), timedelta(minutes=1)) for i in range(20)]

    assert serie(crear_modelos(semilla=7)) == serie(crear_modelos(semilla=7, excluir=["t001", "h003"]))


# ---------------------------------------------------------------------------------------
# Línea de órdenes
# ---------------------------------------------------------------------------------------


def test_la_opcion_se_lee_y_por_defecto_no_hay(monkeypatch):
    monkeypatch.delenv(VARIABLE_EXCLUIR, raising=False)
    assert _opciones([]).excluir is None
    assert _opciones(["--excluir", "costa,t002"]).excluir == "costa,t002"


def test_la_variable_de_entorno_hace_de_valor_por_defecto(monkeypatch):
    """Es lo que usa Docker: el comando del contenedor no se toca, la lista viene del .env."""
    monkeypatch.setenv(VARIABLE_EXCLUIR, "costa")
    assert _opciones([]).excluir == "costa"


def test_la_opcion_manda_sobre_la_variable(monkeypatch):
    monkeypatch.setenv(VARIABLE_EXCLUIR, "costa")
    assert _opciones(["--excluir", "vega"]).excluir == "vega"


def test_una_variable_vacia_cuenta_como_no_haber_nada(monkeypatch):
    """Con ``${VARIABLE:-}`` en un compose, sin definir llega como cadena vacía."""
    monkeypatch.setenv(VARIABLE_EXCLUIR, "")
    assert _opciones([]).excluir is None


@pytest.fixture
def enviadas(monkeypatch):
    """Sustituye el envío por una lista: así se ve a qué sensores manda ``main`` sin usar la red."""
    lista = []

    def falso(_url, _clave, codigo, _instante, _valor, bateria=None):
        lista.append(codigo)
        return Respuesta(estado=201)

    monkeypatch.setattr(simulador, "enviar", falso)
    monkeypatch.delenv(VARIABLE_EXCLUIR, raising=False)
    return lista


def test_main_no_manda_a_los_sensores_excluidos(enviadas, capsys):
    assert main(["--excluir", "costa", "--rondas", "1", "--intervalo", "0.01", "--semilla", "1"]) == 0
    assert sorted(enviadas) == sorted(DE_FINCA[FINCA_2] + DE_FINCA[FINCA_3])
    salida = capsys.readouterr().out
    assert "Excluidos 5 sensores" in salida and "t001" in salida
    assert "Simulando 9 sensores" in salida  # y lo que cuenta es lo que de verdad se simula


def test_main_con_la_variable_de_entorno_excluye_igual(enviadas, monkeypatch):
    monkeypatch.setenv(VARIABLE_EXCLUIR, "t001,h001")
    assert main(["--rondas", "1", "--intervalo", "0.01"]) == 0
    assert "t001" not in enviadas and "h001" not in enviadas
    assert len(enviadas) == len(TODOS) - 2


def test_main_sin_excluir_manda_a_todos_y_no_habla_de_exclusiones(enviadas, capsys):
    assert main(["--rondas", "1", "--intervalo", "0.01"]) == 0
    assert sorted(enviadas) == sorted(TODOS)
    assert "Excluidos" not in capsys.readouterr().out


@pytest.mark.parametrize("args, trozo", [
    (["--excluir", "invernadero"], "ni una finca"),
    (["--excluir", "t999"], "t999"),
    (["--excluir", "de"], "varias"),
    (["--excluir", ",".join(TODOS)], "ningún sensor"),
    (["--sensores", "t001", "--excluir", "t001"], "ningún sensor"),
])
def test_main_rechaza_exclusiones_imposibles_antes_de_mandar_nada(enviadas, capsys, args, trozo):
    assert main([*args, "--rondas", "1"]) == 2
    assert trozo in capsys.readouterr().err
    assert enviadas == []  # no ha salido ninguna lectura


def test_un_escenario_sobre_una_finca_excluida_avisa_y_no_arranca(enviadas, capsys):
    """Sin esto, quien presenta lanzaría la helada y se quedaría esperando una alerta que nunca llega."""
    assert main(["--excluir", "costa", "--escenario", "helada", "--finca", "costa", "--rondas", "1"]) == 2
    err = capsys.readouterr().err
    assert "ningún sensor" in err and "--excluir" in err
    assert enviadas == []


def test_un_escenario_sobre_otra_finca_sigue_funcionando(enviadas):
    assert main(["--excluir", "costa", "--escenario", "helada", "--finca", "rio",
                 "--rondas", "1", "--intervalo", "0.01"]) == 0
    assert "t001" not in enviadas and "t002" in enviadas
