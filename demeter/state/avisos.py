"""Aviso de alerta nueva con Demetreo, en todas las pantallas con sesión.

Cuando el motor de alertas abre una alerta (un sensor sale de su margen o se calla), Demetreo se asoma por abajo con
lo que ha pasado y qué hacer, y un enlace al panel de esa finca. El aviso lo pinta ``assets/proto/mascota.js``; este
estado vigila la API y le pasa la alerta por atributos ``data-*`` de un nodo oculto del layout (``[data-aviso-real]``).

- Al entrar se apunta cuál es la última alerta que ya existía: solo se avisa de las que se abren **después**.
- Si entran varias a la vez se avisa de la más reciente y se dice cuántas son («3 alertas nuevas»).
- De paso, el contador de alertas sin leer de la barra deja de ser el de la maqueta en todas las pantallas.
- Las reglas para no molestar (una cada 3 min, se va sola, espera a que termine la guía de Parcelas) están en
  ``mascota.js``.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any

import reflex as rx

from demeter.despliegue import pagina

from demeter.state import api
from demeter.state import parcelas_vista as vista
from demeter.state.auth import AuthState
from demeter.state.ui import UIState

REFRESCO_S = 10  # cada cuánto se mira si hay alertas nuevas
ULTIMAS = 20  # cuántas alertas recientes se piden cada vez
# Pantallas sin sesión: ahí no se vigila (y la vigilancia se para al llegar a una de ellas).
PUBLICAS = {"", "/", "/login", "/registro", "/salir"}
ESTADO_SNAP = {"LOW": "LOW", "HIGH": "HIGH", "OFFLINE": "offline"}


def aviso_de(alerta: dict, sensor: dict | None, finca: str, ahora: datetime, nuevas: int = 1) -> dict[str, Any]:
    """Lo que dice Demetreo de una alerta: las mismas frases que la tarjeta de la finca en Parcelas.

    ``sensor`` es el de ``/api/parcels/{id}/sensors`` (``None`` si ya no existe); de la alerta se usan la lectura
    y el margen que había **cuando se abrió**, no los de ahora. Devuelve ``id``, ``k`` (la cabecera: «Alerta nueva ·
    Finca La Costa» o «3 alertas nuevas · …»), ``t`` (qué pasa), ``s`` (el detalle y qué hacer) y ``href``.
    """
    s = dict(sensor or {"id": alerta.get("sensor_id", ""), "type": "", "unit": ""})
    tipo = alerta.get("type", "")
    if tipo == "LOW":
        s["threshold_low"] = alerta.get("threshold")
    elif tipo == "HIGH":
        s["threshold_high"] = alerta.get("threshold")
    snap = {"sensor": s, "status": ESTADO_SNAP.get(tipo, "offline"),
            "last": {"value": alerta.get("value"), "timestamp": alerta.get("timestamp")}}
    frase = vista.accion([snap], None, ahora)
    if tipo == "OFFLINE" and not (sensor or {}).get("type"):
        frase = {"titulo": "Un sensor sin señal", "texto": alerta.get("message") or "No envía datos."}
    cab = "Alerta nueva" if nuevas <= 1 else f"{nuevas} alertas nuevas"
    pid = (sensor or {}).get("parcel_id")
    return {
        "id": int(alerta.get("id", 0)),
        "k": f"{cab} · {finca}" if finca else cab,
        "t": frase["titulo"].rstrip("."),
        "s": frase["texto"],
        "href": f"/dashboard?parcela={pid}" if pid else "/alertas",
    }


def nuevas_desde(alertas: list[dict], ultimo: int) -> list[dict]:
    """Las alertas abiertas después de ``ultimo`` y aún sin leer, de la más reciente a la más antigua."""
    return sorted((a for a in alertas if int(a.get("id", 0)) > ultimo and not a.get("acknowledged")),
                  key=lambda a: int(a["id"]), reverse=True)


async def _mapa_sensores(token: str) -> dict[str, dict]:
    """sensor_id → sensor (con el nombre de su finca en ``finca``), de todas las parcelas que ve el usuario."""
    parcelas = await api.get("/api/parcels", token)
    listas = await api.get_many(token, *((f"/api/parcels/{p['id']}/sensors", None) for p in parcelas))
    nombres = {p["id"]: p.get("name", "") for p in parcelas}
    return {s["id"]: {**s, "finca": nombres.get(s.get("parcel_id"), "")}
            for lista in listas if isinstance(lista, list) for s in lista}


class AvisosState(rx.State):
    """Vigila las alertas y deja la última nueva en ``aviso_*`` para que Demetreo la cuente."""

    # la última alerta nueva, campo a campo (el layout los pinta como atributos data-* para mascota.js)
    aviso_id: int = 0
    aviso_k: str = ""
    aviso_t: str = ""
    aviso_s: str = ""
    aviso_href: str = "/alertas"
    _ultimo: int = -1  # id de la última alerta vista (-1: aún no se ha mirado)
    _sensores: dict[str, dict] = {}  # caché de sensor_id → sensor (se renueva si llega uno que no está)
    _vigilando: bool = False

    @rx.event(background=True)
    async def vigilar(self):
        """Lo arranca el layout de las pantallas con sesión; una sola vigilancia por pestaña.

        Las peticiones a la API se hacen fuera de ``async with self`` para no bloquear el resto de eventos de la
        pestaña mientras tanto.
        """
        async with self:
            if self._vigilando:
                return
            self._vigilando = True
        try:
            while True:
                async with self:
                    if pagina(self.router.url.path) in PUBLICAS:
                        return
                    token = (await self.get_state(AuthState)).token
                    ultimo, sensores = self._ultimo, self._sensores
                if not token:
                    return
                try:
                    recientes, sin_leer, invitaciones = await asyncio.gather(
                        api.get("/api/alerts", token, {"limit": ULTIMAS}),
                        api.contar("/api/alerts", token, {"unread_only": "true"}),
                        api.get("/api/invitations", token),
                    )
                    tope = max((int(a["id"]) for a in recientes), default=0)
                    nuevas = nuevas_desde(recientes, ultimo) if ultimo >= 0 else []  # lo que ya había no es nuevo
                    aviso = None
                    if nuevas:
                        sid = nuevas[0].get("sensor_id", "")
                        if sid not in sensores:
                            sensores = await _mapa_sensores(token)
                        sensor = sensores.get(sid)
                        aviso = aviso_de(nuevas[0], sensor, (sensor or {}).get("finca", ""),
                                         datetime.now(timezone.utc), len(nuevas))
                except api.ApiError as e:
                    if e.caducada:  # la pantalla ya cierra la sesión por su cuenta
                        return
                    await asyncio.sleep(REFRESCO_S)
                    continue
                async with self:
                    self._ultimo = max(ultimo, tope)
                    self._sensores = sensores
                    if aviso:
                        self.aviso_id, self.aviso_k, self.aviso_t = aviso["id"], aviso["k"], aviso["t"]
                        self.aviso_s, self.aviso_href = aviso["s"], aviso["href"]
                    ui = await self.get_state(UIState)
                    ui.alertas_sin_leer = max(0, int(sin_leer))
                    ui.invitaciones_pendientes = len(invitaciones)
                await asyncio.sleep(REFRESCO_S)
        finally:
            async with self:
                self._vigilando = False
