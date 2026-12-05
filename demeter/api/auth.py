"""Quién es el usuario de cada petición (A3, issue #21).

``UserStore`` es la única puerta de la API a los usuarios guardados. Hoy hay una versión en
memoria con los tres usuarios de ejemplo (solo para pruebas) y otra, ``DbUserStore``, que lee de
la tabla ``users``: es la que usa la API. Los tests pueden cambiarla con
``api.dependency_overrides[get_user_store]``.
"""

from dataclasses import dataclass
from typing import Optional, Protocol

from fastapi import Depends, Header, HTTPException

from demeter.api import sample_data as d
from demeter.api import schemas as s
from demeter.db import repositorio as repo
from demeter.api.security import (
    DUMMY_HASH,
    create_access_token,
    decode_access_claims,
    hash_password,
    password_version,
    verify_password,
)


@dataclass
class StoredUser:
    """Usuario tal y como se guarda: con la huella de la contraseña (que nunca sale de aquí)."""

    user: s.User
    password_hash: str
    # Huella de la contraseña guardada (``security.password_version``): va en el token de sesión. Vacía
    # = no se comprueba (usuarios de ejemplo de las pruebas).
    password_version: str = ""


class UserStore(Protocol):
    def get_by_username(self, username: str) -> Optional[StoredUser]: ...

    def get_by_id(self, user_id: int) -> Optional[StoredUser]: ...


class DemoUserStore:
    """Usuarios de ejemplo (``admin``, ``tecnico``, ``lector``, contraseña ``demo1234``)."""

    def __init__(self) -> None:
        demo_hash = hash_password("demo1234")
        # Copias propias: cambiar a un usuario en un almacén no toca los datos de ejemplo.
        self._users = [StoredUser(u.model_copy(update={"email_verified": True}), demo_hash) for u in d.USERS.values()]

    def get_by_username(self, username: str) -> Optional[StoredUser]:
        return next((u for u in self._users if u.user.username == username), None)

    def get_by_id(self, user_id: int) -> Optional[StoredUser]:
        return next((u for u in self._users if u.user.id == user_id), None)


class DbUserStore:
    """Usuarios guardados en la base de datos (tabla ``users``, repositorio de B6)."""

    @staticmethod
    def _stored(row) -> Optional[StoredUser]:
        if row is None:
            return None
        user = s.User(
            id=row.id, username=row.username, role=row.role, is_active=row.is_active,
            email=row.email, email_verified=row.email_verified, requested_role=row.requested_role,
        )
        # Un usuario que solo entra con Google no tiene contraseña. ``DUMMY_HASH`` es de una
        # contraseña inventada y aleatoria, así que nunca coincide: para el login es una
        # contraseña incorrecta y tarda lo mismo que cualquier otra.
        return StoredUser(user=user, password_hash=row.password_hash or DUMMY_HASH,
                          password_version=password_version(row.password_hash))

    def get_by_username(self, username: str) -> Optional[StoredUser]:
        # Un nombre de usuario nunca lleva «@», así que un texto con «@» es un correo.
        row = repo.get_user_by_email(username) if "@" in username else repo.get_user_by_username(username)
        return self._stored(row)

    def get_by_id(self, user_id: int) -> Optional[StoredUser]:
        return self._stored(repo.get_user(user_id))


_db_store = DbUserStore()


def get_user_store() -> UserStore:
    return _db_store


# ---------------------------------------------------------------- login


def authenticate(store: UserStore, username: str, password: str) -> Optional[s.User]:
    """El usuario si el nombre y la contraseña son correctos y está activo; si no, ``None``.

    Tarda lo mismo exista o no el usuario, y no distingue «no existe», «contraseña mala» y
    «dado de baja»: así no se puede averiguar qué usuarios hay.
    """
    stored = store.get_by_username(username)
    ok = verify_password(password, stored.password_hash if stored else DUMMY_HASH)
    if stored is None or not ok or not stored.user.is_active:
        return None
    return stored.user


# ---------------------------------------------------------------- dependencias de FastAPI


def user_from_token(token: str, store: UserStore) -> Optional[s.User]:
    """El usuario al que pertenece un token de sesión, o ``None`` si no vale.

    Se vuelve a leer el usuario cada vez: si lo dieron de baja, lo borraron o le cambiaron el rol, vale
    desde ya aunque el token no haya caducado. Y si el token lleva la huella de la contraseña (``pv``) y
    ya no coincide, es que **cambió la contraseña** y ese token se descarta.
    """
    claims = decode_access_claims(token)
    stored = store.get_by_id(claims["sub"]) if claims else None
    if stored is None or not stored.user.is_active:
        return None
    if "pv" in claims and stored.password_version and claims["pv"] != stored.password_version:
        return None
    return stored.user


def session_for(store: UserStore, user: s.User) -> s.LoginResponse:
    """La respuesta de un inicio de sesión: token (con la huella de la contraseña) y usuario."""
    stored = store.get_by_id(user.id)
    pv = stored.password_version if stored and stored.password_version else None
    return s.LoginResponse(access_token=create_access_token(user.id, pv=pv), user=user)


def current_user(
    authorization: Optional[str] = Header(default=None),
    store: UserStore = Depends(get_user_store),
) -> s.User:
    scheme, _, token = (authorization or "").partition(" ")
    user = user_from_token(token.strip(), store) if scheme.lower() == "bearer" else None
    if user is None:
        raise HTTPException(
            401, "Falta el token o no es válido", headers={"WWW-Authenticate": "Bearer"}
        )
    return user


def require(*roles: str):
    def check(user: s.User = Depends(current_user)) -> s.User:
        if user.role not in roles:
            raise HTTPException(403, "No tienes permiso para hacer esto")
        return user

    return check


ANY = Depends(current_user)
# Editar ya no depende del rol de la cuenta sino del rol en CADA finca (``mi_rol`` / ``puede_editar``): cada ruta
# que escribe lo comprueba con ``_editable_parcel`` o ``_exige_edicion`` (403 al lector del grupo, 404 si no la ve).
# Todo el mundo empieza como técnico de sus propias fincas; ``EDITOR`` queda como nombre de «usuario con sesión».
EDITOR = ANY
ADMIN = Depends(require("admin"))
