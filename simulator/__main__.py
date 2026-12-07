"""Bucle del simulador y opciones de la línea de órdenes (B4, issue #15).

    python -m simulator --help
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from demeter.db.seed import SENSORS
from simulator.cliente import Respuesta, enviar
from simulator.escenarios import DURACION_MINIMA, ESCENARIOS, Escenario, crear_escenario, resolver_finca
from simulator.modelos import Modelo, crear_modelo

# Variable de entorno con los sensores a excluir (misma sintaxis que --excluir). Existe para Docker:
# el comando del simulador está fijo en docker-compose.yml, pero las variables se pueden poner en el
# .env sin tocar ese fichero.
VARIABLE_EXCLUIR = "DEMETER_SIMULADOR_EXCLUIR"

# ---------------------------------------------------------------------------------------
# Qué sensores se simulan
#
# Solo los del seed: la lista sale de ``demeter.db.seed.SENSORS``, así que si el seed cambia, el
# simulador lo sigue sin tocar nada. Un sensor que no está en el seed (p. ej. uno real de una
# placa Arduino) NUNCA se simula, aunque esté en la base de datos: así no se mezclan sus datos.
# ---------------------------------------------------------------------------------------


def crear_modelos(codigos: list[str] | None = None, semilla: int | None = None,
                  excluir: list[str] | None = None) -> list[Modelo]:
    """Un modelo por sensor del seed. Con ``codigos``, solo esos (``ValueError`` si alguno no es
    del seed, para que una errata no se pase por alto). Con ``excluir``, todos menos esos.

    Si se dan las dos cosas, primero se elige y luego se quita: un sensor que esté en ambas listas
    se excluye. Si no queda ninguno, ``ValueError``: un simulador sin sensores arrancaría y no haría
    nada, y quien presenta se quedaría esperando.
    """
    del_seed = {codigo: tipo for codigo, _finca, tipo, _desc in SENSORS}
    if codigos:
        desconocidos = sorted(set(codigos) - set(del_seed))
        if desconocidos:
            raise ValueError(f"Estos sensores no son del seed: {', '.join(desconocidos)}")
        elegidos = [c for c in del_seed if c in codigos]  # en el orden del seed
    else:
        elegidos = list(del_seed)
    if excluir:
        # ``excluir`` ya viene resuelto a códigos del seed (``resolver_exclusiones``).
        elegidos = [c for c in elegidos if c not in set(excluir)]
        if not elegidos:
            raise ValueError("Con esas exclusiones no queda ningún sensor que simular")
    return [crear_modelo(codigo, del_seed[codigo], semilla) for codigo in elegidos]


def resolver_exclusiones(texto: str | None) -> list[str]:
    """Convierte ``--excluir`` en códigos de sensor del seed, en el orden del seed.

    Cada elemento (separados por comas) puede ser un CÓDIGO de sensor (``t001``) o una FINCA
    (``costa``, con las mismas reglas que ``--finca``: nombre o trozo, sin tildes ni mayúsculas), que
    excluye todos sus sensores. El móvil trabaja por fincas, así que lo normal es excluir una entera.

    ``ValueError`` si algo no es ni lo uno ni lo otro, o si un trozo encaja con varias fincas: una
    errata no puede dejar al simulador pisando los sensores que lleva el móvil sin que nadie se entere.
    """
    if not texto:
        return []
    elementos = [e.strip() for e in texto.split(",") if e.strip()]
    codigos = {codigo for codigo, _finca, _tipo, _desc in SENSORS}
    quitar: set[str] = set()
    desconocidos: list[str] = []
    for elemento in elementos:
        if elemento in codigos:
            quitar.add(elemento)
            continue
        try:
            finca = resolver_finca(elemento)
        except ValueError as error:
            if "varias" in str(error):  # ambiguo: el mensaje ya dice cuáles encajan
                raise
            desconocidos.append(elemento)
            continue
        quitar.update(c for c, de_finca, _t, _d in SENSORS if de_finca == finca)
    if desconocidos:
        fincas = ", ".join(sorted({finca for _c, finca, _t, _d in SENSORS}))
        raise ValueError(
            f"No es un sensor del seed ni una finca: {', '.join(desconocidos)}. "
            f"Usa códigos (t001) o el nombre de una finca. Fincas: {fincas}"
        )
    return [c for c, *_resto in SENSORS if c in quitar]


# ---------------------------------------------------------------------------------------
# El bucle
# ---------------------------------------------------------------------------------------


@dataclass
class Resumen:
    """Lo que ha pasado en una ronda (una lectura por sensor)."""

    enviadas: int = 0
    repetidas: int = 0
    errores: dict[str, str] = field(default_factory=dict)  # código -> por qué falló


def ahora_utc() -> datetime:
    return datetime.now(timezone.utc)


def ejecutar(
    modelos: list[Modelo],
    mandar: Callable[[str, datetime, float], Respuesta],
    rondas: int = 0,
    intervalo: float = 60.0,
    velocidad: float = 1.0,
    reloj: Callable[[], datetime] = ahora_utc,
    dormir: Callable[[float], None] = time.sleep,
    avisar: Callable[[str], None] = print,
    escenario: Escenario | None = None,
) -> int:
    """Manda una lectura por sensor cada ``intervalo`` segundos. Devuelve el código de salida.

    - ``rondas``: cuántas rondas; 0 = sin fin (hasta Ctrl+C).
    - ``velocidad``: cuánto tiempo SIMULADO pasa por cada segundo real. Con 60, cada minuto real
      avanza una hora el ciclo del día. Las lecturas se envían siempre con la hora REAL, porque la
      API rechaza horas de más de 5 min en el futuro; lo que se acelera son los valores.
    - ``escenario``: una crisis (helada, sequía...) que, a su hora, cambia los valores de los
      sensores de una finca (``escenarios.py``). Se cuenta con el reloj REAL, no con el simulado.
    - ``mandar``, ``reloj``, ``dormir`` y ``avisar`` se pueden cambiar: las pruebas los sustituyen
      para no usar la red ni esperar de verdad.

    Qué hace ante cada fallo:
    - API apagada o inalcanzable: avisa y lo reintenta en la ronda siguiente.
    - 401 (clave incorrecta): para, porque todas las demás fallarían igual.
    - 404 (sensor que no está en la base de datos): avisa una vez y deja de simular ese sensor.
    - Cualquier otro error: avisa y sigue.
    """
    activos = list(modelos)
    inicio = reloj()
    instante_simulado = inicio
    paso = timedelta(seconds=intervalo * velocidad)
    ronda = 0
    fase_anterior = "espera"  # el escenario empieza esperando; solo se avisa de los CAMBIOS
    while activos and (rondas == 0 or ronda < rondas):
        ronda += 1
        empieza = reloj()
        resumen = Resumen()
        # Segundos reales desde que arrancó el simulador: con ellos el escenario sabe en qué fase está.
        transcurrido_total = (empieza - inicio).total_seconds()
        if escenario is not None:
            fase = escenario.fase(transcurrido_total)
            if fase != fase_anterior:
                avisar(_aviso_de_fase(escenario, fase))
                fase_anterior = fase
        for modelo in list(activos):
            valor = modelo.avanzar(instante_simulado, paso)
            modelo.gastar_bateria(paso)  # la lee ``mandar`` de ``modelo.bateria`` (#178)
            if escenario is not None:
                valor = escenario.aplicar(modelo.codigo, valor, transcurrido_total)
            respuesta = mandar(modelo.codigo, empieza, valor)
            if respuesta.ok:
                resumen.enviadas += 1
                resumen.repetidas += respuesta.repetida
            elif respuesta.estado == 401:
                avisar("La API rechaza la clave (X-API-Key). Revisa --api-key o DEMETER_INGEST_KEY.")
                return 2
            elif respuesta.estado == 404:
                avisar(f"El sensor {modelo.codigo} no existe en la base de datos: se deja de simular.")
                activos.remove(modelo)
            else:
                resumen.errores[modelo.codigo] = respuesta.detalle or f"HTTP {respuesta.estado}"
        avisar(_linea(ronda, empieza, instante_simulado, resumen, velocidad))
        instante_simulado += paso
        if rondas == 0 or ronda < rondas:
            # Se descuenta lo que ha tardado la ronda, para no ir acumulando retraso.
            transcurrido = (reloj() - empieza).total_seconds()
            dormir(max(0.0, intervalo - transcurrido))
    if not activos:
        avisar("No queda ningún sensor que simular.")
        return 1
    return 0


def _aviso_de_fase(escenario: Escenario, fase: str) -> str:
    """La línea que se escribe cuando el escenario cambia de fase (para quien presenta la demo)."""
    afectados = ", ".join(escenario.afectados)
    if fase == "entrando":
        return f">>> ESCENARIO «{escenario.nombre}» en {escenario.finca}: empieza ({afectados}). {escenario.descripcion}"
    if fase == "saliendo":
        return f">>> Escenario «{escenario.nombre}»: empieza la recuperación."
    if fase == "terminado":
        return f">>> Escenario «{escenario.nombre}» terminado: los sensores vuelven a la normalidad."
    # "dentro": el valor ya está en su objetivo, así que la alerta tiene que estar abierta.
    return f">>> Escenario «{escenario.nombre}» en su punto más fuerte: la alerta ya debería verse."


def _linea(ronda: int, real: datetime, simulado: datetime, r: Resumen, velocidad: float) -> str:
    texto = f"[{real:%H:%M:%S}] ronda {ronda}: {r.enviadas} enviadas"
    if velocidad != 1:
        texto += f" (hora simulada {simulado:%H:%M})"
    if r.repetidas:
        texto += f", {r.repetidas} repetidas"
    if r.errores:
        motivos = sorted(set(r.errores.values()))
        texto += f", {len(r.errores)} con error: {'; '.join(motivos)}"
    return texto


# ---------------------------------------------------------------------------------------
# Línea de órdenes
# ---------------------------------------------------------------------------------------


def _opciones(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m simulator",
        description="Manda lecturas inventadas de los sensores del seed a la API de Demeter.",
    )
    p.add_argument("--api-url", default=os.environ.get("DEMETER_API_URL", "http://127.0.0.1:8000"),
                   help="dirección de la API (o DEMETER_API_URL). Por defecto: %(default)s")
    p.add_argument("--api-key", default=os.environ.get("DEMETER_INGEST_KEY", "demo-ingest-key"),
                   help="clave de ingesta, la misma que usa la API (o DEMETER_INGEST_KEY)")
    p.add_argument("--intervalo", type=float, default=60.0,
                   help="segundos entre rondas. Por defecto: %(default)s")
    p.add_argument("--velocidad", type=float, default=1.0,
                   help="tiempo simulado por cada segundo real. Por defecto: %(default)s")
    p.add_argument("--rapido", action="store_true",
                   help="atajo para la demo: --intervalo 2 --velocidad 60 (un día en 24 min)")
    p.add_argument("--sensores", help="solo estos sensores, separados por comas (p. ej. t001,h001)")
    p.add_argument("--excluir", default=os.environ.get(VARIABLE_EXCLUIR) or None,
                   help="todos MENOS estos, para repartir sensores con otra fuente (la app del móvil): "
                        "códigos y/o fincas separados por comas (p. ej. costa o t001,h001). Con "
                        f"--sensores, primero se elige y luego se quita. También: {VARIABLE_EXCLUIR}")
    p.add_argument("--rondas", type=int, default=0, help="cuántas rondas; 0 = sin fin (Ctrl+C)")
    p.add_argument("--semilla", type=int, help="para que la simulación salga igual cada vez")
    # Escenarios de crisis (#16). Los minutos son REALES, los de reloj: con --rapido pasa un día
    # cada 24 min, pero "--en 3" sigue siendo esperar tres minutos de verdad.
    p.add_argument("--escenario", choices=sorted(ESCENARIOS),
                   help="provoca una crisis en una finca: " + "; ".join(
                       f"{nombre} ({d.descripcion.rstrip('.').lower()})" for nombre, d in sorted(ESCENARIOS.items())))
    p.add_argument("--en", type=float, metavar="MIN",
                   help="minutos reales hasta que empieza el escenario. Por defecto: 0 (nada más arrancar)")
    p.add_argument("--dura", type=float, metavar="MIN",
                   help=f"minutos reales que dura, con entrada y recuperación incluidas (mínimo "
                        f"{DURACION_MINIMA / 60:g}). Por defecto: 10")
    p.add_argument("--finca", help="finca a la que afecta (nombre o un trozo, p. ej. costa). "
                                   "Por defecto: la primera del seed")
    opciones = p.parse_args(argv)
    if opciones.rapido:
        opciones.intervalo, opciones.velocidad = 2.0, 60.0
    if opciones.intervalo <= 0 or opciones.velocidad <= 0:
        p.error("--intervalo y --velocidad tienen que ser mayores que 0")
    if opciones.rondas < 0:
        p.error("--rondas no puede ser negativo")
    # --en, --dura y --finca sin --escenario no harían nada: se rechaza en vez de ignorarlo en silencio
    # (el mismo motivo por el que `reset_demo --historico 0` no se acepta).
    if opciones.escenario is None:
        sueltas = [n for n in ("en", "dura", "finca") if getattr(opciones, n) is not None]
        if sueltas:
            p.error(f"--{sueltas[0]} solo tiene sentido junto a --escenario")
    else:
        if opciones.en is None:
            opciones.en = 0.0
        if opciones.dura is None:
            opciones.dura = 10.0
        if opciones.en < 0:
            p.error("--en no puede ser negativo")
        if opciones.dura * 60 < DURACION_MINIMA:
            p.error(f"--dura tiene que ser de al menos {DURACION_MINIMA / 60:g} minutos")
    return opciones


def main(argv: list[str] | None = None) -> int:
    opciones = _opciones(argv)
    codigos = [c.strip() for c in opciones.sensores.split(",")] if opciones.sensores else None
    try:
        excluidos = resolver_exclusiones(opciones.excluir)
        modelos = crear_modelos(codigos, opciones.semilla, excluidos)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2

    escenario = None
    if opciones.escenario:
        try:
            escenario = crear_escenario(
                opciones.escenario, opciones.finca, opciones.en * 60, opciones.dura * 60, opciones.semilla
            )
        except ValueError as error:
            print(error, file=sys.stderr)
            return 2
        # Con --sensores puede pasar que ninguno de los elegidos sea de la finca del escenario o
        # de un tipo que este toque: entonces no pasaría nada y quien presenta se quedaría esperando.
        simulados = {m.codigo for m in modelos}
        tocados = [c for c in escenario.afectados if c in simulados]
        if not tocados:
            print(f"El escenario «{escenario.nombre}» no afectaría a ningún sensor simulado de "
                  f"{escenario.finca}. Revisa --sensores, --excluir y --finca.", file=sys.stderr)
            return 2

    por_codigo = {m.codigo: m for m in modelos}

    def mandar(codigo: str, instante: datetime, valor: float) -> Respuesta:
        return enviar(opciones.api_url, opciones.api_key, codigo, instante, valor,
                      bateria=por_codigo[codigo].bateria)

    print(
        f"Simulando {len(modelos)} sensores contra {opciones.api_url}, una ronda cada "
        f"{opciones.intervalo:g} s (velocidad x{opciones.velocidad:g}). Ctrl+C para parar."
    )
    if excluidos:
        # Se dice en voz alta: si el móvil NO lleva alguno de estos, se quedará sin señal a los 10 min.
        print(f"Excluidos {len(excluidos)} sensores (los lleva otra fuente): {', '.join(excluidos)}.")
    if escenario is not None:
        print(f"Escenario «{escenario.nombre}» en {escenario.finca}: empieza dentro de "
              f"{opciones.en:g} min y dura {opciones.dura:g} (minutos reales). "
              f"Afecta a: {', '.join(tocados)}.")
    try:
        return ejecutar(modelos, mandar, opciones.rondas, opciones.intervalo, opciones.velocidad,
                        escenario=escenario)
    except KeyboardInterrupt:
        print("\nSimulador parado.")
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
