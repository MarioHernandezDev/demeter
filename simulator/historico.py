"""Histórico de 30 días para la demo (B5, issue #16).

Sin histórico, las gráficas de 7 y 30 días salen casi vacías: el simulador en directo solo genera
una lectura por minuto desde que se arranca. Este módulo inventa los días anteriores y los guarda
de golpe en la base de datos:

    python -m demeter.db.reset_demo --historico     # base nueva + 30 días (lo normal)
    python -m simulator.historico                   # solo el histórico, en una base ya sembrada

Cómo se hace, y por qué así:

- **Con los mismos modelos que el simulador en directo** (``simulator.modelos``): el histórico y
  lo que llega después tienen el mismo aspecto (mismos rangos, mismos ciclos del día).
- **Directo a la base de datos**, sin pasar por la API: son ~600.000 lecturas (14 sensores x 1 por
  minuto x 30 días) y se guardan en unos segundos. Por la API serían unas 600 llamadas y la API
  encendida. Se hace con ``repositorio.save_readings_bulk``, que no genera alertas: es historia.
- **Reproducible**: con la misma semilla sale siempre exactamente lo mismo, así que cada
  ``reset_demo --historico`` deja la misma historia y la demo es repetible.
- **Dentro de los umbrales**: es historia normal, sin alertas. Las crisis (helada, ola de calor...)
  son los escenarios en directo, que se disparan a propósito durante la demo.
- **Con altibajos de un día a otro**: si cada día fuera idéntico, la gráfica de 30 días sería la
  misma onda repetida y se vería falsa. Cada día tiene su temperatura y su nubosidad (ver ``Dia``).

Un límite conocido: al pasar del histórico al simulador en directo hay un pequeño salto en las
magnitudes con memoria (humedad del suelo, nivel del depósito), porque el simulador arranca con un
estado nuevo. Es poco visible y arreglarlo no compensa.
"""

from __future__ import annotations

import argparse
import random
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from demeter.db import repositorio
from demeter.db.seed import SENSORS
from simulator.__main__ import crear_modelos
from simulator.modelos import HumedadSuelo

DIAS_POR_DEFECTO = 30
SEMILLA_POR_DEFECTO = 42
PASO = timedelta(minutes=1)  # una lectura por minuto, como en directo
MAX_DIAS = 90  # 90 días son ~1,8 millones de lecturas (~170 MB): más no tiene sentido en una demo

TIPO = {codigo: tipo for codigo, _finca, tipo, _descripcion in SENSORS}


# ---------------------------------------------------------------------------------------
# El tiempo de cada día
# ---------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Dia:
    """Cómo ha sido el día, respecto al día «normal» de los modelos."""

    temperatura: float  # ºC de más (+) o de menos (-)
    luz: float  # de 0 a 1: cuánta de la luz del modelo llega (1 = despejado)
    lluvia: bool  # los días muy nublados llueve

    @property
    def humedad_ambiente(self) -> float:
        """Puntos de humedad del aire de más o de menos: un día cálido es más seco."""
        return -1.2 * self.temperatura


# Límites de la variación de temperatura. El modelo oscila entre ~10 y ~26 ºC y el umbral del seed
# es 8 por abajo y 35 por arriba: con estos límites el peor caso (10 - 1,5 = 8,5 y 26 + 3,5 = 29,5)
# se queda dentro, y una prueba lo comprueba con los 14 sensores.
DESVIO_TEMPERATURA = (-1.5, 3.5)
PROBABILIDAD_NUBLADO = 0.2


def tiempo_de_cada_dia(dias: int, semilla: int) -> list[Dia]:
    """El tiempo de ``dias`` días seguidos, igual para todos los sensores y reproducible.

    La temperatura es un «paseo» que se parece al día anterior (una racha cálida dura varios días,
    no salta de uno a otro) y la nubosidad se sortea cada día. Se usa un generador propio, distinto
    del de los modelos, para que añadir o quitar variación no cambie los valores de los sensores.
    """
    azar = random.Random(f"{semilla}-tiempo")
    minimo, maximo = DESVIO_TEMPERATURA
    desvio = 0.0
    resultado = []
    for _ in range(dias):
        # 0,7 de lo de ayer + un empujón nuevo: persistencia sin irse nunca muy lejos.
        desvio = max(minimo, min(maximo, 0.7 * desvio + azar.gauss(0, 1.2)))
        nublado = azar.random() < PROBABILIDAD_NUBLADO
        luz = azar.uniform(0.35, 0.7) if nublado else azar.uniform(0.85, 1.0)
        resultado.append(Dia(temperatura=desvio, luz=luz, lluvia=nublado))
    return resultado


def ajustar(tipo: str, valor: float, dia: Dia) -> float:
    """Aplica el tiempo del día al valor que ha dado el modelo."""
    if tipo == "temperatura":
        return round(valor + dia.temperatura, 1)
    if tipo == "luminosidad":
        return round(valor * dia.luz, 1)
    if tipo == "humedad_ambiente":
        return round(max(0.0, min(100.0, valor + dia.humedad_ambiente)), 1)
    return valor  # la humedad del suelo y el depósito no dependen del tiempo (salvo la lluvia)


# ---------------------------------------------------------------------------------------
# El generador
# ---------------------------------------------------------------------------------------


def redondear_al_minuto(instante: datetime) -> datetime:
    return instante.astimezone(timezone.utc).replace(second=0, microsecond=0)


