"""Pruebas de los escenarios de crisis del simulador (B5, issue #16).

Ninguna usa la red ni espera de verdad: el reloj es una variable que las pruebas hacen avanzar.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.api.ranges import out_of_range
from demeter.db import repositorio
from demeter.db.seed import PARCELS, SENSORS, THRESHOLDS
from simulator.__main__ import _opciones, crear_modelos, ejecutar, main
from simulator.cliente import Respuesta
from simulator.escenarios import (
    DURACION_MINIMA, ENTRADA, ESCENARIOS, SALIDA, crear_escenario, resolver_finca,
)

TIPO = {codigo: tipo for codigo, _finca, tipo, _desc in SENSORS}
FINCA_1, FINCA_2, FINCA_3 = (nombre for nombre, *_resto in PARCELS)
T0 = datetime(2026, 11, 24, 0, 0, tzinfo=timezone.utc)


class Reloj:
    """Un reloj de pega: solo avanza cuando el simulador «duerme», así el tiempo es exacto."""

    def __init__(self, inicio: datetime) -> None:
        self.ahora = inicio

    def __call__(self) -> datetime:
        return self.ahora

    def dormir(self, segundos: float) -> None:
        self.ahora += timedelta(seconds=segundos)


# ---------------------------------------------------------------------------------------
# Fases e intensidad
# ---------------------------------------------------------------------------------------


def test_la_intensidad_sube_se_mantiene_y_baja():
    e = crear_escenario("helada", en=100, dura=300)
    assert e.intensidad(0) == 0 and e.intensidad(100) == 0  # esperando
    assert e.intensidad(100 + ENTRADA / 2) == pytest.approx(0.5)  # a mitad de la entrada
    assert e.intensidad(100 + ENTRADA) == 1 and e.intensidad(250) == 1  # en el máximo
    assert e.intensidad(100 + 300 - SALIDA / 2) == pytest.approx(0.5)  # a mitad de la salida
    assert e.intensidad(100 + 300) == 0 and e.intensidad(10_000) == 0  # terminado


def test_las_fases_se_suceden_en_orden():
    e = crear_escenario("helada", en=100, dura=300)
    fases = [e.fase(t) for t in (0, 100, 101, 100 + ENTRADA, 300, 100 + 300 - 1, 400, 999)]
    assert fases == ["espera", "espera", "entrando", "dentro", "dentro", "saliendo", "terminado", "terminado"]


def test_el_escenario_mas_corto_es_entrar_y_salir_sin_tiempo_en_el_maximo():
    e = crear_escenario("helada", dura=DURACION_MINIMA)
    assert e.intensidad(ENTRADA) == pytest.approx(1)  # toca el máximo un instante
    assert e.intensidad(ENTRADA - 1) < 1 and e.intensidad(ENTRADA + 1) < 1


# ---------------------------------------------------------------------------------------
# Validación (se rechaza al lanzar, no en mitad de la demo)
# ---------------------------------------------------------------------------------------


def test_un_escenario_desconocido_se_rechaza_y_dice_cuales_hay():
    with pytest.raises(ValueError, match="helada"):
        crear_escenario("terremoto")


@pytest.mark.parametrize("en, dura", [(-1, 600), (0, DURACION_MINIMA - 1), (0, 0)])
def test_tiempos_imposibles_se_rechazan(en, dura):
    with pytest.raises(ValueError):
        crear_escenario("helada", en=en, dura=dura)


# ---------------------------------------------------------------------------------------
# Qué finca
# ---------------------------------------------------------------------------------------


def test_sin_indicarla_afecta_a_la_primera_finca_del_seed():
    assert resolver_finca(None) == FINCA_1
    e = crear_escenario("helada")
    assert e.finca == FINCA_1 and e.afectados == ["t001"]


@pytest.mark.parametrize("texto, esperada", [
    ("Finca La Costa", FINCA_1),
    ("costa", FINCA_1),  # un trozo, sin mayúsculas
    ("RÍO", FINCA_2),  # sin tildes ni mayúsculas
    ("rio", FINCA_2),
    ("vega", FINCA_3),
])
def test_la_finca_se_elige_por_nombre_o_por_un_trozo(texto, esperada):
    assert resolver_finca(texto) == esperada


def test_una_finca_que_no_existe_lista_las_que_hay():
    with pytest.raises(ValueError, match="Huerta del Río"):
        resolver_finca("invernadero")


def test_un_trozo_que_encaja_con_varias_fincas_es_ambiguo():
    # «de» sale en «Huerta del Río» y en «Vega de Motril»: no se elige una al azar.
    with pytest.raises(ValueError, match="varias"):
        resolver_finca("de")


def test_un_texto_vacio_no_encaja_con_todo():
    # Sin la guarda, "" estaría dentro de todos los nombres y saldría «varias» en vez de «ninguna».
    with pytest.raises(ValueError, match="ninguna"):
        resolver_finca("")


# ---------------------------------------------------------------------------------------
# Los valores: cruzan el umbral a cualquier hora, caben en el rango físico y se recuperan
# ---------------------------------------------------------------------------------------


def _base(codigo: str, hora: int) -> float:
    """El valor NORMAL (sin escenario) del sensor a esa hora del día."""
    modelo = {m.codigo: m for m in crear_modelos([codigo], semilla=1)}[codigo]
    return modelo.avanzar(T0.replace(hour=hora), timedelta(minutes=1))


def _casos_de_umbral():
    for nombre, definicion in ESCENARIOS.items():
        for tipo, objetivo in definicion.objetivos.items():
            bajo, alto = THRESHOLDS[tipo]
            yield pytest.param(nombre, tipo, bajo, alto, id=f"{nombre}-{tipo}")


@pytest.mark.parametrize("nombre, tipo, bajo, alto", list(_casos_de_umbral()))
@pytest.mark.parametrize("hora", [0, 4, 8, 12, 15, 18, 22])
def test_en_su_punto_maximo_el_escenario_cruza_el_umbral_a_cualquier_hora(nombre, tipo, bajo, alto, hora):
    """Con un objetivo ABSOLUTO la alerta salta de madrugada y a mediodía; con un desvío fijo, no."""
    e = crear_escenario(nombre, finca=FINCA_1, dura=600, semilla=1)
    codigo = next(c for c in e.afectados if TIPO[c] == tipo)
    valor = e.aplicar(codigo, _base(codigo, hora), t=ENTRADA + 5)  # ya en el máximo
    assert (bajo is not None and valor < bajo) or (alto is not None and valor > alto), (codigo, hora, valor)
    assert out_of_range(tipo, valor) is None  # y la API no lo rechazaría por imposible


@pytest.mark.parametrize("nombre", sorted(ESCENARIOS))
def test_el_objetivo_de_cada_escenario_es_un_valor_fisicamente_posible(nombre):
    for tipo, objetivo in ESCENARIOS[nombre].objetivos.items():
        assert out_of_range(tipo, objetivo) is None


def test_si_un_objetivo_se_saliera_del_rango_fisico_se_recorta(monkeypatch):
    """Defensa por si alguien cambia un objetivo a un valor imposible: la API rechazaría la lectura
    (422) y la alerta no saltaría, sin que nadie supiera por qué."""
    from simulator import escenarios

    monkeypatch.setitem(escenarios.ESCENARIOS, "helada",
                        escenarios.Definicion("prueba", {"temperatura": -300.0}))
    e = crear_escenario("helada", dura=600, semilla=1)
    valores = [e.aplicar("t001", 20.0, t=ENTRADA + i) for i in range(20)]
    assert min(valores) == -50.0  # el mínimo físico de una temperatura
    assert all(out_of_range("temperatura", v) is None for v in valores)


def test_antes_y_despues_del_escenario_el_valor_no_se_toca():
    e = crear_escenario("helada", en=100, dura=300, semilla=1)
    assert e.aplicar("t001", 17.3, t=0) == 17.3
    assert e.aplicar("t001", 17.3, t=100) == 17.3
    assert e.aplicar("t001", 17.3, t=100 + 300) == 17.3  # recuperado del todo
    assert e.aplicar("t001", 17.3, t=99_999) == 17.3


def test_no_toca_a_otras_fincas_ni_a_otros_tipos_de_sensor():
    e = crear_escenario("helada", finca="costa", dura=600, semilla=1)
    en_el_maximo = ENTRADA + 30
    assert e.aplicar("t002", 17.3, en_el_maximo) == 17.3  # temperatura, pero de otra finca
    assert e.aplicar("h001", 41.0, en_el_maximo) == 41.0  # de la finca, pero no es temperatura
    assert e.aplicar("t001", 17.3, en_el_maximo) < 8  # esta sí


def test_ola_de_calor_toca_dos_tipos_y_sequia_tambien():
    assert crear_escenario("ola_calor").afectados == ["t001", "a001"]
    assert crear_escenario("sequia").afectados == ["h001", "d001"]
    assert crear_escenario("fallo_riego").afectados == ["h001"]


def test_el_valor_va_acercandose_al_objetivo_sin_saltos_bruscos():
    e = crear_escenario("helada", dura=600, semilla=1)
    valores = [e.aplicar("t001", 24.0, t=t) for t in range(0, int(ENTRADA) + 1, 6)]
    assert valores[0] == 24.0 and valores[-1] < 5
    # Cada paso de 6 s baja a lo sumo unos pocos grados: es una rampa, no un salto.
    assert all(a - b < 4 for a, b in zip(valores, valores[1:]))


def test_en_el_maximo_el_valor_tiembla_un_poco_y_no_es_una_recta():
    e = crear_escenario("helada", dura=600, semilla=1)
    valores = {e.aplicar("t001", 24.0, t=ENTRADA + i) for i in range(20)}
    assert len(valores) > 5


def test_con_la_misma_semilla_sale_lo_mismo_y_con_otra_no():
    def serie(semilla):
        e = crear_escenario("helada", dura=600, semilla=semilla)
        return [e.aplicar("t001", 24.0, t=ENTRADA + i) for i in range(10)]

    assert serie(1) == serie(1)
    assert serie(1) != serie(2)


@pytest.mark.parametrize("nombre", sorted(ESCENARIOS))
def test_ninguna_alerta_parpadea_durante_un_escenario(nombre):
    """Cada sensor afectado abre UNA alerta y la cierra al recuperarse; nunca abre, cierra y reabre.

    Se prueba con las reglas reales de la API (``decide``), al ritmo de la demo (una ronda cada 2 s
    con ``--rapido``) y con muchas semillas y horas: el parpadeo es raro (con ruido en toda la rampa
    le pasaba a ~2 de cada 100 alertas de humedad ambiente), así que una sola semilla no lo vería.
    """
    from collections import Counter

    from demeter.services.alert_rules import decide

    for semilla in range(1, 61):
        for hora in (0, 6, 12, 18):
            e = crear_escenario(nombre, finca="costa", dura=600, semilla=semilla)
            modelos = {m.codigo: m for m in crear_modelos(e.afectados, semilla)}
            activa = {codigo: None for codigo in modelos}
            aperturas = Counter()
            ahora = T0.replace(hour=hora)
            for ronda in range(0, 310):  # 310 rondas de 2 s: pasa de los 600 s del escenario
                for codigo, modelo in modelos.items():
                    valor = e.aplicar(codigo, modelo.avanzar(ahora, timedelta(seconds=120)), ronda * 2.0)
                    bajo, alto = THRESHOLDS[TIPO[codigo]]
                    d = decide(activa[codigo], valor, bajo, alto)
                    if d.close is not None:
                        activa[codigo] = None
                    if d.open is not None:
                        activa[codigo] = d.open
                        aperturas[codigo] += 1
                ahora += timedelta(seconds=120)
            assert dict(aperturas) == {c: 1 for c in modelos}, (nombre, semilla, hora, dict(aperturas))
            assert all(a is None for a in activa.values())  # y al terminar no queda ninguna abierta


# ---------------------------------------------------------------------------------------
# En el bucle del simulador
# ---------------------------------------------------------------------------------------


def _recoger(escenario, rondas, intervalo=10.0, velocidad=1.0):
    """Ejecuta el simulador con reloj de pega y devuelve (lecturas, avisos)."""
    reloj = Reloj(T0.replace(hour=15))
    lecturas, avisos = [], []

    def mandar(codigo, instante, valor):
        lecturas.append((codigo, instante, valor))
        return Respuesta(estado=201)

    salida = ejecutar(
        crear_modelos(semilla=1), mandar, rondas=rondas, intervalo=intervalo, velocidad=velocidad,
        reloj=reloj, dormir=reloj.dormir, avisar=avisos.append, escenario=escenario,
    )
    assert salida == 0
    return lecturas, avisos


def test_en_el_bucle_solo_cambian_los_sensores_afectados():
    normales, _ = _recoger(None, rondas=20)
    con, _ = _recoger(crear_escenario("helada", dura=180, semilla=1), rondas=20)
    cambiadas = {c for (c, _i, v), (_c2, _i2, v2) in zip(normales, con) if v != v2}
    assert cambiadas == {"t001"}  # el resto (13 sensores) sale idéntico


def test_el_bucle_avisa_de_cada_cambio_de_fase_una_sola_vez():
    _, avisos = _recoger(crear_escenario("helada", en=30, dura=180, semilla=1), rondas=30)
    fases = [a for a in avisos if a.startswith(">>>")]
    assert len(fases) == 4  # una por fase, nunca repetidas
    assert "empieza" in fases[0] and "helada" in fases[0] and FINCA_1 in fases[0]
    assert "punto más fuerte" in fases[1]
    assert "recuperación" in fases[2]
    assert "terminado" in fases[3]


def test_con_rapido_el_escenario_sigue_contando_minutos_de_reloj_no_de_dia_simulado():
    """Con --rapido (x60) pasa una hora simulada cada minuto real. «--en 30» tiene que seguir siendo
    30 segundos de reloj: si contara el tiempo simulado, el escenario habría terminado en la
    segunda ronda y quien presenta no vería nada."""
    _, avisos = _recoger(crear_escenario("helada", en=30, dura=180, semilla=1), rondas=30, velocidad=60)
    texto = [a for a in avisos]
    primera = next(i for i, a in enumerate(texto) if a.startswith(">>>"))
    assert primera == 4  # cuatro rondas normales (t=0,10,20,30 s) y a la quinta (t=40 s) empieza
    assert "empieza" in texto[primera]
    assert sum(a.startswith(">>>") for a in texto) == 4  # y recorre las 4 fases, no se salta ninguna


def test_la_hora_que_se_manda_es_la_real_aunque_haya_escenario():
    lecturas, _ = _recoger(crear_escenario("helada", dura=180, semilla=1), rondas=3, intervalo=10)
    horas = sorted({i for _c, i, _v in lecturas})
    assert horas == [T0.replace(hour=15) + timedelta(seconds=10 * n) for n in range(3)]


def test_sin_escenario_el_bucle_se_comporta_como_antes():
    _, avisos = _recoger(None, rondas=5)
    assert not [a for a in avisos if a.startswith(">>>")]


# ---------------------------------------------------------------------------------------
# De extremo a extremo: la API abre la alerta y la cierra al recuperarse
# ---------------------------------------------------------------------------------------


@pytest.mark.usefixtures("api_db")
def test_una_helada_abre_la_alerta_de_temperatura_y_la_recuperacion_la_cierra():
    http = TestClient(api)

    def mandar(codigo, instante, valor):
        # Lo mismo que hace ``cliente.enviar``, pero por el cliente de pruebas de FastAPI.
        r = http.post(
            f"/api/sensors/{codigo}/data",
            json={"timestamp": instante.isoformat(), "value": valor},
            headers={"X-API-Key": "demo-ingest-key"},
        )
        return Respuesta(estado=r.status_code, repetida=r.json().get("duplicate", False))

    inicio = datetime.now(timezone.utc) - timedelta(minutes=10)  # el pasado no se rechaza
    reloj = Reloj(inicio)
    # Una «foto» de las alertas abiertas en mitad de la crisis (a los 120 s, ya en el máximo).
    en_mitad: list[tuple[str, str]] = []

    def mandar_y_mirar(codigo, instante, valor):
        respuesta = mandar(codigo, instante, valor)
        if codigo == "t001" and instante == inicio + timedelta(seconds=120):
            abiertas, _total = repositorio.list_alerts(active=True)
            en_mitad.extend((a.sensor_id, a.type) for a in abiertas)
        return respuesta

    # 22 rondas de 10 s = 210 s: la crisis dura 180 s (entra 60, se mantiene 60, sale 60).
    ejecutar(crear_modelos(semilla=1), mandar_y_mirar, rondas=22, intervalo=10, reloj=reloj,
             dormir=reloj.dormir, avisar=lambda _m: None,
             escenario=crear_escenario("helada", dura=180, semilla=1))

    assert en_mitad == [("t001", "LOW")]  # en plena helada: UNA alerta, la de temperatura baja
    # Al terminar, la alerta sigue en el historial pero ya resuelta, y no queda ninguna abierta.
    historial, _ = repositorio.list_alerts(sensor_id="t001")
    assert [(a.type, a.resolved_at is not None) for a in historial] == [("LOW", True)]
    assert repositorio.list_alerts(active=True)[1] == 0
    # Las otras fincas no han tenido ninguna.
    assert repositorio.list_alerts(sensor_id="t002")[1] == 0
    assert repositorio.list_alerts(sensor_id="t003")[1] == 0


# ---------------------------------------------------------------------------------------
# Línea de órdenes
# ---------------------------------------------------------------------------------------


def test_las_opciones_del_escenario_tienen_valores_por_defecto():
    o = _opciones(["--escenario", "helada"])
    assert (o.escenario, o.en, o.dura, o.finca) == ("helada", 0.0, 10.0, None)


def test_las_opciones_del_escenario_se_leen():
    o = _opciones(["--rapido", "--escenario", "sequia", "--en", "3", "--dura", "5", "--finca", "vega"])
    assert (o.escenario, o.en, o.dura, o.finca) == ("sequia", 3.0, 5.0, "vega")


@pytest.mark.parametrize("args", [
    ["--en", "3"],  # sin --escenario no harían nada
    ["--dura", "5"],
    ["--finca", "costa"],
    ["--escenario", "helada", "--en", "-1"],
    ["--escenario", "helada", "--dura", "1"],  # menos de lo que tarda en entrar y salir
    ["--escenario", "terremoto"],  # no es uno de los cuatro
])
def test_opciones_de_escenario_imposibles_se_rechazan(args):
    with pytest.raises(SystemExit):
        _opciones(args)


def test_una_finca_que_no_existe_sale_con_error_antes_de_arrancar(capsys):
    assert main(["--escenario", "helada", "--finca", "invernadero", "--rondas", "1"]) == 2
    assert "Fincas:" in capsys.readouterr().err


def test_si_el_escenario_no_toca_ningun_sensor_elegido_avisa_y_no_arranca(capsys):
    # Se simula solo la humedad del suelo, y una helada solo toca temperaturas.
    assert main(["--escenario", "helada", "--sensores", "h001", "--rondas", "1"]) == 2
    assert "ningún sensor" in capsys.readouterr().err


def test_si_los_sensores_elegidos_son_de_otra_finca_tampoco_arranca(capsys):
    assert main(["--escenario", "helada", "--finca", "costa", "--sensores", "t002", "--rondas", "1"]) == 2
    assert "ningún sensor" in capsys.readouterr().err
