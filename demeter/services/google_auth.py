"""Entrar con Google: comprobar el «ID token» que da el botón de Google.

El navegador obtiene el token de Google (botón «Sign in with Google») y lo manda a
``POST /api/auth/google``. Aquí se comprueba que **es de Google y es para esta app**:

- la firma, con las claves públicas de Google (RS256; se descargan y se guardan una hora);
- ``iss`` (``accounts.google.com``), ``aud`` (nuestro ``DEMETER_GOOGLE_CLIENT_ID``) y ``exp``;
- que Google dice que el correo está verificado (``email_verified``).

Sin ``DEMETER_GOOGLE_CLIENT_ID`` esta función no está disponible y la API lo dice con un 503.
"""

from __future__ import annotations

import os
from typing import Any

import jwt

JWKS_URL = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("https://accounts.google.com", "accounts.google.com")


class GoogleAuthError(Exception):
    """El token no es válido (firma, caducidad, destinatario…) o Google no pudo comprobarse."""


def client_id() -> str:
    return os.environ.get("DEMETER_GOOGLE_CLIENT_ID", "").strip()


_jwks: jwt.PyJWKClient | None = None


def _signing_key(token: str):
    """La clave pública de Google con la que se firmó el token. Aparte para sustituirla en pruebas."""
    global _jwks
    if _jwks is None:
        _jwks = jwt.PyJWKClient(JWKS_URL, cache_keys=True, lifespan=3600, timeout=5)
    return _jwks.get_signing_key_from_jwt(token).key


def verify_id_token(token: str, audience: str) -> dict[str, Any]:
    """Las claims del token si es válido para ``audience`` (el client id). ``GoogleAuthError`` si no."""
    try:
        claims = jwt.decode(
            token, _signing_key(token), algorithms=["RS256"], audience=audience,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except (jwt.PyJWTError, OSError, ValueError) as e:  # firma, caducidad, audiencia, o sin red para las claves
        raise GoogleAuthError(str(e)) from e
    if claims.get("iss") not in ISSUERS:
        raise GoogleAuthError("El token no lo emitió Google")
    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise GoogleAuthError("El token no trae identificador de usuario")
    return claims


def email_is_verified(claims: dict[str, Any]) -> bool:
    """Google manda ``email_verified`` como booleano o, a veces, como el texto ``"true"``."""
    value = claims.get("email_verified")
    return value is True or (isinstance(value, str) and value.lower() == "true")