def generar(
    dias: int = DIAS_POR_DEFECTO,
    fin: datetime | None = None,
    semilla: int = SEMILLA_POR_DEFECTO,
    sensores: list[str] | None = None,
) -> Iterator[tuple[str, datetime, float]]:
    """Las lecturas de ``dias`` días que terminan en ``fin`` (por defecto, ahora): una por minuto y
    sensor, como ``(código, hora, valor)``.

    Sale sensor por sensor y de la más antigua a la más reciente (el orden del índice de la tabla,
    que así se rellena más deprisa). Es un generador: no hay 600.000 lecturas en memoria a la vez.
    ``sensores`` limita a unos pocos (``ValueError`` si alguno no es del seed). Los errores saltan
    al llamar a la función, no al empezar a recorrer el resultado.
    """
    if not 1 <= dias <= MAX_DIAS:
        raise ValueError(f"Los días tienen que estar entre 1 y {MAX_DIAS}")
    modelos = crear_modelos(sensores, semilla)  # aquí falla un sensor que no sea del seed
    ultimo = redondear_al_minuto(fin or datetime.now(timezone.utc))
    return _generar(modelos, dias, ultimo, semilla)


def _generar(modelos: list, dias: int, ultimo: datetime, semilla: int) -> Iterator[tuple[str, datetime, float]]:
    lecturas_por_sensor = dias * 24 * 60
    primero = ultimo - (lecturas_por_sensor - 1) * PASO
    # +2: el primer y el último día, que casi nunca son días enteros, también tienen su tiempo.
    tiempo = tiempo_de_cada_dia(dias + 2, semilla)
    dia_cero = primero.date()

    for modelo in modelos:
        tipo = TIPO[modelo.codigo]
        instante = primero
        dia_anterior = -1
        for _ in range(lecturas_por_sensor):
            numero_de_dia = (instante.date() - dia_cero).days
            dia = tiempo[numero_de_dia]
            if numero_de_dia != dia_anterior:
                dia_anterior = numero_de_dia
                if dia.lluvia and isinstance(modelo, HumedadSuelo):
                    # Llueve: el suelo se moja un poco y tarda más en necesitar riego. Se queda
                    # por debajo del umbral alto (60) incluso con el ruido de medida.
                    modelo.humedad = min(modelo.humedad + 6.0, 56.0)
            yield modelo.codigo, instante, ajustar(tipo, modelo.avanzar(instante, PASO), dia)
            instante += PASO


# ---------------------------------------------------------------------------------------
# Guardado y línea de órdenes
# ---------------------------------------------------------------------------------------


def cargar(
    dias: int = DIAS_POR_DEFECTO,
    fin: datetime | None = None,
    semilla: int = SEMILLA_POR_DEFECTO,
    sensores: list[str] | None = None,
) -> int:
    """Genera el histórico y lo guarda en la base de datos. Devuelve cuántas lecturas guardó.

    La base de datos tiene que estar migrada y sembrada (los sensores del seed tienen que existir:
    si no, ``NotFoundError``). Repetir la carga no duplica nada, pero tampoco la «arregla»: lo que
    ya hay en esos minutos se conserva. Para empezar de cero, ``reset_demo --historico``.
    """
    return repositorio.save_readings_bulk(generar(dias, fin, semilla, sensores))


def _opciones(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m simulator.historico",
        description="Guarda en la base de datos el histórico inventado de los sensores del seed.",
        epilog="Para empezar de cero: python -m demeter.db.reset_demo --historico",
    )
    p.add_argument("--dias", type=int, default=DIAS_POR_DEFECTO,
                   help="cuántos días hacia atrás. Por defecto: %(default)s")
    p.add_argument("--semilla", type=int, default=SEMILLA_POR_DEFECTO,
                   help="misma semilla, misma historia. Por defecto: %(default)s")
    p.add_argument("--sensores", help="solo estos sensores, separados por comas (p. ej. t001,h001)")
    p.add_argument("--forzar", action="store_true",
                   help="cargar aunque ya haya lecturas (las de esos minutos se conservan)")
    opciones = p.parse_args(argv)
    if not 1 <= opciones.dias <= MAX_DIAS:
        p.error(f"--dias tiene que estar entre 1 y {MAX_DIAS}")
    return opciones


def main(argv: list[str] | None = None) -> int:
    opciones = _opciones(argv)
    codigos = [c.strip() for c in opciones.sensores.split(",")] if opciones.sensores else None
    # Un sensor mal escrito se detecta ANTES de generar nada.
    try:
        crear_modelos(codigos, opciones.semilla)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    if not opciones.forzar:
        con_lecturas = [c for c in (codigos or TIPO) if repositorio.last_reading(c) is not None]
        if con_lecturas:
            print(
                f"Ya hay lecturas de {len(con_lecturas)} sensores: no cargo el histórico encima.\n"
                "Para empezar de cero: python -m demeter.db.reset_demo --historico\n"
                "Para cargarlo igualmente (conservando lo que ya hay): --forzar",
                file=sys.stderr,
            )
            return 1

    try:
        guardadas = cargar(opciones.dias, semilla=opciones.semilla, sensores=codigos)
    except repositorio.NotFoundError as error:
        print(f"{error}. ¿Está la base de datos migrada y sembrada? (python -m demeter.db.reset_demo)",
              file=sys.stderr)
        return 1
    dias = "1 día" if opciones.dias == 1 else f"{opciones.dias} días"
    print(f"Guardadas {guardadas:,} lecturas de {dias}.".replace(",", "."))  # 604.800, a la española
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
