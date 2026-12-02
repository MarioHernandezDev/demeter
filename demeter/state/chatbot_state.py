"""Estado del chatbot «Pregúntale a Demetreo» (árbol de decisiones de ``demeter/services/chatbot.py``).

Guarda la conversación (burbujas de Demetreo y del usuario) y las opciones del nodo actual. Al
elegir una opción se añade la burbuja del usuario y la de Demetreo; si el nodo tiene ``dato``,
se piden a la API los datos reales de la parcela abierta en Insights para completar la frase.
"""

from __future__ import annotations

from typing import Any

import reflex as rx

from demeter.services import chatbot as arbol
from demeter.state import api
from demeter.state.auth import AuthState
from demeter.state.insights_state import InsightsState

MAX_BURBUJAS = 40  # la conversación no crece sin fin


def burbuja_demetreo(nodo: arbol.Nodo, extra: str = "") -> dict[str, Any]:
    texto = f"{nodo.texto} {extra}".strip() if extra else nodo.texto
    return {
        "quien": "demetreo", "texto": texto, "pasos": list(nodo.pasos), "animo": nodo.animo,
        "enlace_texto": nodo.enlace[0] if nodo.enlace else "", "enlace_ruta": nodo.enlace[1] if nodo.enlace else "",
    }


def burbuja_usuario(texto: str) -> dict[str, Any]:
    return {"quien": "tu", "texto": texto, "pasos": [], "animo": "", "enlace_texto": "", "enlace_ruta": ""}


def opciones(nodo: arbol.Nodo) -> list[dict[str, str]]:
    return [{"texto": t, "destino": d} for t, d in nodo.opciones]


class ChatbotState(rx.State):
    """Estado del chatbot."""

    mensajes: list[dict[str, Any]] = [burbuja_demetreo(arbol.ARBOL[arbol.INICIO])]
    botones: list[dict[str, str]] = opciones(arbol.ARBOL[arbol.INICIO])
    pensando: bool = False

    @rx.var
    def mensajes_al_reves(self) -> list[dict[str, Any]]:
        """Del más nuevo al más viejo: la caja los pinta con ``column-reverse`` y así se queda
        siempre abajo, en el último mensaje, sin tener que mover el scroll con JavaScript."""
        return list(reversed(self.mensajes))

    @rx.event
    def reiniciar(self):
        self.mensajes = [burbuja_demetreo(arbol.ARBOL[arbol.INICIO])]
        self.botones = opciones(arbol.ARBOL[arbol.INICIO])

    @rx.event
    async def elegir(self, destino: str, etiqueta: str):
        nodo = arbol.ARBOL.get(destino)
        if nodo is None:
            return
        self.mensajes = [*self.mensajes, burbuja_usuario(etiqueta)][-MAX_BURBUJAS:]
        self.botones = []
        extra = ""
        if nodo.dato:
            self.pensando = True
            yield
            extra = await self._dato(nodo.dato)
            self.pensando = False
        self.mensajes = [*self.mensajes, burbuja_demetreo(nodo, extra)][-MAX_BURBUJAS:]
        self.botones = opciones(nodo)

    async def _dato(self, dato: str) -> str:
        """La frase con los datos reales de la parcela abierta (la de Insights)."""
        token = (await self.get_state(AuthState)).token
        pid = (await self.get_state(InsightsState)).pid
        if not token or not pid:
            return arbol.texto_dato(dato, None)
        ruta = arbol.DATOS[dato].format(pid=pid)
        try:
            if dato == "prediccion":
                sensores = [x for x in await api.get(ruta, token) if x.get("is_active", True)]
                preds = await api.get_many(token, *[(f"/api/sensors/{x['id']}/prediction", None) for x in sensores])
                datos: Any = [(x, None if isinstance(p, Exception) else p) for x, p in zip(sensores, preds)]
            elif dato == "alertas":
                datos = await api.get(ruta, token, {"parcel_id": pid, "active": "true"})
            else:
                datos = await api.get(ruta, token)
        except api.ApiError:
            datos = None
        return arbol.texto_dato(dato, datos)
