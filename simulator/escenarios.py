"""Escenarios de crisis para la demo (B5, issue #16): helada, ola de calor, fallo de riego y sequía.

    python -m simulator --rapido --escenario helada --en 3 --dura 10

Qué es un escenario
-------------------
Durante unos minutos, los sensores de UNA finca mandan valores anómalos (una temperatura de 3 ºC,
una humedad del suelo del 20 %...). La API hace el resto: al recibir una lectura que cruza un
umbral abre la alerta, y la cierra cuando el valor vuelve a la normalidad. Este módulo no toca la
API ni la base de datos: solo cambia los valores que el simulador manda.

Por qué se MODIFICA el valor del modelo en vez de cambiar el modelo
-------------------------------------------------------------------
- Los modelos (``modelos.py``) son demasiado lentos para una demo: con ``--rapido`` la humedad del
  suelo tarda de 20 a 60 minutos REALES en bajar del 25 %, y una helada "natural" obligaría a
  esperar a la madrugada simulada. Un escenario tiene que dar la alerta en un par de minutos.
- Así los modelos quedan intactos y, al terminar el escenario, vuelven solos a su valor normal.

Cómo se mueve el valor: a un objetivo ABSOLUTO, no sumando un desvío
--------------------------------------------------------------------
Si la helada restara 15 ºC a la temperatura, a las 3 de la tarde (24 ºC) quedaría en 9 ºC y NO
cruzaría el umbral de 8. Con un objetivo absoluto (3 ºC) cruza a cualquier hora del día.

El tiempo es el REAL (el que ve quien presenta), no el simulado: "empieza en 3 minutos" son tres
minutos de reloj aunque con ``--rapido`` pase un día cada 24 minutos.

Las tres fases (después de esperar ``en``):

    intensidad
        1 |          ______________
          |         /              \\
        0 |________/                \\________  tiempo
          espera  entra  se mantiene  sale   normal
                  (1 min)             (1 min)

Los valores objetivo respetan el rango físico de ``demeter/api/ranges.py``: la API rechaza lecturas
imposibles, y un escenario que las mandara no abriría ninguna alerta.
"""

from __future__ import annotations

import random
import unicodedata
from dataclasses import dataclass

from demeter.api.ranges import PHYSICAL_RANGE
from demeter.db.seed import PARCELS, SENSORS

# Cuánto tarda el valor en llegar a su objetivo y en volver, en segundos REALES. Un minuto basta
# para que la alerta salte pronto (la helada cruza el umbral a los ~40 s) sin que el salto de
# valores parezca un fallo del sensor.
ENTRADA = 60.0
SALIDA = 60.0

# El escenario más corto posible: entrar y salir, sin tiempo en el máximo.
DURACION_MINIMA = ENTRADA + SALIDA


@dataclass(frozen=True)
class Definicion:
    """Qué hace un escenario: a qué valor lleva cada tipo de sensor."""

    descripcion: str
    # Tipo de sensor (los de ``seed.THRESHOLDS``) -> valor al que tiende mientras dura. Los tipos
    # que no salen aquí no se tocan. Cada objetivo está FUERA del umbral de alerta del seed.
    objetivos: dict[str, float]


# Los valores objetivo, junto a los umbrales del seed (``seed.THRESHOLDS``) que cruzan.
# Si hay que alinearlos con los escenarios de la app del móvil, este es el único sitio que cambia.
ESCENARIOS: dict[str, Definicion] = {
    "helada": Definicion(
        "La temperatura se hunde por debajo del mínimo.",
        {"temperatura": 3.0},  # umbral mínimo: 8
    ),
    "ola_calor": Definicion(
        "Calor extremo y aire muy seco.",
        {"temperatura": 39.0, "humedad_ambiente": 22.0},  # umbrales: máx. 35 y mín. 30
    ),
    "fallo_riego": Definicion(
        "El riego falla y el suelo se seca.",
        {"humedad_suelo": 20.0},  # umbral mínimo: 25
    ),
    "sequia": Definicion(
        "El suelo se seca y el depósito casi se vacía.",
        {"humedad_suelo": 18.0, "nivel_deposito": 12.0},  # umbrales mínimos: 25 y 20
    ),
}

# Pequeño temblor de medida mientras el escenario está en su punto máximo. Sin él, el valor se
# quedaría clavado en el objetivo y la gráfica sería una recta, que ningún sensor real da.
RUIDO = {
    "temperatura": 0.3,
    "humedad_ambiente": 1.0,
    "humedad_suelo": 0.2,
    "nivel_deposito": 0.1,
    "luminosidad": 0.5,
}


