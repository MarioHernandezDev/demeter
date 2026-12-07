"""Lista de sensores que se pueden dar de alta a mano (fase 9 de ``docs/plan-editor-finca.md``).

Un solo sitio con lo que hay que saber de cada tipo: su prefijo de código (el que usan el simulador y el
reto: ``h001``, ``t002``…), su unidad, para qué sirve y unos umbrales de alerta razonables para empezar
en la Costa Tropical (se pueden cambiar después en el panel). Lo usan la API (alta de sensores) y el
editor de la finca (la lista para elegir).
"""

from __future__ import annotations

CATALOGO: dict[str, dict] = {
    "humedad_suelo": {
        "nombre": "Humedad del suelo", "prefijo": "h", "unidad": "%",
        "para": "Cuándo regar cada bancal o sector", "umbral_bajo": 25.0, "umbral_alto": 60.0, "color": "#3d86a8",
    },
    "temperatura": {
        "nombre": "Temperatura", "prefijo": "t", "unidad": "ºC",
        "para": "Heladas y golpes de calor", "umbral_bajo": 8.0, "umbral_alto": 35.0, "color": "#d2a033",
    },
    "humedad_ambiente": {
        "nombre": "Humedad ambiente", "prefijo": "a", "unidad": "%",
        "para": "Hongos y estrés por aire seco", "umbral_bajo": 30.0, "umbral_alto": 85.0, "color": "#7fb6c9",
    },
    "luminosidad": {
        "nombre": "Luminosidad", "prefijo": "l", "unidad": "klx",
        "para": "Sombreo e invernaderos", "umbral_bajo": None, "umbral_alto": 100.0, "color": "#f2b134",
    },
    "nivel_deposito": {
        "nombre": "Nivel de depósito", "prefijo": "d", "unidad": "%",
        "para": "Agua disponible para regar", "umbral_bajo": 20.0, "umbral_alto": None, "color": "#2f6f91",
    },
    # Margen de partida de 5,5 a 7,5: el que admite la mayoría de cultivos de la Costa Tropical. Cada cultivo
    # tiene el suyo (el tomate prefiere 6 a 6,8) y se cambia después en el panel, como los demás.
    "ph": {
        "nombre": "pH del suelo", "prefijo": "p", "unidad": "pH",
        "para": "Acidez del suelo: que las raíces absorban bien los nutrientes", "umbral_bajo": 5.5,
        "umbral_alto": 7.5, "color": "#8a6fb0",
    },
}


def siguiente_codigo(tipo: str, existentes: list[str]) -> str:
    """El primer código libre del tipo: prefijo + número de tres cifras (``h004``) o más si hace falta."""
    prefijo = CATALOGO[tipo]["prefijo"]
    usados = {int(c[1:]) for c in existentes if c[:1] == prefijo and c[1:].isdigit()}
    n = max(usados, default=0) + 1
    return f"{prefijo}{n:03d}"


def lista() -> list[dict]:
    """El catálogo como lista (para la interfaz), en el orden de arriba."""
    return [{"tipo": tipo, **datos} for tipo, datos in CATALOGO.items()]
