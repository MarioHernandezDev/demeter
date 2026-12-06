"""Simulador de riego: «eliges minutos y te dice cuántos litros y qué humedad tendrás».

Es una **estimación**, no una medida, y así se dice siempre en la respuesta (``estimate: true`` y la
lista de suposiciones). El recomendador de riego (``irrigation.py``) decide *cuánto hace falta*; esto
responde a la pregunta contraria: *«si riego X minutos, ¿qué pasa?»*.

El modelo es el de un agricultor con una libreta, todo explicable:

1. **Litros** = minutos × caudal de la bomba (el mismo que usa el recomendador).
2. **Milímetros** = litros / superficie de la zona (1 L por m² = 1 mm de agua).
3. **Humedad que sube** = milímetros × eficiencia / grosor de la capa × 100. El sensor de humedad
   mide la capa de arriba del suelo (unos 30 cm = 300 mm), que es donde llega el riego: 1 mm de agua
   en 300 mm de suelo sube la humedad 0,33 puntos, y con la eficiencia (0,9, lo que no se pierde por
   evaporación ni por el camino) unos 0,3. Subir la humedad 10 puntos pide unos 33 mm: **mucho más
   que la dosis diaria** que reparte el recomendador, que repone lo que gasta el cultivo en un día.
   Son dos preguntas distintas (reponer cada día / llevar el suelo a una humedad cómoda de una vez).
4. **Humedad después** = la de antes + lo que sube, sin pasar de 100 %. Si pasa del umbral máximo del
   sensor, se avisa: se estaría regando de más.
5. **Agua que queda** en los depósitos tras regar, y si alcanza.

El **tipo de suelo** (issue #128) cambia la eficiencia: en arena se escapa más agua hacia abajo (0,75) y en
arcilla algo se pierde por encharcamiento (0,85); en suelo franco, 0,9 como siempre. No se modela la pendiente
ni la lluvia: por eso es aproximado. Todo son
funciones puras: reciben los datos y no tocan la base de datos.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

from demeter.services.irrigation import DEFAULT_FLOW_L_MIN, TARGET_FRACTION, suelo

# Grosor (mm) de la capa de suelo que mide el sensor de humedad y a la que llega el riego.
SENSOR_LAYER_MM = 300.0
APPLICATION_EFFICIENCY = 0.9  # parte del agua que llega de verdad al suelo
MAX_MINUTES = 720.0


@dataclass
class Simulation:
    minutes: float
    flow_l_min: float
    liters: float
    mm: float
    layer_mm: float
    efficiency: float
    moisture_before_pct: Optional[float]
    moisture_after_pct: Optional[float]
    moisture_gain_pct: float
    target_pct: Optional[float]
    suggested_minutes: Optional[int]
    available_l: float
    tank_after_l: float
    tank_after_pct: Optional[float]
    enough_water: bool
    warnings: list[str] = field(default_factory=list)


def simulate(
    *,
    minutes: float,
    area_m2: float,
    moisture_before: Optional[float],
    threshold_low: Optional[float],
    threshold_high: Optional[float],
    available_l: float,
    capacity_l: float,
    flow_l_min: float = DEFAULT_FLOW_L_MIN,
    agua_red: bool = False,
    soil_type: Optional[str] = None,
) -> Simulation:
    """Qué pasa si se riega ``minutes`` una zona de ``area_m2``. ``ValueError`` con datos imposibles."""
    if not (0 < minutes <= MAX_MINUTES):
        raise ValueError(f"Los minutos deben estar entre 0 y {MAX_MINUTES:g}")
    if flow_l_min <= 0:
        raise ValueError("El caudal debe ser positivo")
    if area_m2 <= 0:
        raise ValueError("La zona no tiene superficie: no se puede repartir el agua")

    depth = SENSOR_LAYER_MM
    efficiency = suelo(soil_type).eficiencia if soil_type else APPLICATION_EFFICIENCY
    liters = minutes * flow_l_min
    mm = liters / area_m2
    gain = mm * efficiency / depth * 100.0

    after = None if moisture_before is None else min(100.0, moisture_before + gain)
    target = None
    if threshold_low is not None and threshold_high is not None and threshold_high > threshold_low:
        target = threshold_low + TARGET_FRACTION * (threshold_high - threshold_low)

    suggested = None
    if moisture_before is not None and target is not None:
        missing = max(0.0, target - moisture_before)  # puntos de humedad que faltan
        needed_mm = missing / 100.0 * depth / efficiency
        suggested = math.ceil(needed_mm * area_m2 / flow_l_min)

    # Con agua de red (pública o de regantes) no hay depósito que se vacíe: siempre hay agua.
    enough = agua_red or liters <= available_l + 1e-9
    tank_after = available_l if agua_red else max(0.0, available_l - liters)

    warnings: list[str] = []
    if moisture_before is None:
        warnings.append("Sin lectura de humedad del suelo: solo se calcula el agua, no la humedad.")
    if after is not None and threshold_high is not None and after > threshold_high:
        warnings.append(
            f"Se pasaría del máximo del sensor ({threshold_high:g} %): estarías regando de más."
        )
    if after is not None and moisture_before is not None and after >= 100.0 and moisture_before + gain > 100.0:
        warnings.append("La estimación llega a saturación (100 %): el agua sobrante se perdería.")
    if agua_red:
        warnings.append("Agua de red: no se descuenta de ningún depósito; comprueba tu turno o el contador.")
    if not enough:
        warnings.append(
            f"No hay agua para tanto tiempo: pides {liters:.0f} L y hay {available_l:.0f} L en los depósitos."
        )
    return Simulation(
        minutes=minutes, flow_l_min=flow_l_min, liters=round(liters, 1), mm=round(mm, 2),
        layer_mm=depth, efficiency=efficiency,
        moisture_before_pct=None if moisture_before is None else round(moisture_before, 1),
        moisture_after_pct=None if after is None else round(after, 1),
        moisture_gain_pct=round(gain, 1), target_pct=None if target is None else round(target, 1),
        suggested_minutes=suggested, available_l=round(available_l, 1), tank_after_l=round(tank_after, 1),
        tank_after_pct=round(100 * tank_after / capacity_l, 1) if capacity_l > 0 else None,
        enough_water=enough, warnings=warnings,
    )