def _normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para que ``--finca costa`` encuentre «Finca La Costa»."""
    sin_tildes = unicodedata.normalize("NFD", texto)
    return "".join(c for c in sin_tildes if unicodedata.category(c) != "Mn").casefold().strip()


def resolver_finca(texto: str | None) -> str:
    """El nombre completo de la finca a la que afecta el escenario.

    Sin ``texto``, la primera del seed. Con texto, vale el nombre entero o un trozo (sin tildes ni
    mayúsculas). Si no hay ninguna o hay varias que encajan, ``ValueError``: elegir una al azar
    sería una forma muy tonta de estropear una demo.
    """
    fincas = [nombre for nombre, *_resto in PARCELS]
    if texto is None:
        return fincas[0]
    buscado = _normalizar(texto)
    exactas = [f for f in fincas if _normalizar(f) == buscado]
    if exactas:
        return exactas[0]
    parecidas = [f for f in fincas if buscado and buscado in _normalizar(f)]
    if len(parecidas) == 1:
        return parecidas[0]
    lista = ", ".join(fincas)
    if not parecidas:
        raise ValueError(f"No hay ninguna finca que encaje con «{texto}». Fincas: {lista}")
    raise ValueError(f"«{texto}» encaja con varias fincas ({', '.join(parecidas)}). Sé más concreto.")


class Escenario:
    """Un escenario en marcha: sabe a qué sensores afecta y cuánto, según los segundos transcurridos.

    ``en`` y ``dura`` son segundos REALES. ``dura`` cuenta desde que EMPIEZA a afectar (después de
    esperar ``en``) hasta que termina de recuperarse: entrada + tiempo en el máximo + salida.
    """

    def __init__(self, nombre: str, finca: str, tipos: dict[str, str], en: float, dura: float,
                 semilla: int | None = None) -> None:
        self.nombre = nombre
        self.finca = finca
        self.descripcion = ESCENARIOS[nombre].descripcion
        self.objetivos = ESCENARIOS[nombre].objetivos
        self.tipos = tipos  # código -> tipo, de todos los sensores de la finca
        self.en = en
        self.dura = dura
        # Un generador por sensor, como en los modelos: con la misma semilla sale igual cada vez.
        self.azar = {
            codigo: random.Random(f"{semilla}-{nombre}-{codigo}" if semilla is not None else None)
            for codigo in tipos
        }

    @property
    def afectados(self) -> list[str]:
        """Los sensores de la finca cuyo tipo toca el escenario, en el orden del seed."""
        return [codigo for codigo, tipo in self.tipos.items() if tipo in self.objetivos]

    def intensidad(self, t: float) -> float:
        """Cuánto afecta el escenario ``t`` segundos después de arrancar el simulador: de 0 a 1."""
        t -= self.en
        if t <= 0 or t >= self.dura:
            return 0.0
        if t < ENTRADA:
            return t / ENTRADA
        if t > self.dura - SALIDA:
            return (self.dura - t) / SALIDA
        return 1.0

    def fase(self, t: float) -> str:
        """``espera``, ``entrando``, ``dentro``, ``saliendo`` o ``terminado``."""
        t -= self.en
        if t <= 0:
            return "espera"
        if t >= self.dura:
            return "terminado"
        if t < ENTRADA:
            return "entrando"
        if t > self.dura - SALIDA:
            return "saliendo"
        return "dentro"

    def aplicar(self, codigo: str, valor: float, t: float) -> float:
        """El valor que manda el sensor ``codigo``: el del modelo, llevado hacia el objetivo."""
        tipo = self.tipos.get(codigo)
        objetivo = self.objetivos.get(tipo) if tipo else None
        fuerza = self.intensidad(t)
        if objetivo is None or fuerza == 0.0:
            return valor  # otra finca, otro tipo de sensor, o fuera de tiempo: sin cambios
        nuevo = valor + fuerza * (objetivo - valor)
        # El temblor solo se nota en el punto máximo (el último 5 % de la rampa). Mientras el valor
        # CRUZA el umbral tiene que bajar limpio: la API cierra una alerta cuando el valor se aleja
        # un margen (el 2 % del rango del umbral: 1,1 puntos en humedad ambiente), y un ruido de
        # ese tamaño la cerraría y la volvería a abrir en pocos segundos («parpadeo»). Medido con
        # 100 semillas x 4 horas: con ruido en toda la rampa parpadeaba el 2 % de las alertas de
        # humedad ambiente; así, ninguna. En el máximo el valor está lejos del umbral y da igual.
        temblor = min(1.0, max(0.0, (fuerza - 0.95) / 0.05))
        nuevo += temblor * self.azar[codigo].gauss(0, RUIDO[tipo])
        bajo, alto = PHYSICAL_RANGE[tipo]
        return round(max(bajo, min(alto, nuevo)), 1)


def crear_escenario(nombre: str, finca: str | None = None, en: float = 0.0,
                    dura: float = 600.0, semilla: int | None = None) -> Escenario:
    """Prepara un escenario validando todo antes de arrancar (``ValueError`` si algo no cuadra).

    ``en`` y ``dura`` en segundos reales. Se valida AQUÍ y no al usarlo para que una errata se vea
    al lanzar el comando y no cuatro minutos después, en mitad de la demo.
    """
    if nombre not in ESCENARIOS:
        raise ValueError(f"Escenario desconocido: {nombre}. Los hay: {', '.join(sorted(ESCENARIOS))}")
    if en < 0:
        raise ValueError("El escenario no puede empezar en un instante negativo")
    if dura < DURACION_MINIMA:
        raise ValueError(
            f"Un escenario tiene que durar al menos {DURACION_MINIMA / 60:g} minutos "
            f"(uno para entrar y otro para recuperarse)"
        )
    nombre_finca = resolver_finca(finca)
    pertenecen = {nombre_f: [] for nombre_f, *_resto in PARCELS}
    for codigo, de_finca, tipo, _descripcion in SENSORS:
        pertenecen[de_finca].append((codigo, tipo))
    tipos = dict(pertenecen[nombre_finca])
    return Escenario(nombre, nombre_finca, tipos, en, dura, semilla)
