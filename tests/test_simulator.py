"""Pruebas del simulador (B4, issue #15). Ninguna usa la red ni espera de verdad."""

import json
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.db import repositorio
from demeter.db.seed import SENSORS, THRESHOLDS
from simulator import cliente
from simulator.__main__ import _opciones, crear_modelos, ejecutar
from simulator.cliente import Respuesta
from simulator.modelos import BATERIA_POR_HORA, HumedadSuelo, Luminosidad, NivelDeposito, Ph, Temperatura

T0 = datetime(2026, 11, 24, 0, 0, tzinfo=timezone.utc)  # medianoche UTC
MINUTO = timedelta(minutes=1)
TIPO = {codigo: tipo for codigo, _finca, tipo, _desc in SENSORS}


def _serie(modelo, dias=1, paso=MINUTO, inicio=T0):
    """Los valores de un modelo durante ``dias``, con un paso por minuto: ``[(instante, valor)]``."""
    valores, instante = [], inicio
    for _ in range(int(dias * 24 * 60 * MINUTO / paso)):
        valores.append((instante, modelo.avanzar(instante, paso)))
        instante += paso
    return valores


# ---------------------------------------------------------------------------------------
# Modelos
# ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("semilla", [1, 2, 3])
def test_una_semana_normal_no_cruza_ningun_umbral_del_seed(semilla):
    """En funcionamiento normal no debe saltar ninguna alerta: eso queda para los escenarios."""
    for modelo in crear_modelos(semilla=semilla):
        bajo, alto = THRESHOLDS[TIPO[modelo.codigo]]
        for instante, valor in _serie(modelo, dias=7):
            assert bajo is None or valor >= bajo, (modelo.codigo, instante, valor)
            assert alto is None or valor <= alto, (modelo.codigo, instante, valor)


def test_la_temperatura_sube_por_la_tarde_y_baja_de_madrugada():
    serie = dict(_serie(Temperatura("t001", semilla=1)))
    assert serie[T0.replace(hour=15)] > serie[T0.replace(hour=4)] + 8


def test_la_luz_es_cero_de_noche_y_alta_a_mediodia():
    serie = dict(_serie(Luminosidad("l001", semilla=1)))
    assert serie[T0.replace(hour=2)] == 0 and serie[T0.replace(hour=22)] == 0
    assert serie[T0.replace(hour=12, minute=30)] > 40


def test_la_humedad_del_suelo_baja_y_se_riega_al_llegar_al_minimo():
    valores = [v for _, v in _serie(HumedadSuelo("h001", semilla=1), dias=5)]
    subidas = [b - a for a, b in zip(valores, valores[1:]) if b - a > 10]
    assert subidas, "debería haber al menos un riego en 5 días"
    assert min(valores) >= 30  # se riega antes de acercarse al umbral de 25


def test_sin_riego_la_humedad_del_suelo_cruza_el_umbral():
    # Lo que aprovechará el escenario "fallo de riego" (#16).
    modelo = HumedadSuelo("h001", semilla=1)
    modelo.riega = False
    assert min(v for _, v in _serie(modelo, dias=5)) < THRESHOLDS["humedad_suelo"][0]


def test_el_deposito_baja_y_se_rellena():
    valores = [v for _, v in _serie(NivelDeposito("d001", semilla=1), dias=15)]
    assert any(b - a > 30 for a, b in zip(valores, valores[1:])), "debería rellenarse"


# ---- batería y pH (#178)


def test_el_ph_se_queda_en_su_margen_cambia_poco_y_no_tiene_ciclo_diario():
    """Una semana de pH normal no cruza el margen de partida (5,5 a 7,5), nunca sale de la escala (0 a 14), da
    dos decimales como mucho y entre un minuto y el siguiente casi no se mueve."""
    for semilla in (1, 2, 3):
        valores = [v for _, v in _serie(Ph("p001", semilla=semilla), dias=7)]
        assert all(5.5 <= v <= 7.5 for v in valores), (semilla, min(valores), max(valores))
        assert all(round(v, 2) == v for v in valores)
        assert max(abs(b - a) for a, b in zip(valores, valores[1:])) < 0.2


