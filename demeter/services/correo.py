"""Envío de correos (verificación de la cuenta).

Con ``DEMETER_SMTP_HOST`` configurado se envía de verdad por SMTP (con STARTTLS). Sin él, **el correo
no sale**: se escribe en el registro del servidor (el enlace de verificación se puede copiar de ahí) y
queda en ``OUTBOX`` en memoria. Así la demo y el desarrollo funcionan sin cuenta de correo.

Variables: ``DEMETER_SMTP_HOST``, ``DEMETER_SMTP_PORT`` (587), ``DEMETER_SMTP_USER``,
``DEMETER_SMTP_PASSWORD``, ``DEMETER_SMTP_FROM`` (por defecto el usuario). Con Gmail hace falta una
«contraseña de aplicación», no la de la cuenta.
"""

from __future__ import annotations

import logging
import os
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage

log = logging.getLogger(__name__)
OUTBOX: list["Mail"] = []  # lo último enviado (o que se habría enviado); para pruebas y desarrollo
OUTBOX_MAX = 50


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str


def configured() -> bool:
    return bool(os.environ.get("DEMETER_SMTP_HOST", "").strip())


def send(to: str, subject: str, body: str) -> bool:
    """Envía un correo. ``True`` si salió por SMTP; ``False`` si solo quedó en el registro (o falló).

    Nunca lanza: un correo que no sale no debe romper el registro (la persona puede pedir otro).
    """
    OUTBOX.append(Mail(to, subject, body))
    del OUTBOX[:-OUTBOX_MAX]
    if not configured():
        log.warning("Correo NO enviado (no hay DEMETER_SMTP_HOST). Para %s — %s\n%s", to, subject, body)
        return False
    try:
        user = os.environ.get("DEMETER_SMTP_USER", "")
        message = EmailMessage()
        message["From"] = os.environ.get("DEMETER_SMTP_FROM") or user
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP(os.environ["DEMETER_SMTP_HOST"], int(os.environ.get("DEMETER_SMTP_PORT", "587")),
                          timeout=10) as smtp:
            smtp.starttls()
            if user:
                smtp.login(user, os.environ.get("DEMETER_SMTP_PASSWORD", ""))
            smtp.send_message(message)
        return True
    except Exception as e:  # servidor caído, credenciales malas, dirección rechazada…
        log.error("No se pudo enviar el correo a %s: %s", to, e)
        return False
