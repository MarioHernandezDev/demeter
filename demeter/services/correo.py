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
from pathlib import Path

log = logging.getLogger(__name__)
OUTBOX: list["Mail"] = []  # lo último enviado (o que se habría enviado); para pruebas y desarrollo
OUTBOX_MAX = 50
LOGO = Path(__file__).resolve().parents[2] / "assets" / "marca" / "logo-negro.png"  # el aguacate de la barra (fondo transparente)


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str
    html: str | None = None


def configured() -> bool:
    return bool(os.environ.get("DEMETER_SMTP_HOST", "").strip())


def send(to: str, subject: str, body: str, raise_errors: bool = False, html: str | None = None) -> bool:
    """Envía un correo. ``True`` si salió por SMTP; ``False`` si solo quedó en el registro (o falló).

    Por defecto nunca lanza: un correo que no sale no debe romper el registro (la persona puede pedir
    otro). Con ``raise_errors=True`` (el comando de prueba) el error de SMTP se propaga para poder verlo.

    Con ``html`` el mensaje lleva las dos versiones (texto y HTML) y el logo incrustado como ``cid:logo``;
    quien no vea HTML lee ``body``.
    """
    OUTBOX.append(Mail(to, subject, body, html))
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
        if html:
            message.add_alternative(html, subtype="html")
            if LOGO.is_file():  # el logo viaja dentro del correo: no depende de que el cliente cargue imágenes
                message.get_payload()[1].add_related(LOGO.read_bytes(), "image", "png", cid="<logo>",
                                                     disposition="inline", filename="demeter.png")
        with smtplib.SMTP(os.environ["DEMETER_SMTP_HOST"], int(os.environ.get("DEMETER_SMTP_PORT", "587")),
                          timeout=10) as smtp:
            smtp.starttls()
            if user:
                smtp.login(user, os.environ.get("DEMETER_SMTP_PASSWORD", ""))
            smtp.send_message(message)
        return True
    except Exception as e:  # servidor caído, credenciales malas, dirección rechazada…
        if raise_errors:
            raise
        log.error("No se pudo enviar el correo a %s: %s", to, e)
        return False


# ---------------------------------------------------------------- comando de prueba

def _explicar(error: Exception) -> str:
    """Qué significa un error de SMTP, en cristiano y con lo que hay que mirar."""
    if isinstance(error, smtplib.SMTPAuthenticationError):
        return ("El servidor rechazó el usuario o la contraseña. Con Gmail hace falta una «contraseña de "
                "aplicación» (cuenta de Google → Seguridad → Verificación en 2 pasos → Contraseñas de "
                "aplicaciones), no la de la cuenta, y la verificación en 2 pasos activada.")
    if isinstance(error, (smtplib.SMTPRecipientsRefused, smtplib.SMTPSenderRefused)):
        return "El servidor rechazó el remitente o el destinatario: revisa DEMETER_SMTP_FROM y la dirección de destino."
    if isinstance(error, (ConnectionRefusedError, TimeoutError, OSError)):
        return ("No se pudo conectar con el servidor: revisa DEMETER_SMTP_HOST y DEMETER_SMTP_PORT (587 con "
                "STARTTLS) y que haya internet y el puerto no esté bloqueado.")
    if isinstance(error, smtplib.SMTPException):
        return "El servidor SMTP respondió con un error (ver abajo)."
    return "Error inesperado (ver abajo)."


def main(argv: list[str] | None = None) -> int:
    """``python -m demeter.services.correo destino@correo.es``: manda un correo de prueba **de verdad**.

    Lee la configuración del ``.env`` (y del entorno), la enseña (sin la contraseña) y envía un mensaje
    con un enlace de ejemplo. Termina con 0 si salió, 1 si no. Sirve para comprobar el SMTP antes de la demo.
    """
    import sys

    from demeter import entorno

    args = list(sys.argv[1:] if argv is None else argv)
    cargadas = entorno.cargar()
    if len(args) != 1 or "@" not in args[0]:
        print("Uso: python -m demeter.services.correo destino@correo.es")
        return 2
    print(f"Fichero .env: {'leído (' + ', '.join(cargadas) + ')' if cargadas else 'sin variables nuevas'}")
    if not configured():
        print("DEMETER_SMTP_HOST no está definido: el correo NO saldría. Pon en el .env:\n"
              "  DEMETER_SMTP_HOST=smtp.gmail.com\n  DEMETER_SMTP_PORT=587\n"
              "  DEMETER_SMTP_USER=tu-cuenta@gmail.com\n  DEMETER_SMTP_PASSWORD=la-contraseña-de-aplicación")
        return 1
    usuario = os.environ.get("DEMETER_SMTP_USER", "")
    print(f"Servidor: {os.environ['DEMETER_SMTP_HOST']}:{os.environ.get('DEMETER_SMTP_PORT', '587')}")
    print(f"Usuario:  {usuario or '(sin usuario)'}   Contraseña: {'definida' if os.environ.get('DEMETER_SMTP_PASSWORD') else 'VACÍA'}")
    print(f"Remitente: {os.environ.get('DEMETER_SMTP_FROM') or usuario}")
    print(f"Enviando a {args[0]} …")
    base = os.environ.get("DEMETER_PUBLIC_URL", "http://localhost:3000").rstrip("/")
    try:
        from demeter.services import correo_html

        p = correo_html.prueba(base)
        send(args[0], p.asunto, p.texto, raise_errors=True, html=p.html)
    except Exception as error:
        print(f"\n❌ No se pudo enviar.\n{_explicar(error)}\n\nDetalle técnico: {type(error).__name__}: {error}")
        return 1
    print("\n✅ Enviado. Mira la bandeja de entrada (y el spam) de esa dirección.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