def test_un_ph_no_es_igual_a_otro_ni_cambia_con_la_semilla_repetida():
    a, b = Ph("p001", semilla=1), Ph("p002", semilla=1)
    assert [v for _, v in _serie(a, dias=0.1)] != [v for _, v in _serie(b, dias=0.1)]
    assert [v for _, v in _serie(Ph("p001", semilla=4), dias=0.1)] == [v for _, v in _serie(Ph("p001", semilla=4), dias=0.1)]


def test_la_bateria_arranca_entre_70_y_100_y_con_la_misma_semilla_es_la_misma():
    for modelo in crear_modelos(semilla=1):
        assert 70 <= modelo.bateria <= 100, modelo.codigo
    assert [m.bateria for m in crear_modelos(semilla=3)] == [m.bateria for m in crear_modelos(semilla=3)]
    assert len({m.bateria for m in crear_modelos(semilla=1)}) > 1  # no todas iguales


def test_la_bateria_baja_con_el_tiempo_simulado_y_nunca_sube_ni_baja_de_cero():
    modelo = Temperatura("t001", semilla=1)
    antes = modelo.bateria
    assert modelo.gastar_bateria(timedelta(hours=10)) == pytest.approx(antes - 10 * BATERIA_POR_HORA, abs=0.01)
    historia = [modelo.gastar_bateria(timedelta(hours=1)) for _ in range(400)]  # mucho más de lo que dura
    assert all(b >= a for a, b in zip(historia[1:], historia)), "nunca sube"
    assert all(0 <= b <= 100 for b in historia) and historia[-1] == 0


def test_tener_bateria_no_cambia_los_valores_que_da_cada_modelo():
    """Los valores fijos son los que daban estos modelos ANTES de tener batería (semilla 5, de medianoche): la
    batería usa su propio generador de azar para no mover ni una décima de lo que ya salía."""
    for modelo, esperado in ((Temperatura("t001", semilla=5), [14.4, 13.9, 14.6, 14.1, 13.7]),
                             (HumedadSuelo("h001", semilla=5), [39.3, 39.0, 39.1, 38.8, 38.8])):
        obtenido = []
        for i in range(5):
            obtenido.append(modelo.avanzar(T0 + i * MINUTO, MINUTO))
            modelo.gastar_bateria(MINUTO)  # gastar batería entre medias tampoco los mueve
        assert obtenido == esperado, modelo.codigo


def test_con_la_misma_semilla_sale_lo_mismo_y_con_otra_no():
    def serie(semilla):
        return [v for _, v in _serie(Temperatura("t001", semilla=semilla), dias=0.1)]

    assert serie(5) == serie(5)
    assert serie(5) != serie(6)


def test_dos_sensores_del_mismo_tipo_no_dan_lo_mismo():
    a, b = crear_modelos(["t001", "t002"], semilla=1)
    assert [v for _, v in _serie(a, dias=0.1)] != [v for _, v in _serie(b, dias=0.1)]


# ---------------------------------------------------------------------------------------
# Qué sensores se simulan
# ---------------------------------------------------------------------------------------


def test_por_defecto_simula_los_14_sensores_del_seed():
    assert [m.codigo for m in crear_modelos()] == [codigo for codigo, *_ in SENSORS]


def test_se_puede_elegir_sensores_y_salen_en_el_orden_del_seed():
    assert [m.codigo for m in crear_modelos(["h001", "t001"])] == ["t001", "h001"]


def test_un_sensor_que_no_es_del_seed_es_un_error():
    # Así un sensor real (p. ej. de una placa Arduino) nunca se simula, ni por una errata.
    with pytest.raises(ValueError, match="t101"):
        crear_modelos(["t001", "t101"])


# ---------------------------------------------------------------------------------------
# El bucle (con un "mandar" de mentira)
# ---------------------------------------------------------------------------------------


class _Api:
    """Hace de API: apunta lo que recibe y contesta lo que le digamos por sensor."""

    def __init__(self, respuestas=None):
        self.recibido: list[tuple[str, datetime, float]] = []
        self.respuestas = respuestas or {}

    def __call__(self, codigo, instante, valor):
        self.recibido.append((codigo, instante, valor))
        return self.respuestas.get(codigo, Respuesta(estado=200))


