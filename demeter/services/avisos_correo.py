"""Avisos por correo cuando se abre una alerta de un sensor.

Lo llaman la ingesta (lectura fuera de umbral) y el vigilante de sensores sin señal. Hace tres cosas
para que el buzón de nadie se llene:

- **Agrupa**: las alertas que llegan juntas salen en UN correo, ordenadas por finca.
- **No repite**: la misma alerta (mismo sensor y tipo) no vuelve a avisar hasta pasada una cooldown
  (``DEMETER_ALERT_EMAIL_COOLDOWN_MIN``, 60 por defecto). Un sensor que oscila alrededor del umbral no
  manda un correo por lectura. La cooldown vive en memoria: al reiniciar el servidor se vuelve a avisar.
- **Solo si hay SMTP**: sin ``DEMETER_SMTP_HOST`` no hace nada (ni cuenta como enviado ni llena el
  registro); las alertas siguen viéndose en la app y por WebSocket.

Destinatarios: la lista ``DEMETER_ALERT_EMAILS`` (separada por comas) si está definida (recibe todas las
alertas); si no, **por finca**: los administradores y técnicos de su grupo, o su dueño si es personal
(``repositorio.destinatarios_de_finca``), con el correo verificado. Cada persona recibe un solo correo con las
alertas de SUS fincas y nada de las demás. Se descartan las direcciones de ejemplo
(``@demeter.example``, ``example.com``…): son las de la demo y no existen.

Nunca lanza: un fallo de correo no debe romper la ingesta ni matar el vigilante.
"""

from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass

from demeter.db import conexion, repositorio as repo
from demeter.models import Parcel, Sensor
from demeter.services import correo, correo_html

log = logging.getLogger(__name__)

COOLDOWN_POR_DEFECTO_MIN = 60
_ultimo_aviso: dict[tuple[str, str], float] = {}  # (sensor, tipo) → instante (time.monotonic)

# Dominios reservados para ejemplos (RFC 2606 y 6761): nadie recibe correo ahí.
_RESERVADOS = {"example", "test", "invalid", "localhost"}
_DOMINIOS_EJEMPLO = {"example.com", "example.org", "example.net"}


@dataclass(frozen=True)
class AlertaNueva:
    """Lo mínimo de una alerta recién abierta. Se copia antes del ``commit`` (después la fila caduca)."""

    sensor_id: str
    type: str
    message: str

    @classmethod
    def de(cls, fila) -> "AlertaNueva":
        return cls(fila.sensor_id, fila.type, fila.message)


def limpiar() -> None:
    """Olvida los avisos ya enviados (para las pruebas)."""
    _ultimo_aviso.clear()


def _cooldown_s() -> float:
    try:
        return max(0.0, float(os.environ.get("DEMETER_ALERT_EMAIL_COOLDOWN_MIN", COOLDOWN_POR_DEFECTO_MIN))) * 60
    except ValueError:
        return COOLDOWN_POR_DEFECTO_MIN * 60


def _es_ejemplo(email: str) -> bool:
    dominio = email.rpartition("@")[2].lower()
    return dominio.rpartition(".")[2] in _RESERVADOS or dominio in _DOMINIOS_EJEMPLO or any(
        dominio.endswith("." + d) for d in _DOMINIOS_EJEMPLO)


def destinatarios(parcel_id: int) -> list[str]:
    """A quién se avisa de lo que pasa en la finca (ver la cabecera del módulo). Sin repetidos, en minúsculas."""
    explicita = os.environ.get("DEMETER_ALERT_EMAILS", "").strip()
    if explicita:
        correos = [c.strip().lower() for c in explicita.split(",") if "@" in c]
    else:
        correos = [
            u.email.lower() for u in repo.destinatarios_de_finca(parcel_id)
            if u.email_verified and u.email and not _es_ejemplo(u.email)
        ]
    return list(dict.fromkeys(correos))


def _por_finca(nuevas: list[AlertaNueva]) -> dict[int, tuple[str, list[correo_html.AlertaCorreo]]]:
    """Agrupa por finca (``id`` → nombre y alertas), con el nombre legible de cada sensor. Ignora sensores que ya no existen."""
    fincas: dict[int, tuple[str, list[correo_html.AlertaCorreo]]] = {}
    with conexion.open_session() as session:
        for alerta in nuevas:
            sensor = session.get(Sensor, alerta.sensor_id)
            finca = session.get(Parcel, sensor.parcel_id) if sensor else None
            if sensor is None or finca is None:
                continue
            fincas.setdefault(finca.id, (finca.name, []))[1].append(correo_html.AlertaCorreo(
                sensor=sensor.description or sensor.id, sensor_id=sensor.id, tipo=alerta.type,
                mensaje=alerta.message))
    return fincas


def _alertas_por_persona(
    fincas: dict[int, tuple[str, list[correo_html.AlertaCorreo]]],
) -> dict[str, dict[str, list[correo_html.AlertaCorreo]]]:
    """``correo`` → ``{nombre de finca: alertas}``: a cada persona, solo lo de las fincas de las que es destinataria."""
    personas: dict[str, dict[str, list[correo_html.AlertaCorreo]]] = {}
    for parcel_id, (nombre, alertas) in fincas.items():
        for c in destinatarios(parcel_id):
            personas.setdefault(c, {}).setdefault(nombre, []).extend(alertas)
    return personas


def avisar(nuevas: list[AlertaNueva], ahora: float | None = None) -> int:
    """Manda el correo de las alertas nuevas. Devuelve a cuántas personas se lo envió (0 si nada que decir)."""
    try:
        if not nuevas or not correo.configured():
            return 0
        ahora = time.monotonic() if ahora is None else ahora
        pasada = _cooldown_s()
        pendientes = [
            a for a in nuevas
            if (a.sensor_id, a.type) not in _ultimo_aviso or ahora - _ultimo_aviso[(a.sensor_id, a.type)] >= pasada
        ]
        if not pendientes:
            return 0
        fincas = _por_finca(pendientes)
        personas = _alertas_por_persona(fincas)
        if not personas:
            return 0
        for a in pendientes:
            _ultimo_aviso[(a.sensor_id, a.type)] = ahora
        enviados = 0
        # Un correo por persona, solo con las alertas de sus fincas: nadie ve las direcciones de las demás.
        for c, sus_fincas in personas.items():
            mail = correo_html.avisos(sus_fincas)
            enviados += correo.send(c, mail.asunto, mail.texto, html=mail.html)
        return enviados
    except Exception:  # noqa: BLE001 - un aviso fallido no debe romper la ingesta
        log.exception("No se pudo enviar el aviso de alertas por correo")
        return 0
