"""«Pregúntale a Demetreo»: un chatbot de árbol de decisiones, sin inteligencia artificial.

Demetreo hace una pregunta y ofrece botones; cada botón lleva a otro nodo del árbol. No escribe
nada libre ni «se inventa» respuestas: lo que dice sale de este árbol y, en los nodos marcados con
``dato``, de los datos reales de la finca que pide la página a la API (consejo de riego, alertas,
predicción, agua y dinero). Por eso es predecible, se puede probar entero y no cuesta nada.

- :data:`ARBOL`: los nodos, por id. Cada uno tiene el texto de Demetreo, sus opciones
  ``(etiqueta, destino)`` y, si hace falta, un ``dato`` y un ``enlace`` a la pantalla adecuada.
- :func:`texto_dato`: convierte el JSON de la API en la frase de Demetreo para ese ``dato``.
- Los consejos ante un aviso son los mismos que usa la guía de Parcelas
  (``demeter/state/parcelas_vista.CONSEJOS``), para que las dos digan lo mismo.

Funciones puras: se prueban en ``tests/test_chatbot.py`` (que el árbol no tenga callejones sin
salida ni enlaces rotos, y las frases con datos).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

INICIO = "inicio"
VOLVER = ("Volver al principio", INICIO)


@dataclass(frozen=True)
class Nodo:
    texto: str
    opciones: tuple[tuple[str, str], ...] = ()
    dato: Optional[str] = None  # qué dato real completa la respuesta (ver DATOS)
    enlace: Optional[tuple[str, str]] = None  # (texto, ruta) a la pantalla donde se hace
    animo: str = "ok"  # cara de Demetreo: ok, alerta, perdido
    pasos: tuple[str, ...] = field(default_factory=tuple)


# Qué endpoint necesita cada ``dato`` ({pid} = parcela). La página los pide al llegar al nodo.
DATOS: dict[str, str] = {
    "riego": "/api/parcels/{pid}/irrigation",
    "agua": "/api/parcels/{pid}/water",
    "alertas": "/api/alerts",
    "prediccion": "/api/parcels/{pid}/sensors",  # + la predicción de cada sensor (ver la página)
    "economia": "/api/parcels/{pid}/balance",
}


def _consejo(tipo: str, estado: str) -> tuple[str, tuple[str, ...]]:
    """Por qué importa y qué hacer, tomado de la guía de Parcelas (sin finca concreta)."""
    from demeter.state.parcelas_vista import CONSEJO_SIN_SENAL, CONSEJOS

    if estado == "offline":
        base = CONSEJO_SIN_SENAL
        datos = {"el_sensor": "el sensor", "lo_que_mide": "lo que mide"}
    else:
        base = CONSEJOS[(tipo, estado)]
        datos = {}
    datos.update(cultivo="cultivo", sitio="esa zona")
    return base["porque"].format(**datos), tuple(p.format(**datos) for p in base["pasos"])


def _nodo_consejo(tipo: str, estado: str, titulo: str) -> Nodo:
    porque, pasos = _consejo(tipo, estado)
    return Nodo(f"{titulo}. {porque}", (("Tengo otro aviso", "aviso"), VOLVER), pasos=pasos,
                animo="perdido" if estado == "offline" else "alerta")


ARBOL: dict[str, Nodo] = {
    INICIO: Nodo(
        "¡Hola! Soy Demetreo. Te ayudo con tu finca. ¿Qué quieres saber?",
        (("¿Riego hoy?", "riego"), ("Me ha saltado un aviso", "aviso"), ("¿Qué va a pasar mañana?", "manana"),
         ("¿Cómo va el dinero?", "economia"), ("¿Cómo se usa la app?", "ayuda")),
    ),
    # ---- riego
    "riego": Nodo("Esto es lo que te aconsejo hoy:", (("¿Por qué?", "riego_porque"), ("¿Cuánta agua me queda?", "agua"),
                                                     VOLVER),
                  dato="riego", enlace=("Programar el riego en el panel", "/dashboard")),
    "riego_porque": Nodo(
        "Miro tres cosas: lo húmeda que está la tierra en cada zona, si va a llover en las próximas 24 h y el agua "
        "que queda en los depósitos. Si la tierra está bien, espero; si va a llover lo suficiente, no riego; y si "
        "riego, elijo la hora más fresca de la mañana para que se evapore menos.",
        (("¿Cuánta agua me queda?", "agua"), VOLVER), enlace=("Ver todos los detalles", "/dashboard#datos"),
    ),
    "agua": Nodo("En los depósitos tienes:", (("¿Riego hoy?", "riego"), VOLVER), dato="agua"),
    # ---- avisos
    "aviso": Nodo(
        "Vamos a verlo. ¿Qué te dice el aviso?",
        (("La tierra está seca", "aviso_suelo_seco"), ("La tierra está encharcada", "aviso_suelo_mojado"),
         ("Hace mucho calor", "aviso_calor"), ("Puede helar", "aviso_frio"),
         ("Mucha humedad en el aire", "aviso_humedad"), ("El depósito está bajo", "aviso_deposito"),
         ("Un sensor no envía datos", "aviso_sin_senal"), ("No lo sé, ¿qué avisos tengo?", "avisos_activos")),
        animo="alerta",
    ),
    "avisos_activos": Nodo("Ahora mismo:", (("Me ha saltado un aviso", "aviso"), VOLVER), dato="alertas",
                           enlace=("Ver todas las alertas", "/alertas"), animo="alerta"),
    "aviso_suelo_seco": _nodo_consejo("humedad_suelo", "LOW", "La tierra está más seca de lo que debe"),
    "aviso_suelo_mojado": _nodo_consejo("humedad_suelo", "HIGH", "La tierra tiene demasiada agua"),
    "aviso_calor": _nodo_consejo("temperatura", "HIGH", "Hace demasiado calor"),
    "aviso_frio": _nodo_consejo("temperatura", "LOW", "Hace demasiado frío"),
    "aviso_humedad": _nodo_consejo("humedad_ambiente", "HIGH", "Hay mucha humedad en el aire"),
    "aviso_deposito": _nodo_consejo("nivel_deposito", "LOW", "El depósito se está quedando sin agua"),
    "aviso_sin_senal": _nodo_consejo("humedad_suelo", "offline", "Un sensor ha dejado de enviar datos"),
    # ---- mañana
    "manana": Nodo("Para las próximas 24 horas preveo:", (("¿Riego hoy?", "riego"), VOLVER), dato="prediccion",
                   enlace=("Ver las gráficas", "/dashboard#datos")),
    # ---- dinero
    "economia": Nodo("Las cuentas de esta finca:", (("¿Cómo apunto un gasto?", "ayuda_gasto"), VOLVER),
                     dato="economia", enlace=("Ver el detalle", "/dashboard#datos")),
    # ---- ayuda con la app
    "ayuda": Nodo(
        "Claro. ¿Qué quieres hacer?",
        (("Ver mis parcelas en el mapa", "ayuda_parcelas"), ("Cambiar los límites de un sensor", "ayuda_limites"),
         ("Programar un riego", "ayuda_programar"), ("Apuntar un gasto o una venta", "ayuda_gasto"),
         ("Descargar los datos", "ayuda_descargar"), ("Hablar con una persona", "persona")),
    ),
    "ayuda_parcelas": Nodo("En «Parcelas» ves todas tus fincas en el mapa, con un color según cómo están. Pulsa una "
                           "para ver su ficha y abrir su panel.", (("Otra duda con la app", "ayuda"), VOLVER),
                           enlace=("Ir a Parcelas", "/parcelas")),
    "ayuda_limites": Nodo("En «Ajustes» eliges un sensor y mueves sus límites (mínimo y máximo). Fuera de ellos salta "
                          "un aviso. Solo un administrador puede cambiarlos.", (("Otra duda con la app", "ayuda"), VOLVER),
                          enlace=("Ir a Ajustes", "/ajustes")),
    "ayuda_programar": Nodo("En el panel de la finca, en la tarjeta de riego, eliges los minutos y pulsas «Programar "
                            "riego». Cuando lo hayas hecho, márcalo como hecho. Lo pueden hacer técnicos y "
                            "administradores.", (("Otra duda con la app", "ayuda"), VOLVER),
                            enlace=("Ir al panel", "/dashboard")),
    "ayuda_gasto": Nodo("En el panel de la finca, en «Datos de la finca» → Economía, pulsa «+ Apuntar», elige si es gasto o ingreso, la "
                        "categoría y el importe. Lo pueden hacer técnicos y administradores.",
                        (("Otra duda con la app", "ayuda"), VOLVER), enlace=("Ver en el panel", "/dashboard#datos")),
    "ayuda_descargar": Nodo("En el panel de la finca, en «Datos de la finca», «Descargar lecturas» te da todas las lecturas de la semana. Elige "
                            "«Para Excel» si lo vas a abrir con Excel. Desde la gráfica del panel puedes bajar también "
                            "el resumen que se ve.", (("Otra duda con la app", "ayuda"), VOLVER),
                            enlace=("Ver en el panel", "/dashboard#datos")),
    "persona": Nodo("Yo solo sé lo que me han enseñado. Para algo más, habla con el técnico de tu finca o con quien "
                    "te dio de alta en Demeter (lo ves en «Usuarios» si eres administrador).", (VOLVER,)),
}


# ---------------------------------------------------------------- frases con datos reales


def _n(valor: Optional[float], decimales: int = 0) -> str:
    if valor is None:
        return "—"
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "_").replace(".", ",").replace("_", ".")


TIPOS = {"temperatura": "la temperatura", "humedad_suelo": "la humedad del suelo", "luminosidad": "la luz",
         "humedad_ambiente": "la humedad del aire", "nivel_deposito": "el nivel del depósito"}


def texto_dato(dato: str, datos: Any) -> str:
    """La frase de Demetreo con los datos de la API. ``datos`` es el JSON del endpoint de :data:`DATOS`
    (en ``prediccion``, una lista de ``(sensor, predicción o None)``). Sin datos, lo dice."""
    if datos is None or isinstance(datos, Exception):
        return "Ahora mismo no consigo esos datos. Prueba otra vez en un momento."
    if dato == "riego":
        return datos.get("summary") or "No tengo consejo de riego para esta finca."
    if dato == "agua":
        tanques = datos.get("tanks") or []
        if not tanques:
            return "Esta finca no tiene depósitos con datos."
        partes = [f"{t.get('name', 'Depósito')}: {_n(t.get('available_l'))} L ({_n(t.get('level_pct'))} %)"
                  for t in tanques]
        return f"{_n(datos.get('available_l'))} litros en total. " + "; ".join(partes) + "."
    if dato == "alertas":
        activas = [a for a in datos if not a.get("resolved_at")]
        if not activas:
            return "No tienes ningún aviso activo. Todo en orden."
        lista = "; ".join(a.get("message", "") for a in activas[:3])
        mas = f" y {len(activas) - 3} más" if len(activas) > 3 else ""
        return f"Tienes {len(activas)} aviso{'s' if len(activas) != 1 else ''}: {lista}{mas}."
    if dato == "prediccion":
        cruces = [(x, p) for x, p in datos if p and p.get("crossing")]
        if not datos:
            return "Esta finca no tiene sensores todavía."
        if not cruces:
            return "Nada fuera de lo normal: ningún sensor debería salirse de sus límites en 24 horas."
        frases = []
        for x, p in cruces:
            lado = "bajará de su mínimo" if p["crossing"]["type"] == "LOW" else "subirá de su máximo"
            frases.append(f"{TIPOS.get(x.get('type', ''), 'un sensor')} ({x.get('id', '')}) {lado}")
        return "Ojo: " + "; ".join(frases) + ". Mira la hora exacta en las gráficas."
    if dato == "economia":
        saldo = datos.get("balance", 0)
        estado = "vas ganando" if saldo >= 0 else "vas perdiendo"
        return (f"Ingresos {_n(datos.get('income'), 2)} €, gastos {_n(datos.get('expense'), 2)} €: "
                f"{estado} {_n(abs(saldo), 2)} €.")
    return ""


def destinos(nodo: Nodo) -> list[str]:
    return [d for _, d in nodo.opciones]