def _ejecutar(api_falsa, modelos=None, **kwargs):
    mensajes: list[str] = []
    salida = ejecutar(
        modelos or crear_modelos(["t001", "h001"], semilla=1), api_falsa,
        reloj=lambda: T0, dormir=lambda _s: None, avisar=mensajes.append, **kwargs,
    )
    return salida, mensajes


def test_cada_ronda_manda_una_lectura_por_sensor_con_la_hora_real():
    api_falsa = _Api()
    salida, mensajes = _ejecutar(api_falsa, rondas=3)
    assert salida == 0 and len(mensajes) == 3
    assert [c for c, _, _ in api_falsa.recibido] == ["t001", "h001"] * 3
    assert all(instante == T0 for _, instante, _ in api_falsa.recibido)


def test_la_velocidad_acelera_los_valores_pero_no_la_hora_enviada():
    # Con velocidad 60 y una ronda por minuto, cada ronda avanza una hora simulada. La hora que
    # se envía sigue siendo la real: la API rechaza horas de más de 5 min en el futuro.
    api_falsa = _Api()
    modelos = crear_modelos(["l001"], semilla=1)
    _ejecutar(api_falsa, modelos=modelos, rondas=13, intervalo=60, velocidad=60)
    valores = [v for _, _, v in api_falsa.recibido]
    assert valores[0] == 0  # medianoche simulada: noche
    assert valores[12] > 40  # doce rondas después son las 12:00 simuladas: pleno sol
    assert all(instante == T0 for _, instante, _ in api_falsa.recibido)


def test_espera_el_intervalo_descontando_lo_que_tarda_la_ronda():
    horas = iter([T0, T0, T0 + timedelta(seconds=5), T0, T0])
    esperas: list[float] = []
    ejecutar(
        crear_modelos(["t001"], semilla=1), _Api(), rondas=2, intervalo=60,
        reloj=lambda: next(horas), dormir=esperas.append, avisar=lambda _m: None,
    )
    assert esperas == [55.0]  # una sola espera (entre las dos rondas), de 60 - 5 s


def test_una_lectura_repetida_se_cuenta_pero_no_es_error():
    api_falsa = _Api({"t001": Respuesta(estado=200, repetida=True)})
    salida, mensajes = _ejecutar(api_falsa, rondas=1)
    assert salida == 0 and "1 repetidas" in mensajes[0]


def test_con_la_clave_incorrecta_para_enseguida():
    api_falsa = _Api({"t001": Respuesta(estado=401)})
    salida, mensajes = _ejecutar(api_falsa, rondas=5)
    assert salida == 2 and len(api_falsa.recibido) == 1
    assert "X-API-Key" in mensajes[-1]


def test_un_sensor_que_no_existe_en_la_api_se_deja_de_simular():
    api_falsa = _Api({"t001": Respuesta(estado=404)})
    salida, _ = _ejecutar(api_falsa, rondas=3)
    assert salida == 0
    assert [c for c, _, _ in api_falsa.recibido] == ["t001", "h001", "h001", "h001"]


def test_si_no_queda_ningun_sensor_termina():
    api_falsa = _Api({"t001": Respuesta(estado=404), "h001": Respuesta(estado=404)})
    salida, mensajes = _ejecutar(api_falsa, rondas=0)  # 0 = sin fin, pero no queda nada
    assert salida == 1 and "ningún sensor" in mensajes[-1]


def test_con_la_api_apagada_avisa_y_sigue_intentandolo():
    apagada = Respuesta(estado=None, detalle="Connection refused")
    api_falsa = _Api({"t001": apagada, "h001": apagada})
    salida, mensajes = _ejecutar(api_falsa, rondas=3)
    assert salida == 0 and len(api_falsa.recibido) == 6  # lo intenta las tres rondas
    assert all("Connection refused" in m for m in mensajes)


# ---------------------------------------------------------------------------------------
# Opciones de la línea de órdenes
# ---------------------------------------------------------------------------------------


