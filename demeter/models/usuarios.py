"""Modelo de la tabla ``users`` (docs/modelo-datos.md, sección 3.1)."""

from datetime import datetime

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from .base import ahora_utc


class User(SQLModel, table=True):
    """Persona que puede entrar en la aplicación."""

    __tablename__ = "users"

    # Un usuario sin contraseña Y sin cuenta de Google no podría entrar nunca:
    # sería una fila inservible. La base de datos lo impide, en vez de confiar
    # en que el código de registro nunca falle.
    __table_args__ = (
        sa.CheckConstraint(
            "password_hash IS NOT NULL OR google_sub IS NOT NULL",
            name="ck_users_tiene_credencial",
        ),
        # Una solicitud de rol solo tiene sentido en quien AÚN no tiene el rol:
        # solo se puede pedir ser técnico y solo lo pide un lector. Con esta
        # restricción es imposible que quede una solicitud huérfana (por
        # ejemplo, de alguien que ya es admin), aunque falle algún código.
        sa.CheckConstraint(
            "requested_role IS NULL OR (requested_role = 'tecnico' AND role = 'lector')",
            name="ck_users_solicitud_rol",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(unique=True, index=True)

    # Obligatorio y único. Se guarda SIEMPRE en minúsculas (lo normaliza el
    # código antes de guardar), porque SQLite distingue mayúsculas al comparar
    # y "Ana@x.com" y "ana@x.com" serían dos cuentas distintas.
    email: str = Field(unique=True, index=True)

    # Falso hasta que la persona pulsa el enlace del correo. Es independiente
    # de ``is_active``: ese lo decide un administrador (baja), este lo decide
    # el correo. Mezclarlos permitiría que un usuario dado de baja se
    # reactivara solo verificando su correo.
    email_verified: bool = Field(default=False)

    # Vacío si la cuenta solo entra con Google.
    password_hash: str | None = Field(default=None)

    # Identificador estable de la cuenta de Google (el campo "sub" de su
    # token). Las cuentas de Google se enlazan SOLO por aquí, nunca por email:
    # si no, alguien podría registrarse con el correo de otra persona y
    # quedarse con su cuenta. Único; vacío si no usa Google. SQLite permite
    # varias filas con valor vacío en una columna única.
    google_sub: str | None = Field(default=None, unique=True, index=True)

    role: str

    # «Quiero ser técnico»: lo marca la persona al registrarse y SOLO es un aviso
    # para el administrador; no concede ningún permiso (la decisión 30 sigue
    # igual: toda cuenta nueva es lector hasta que un admin le sube el rol).
    # Vacío = sin solicitud. Solo puede valer ``tecnico`` y solo en un lector
    # (``ck_users_solicitud_rol``). Se cierra al subir el rol, al dar de baja
    # o al descartarla; dejar al usuario como lector NO la cierra.
    requested_role: str | None = Field(default=None)

    is_active: bool = Field(default=True)
    created_at: datetime = Field(default_factory=ahora_utc)
