"""Simula sensores que NO son del seed (p. ej. los de una parcela creada en vivo en la demo).

El simulador normal (``python -m simulator``) solo mueve los sensores del seed. Este módulo reutiliza sus
modelos y su bucle, pero acepta cualquier código de sensor que ya exista en la base de datos:

    python -m simulator.nuevos h006 t006 --rapido
    python -m simulator.nuevos h006:humedad_suelo d007:nivel_deposito

El tipo se deduce de la letra del código (la misma regla que el seed: t temperatura, h humedad del suelo,
l luminosidad, a humedad ambiente, d nivel del depósito) o se indica con ``codigo:tipo``.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import datetime

from simulator.__main__ import ejecutar
from simulator.cliente import Respuesta, enviar
from simulator.modelos import MODELO_POR_TIPO, Modelo, crear_modelo

TIPO_POR_LETRA = {
    "t": "temperatura",
    "h": "humedad_suelo",
    "l": "luminosidad",
    "a": "humedad_ambiente",
    "d": "nivel_deposito",
    "p": "ph",
}


def crear_modelos_nuevos(elementos: list[str], semilla: int | None = None) -> list[Modelo]:
    """``["h006", "t006", "d007:nivel_deposito"]`` → un modelo por sensor. ``ValueError`` si no se entiende."""
    modelos: list[Modelo] = []
    vistos: set[str] = set()
    for elemento in elementos:
        codigo, _, tipo = elemento.strip().partition(":")
        codigo, tipo = codigo.strip(), tipo.strip()
        if not codigo:
            raise ValueError("Hay un sensor sin código.")
        if codigo in vistos:
            raise ValueError(f"El sensor {codigo} está repetido.")
        vistos.add(codigo)
        if not tipo:
            tipo = TIPO_POR_LETRA.get(codigo[0].lower(), "")
            if not tipo:
                raise ValueError(
                    f"No sé de qué tipo es «{codigo}». Escríbelo como {codigo}:tipo "
                    f"(tipos: {', '.join(sorted(MODELO_POR_TIPO))})."
                )
        if tipo not in MODELO_POR_TIPO:
            raise ValueError(f"Tipo desconocido «{tipo}» para {codigo}. Los hay: {', '.join(sorted(MODELO_POR_TIPO))}.")
        modelos.append(crear_modelo(codigo, tipo, semilla))
    return modelos


def _opciones(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m simulator.nuevos",
        description="Manda lecturas inventadas a sensores que ya existen en la base de datos (aunque no sean del seed).",
    )
    p.add_argument("sensores", nargs="+", help="códigos de los sensores (h006 t006) o codigo:tipo (d007:nivel_deposito)")
    p.add_argument("--api-url", default=os.environ.get("DEMETER_API_URL", "http://127.0.0.1:8000"),
                   help="dirección de la API (o DEMETER_API_URL). Por defecto: %(default)s")
    p.add_argument("--api-key", default=os.environ.get("DEMETER_INGEST_KEY", "demo-ingest-key"),
                   help="clave de ingesta (o DEMETER_INGEST_KEY)")
    p.add_argument("--intervalo", type=float, default=60.0, help="segundos entre rondas. Por defecto: %(default)s")
    p.add_argument("--velocidad", type=float, default=1.0,
                   help="tiempo simulado por cada segundo real. Por defecto: %(default)s")
    p.add_argument("--rapido", action="store_true", help="atajo para la demo: --intervalo 2 --velocidad 60")
    p.add_argument("--rondas", type=int, default=0, help="cuántas rondas; 0 = sin fin (Ctrl+C)")
    p.add_argument("--semilla", type=int, help="para que la simulación salga igual cada vez")
    opciones = p.parse_args(argv)
    if opciones.rapido:
        opciones.intervalo, opciones.velocidad = 2.0, 60.0
    if opciones.intervalo <= 0 or opciones.velocidad <= 0:
        p.error("--intervalo y --velocidad tienen que ser mayores que 0")
    if opciones.rondas < 0:
        p.error("--rondas no puede ser negativo")
    return opciones


def main(argv: list[str] | None = None) -> int:
    opciones = _opciones(argv)
    try:
        modelos = crear_modelos_nuevos(opciones.sensores, opciones.semilla)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    por_codigo = {m.codigo: m for m in modelos}

    def mandar(codigo: str, instante: datetime, valor: float) -> Respuesta:
        return enviar(opciones.api_url, opciones.api_key, codigo, instante, valor,
                      bateria=por_codigo[codigo].bateria)

    print(
        f"Simulando {len(modelos)} sensores nuevos ({', '.join(m.codigo for m in modelos)}) contra "
        f"{opciones.api_url}, una ronda cada {opciones.intervalo:g} s. Ctrl+C para parar."
    )
    try:
        return ejecutar(modelos, mandar, opciones.rondas, opciones.intervalo, opciones.velocidad)
    except KeyboardInterrupt:
        print("\nSimulador parado.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