def test_rapido_es_un_atajo_de_intervalo_y_velocidad():
    opciones = _opciones(["--rapido"])
    assert (opciones.intervalo, opciones.velocidad) == (2.0, 60.0)


@pytest.mark.parametrize("args", [["--intervalo", "0"], ["--velocidad", "-1"], ["--rondas", "-2"]])
def test_opciones_imposibles_se_rechazan(args):
    with pytest.raises(SystemExit):
        _opciones(args)


def test_la_clave_y_la_url_salen_del_entorno(monkeypatch):
    monkeypatch.setenv("DEMETER_INGEST_KEY", "otra-clave")
    monkeypatch.setenv("DEMETER_API_URL", "http://api:8000")
    opciones = _opciones([])
    assert (opciones.api_key, opciones.api_url) == ("otra-clave", "http://api:8000")


# ---------------------------------------------------------------------------------------
# De punta a punta: el simulador contra la API de verdad (en memoria, sin red)
# ---------------------------------------------------------------------------------------


@pytest.mark.usefixtures("api_db")
def test_contra_la_api_guarda_las_lecturas_y_no_abre_alertas():
    http = TestClient(api)

    def mandar(codigo, instante, valor):
        # Lo mismo que hace ``cliente.enviar``, pero por el cliente de pruebas de FastAPI.
        r = http.post(
            f"/api/sensors/{codigo}/data",
            json={"timestamp": instante.isoformat(), "value": valor},
            headers={"X-API-Key": "demo-ingest-key"},
        )
        return Respuesta(estado=r.status_code, repetida=r.json().get("duplicate", False))

    ahora = datetime.now(timezone.utc)
    horas = iter(ahora + timedelta(seconds=i) for i in range(100))
    salida = ejecutar(
        crear_modelos(semilla=1), mandar, rondas=3,
        reloj=lambda: next(horas), dormir=lambda _s: None, avisar=lambda _m: None,
    )
    assert salida == 0
    assert len(repositorio.readings("t001")) == 3
    assert set(repositorio.last_readings(1)) == {"t001", "h001", "l001", "a001", "d001"}
    assert repositorio.list_alerts()[1] == 0  # valores normales: ninguna alerta
    (deposito,) = repositorio.tanks(1)
    assert deposito.level_pct is not None  # el depósito ya sabe cuánta agua tiene


# ---------------------------------------------------------------------------------------
# cliente.enviar
# ---------------------------------------------------------------------------------------


def test_enviar_sin_api_no_lanza_excepcion():
    # Puerto 9 ("discard"): nadie escucha, la conexión se rechaza al momento.
    respuesta = cliente.enviar("http://127.0.0.1:9", "k", "t001", T0, 1.0, timeout=1)
    assert respuesta.estado is None and not respuesta.ok


def test_enviar_manda_la_bateria_solo_si_la_hay(monkeypatch):
    """El cuerpo es el de siempre salvo que haya batería: así sigue valiendo para una API que no la conozca."""
    cuerpos = []

    class _Respuesta:
        status = 200

        def read(self):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def falso_urlopen(peticion, timeout):
        cuerpos.append(json.loads(peticion.data))
        return _Respuesta()

    monkeypatch.setattr(cliente.urllib.request, "urlopen", falso_urlopen)
    assert cliente.enviar("http://x", "k", "t001", T0, 21.5).ok
    assert cliente.enviar("http://x", "k", "t001", T0, 21.5, bateria=63.4).ok
    assert cuerpos == [{"timestamp": T0.isoformat(), "value": 21.5},
                       {"timestamp": T0.isoformat(), "value": 21.5, "battery": 63.4}]


def test_el_bucle_baja_la_bateria_una_vez_por_ronda():
    modelos = crear_modelos(["t001"], semilla=1)
    inicial = modelos[0].bateria
    _ejecutar(_Api(), modelos=modelos, rondas=5, intervalo=60, velocidad=60)  # 5 rondas de 1 h simulada
    assert modelos[0].bateria == pytest.approx(inicial - 5 * BATERIA_POR_HORA, abs=0.01)
