"""Estado del chatbot «Pregúntale a Demetreo» (árbol de decisiones de ``demeter/services/chatbot.py``).

Guarda la conversación (burbujas de Demetreo y del usuario), las opciones del nodo actual y la finca sobre la
que responde (``pid``, con la lista de fincas del usuario para cambiarla). Al elegir una opción se añade la burbuja
del usuario y la de Demetreo; si el nodo tiene ``dato``, se piden a la API los datos reales de la finca.
Las peticiones van fuera de ``async with self`` para no bloquear el resto de eventos de la pestaña.
"""

from __future__ import annotations

from typing import Any

import reflex as rx

from demeter.despliegue import pagina

from demeter.services import chatbot as arbol
from demeter.state import api
from demeter.state.auth import AuthState
from demeter.state.parcelas import ParcelasState

MAX_BURBUJAS = 40  # la conversación no crece sin fin


def ruta_enlace(ruta: str, pid: int = 0) -> str:
    """Los enlaces al panel van a la finca del chat (``/dashboard?parcela=ID``), con su ``#ancla`` si la llevan."""
    if not ruta.startswith("/dashboard"):
        return ruta
    ancla = ruta[ruta.index("#"):] if "#" in ruta else ""
    return f"/dashboard?parcela={pid}{ancla}" if pid else "/parcelas"  # sin finca, a elegirla


def elegir_pid(fincas: list[dict[str, Any]], pedida: str = "", ruta: str = "", seleccionada: int = 0) -> int:
    """La finca del chat: ``?parcela=`` si existe; en /parcelas, la abierta en el mapa; si no, la primera (0 = ninguna)."""
    ids = [int(f["id"]) for f in fincas]
    if pedida.isdigit() and int(pedida) in ids:
        return int(pedida)
    if ruta.rstrip("/") == "/parcelas" and seleccionada in ids:  # 0 nunca está en ids
        return seleccionada
    return ids[0] if ids else 0


def burbuja_demetreo(nodo: arbol.Nodo, extra: str = "", pid: int = 0) -> dict[str, Any]:
    texto = f"{nodo.texto} {extra}".strip() if extra else nodo.texto
    return {
        "quien": "demetreo", "texto": texto, "pasos": list(nodo.pasos), "animo": nodo.animo,
        "enlace_texto": nodo.enlace[0] if nodo.enlace else "",
        "enlace_ruta": ruta_enlace(nodo.enlace[1], pid) if nodo.enlace else "",
    }


def burbuja_usuario(texto: str) -> dict[str, Any]:
    return {"quien": "tu", "texto": texto, "pasos": [], "animo": "", "enlace_texto": "", "enlace_ruta": ""}


def opciones(nodo: arbol.Nodo) -> list[dict[str, str]]:
    return [{"texto": t, "destino": d} for t, d in nodo.opciones]


class ChatbotState(rx.State):
    """Estado del chatbot."""

    abierto: bool = False  # el panel flotante (solo lo usa el chat de /dashboard, /parcelas y /alertas)
    pid: int = 0  # finca sobre la que responde
    fincas: list[dict[str, Any]] = []  # {"id", "nombre"} para las pastillas
    mensajes: list[dict[str, Any]] = [burbuja_demetreo(arbol.ARBOL[arbol.INICIO])]
    botones: list[dict[str, str]] = opciones(arbol.ARBOL[arbol.INICIO])
    pensando: bool = False

    @rx.var
    def mensajes_al_reves(self) -> list[dict[str, Any]]:
        """Del más nuevo al más viejo: la caja los pinta con ``column-reverse`` y así se queda
        siempre abajo, en el último mensaje, sin tener que mover el scroll con JavaScript."""
        return list(reversed(self.mensajes))

    @rx.event
    def abrir(self):
        self.abierto = True
        return rx.call_script("setTimeout(() => document.getElementById('dm-chat-cerrar')?.focus(), 60)")

    @rx.event
    def alternar(self):
        return ChatbotState.cerrar if self.abierto else ChatbotState.abrir

    @rx.event
    def tecla(self, tecla: str):
        """Esc cierra el panel (se escucha en la ventana solo mientras está abierto)."""
        if tecla == "Escape" and self.abierto:
            return ChatbotState.cerrar

    @rx.event
    def cerrar(self):
        self.abierto = False
        return rx.call_script("document.getElementById('dm-chat-fab')?.focus()")

    @rx.event
    def reiniciar(self):
        self.mensajes = [burbuja_demetreo(arbol.ARBOL[arbol.INICIO])]
        self.botones = opciones(arbol.ARBOL[arbol.INICIO])
        self.pensando = False

    @rx.event
    def cambiar_finca(self, pid: int):
        """Otra finca: el árbol vuelve al inicio."""
        self.pid = pid
        return ChatbotState.reiniciar

    @rx.event(background=True)
    async def cargar_fincas(self):
        """Al montarse el chat: las fincas del usuario y la que toca según la URL (ver :func:`elegir_pid`)."""
        async with self:
            token = (await self.get_state(AuthState)).token
            url = self.router.url
            pedida, ruta = url.query_parameters.get("parcela", ""), pagina(url.path)
            seleccionada = (await self.get_state(ParcelasState)).seleccionada
        if not token:
            return
        try:
            fincas = [f for f in await api.get("/api/parcels", token) if f.get("is_active", True)]
        except api.ApiError:
            fincas = []
        pid = elegir_pid(fincas, pedida, ruta, seleccionada)
        async with self:
            self.fincas = [{"id": int(f["id"]), "nombre": f.get("name", "")} for f in fincas]
            if pid != self.pid:
                self.pid = pid
                self.mensajes = [burbuja_demetreo(arbol.ARBOL[arbol.INICIO])]
                self.botones = opciones(arbol.ARBOL[arbol.INICIO])

    @rx.event(background=True)
    async def elegir(self, destino: str, etiqueta: str):
        nodo = arbol.ARBOL.get(destino)
        if nodo is None:
            return
        async with self:
            self.mensajes = [*self.mensajes, burbuja_usuario(etiqueta)][-MAX_BURBUJAS:]
            self.botones = []
            pid = self.pid
            token = (await self.get_state(AuthState)).token
            self.pensando = bool(nodo.dato)
        extra = await self._dato(nodo.dato, token, pid) if nodo.dato else ""
        async with self:
            if pid != self.pid:  # cambió de finca (o reinició) mientras esperaba: esta respuesta ya no vale
                return
            self.pensando = False
            self.mensajes = [*self.mensajes, burbuja_demetreo(nodo, extra, pid)][-MAX_BURBUJAS:]
            self.botones = opciones(nodo)

    @staticmethod
    async def _dato(dato: str, token: str, pid: int) -> str:
        """La frase con los datos reales de la finca elegida."""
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
