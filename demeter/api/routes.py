"""Endpoints de la API (contrato A1/A2, issue #20).

Todo lee y escribe en la base de datos a través del repositorio (``demeter.db.repositorio``) y
los servicios; ``sample_data`` ya no se usa aquí (solo lo usan los usuarios de ejemplo de las
pruebas y los tests de predicción y riego para generar series).

Permisos (login real con bcrypt y JWT, ver ``auth.py``; usuarios en la BD):
- lector: solo lectura.
- tecnico: lectura + editar terreno, costes y colocar sensores.
- admin: todo, incluidos usuarios y umbrales de sensores.
La ingesta (``POST /api/sensors/{id}/data``) no usa usuario sino la cabecera ``X-API-Key``.
"""

import asyncio
import hmac
import json
import os
import re
from datetime import date, datetime, timedelta, timezone
from typing import Literal, Optional

from fastapi import (
    APIRouter, BackgroundTasks, Depends, Header, HTTPException, Query, Request, Response, WebSocket,
    WebSocketDisconnect, WebSocketException,
)

from sqlmodel import select

from demeter.api import schemas as s
from demeter.api.auth import (
    ADMIN, ANY, EDITOR, DbUserStore, UserStore, authenticate, get_user_store, session_for, user_from_token,
)
from demeter.api.geo import polygon_area_m2, polygon_centroid
from demeter.api.ranges import out_of_range
from demeter.api.security import (
    create_purpose_token, decode_purpose_token, hash_password, password_version, verify_password,
)
from demeter.db import conexion, cultivos
from demeter.db import repositorio as repo
from demeter.services.alert_rules import card_status
from demeter.services import avisos_correo, correo, correo_html, eventos, google_auth, limite
from demeter.services import export as export_service
from demeter.services import history as history_service
from demeter.services import weather as weather_service
from demeter.services.forecast import predict_sensor
from demeter.services import riego_simulacion, riegos
from demeter.services import sensor_placement
from demeter.services.irrigation import DEFAULT_FLOW_L_MIN, point_in_polygon, recommend
from demeter.models import Planting, Zone
from demeter.services import acceso, umbrales
from demeter.services.alerts import evaluar_lectura, umbrales_de_la_finca

VERSION = "0.1.0-contrato"
INGEST_KEY = os.environ.get("DEMETER_INGEST_KEY", "demo-ingest-key")

RECENT_POINTS = 20  # valores del mini histórico de cada tarjeta
DASHBOARD_ALERTS = 5  # alertas que enseña el dashboard
WS_POLL_SECONDS = 2.0  # cada cuánto mira la BD el WebSocket del dashboard

router = APIRouter(prefix="/api")


# ---------------------------------------------------------------- dependencias
# (quién es el usuario y qué rol exige cada endpoint: ver demeter/api/auth.py)


# ---------------------------------------------------------------- salud y auth


@router.get("/health", response_model=s.Health, tags=["sistema"])
def health():
    return s.Health(version=VERSION)


_LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def _client_ip(request: Request) -> str:
    """La IP de quien hace la petición, para los límites de intentos.

    La interfaz (el backend de Reflex) llama a esta API desde la misma máquina, así que sin más todos
    los usuarios compartirían la IP 127.0.0.1 y un solo visitante agotaría el límite de todos. Por eso,
    **solo cuando la petición llega desde la propia máquina**, se acepta la IP real que reenvía la
    interfaz en ``X-Forwarded-For``. Desde fuera esa cabecera se ignora: nadie puede falsearla para
    saltarse el límite.
    """
    host = request.client.host if request.client else "desconocida"
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if host in _LOOPBACK and forwarded:
        return forwarded[:64]
    return host


def _env_flag(name: str, default: bool) -> bool:
    return os.environ.get(name, "1" if default else "0").strip().lower() not in ("0", "false", "no", "")


def registration_enabled() -> bool:
    return _env_flag("DEMETER_REGISTRATION", True)


def verification_required() -> bool:
    return _env_flag("DEMETER_REQUIRE_VERIFIED_EMAIL", False)


LOGIN_ATTEMPTS = (10, 300.0)  # intentos fallidos por IP y usuario, en 5 min
REGISTER_ATTEMPTS = (5, 3600.0)  # cuentas nuevas por IP, en 1 h
RESEND_ATTEMPTS = (3, 3600.0)  # reenvíos del correo por IP y correo, en 1 h
GOOGLE_ATTEMPTS = (30, 60.0)  # entradas con Google por IP, en 1 min
VERIFY_TOKEN_MINUTES = 48 * 60
DEFAULT_ROLE = "lector"  # etiqueta de toda cuenta nueva (registro o Google). Ya no limita nada: editar depende del rol en cada finca (todo el mundo es admin de las suyas)


@router.get("/auth/config", response_model=s.AuthConfig, tags=["auth"])
def auth_config():
    """Qué formas de entrar hay (público): crear cuenta, verificar el correo, entrar con Google."""
    client_id = google_auth.client_id()
    return s.AuthConfig(
        registration_enabled=registration_enabled(), email_verification_required=verification_required(),
        google_enabled=bool(client_id), google_client_id=client_id or None,
    )


@router.post("/auth/login", response_model=s.LoginResponse, tags=["auth"])
def login(body: s.LoginRequest, request: Request, store: UserStore = Depends(get_user_store)):
    """Devuelve un token JWT (caduca en 60 min). Ejemplo: ``admin`` / ``demo1234``.

    Se puede entrar con el nombre de usuario o con el correo. Tras 10 fallos seguidos (misma IP y
    mismo usuario) se bloquea 5 min (429). Si la cuenta aún no tiene el correo verificado y se pide
    verificarlo, 403 (solo tras acertar la contraseña, para no revelar qué cuentas existen).
    """
    key = f"login|{_client_ip(request)}|{body.username.strip().lower()}"
    if limite.too_many(key, *LOGIN_ATTEMPTS):
        raise HTTPException(429, "Demasiados intentos. Espera unos minutos y vuelve a probar")
    user = authenticate(store, body.username, body.password)
    if user is None:
        limite.record(key, LOGIN_ATTEMPTS[1])
        raise HTTPException(401, "Usuario o contraseña incorrectos")
    limite.reset(key)
    if verification_required() and not user.email_verified:
        raise HTTPException(403, "Tienes que verificar tu correo: busca el enlace que te enviamos")
    return session_for(store, user)


# ---------------------------------------------------------------- crear cuenta y verificar el correo

_REGISTERED = "Si el correo es nuevo, te hemos enviado un enlace para verificarlo."


def _verification_mail(user_id: int, username: str, email: str) -> None:
    token = create_purpose_token("verify-email", user_id, VERIFY_TOKEN_MINUTES, email=email)
    base = os.environ.get("DEMETER_PUBLIC_URL", "http://localhost:3000").rstrip("/")
    mail = correo_html.verificacion(username, f"{base}/verificar?token={token}")
    correo.send(email, mail.asunto, mail.texto, html=mail.html)


@router.post("/auth/register", response_model=s.RegisterResult, status_code=202, tags=["auth"])
def register(body: s.RegisterRequest, request: Request, background: BackgroundTasks):
    """Crea una cuenta nueva con rol ``lector`` (un admin la sube de rol) y envía el enlace de verificación.

    - Nombre de usuario ya cogido: 409. Se guarda en minúsculas.
    - Correo ya usado: **la misma respuesta 202** de siempre y no se crea nada (no se revela qué correos
      tienen cuenta).
    - Máximo 5 cuentas por hora y por IP (429). Con ``DEMETER_REGISTRATION=0`` el registro está cerrado (403).
    - Por defecto la cuenta vale al momento; con ``DEMETER_REQUIRE_VERIFIED_EMAIL=1`` no se puede entrar sin verificar el correo.
    """
    if not registration_enabled():
        raise HTTPException(403, "El registro está cerrado: pide a un administrador que te cree la cuenta")
    key = f"register|{_client_ip(request)}"
    if limite.too_many(key, *REGISTER_ATTEMPTS):
        raise HTTPException(429, "Demasiadas cuentas nuevas desde esta conexión. Prueba más tarde")
    limite.record(key, REGISTER_ATTEMPTS[1])
    username = body.username.lower()
    required = verification_required()
    result = s.RegisterResult(message=_REGISTERED if required else "Cuenta creada. Ya puedes entrar.",
                              verification_required=required)
    if repo.get_user_by_username(username) is not None:
        raise HTTPException(409, "Ese nombre de usuario ya existe")
    try:
        user = repo.create_user(
            username=username, email=body.email, role=DEFAULT_ROLE,
            password_hash=hash_password(body.password), email_verified=not required,
            requested_role=body.requested_role,  # solo «tecnico»; el rol sigue siendo lector
        )
    except repo.AlreadyExistsError as e:
        if "username" in str(e):
            raise HTTPException(409, "Ese nombre de usuario ya existe")
        return result  # el correo ya tenía cuenta: misma respuesta, sin crear ni enviar nada
    repo.join_demo_group(user.id)  # la cuenta nueva ve la «Parcela por defecto» (lectora del grupo Demo)
    if required:
        background.add_task(_verification_mail, user.id, user.username, user.email)
    return result


@router.post("/auth/resend-verification", response_model=s.RegisterResult, status_code=202, tags=["auth"])
def resend_verification(body: s.EmailRequest, request: Request, background: BackgroundTasks):
    """Vuelve a enviar el enlace a una cuenta sin verificar. Responde igual exista o no la cuenta (3 por hora)."""
    key = f"resend|{_client_ip(request)}|{body.email.lower()}"
    if limite.too_many(key, *RESEND_ATTEMPTS):
        raise HTTPException(429, "Ya te lo hemos enviado varias veces. Revisa el correo (y el spam)")
    limite.record(key, RESEND_ATTEMPTS[1])
    row = repo.get_user_by_email(body.email)
    if row is not None and row.is_active and not row.email_verified:
        background.add_task(_verification_mail, row.id, row.username, row.email)
    return s.RegisterResult(message=_REGISTERED, verification_required=True)


@router.post("/auth/verify-email", response_model=s.LoginResponse, tags=["auth"])
def verify_email(body: s.TokenRequest):
    """Verifica el correo con el token del enlace y **abre sesión** (el token prueba que controla el buzón).

    Vale 48 h y solo para ese correo: si la cuenta cambió de correo, o el token está caducado o
    manipulado, 400. Repetirlo con una cuenta ya verificada también vale.
    """
    claims = decode_purpose_token(body.token, "verify-email")
    row = repo.get_user(claims["sub"]) if claims else None
    if row is None or not row.is_active or claims.get("email") != row.email:
        raise HTTPException(400, "El enlace no es válido o ha caducado. Pide uno nuevo")
    if not row.email_verified:
        repo.update_user(row.id, {"email_verified": True})
        row = repo.get_user(row.id)
    return session_for(get_user_store(), DbUserStore._stored(row).user)


# ---------------------------------------------------------------- entrar con Google


def _google_claims(id_token: str) -> dict:
    """Las claims de un ID token de Google ya comprobado, o el error HTTP que toque."""
    if not google_auth.client_id():
        raise HTTPException(503, "Entrar con Google no está configurado en este servidor")
    try:
        claims = google_auth.verify_id_token(id_token, google_auth.client_id())
    except google_auth.GoogleAuthError:
        raise HTTPException(401, "El token de Google no es válido")
    return claims


def _unique_username(email: str) -> str:
    """Un nombre de usuario libre sacado de la parte local del correo (``ana.perez@x.com`` → ``ana.perez``)."""
    base = re.sub(r"[^a-z0-9_.-]", "", email.split("@")[0].lower())[:24].ljust(3, "0")
    for n in range(1, 1000):
        name = base if n == 1 else f"{base}{n}"
        if repo.get_user_by_username(name) is None:
            return name
    raise HTTPException(500, "No se pudo elegir un nombre de usuario")


@router.post("/auth/google", response_model=s.LoginResponse, tags=["auth"])
def login_google(body: s.GoogleLoginRequest, request: Request):
    """Entra (o crea la cuenta) con el «ID token» del botón de Google.

    - La cuenta se identifica **solo por el identificador de Google** (``sub``), nunca por el correo:
      si no, quien controlara un correo igual en Google podría entrar en otra cuenta.
    - Primera vez: se crea con rol ``lector`` y correo ya verificado. Un admin la sube de rol.
    - Con el registro cerrado (``DEMETER_REGISTRATION=0``) no crea cuentas nuevas (403), pero las que ya
      existen siguen entrando.
    - Si ya hay una cuenta con ese correo pero sin Google enlazado: 409. Hay que entrar con la
      contraseña y enlazar Google desde la sesión (``POST /auth/google/link``).
    - 503 si el servidor no tiene ``DEMETER_GOOGLE_CLIENT_ID``; 401 si el token no vale o la cuenta está de baja.
    """
    key = f"google|{_client_ip(request)}"
    if limite.too_many(key, *GOOGLE_ATTEMPTS):
        raise HTTPException(429, "Demasiados intentos. Espera un minuto")
    limite.record(key, GOOGLE_ATTEMPTS[1])
    claims = _google_claims(body.id_token)
    row = repo.get_user_by_google_sub(claims["sub"])
    if row is None:
        if not registration_enabled():  # con el registro cerrado, Google tampoco crea cuentas nuevas
            raise HTTPException(403, "El registro está cerrado: pide a un administrador que te cree la cuenta")
        email = str(claims.get("email", "")).strip().lower()
        if not email or not google_auth.email_is_verified(claims):
            raise HTTPException(401, "Google no ha verificado el correo de esa cuenta")
        if repo.get_user_by_email(email) is not None:
            raise HTTPException(
                409, "Ya hay una cuenta con ese correo. Entra con tu contraseña y enlaza Google desde tu perfil"
            )
        try:
            nueva = repo.create_user(username=_unique_username(email), email=email, role=DEFAULT_ROLE,
                                     google_sub=claims["sub"], email_verified=True)
            repo.join_demo_group(nueva.id)
        except repo.AlreadyExistsError:
            raise HTTPException(409, "No se pudo crear la cuenta: el nombre o el correo ya existen")
        row = repo.get_user_by_google_sub(claims["sub"])
    if not row.is_active:
        raise HTTPException(401, "Esta cuenta está dada de baja")
    return session_for(get_user_store(), DbUserStore._stored(row).user)


@router.post("/auth/google/link", response_model=s.User, tags=["auth"])
def link_google(body: s.GoogleLoginRequest, user: s.User = ANY):
    """Enlaza tu cuenta (con sesión iniciada) a una cuenta de Google **con el mismo correo**.

    Es la única forma segura de unir una cuenta con contraseña y Google: se prueba que controlas las dos.
    409 si esa cuenta de Google ya está enlazada a otro usuario; 422 si el correo no coincide.
    """
    claims = _google_claims(body.id_token)
    if not google_auth.email_is_verified(claims) or str(claims.get("email", "")).strip().lower() != (user.email or ""):
        raise HTTPException(422, "El correo de Google no coincide con el de tu cuenta")
    other = repo.get_user_by_google_sub(claims["sub"])
    if other is not None and other.id != user.id:
        raise HTTPException(409, "Esa cuenta de Google ya está enlazada a otro usuario")
    updated = repo.update_user(user.id, {"google_sub": claims["sub"]})
    return updated


@router.get("/auth/me", response_model=s.User, tags=["auth"])
def me(user: s.User = ANY):
    return user


@router.get("/users", response_model=list[s.User], tags=["usuarios"])
def list_users(
    response: Response,
    q: Optional[str] = Query(default=None, max_length=100, description="Texto que debe llevar el nombre o el correo"),
    role: Optional[s.Role] = None,
    is_active: Optional[bool] = None,
    requested_role: Optional[Literal["tecnico"]] = Query(default=None, description="Solo quienes piden ese rol"),
    limit: int = Query(default=200, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _: s.User = ADMIN,
):
    """Los usuarios (solo admin), también los de baja, por id. Se pueden buscar por texto (nombre o
    correo), rol, estado o solicitud de rol pendiente (``requested_role=tecnico``). ``X-Total-Count`` trae
    cuántos cumplen el filtro, sin paginar."""
    users = repo.list_users()
    if q:
        needle = q.strip().lower()
        users = [u for u in users if needle in u.username.lower() or needle in (u.email or "")]
    if role is not None:
        users = [u for u in users if u.role == role]
    if is_active is not None:
        users = [u for u in users if u.is_active == is_active]
    if requested_role is not None:
        users = [u for u in users if u.requested_role == requested_role]
    response.headers["X-Total-Count"] = str(len(users))
    return users[offset:offset + limit]


@router.post("/users", response_model=s.User, status_code=201, tags=["usuarios"])
def create_user(body: s.UserCreate, _: s.User = ADMIN):
    """Crea un usuario con contraseña. La contraseña se guarda cifrada (bcrypt) y nunca se devuelve.

    Nombre de usuario o correo ya usados: 409. El correo se guarda en minúsculas.
    """
    try:
        return repo.create_user(
            username=body.username, email=body.email, role=body.role,
            password_hash=hash_password(body.password), email_verified=True,  # un admin responde del correo
        )
    except repo.AlreadyExistsError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


# --- «mi cuenta»: lo declarado aquí va ANTES de /users/{user_id}, para que «me» no se tome por un id

_EMAIL_CHANGE_MESSAGE = "Si el correo es nuevo, te hemos enviado un enlace para confirmarlo. Hasta abrirlo no cambia."


def _email_change_mail(user: s.User, new_email: str) -> None:
    token = create_purpose_token("change-email", user.id, VERIFY_TOKEN_MINUTES, email=new_email, old=user.email or "")
    base = os.environ.get("DEMETER_PUBLIC_URL", "http://localhost:3000").rstrip("/")
    mail = correo_html.cambio_correo(user.username, f"{base}/confirmar-correo?token={token}")
    correo.send(new_email, mail.asunto, mail.texto, html=mail.html)


def _reset_mail(row) -> None:
    token = create_purpose_token("reset-password", row.id, 60, pv=password_version(row.password_hash))
    base = os.environ.get("DEMETER_PUBLIC_URL", "http://localhost:3000").rstrip("/")
    mail = correo_html.restablecer(row.username, f"{base}/restablecer?token={token}")
    correo.send(row.email, mail.asunto, mail.texto, html=mail.html)


@router.patch("/users/me", response_model=s.ProfileResult, tags=["usuarios"])
def update_me(body: s.ProfileUpdate, request: Request, background: BackgroundTasks, user: s.User = ANY):
    """Cambia tu nombre de usuario o tu correo (solo lo enviado).

    - **Nombre:** se cambia al momento (en minúsculas); 409 si otro ya lo usa.
    - **Correo:** no cambia hasta que abras el enlace que se envía **al correo nuevo** (así nadie se
      queda con un correo equivocado ni se apropia de uno ajeno). Responde igual exista ya o no ese
      correo. Mientras tanto sigue valiendo el actual.
    - El rol y el estado no se cambian aquí: son cosa de un admin.
    """
    changes = body.model_dump(exclude_unset=True)
    pending = False
    if changes.get("username") and changes["username"].lower() != user.username:
        try:
            user = repo.set_username(user.id, changes["username"].lower()) or user
        except repo.AlreadyExistsError:
            raise HTTPException(409, "Ese nombre de usuario ya existe")
    new_email = (changes.get("email") or "").strip().lower()
    if new_email and new_email != (user.email or ""):
        key = f"email-change|{user.id}"
        if limite.too_many(key, *RESEND_ATTEMPTS):
            raise HTTPException(429, "Has pedido cambiar el correo demasiadas veces. Prueba más tarde")
        limite.record(key, RESEND_ATTEMPTS[1])
        pending = True
        if repo.get_user_by_email(new_email) is None:  # si ya es de otra cuenta, no se envía nada (y no se avisa)
            background.add_task(_email_change_mail, user, new_email)
    return s.ProfileResult(user=user, email_change_pending=pending, message=_EMAIL_CHANGE_MESSAGE if pending else "")


@router.post("/users/me/password", response_model=s.LoginResponse, tags=["usuarios"])
def change_my_password(
    body: s.PasswordChange, user: s.User = ANY, store: UserStore = Depends(get_user_store),
):
    """Cambia tu contraseña (hay que dar la actual). **Cierra todas las demás sesiones** y devuelve un
    token nuevo para esta. 403 si la actual no es correcta; 409 si la cuenta solo entra con Google;
    422 si la nueva es igual a la actual."""
    key = f"pwchange|{user.id}"
    if limite.too_many(key, 5, 900.0):
        raise HTTPException(429, "Demasiados intentos. Espera unos minutos")
    row = repo.get_user(user.id)
    if row is None or not row.password_hash:
        raise HTTPException(409, "Tu cuenta entra con Google y no tiene contraseña")
    if not verify_password(body.current_password, row.password_hash):
        limite.record(key, 900.0)
        raise HTTPException(403, "La contraseña actual no es correcta")
    if body.new_password == body.current_password:
        raise HTTPException(422, "La contraseña nueva debe ser distinta de la actual")
    limite.reset(key)
    repo.update_user(user.id, {"password_hash": hash_password(body.new_password)})
    return session_for(store, user)


def _admin_would_be_lost(target_id: int) -> bool:
    """``True`` si quitar de en medio a este usuario dejaría la aplicación sin ningún admin activo."""
    others = [u for u in repo.list_users() if u.role == "admin" and u.is_active and u.id != target_id]
    return not others


def _delete_account(user_id: int) -> None:
    if _admin_would_be_lost(user_id) and next((u for u in repo.list_users() if u.id == user_id), None).role == "admin":
        raise HTTPException(409, "Debe quedar al menos un admin activo")
    try:
        repo.delete_user(user_id)
    except repo.InUseError as e:
        raise HTTPException(
            409, f"{e}. No se puede eliminar: dale de baja (PATCH is_active) o pasa o borra antes lo que depende de él"
        )


@router.delete("/users/me", status_code=204, tags=["usuarios"])
def delete_me(body: s.DeleteAccount, user: s.User = ANY):
    """Elimina tu cuenta **para siempre** (no se puede deshacer; para algo reversible, pide la baja a un admin).

    Hay que confirmar: con tu **contraseña** si la cuenta tiene, o escribiendo tu **nombre de usuario**
    si solo entra con Google. 403 si no coincide. 409 si eres el último admin o tienes parcelas.
    """
    row = repo.get_user(user.id)
    if row is None:
        raise HTTPException(404, "Usuario no encontrado")
    key = f"delete|{user.id}"
    if limite.too_many(key, 5, 900.0):
        raise HTTPException(429, "Demasiados intentos. Espera unos minutos")
    if row.password_hash:
        confirmed = body.password is not None and verify_password(body.password, row.password_hash)
    else:
        confirmed = (body.confirm or "").strip().lower() == user.username.lower()
    if not confirmed:
        limite.record(key, 900.0)
        raise HTTPException(403, "No has confirmado: escribe tu contraseña" if row.password_hash
                            else "No has confirmado: escribe tu nombre de usuario")
    _delete_account(user.id)


@router.post("/users/{user_id}/password-reset", response_model=s.MessageResult, status_code=202, tags=["usuarios"])
def admin_send_password_reset(user_id: int, background: BackgroundTasks, _: s.User = ADMIN):
    """Envía al usuario el enlace para elegir una contraseña nueva (solo admin). El admin no la ve ni la elige."""
    row = repo.get_user(user_id)
    if row is None:
        raise HTTPException(404, "Usuario no encontrado")
    if not row.is_active:
        raise HTTPException(409, "El usuario está dado de baja")
    background.add_task(_reset_mail, row)
    return s.MessageResult(message="Enlace enviado al correo del usuario.")


@router.patch("/users/{user_id}", response_model=s.User, tags=["usuarios"])
def update_user(user_id: int, body: s.UserUpdate, admin: s.User = ADMIN):
    """Cambia el rol, la baja, el nombre de usuario o el correo de un usuario (solo admin). Solo lo enviado.

    Para no quedarse sin acceso, un admin no puede quitarse a sí mismo el rol ni darse de baja,
    y siempre debe quedar al menos un admin activo (409). Nombre o correo ya usados: 409. Un correo
    cambiado por un admin queda verificado (el admin responde de él).

    **Solicitud de rol:** ``{"requested_role": null}`` la **descarta** sin cambiar el rol. Aprobarla es cambiar el
    ``role`` a ``tecnico`` (o ``admin``): la solicitud se cierra sola, igual que al dar de baja. Dejar el rol como
    ``lector`` NO la cierra. Es el único campo que admite ``null``; otro valor da 422.
    """
    changes = body.model_dump(exclude_unset=True)
    if any(changes.get(k) is None for k in changes if k != "requested_role"):
        raise HTTPException(422, "Los campos enviados no pueden ser null")
    if changes.get("requested_role") is not None:
        raise HTTPException(422, "requested_role solo admite null (descartar la solicitud); la pide quien se registra")
    target = next((u for u in repo.list_users() if u.id == user_id), None)
    if target is None:
        raise HTTPException(404, "Usuario no encontrado")
    quita_admin = target.role == "admin" and target.is_active and (
        changes.get("role", "admin") != "admin" or changes.get("is_active", True) is False
    )
    if quita_admin:
        if target.id == admin.id:
            raise HTTPException(409, "No puedes quitarte a ti mismo el rol de admin ni darte de baja")
        if sum(u.role == "admin" and u.is_active for u in repo.list_users()) <= 1:
            raise HTTPException(409, "Debe quedar al menos un admin activo")
    updated = target
    try:
        if "username" in changes and changes["username"] != target.username:
            updated = repo.set_username(user_id, changes["username"]) or updated
        if "email" in changes and changes["email"].strip().lower() != (target.email or ""):
            updated = repo.set_email(user_id, changes["email"], email_verified=True) or updated
        basic = {k: v for k, v in changes.items() if k in ("role", "is_active", "requested_role")}
        if basic:
            updated = repo.update_user(user_id, basic) or updated
    except repo.AlreadyExistsError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))
    return updated


@router.delete("/users/{user_id}", status_code=204, tags=["usuarios"])
def delete_user(user_id: int, admin: s.User = ADMIN):
    """Elimina un usuario **para siempre** (solo admin). Es distinto de la baja (``PATCH is_active``), que se
    puede deshacer. No se puede borrar a uno mismo por aquí (usa ``DELETE /users/me``), ni al último admin
    activo, ni a quien tenga parcelas (409). Sus sesiones dejan de valer al instante."""
    target = next((u for u in repo.list_users() if u.id == user_id), None)
    if target is None:
        raise HTTPException(404, "Usuario no encontrado")
    if target.id == admin.id:
        raise HTTPException(409, "Para eliminar tu propia cuenta usa DELETE /users/me")
    _delete_account(user_id)


# ---------------------------------------------------------------- recuperar la contraseña y confirmar un correo nuevo


@router.post("/auth/forgot-password", response_model=s.RegisterResult, status_code=202, tags=["auth"])
def forgot_password(body: s.EmailRequest, request: Request, background: BackgroundTasks):
    """Envía el enlace para elegir una contraseña nueva. Responde igual exista o no la cuenta (3 por hora)."""
    key = f"forgot|{_client_ip(request)}|{body.email.lower()}"
    if limite.too_many(key, *RESEND_ATTEMPTS):
        raise HTTPException(429, "Ya te lo hemos enviado varias veces. Revisa el correo (y el spam)")
    limite.record(key, RESEND_ATTEMPTS[1])
    row = repo.get_user_by_email(body.email)
    if row is not None and row.is_active:
        background.add_task(_reset_mail, row)
    return s.RegisterResult(message="Si hay una cuenta con ese correo, te hemos enviado un enlace.",
                            verification_required=False)


@router.post("/auth/reset-password", response_model=s.MessageResult, tags=["auth"])
def reset_password(body: s.ResetPassword, request: Request):
    """Pone la contraseña nueva con el token del enlace del correo. **Solo sirve una vez** (el token lleva la
    huella de la contraseña vieja) y cierra todas las sesiones abiertas. También da el correo por verificado:
    quien lo abre controla ese buzón. 400 si está caducado, ya usado o manipulado."""
    key = f"reset|{_client_ip(request)}"
    if limite.too_many(key, 10, 900.0):
        raise HTTPException(429, "Demasiados intentos. Espera unos minutos")
    claims = decode_purpose_token(body.token, "reset-password")
    row = repo.get_user(claims["sub"]) if claims else None
    if row is None or not row.is_active or claims.get("pv") != password_version(row.password_hash):
        limite.record(key, 900.0)
        raise HTTPException(400, "El enlace no es válido o ya se usó. Pide uno nuevo")
    repo.update_user(row.id, {"password_hash": hash_password(body.new_password), "email_verified": True})
    return s.MessageResult(message="Contraseña cambiada. Ya puedes entrar con la nueva.")


@router.post("/auth/confirm-email-change", response_model=s.User, tags=["auth"])
def confirm_email_change(body: s.TokenRequest):
    """Confirma el correo nuevo con el token del enlace que se envió a ese correo. Lo deja verificado.
    400 si está caducado, manipulado, o si mientras tanto la cuenta cambió de correo; 409 si otro usuario
    ya tiene ese correo."""
    claims = decode_purpose_token(body.token, "change-email")
    row = repo.get_user(claims["sub"]) if claims else None
    if row is None or not row.is_active or claims.get("old") != row.email:
        raise HTTPException(400, "El enlace no es válido o ha caducado")
    try:
        user = repo.set_email(row.id, claims["email"], email_verified=True)
    except repo.AlreadyExistsError:
        raise HTTPException(409, "Ese correo ya lo usa otra cuenta")
    return user


@router.delete("/auth/google/link", response_model=s.User, tags=["auth"])
def unlink_google(user: s.User = ANY):
    """Quita el enlace de tu cuenta con Google. Solo si la cuenta tiene contraseña: si no, te quedarías
    sin forma de entrar (409)."""
    row = repo.get_user(user.id)
    if row is None or not row.google_sub:
        raise HTTPException(409, "Tu cuenta no está enlazada a Google")
    if not row.password_hash:
        raise HTTPException(409, "Tu cuenta solo entra con Google: crea antes una contraseña (recuperar contraseña)")
    return repo.update_user(user.id, {"google_sub": None})


# ---------------------------------------------------------------- parcelas y sensores
# Leen y escriben en la base de datos (repositorio de David, #13).


def _active_parcel_ids() -> set[int]:
    # Hasta que el repositorio rellene ``is_active`` en las parcelas, se deduce de aquí:
    # las que salen en la lista normal están activas y el resto está de baja.
    return {p.id for p in repo.list_parcels()}


def _con_acceso(parcel, user: s.User, accesos: dict | None = None):
    """La parcela con ``mi_rol``, ``puede_editar`` y el grupo de quien la consulta (ver demeter/services/acceso.py).

    ``accesos`` (``{parcel_id: ParcelAccess}``, de ``visible_parcels``) evita una consulta por finca en las listas.
    """
    fila = accesos.get(parcel.id) if accesos else None
    a = acceso.desde_acceso(fila) if fila else acceso.acceso_a_finca(user.id, parcel.id)
    return parcel.model_copy(update={
        "mi_rol": a.mi_rol, "puede_editar": a.puede_editar, "grupo_id": a.grupo_id, "grupo_nombre": a.grupo_nombre,
        "es_propietario": a.es_propietario,
    })


def _visible_parcel(parcel_id: int, user: s.User) -> tuple[s.ParcelDetail, bool]:
    """La parcela y si está activa. 404 si no existe o no es de quien pregunta (ni suya ni de uno de sus grupos).

    Una dada de baja solo existe para un admin de la plataforma (404 al resto).
    """
    parcel = repo.get_parcel(parcel_id)
    active = parcel_id in _active_parcel_ids() if parcel else False
    if parcel is None or (not active and user.role != "admin") or repo.parcel_role(user.id, parcel_id) is None:
        raise HTTPException(404, "Parcela no encontrada")
    return _con_acceso(parcel.model_copy(update={"is_active": active}), user), active


def _exige_edicion(parcel: s.ParcelDetail) -> None:
    """403 si quien consulta puede ver la finca pero no editarla (lector del grupo)."""
    if not parcel.puede_editar:
        raise HTTPException(403, "Tu rol en esta finca no permite editarla")


@router.get("/parcels", response_model=list[s.Parcel], tags=["parcelas"])
def list_parcels(include_inactive: bool = False, user: s.User = ANY):
    """Parcelas activas. Con ``include_inactive=true`` también las de baja (solo admin)."""
    if include_inactive and user.role != "admin":
        raise HTTPException(403, "Solo un admin puede ver las parcelas dadas de baja")
    active = _active_parcel_ids()
    accesos = {a.parcel_id: a for a in repo.visible_parcels(user.id, include_inactive=include_inactive)}
    return [
        _con_acceso(p.model_copy(update={"is_active": p.id in active}), user, accesos)
        for p in repo.list_parcels(include_inactive=include_inactive)
        if p.id in accesos  # solo las suyas o las de sus grupos
    ]


@router.post("/parcels", response_model=s.ParcelDetail, status_code=201, tags=["parcelas"])
def create_parcel(body: s.ParcelCreate, user: s.User = EDITOR):
    """«Añadir parcela»: se dibuja el contorno sobre el mapa y se da nombre, municipio y cultivo.

    - **El centro y los m² los calcula el servidor** a partir del contorno (el centro es el centro de masas
      de la superficie). Sin contorno hay que dar el centro (``latitude`` y ``longitude``); con contorno,
      si también se envía un centro se **ignora**.
    - La parcela nace **activa** y su propietario es quien la crea. Con ``group_id`` es del grupo (404 si no eres
      miembro, 403 si eres lector en él); sin él es personal. No crea sensores ni depósitos.
    - El nombre no puede repetirse entre las parcelas **activas** del mismo propietario, sin mirar
      mayúsculas ni espacios de más (409); una dada de baja libera su nombre.
    - Vale con cualquier sesión: una cuenta es admin de sus fincas personales. Con ``group_id`` hay que ser admin o
      técnico en ese grupo (403 si eres lector en él).
    """
    area = None
    if body.boundary is not None:
        try:
            area = polygon_area_m2(body.boundary)
            latitude, longitude = polygon_centroid(body.boundary)
        except ValueError as e:
            raise HTTPException(422, str(e))
        if area < 1:
            raise HTTPException(422, "El contorno no encierra una superficie: dibuja al menos tres puntos que no estén en línea")
    else:
        latitude, longitude = body.latitude, body.longitude
    if body.group_id is not None:
        rol = repo.group_role(user.id, body.group_id)
        if rol is None:  # no existe o no es suyo: igual que una finca ajena
            raise HTTPException(404, "Grupo no encontrado")
        if rol == "lector":
            raise HTTPException(403, "Un lector no puede crear fincas en el grupo")
    try:
        return _con_acceso(repo.create_parcel(
            owner_id=user.id, name=body.name, location=body.location, crop=body.crop,
            latitude=latitude, longitude=longitude, boundary=body.boundary, area_m2=area, group_id=body.group_id,
        ), user)
    except repo.AlreadyExistsError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.get("/groups", response_model=list[s.Group], tags=["grupos"])
def list_groups(user: s.User = ANY):
    """Mis grupos, con mi rol en cada uno (para elegir dónde crear una finca)."""
    return [
        s.Group(id=g.group.id, name=g.group.name, mi_rol=g.role, puede_crear_fincas=g.role in ("admin", "tecnico"))
        for g in repo.user_groups(user.id)
    ]


def _grupo_para(user: s.User, group_id: int) -> str:
    """Mi rol en el grupo. 404 si no existe o no soy miembro (igual que una finca ajena)."""
    rol = repo.group_role(user.id, group_id)
    if rol is None:
        raise HTTPException(404, "Grupo no encontrado")
    return rol


def _detalle_grupo(group_id: int, mi_rol: str) -> s.GroupDetail:
    grupo = repo.get_group(group_id)
    correos = {u.id: u.email for u in repo.list_users()} if mi_rol == "admin" else {}
    return s.GroupDetail(
        id=grupo.id, name=grupo.name, mi_rol=mi_rol, puede_crear_fincas=mi_rol in ("admin", "tecnico"),
        members=[s.GroupMemberOut(user_id=m.user_id, username=m.username, role=m.role, email=correos.get(m.user_id))
                 for m in repo.group_members(group_id)],
    )


@router.post("/groups", response_model=s.GroupDetail, status_code=201, tags=["grupos"])
def create_group(body: s.GroupCreate, user: s.User = ANY):
    """Crea un grupo; quien lo crea es su administrador. Vale con cualquier sesión."""
    try:
        grupo = repo.create_group(body.name, user.id)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return _detalle_grupo(grupo.id, "admin")


@router.get("/groups/{group_id}", response_model=s.GroupDetail, tags=["grupos"])
def get_group(group_id: int, user: s.User = ANY):
    """El grupo y quién está en él (el correo de cada uno solo lo ve un admin del grupo). 404 si no eres miembro."""
    return _detalle_grupo(group_id, _grupo_para(user, group_id))


@router.patch("/groups/{group_id}/members/{member_id}", response_model=s.GroupDetail, tags=["grupos"])
def update_group_member(group_id: int, member_id: int, body: s.GroupMemberUpdate, user: s.User = ANY):
    """Cambia el rol de un miembro. **Solo un admin del grupo** (403 al resto). 404 si no está en el grupo.
    409 si es el último admin y se le baja de rol: un grupo conserva siempre un administrador."""
    mi_rol = _grupo_para(user, group_id)
    if mi_rol != "admin":
        raise HTTPException(403, "Solo un administrador del grupo cambia los roles")
    try:
        cambiado = repo.set_member_role(group_id, member_id, body.role)
    except repo.LastAdminError as e:
        raise HTTPException(409, str(e))
    if cambiado is None:
        raise HTTPException(404, "Esa persona no está en el grupo")
    return _detalle_grupo(group_id, mi_rol)


@router.delete("/groups/{group_id}/members/{member_id}", status_code=204, tags=["grupos"])
def remove_group_member(group_id: int, member_id: int, user: s.User = ANY):
    """Saca a un miembro del grupo. Un admin del grupo saca a cualquiera; cualquier miembro puede salirse él
    mismo (``member_id`` = su id). 409 si es el último admin. Las fincas siguen siendo del grupo."""
    mi_rol = _grupo_para(user, group_id)
    if member_id != user.id and mi_rol != "admin":
        raise HTTPException(403, "Solo un administrador del grupo saca a otras personas")
    try:
        quitado = repo.remove_member(group_id, member_id)
    except repo.LastAdminError as e:
        raise HTTPException(409, str(e))
    if not quitado:
        raise HTTPException(404, "Esa persona no está en el grupo")


def _admin_del_grupo(user: s.User, group_id: int) -> None:
    if _grupo_para(user, group_id) != "admin":
        raise HTTPException(403, "Solo un administrador del grupo gestiona las invitaciones")


def _invitacion_out(inv: repo.Invitation) -> s.Invitation:
    base = os.environ.get("DEMETER_PUBLIC_URL", "http://localhost:3000").rstrip("/")
    return s.Invitation(id=inv.id, code=inv.code, url=f"{base}/unirse?codigo={inv.code}", role=inv.role,
                        email=inv.email, created_at=inv.created_at, expires_at=inv.expires_at)


@router.post("/groups/{group_id}/invitations", response_model=s.Invitation, status_code=201, tags=["grupos"])
def create_invitation(group_id: int, body: s.InvitationCreate, user: s.User = ANY):
    """Invita a alguien al grupo. **Solo un admin del grupo.** Devuelve un código de un solo uso (caduca a los
    7 días) y el enlace para aceptarlo: se reparte como se quiera. Con ``email`` solo esa cuenta puede aceptarla
    y, si hay SMTP, se le envía el enlace por correo."""
    _admin_del_grupo(user, group_id)
    if body.email is not None and "@" not in body.email:
        raise HTTPException(422, "El correo no parece válido")
    inv = repo.create_invitation(group_id, user.id, body.role, body.email)
    out = _invitacion_out(inv)
    if inv.email:
        grupo = repo.get_group(group_id)
        correo.send(inv.email, f"{user.username} te invita al grupo «{grupo.name}» en Demeter",
                    f"{user.username} te ha invitado al grupo «{grupo.name}» como {inv.role}.\n\n"
                    f"Entra con este enlace (con tu cuenta de este correo, ya verificado): {out.url}\n"
                    f"Caduca el {inv.expires_at:%d/%m/%Y}.")
    return out


@router.get("/groups/{group_id}/invitations", response_model=list[s.Invitation], tags=["grupos"])
def list_invitations(group_id: int, user: s.User = ANY):
    """Las invitaciones vigentes del grupo (sin usar, sin anular y sin caducar). Solo un admin del grupo."""
    _admin_del_grupo(user, group_id)
    return [_invitacion_out(i) for i in repo.group_invitations(group_id)]


@router.delete("/groups/{group_id}/invitations/{invitation_id}", status_code=204, tags=["grupos"])
def revoke_invitation(group_id: int, invitation_id: int, user: s.User = ANY):
    """Anula una invitación vigente. Solo un admin del grupo."""
    _admin_del_grupo(user, group_id)
    if not repo.revoke_invitation(group_id, invitation_id):
        raise HTTPException(404, "Invitación no encontrada")


@router.post("/invitations/accept", response_model=s.GroupDetail, tags=["grupos"])
def accept_invitation(body: s.InvitationAccept, user: s.User = ANY):
    """Acepta una invitación con su código: entras en el grupo con el rol de la invitación. Hace falta el correo
    verificado (403). 404 si el código no vale (no existe, caducó, se anuló, ya se usó o es de otro correo);
    409 si ya estás en el grupo."""
    if not user.email_verified:
        raise HTTPException(403, "Verifica tu correo antes de aceptar una invitación")
    try:
        grupo, rol = repo.accept_invitation(body.code.strip(), user.id)
    except repo.NotFoundError:
        raise HTTPException(404, "Invitación no válida o caducada")
    except repo.AlreadyExistsError as e:
        raise HTTPException(409, str(e))
    return _detalle_grupo(grupo.id, rol)


@router.put("/parcels/{parcel_id}/group", response_model=s.ParcelDetail, tags=["parcelas"])
def move_parcel_to_group(parcel_id: int, body: s.ParcelGroupUpdate, user: s.User = ANY):
    """**Pasa una finca personal a un grupo**: desde ese momento la ven sus miembros, cada uno con su rol.

    - Solo el **propietario** de la finca (403 si no lo eres) y siendo **admin o técnico del grupo** (404 si no eres
      miembro o no existe, 403 si eres lector en él).
    - Solo en un sentido: una finca que ya es de un grupo da **409**, y no se puede volver a hacerla personal.
    - 409 también si ya hay una finca activa con ese nombre en el grupo (cámbiale el nombre antes) o si la finca
      está de baja. El propietario no cambia.
    """
    parcel = _editable_parcel(parcel_id, user)  # 404 si no la ve, 403 si no puede editarla, 409 si está de baja
    if repo.parcel_owner(parcel_id) != user.id:
        raise HTTPException(403, "Solo el propietario de la finca puede pasarla a un grupo")
    if parcel.grupo_id is not None:
        raise HTTPException(409, "La finca ya es de un grupo")
    rol = repo.group_role(user.id, body.group_id)
    if rol is None:
        raise HTTPException(404, "Grupo no encontrado")
    if rol == "lector":
        raise HTTPException(403, "Un lector no puede añadir fincas al grupo")
    try:
        movida = repo.set_parcel_group(parcel_id, body.group_id)
    except repo.AlreadyExistsError as e:
        raise HTTPException(409, str(e))
    except ValueError as e:
        raise HTTPException(409, str(e))
    return _con_acceso(movida.model_copy(update={"is_active": True}), user)


@router.get("/parcels/{parcel_id}", response_model=s.ParcelDetail, tags=["parcelas"])
def get_parcel(parcel_id: int, user: s.User = ANY):
    return _visible_parcel(parcel_id, user)[0]


@router.patch("/parcels/{parcel_id}", response_model=s.Parcel, tags=["parcelas"])
def update_parcel(parcel_id: int, body: s.ParcelUpdate, user: s.User = ADMIN):
    """Da de baja o reactiva una parcela y, con ella, todos sus sensores.

    Reactivarla da 409 si otra parcela activa del mismo propietario ya usa su nombre (una dada de
    baja libera el nombre, y al volver tiene que seguir siendo único)."""
    try:
        parcel = repo.set_parcel_active(parcel_id, body.is_active)
    except repo.AlreadyExistsError as e:
        raise HTTPException(409, str(e))
    if parcel is None:
        raise HTTPException(404, "Parcela no encontrada")
    return _con_acceso(parcel.model_copy(update={"is_active": body.is_active}), user)


@router.put("/parcels/{parcel_id}/boundary", response_model=s.ParcelDetail, tags=["parcelas"])
def set_boundary(parcel_id: int, body: s.BoundaryUpdate, user: s.User = EDITOR):
    parcel, active = _visible_parcel(parcel_id, user)
    _exige_edicion(parcel)
    if not active:
        raise HTTPException(409, "La parcela está dada de baja: reactívala antes de editarla")
    try:
        area = polygon_area_m2(body.boundary)
    except ValueError as e:
        raise HTTPException(422, str(e))
    try:
        updated = repo.set_boundary(parcel_id, body.boundary, area)
    except ValueError as e:  # el repositorio también valida (contorno y superficie van juntos, rangos)
        raise HTTPException(422, str(e))
    if updated is None:
        raise HTTPException(404, "Parcela no encontrada")
    return _con_acceso(updated.model_copy(update={"is_active": True}), user)


@router.get("/parcels/{parcel_id}/sensors", response_model=list[s.Sensor], tags=["sensores"])
def list_sensors(parcel_id: int, user: s.User = ANY):
    """Sensores de la parcela. Los dados de baja solo los ven admin y técnico."""
    parcel, _ = _visible_parcel(parcel_id, user)
    sensors = repo.parcel_sensors(parcel_id)
    return sensors if parcel.puede_editar else [x for x in sensors if x.is_active]


@router.post("/parcels/{parcel_id}/sensors", response_model=s.Sensor, status_code=201, tags=["sensores"])
def create_sensor(parcel_id: int, body: s.SensorCreate, user: s.User = EDITOR):
    """Da de alta un sensor a mano (editor de la finca): tipo de la lista, dónde está y su nombre.

    El servidor le pone el código (prefijo del tipo + número libre: ``h004``), la unidad y, si no se
    envían, los umbrales de partida del catálogo. Para que mande lecturas se usa ese código con la clave
    de ingesta (``POST /api/sensors/{codigo}/data``). Parcela de baja: 409."""
    from demeter.services import sensores_catalogo as cat

    _editable_parcel(parcel_id, user)
    datos = cat.CATALOGO[body.type]
    if body.threshold_low is None and body.threshold_high is None:
        body = body.model_copy(update={"threshold_low": datos["umbral_bajo"], "threshold_high": datos["umbral_alto"]})
    low, high = body.threshold_low, body.threshold_high
    if low is not None and high is not None and low >= high:
        raise HTTPException(422, "El umbral mínimo debe ser menor que el máximo")
    if not body.description.strip():
        body = body.model_copy(update={"description": datos["nombre"]})
    propio = umbrales.es_umbral_propio(body.type, low, high)
    return repo.create_sensor(parcel_id, body, datos["unidad"],
                              lambda existentes: cat.siguiente_codigo(body.type, existentes), custom_thresholds=propio)


@router.patch("/sensors/{sensor_id}", response_model=s.Sensor, tags=["sensores"])
def update_sensor(sensor_id: str, body: s.SensorUpdate, user: s.User = EDITOR):
    """Cambia el nombre, los umbrales, la posición en el mapa o si el sensor está activo. **Admin y técnico** (el lector recibe 403).

    Solo cambia lo enviado; ``null`` vacía el campo. El mínimo debe ser menor que el máximo. Los umbrales nuevos
    se aplican desde la siguiente lectura.
    """
    sensor = repo.get_sensor(sensor_id)
    if sensor is None:
        raise HTTPException(404, "Sensor no encontrado")
    parcel, parcel_active = _visible_parcel(sensor.parcel_id, user)
    _exige_edicion(parcel)

    # Solo lo enviado: un campo ausente no se toca y uno con null se deja vacío.
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        return sensor
    if "description" in changes:
        changes["description"] = (changes["description"] or "").strip()
    if "is_active" in changes:
        if changes["is_active"] is None:
            raise HTTPException(422, "is_active no puede ser null")
        if changes["is_active"] and not parcel_active:
            raise HTTPException(409, "La parcela está dada de baja: reactívala primero")

    # El mínimo debe ser menor que el máximo, mirando también lo que ya estaba guardado.
    low = changes.get("threshold_low", sensor.threshold_low)
    high = changes.get("threshold_high", sensor.threshold_high)
    if low is not None and high is not None and low >= high:
        raise HTTPException(422, "El umbral mínimo debe ser menor que el máximo")

    # Si se tocan los umbrales, el servidor marca si son propios (distintos de los de partida de su tipo)
    # o no: solo los propios mandan sobre el rango del cultivo plantado (#176).
    if "threshold_low" in changes or "threshold_high" in changes:
        changes["custom_thresholds"] = umbrales.es_umbral_propio(sensor.type, low, high)

    updated = repo.update_sensor(sensor_id, changes)
    if updated is None:
        raise HTTPException(404, "Sensor no encontrado")
    return updated


def _readable_sensor(sensor_id: str, user: s.User) -> s.Sensor:
    """El sensor, si el usuario puede verlo (un lector no ve los dados de baja ni los de parcelas de baja)."""
    sensor = repo.get_sensor(sensor_id)
    if sensor is None:
        raise HTTPException(404, "Sensor no encontrado")
    parcel, _ = _visible_parcel(sensor.parcel_id, user)
    if not sensor.is_active and not parcel.puede_editar:
        raise HTTPException(404, "Sensor no encontrado")
    return sensor


def _segundo_entero(fecha: datetime) -> datetime:
    """Una fecha al segundo (sin fracción) → el último instante de ese segundo."""
    return fecha + timedelta(microseconds=999_999) if fecha.microsecond == 0 else fecha


@router.get("/sensors/{sensor_id}/data", response_model=list[s.Reading], tags=["sensores"])
def sensor_data(
    sensor_id: str,
    limit: int = Query(default=100, ge=1, le=1000),
    from_: Optional[datetime] = Query(default=None, alias="from", description="Desde esta fecha ISO 8601, incluida"),
    to: Optional[datetime] = Query(default=None, description="Hasta esta fecha ISO 8601, incluida"),
    since: Optional[str] = Query(default=None, description="ISO 8601; solo lecturas posteriores (excluida)"),
    user: s.User = ANY,
):
    """Lecturas de un sensor, de la más antigua a la más reciente.

    Se filtran por ``from`` y ``to`` (ambas incluidas) y/o por ``since`` (excluida). Si hay más de
    ``limit``, salen las ``limit`` más recientes de esa ventana. Una fecha sin zona se toma como UTC.
    Los ``timestamp`` salen al segundo (``2025-10-10T12:34:56Z``, formato del reto), así que una
    fecha sin fracción de segundo vale por ese segundo entero: ``to`` lo incluye completo y ``since``
    lo excluye completo (devolver la hora de una lectura como cursor funciona).
    Para gráficas de muchos días, ``/history`` devuelve los datos ya agrupados.
    """
    sensor = _readable_sensor(sensor_id, user)
    t0 = None
    if since:
        try:
            t0 = datetime.fromisoformat(since.replace("Z", "+00:00"))
        except ValueError:
            raise HTTPException(422, "«since» debe ser una fecha ISO 8601")
        t0 = _segundo_entero(t0)
    if to is not None:
        to = _segundo_entero(to)
    if from_ is not None and to is not None and _utc(from_) > _utc(to):
        raise HTTPException(422, "«from» no puede ser posterior a «to»")
    rows = history_service.readings_between(sensor_id, start=from_, end=to, since=t0, limit=limit)
    return [s.Reading(sensor_id=sensor_id, timestamp=when, value=value, type=sensor.type, unit=sensor.unit)
            for when, value in rows]


@router.get("/sensors/{sensor_id}/history", response_model=s.SensorHistory, tags=["sensores"])
def sensor_history(
    sensor_id: str,
    range: s.HistoryRange = Query(default="24h", description="24h (tramos de 10 min), 7d (1 h) o 30d (6 h)"),
    user: s.User = ANY,
):
    """Histórico agregado para las gráficas (mín., media y máx. por tramo) y el resumen del rango,
    que Ajustes usa para enseñar «cómo fue la semana» de un sensor junto a sus límites."""
    sensor = _readable_sensor(sensor_id, user)
    since, until, step, buckets = history_service.aggregate(sensor_id, range)
    summary = history_service.summarize(buckets)
    return s.SensorHistory(
        sensor_id=sensor_id, type=sensor.type, unit=sensor.unit, range=range, since=since,
        until=until, bucket_minutes=int(step.total_seconds() // 60),
        threshold_low=sensor.threshold_low, threshold_high=sensor.threshold_high,
        points=[s.HistoryPoint(time=b.start, min=b.minimum, avg=b.average, max=b.maximum, count=b.count)
                for b in buckets],
        summary=None if summary is None else s.HistorySummary(
            min=summary.minimum, avg=summary.average, max=summary.maximum, count=summary.count),
    )


# ---------------------------------------------------------------- exportar a CSV (E6, issue #8)

ExportFormat = Query(default="csv", alias="format", pattern="^(csv|excel)$",
                     description="csv (coma y punto decimal) o excel (punto y coma, coma decimal y BOM)")
ExportFrom = Query(default=None, alias="from", description="Desde esta fecha ISO 8601, incluida (por defecto, 7 días antes de «to»)")
ExportTo = Query(default=None, description="Hasta esta fecha ISO 8601, incluida (por defecto, ahora)")


def _csv_response(text: str, name: str) -> Response:
    return Response(
        content=text.encode("utf-8"), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


def _export_window(from_: Optional[datetime], to: Optional[datetime]) -> tuple[datetime, datetime]:
    try:
        return export_service.window(from_, _segundo_entero(to) if to else None, datetime.now(timezone.utc))
    except export_service.ExportError as exc:
        raise HTTPException(422, str(exc))


@router.get("/sensors/{sensor_id}/export.csv", response_class=Response, tags=["sensores"],
            responses={200: {"content": {"text/csv": {}}}})
def export_sensor(
    sensor_id: str, from_: Optional[datetime] = ExportFrom, to: Optional[datetime] = ExportTo,
    fmt: str = ExportFormat, user: s.User = ANY,
):
    """Descarga las lecturas de un sensor en CSV, una fila por lectura (como mucho 92 días)."""
    sensor = _readable_sensor(sensor_id, user)
    start, end = _export_window(from_, to)
    rows = export_service.sensor_rows(sensor, start, end)
    return _csv_response(export_service.to_csv(rows, fmt), export_service.filename(sensor.id, start, end))


@router.get("/parcels/{parcel_id}/export.csv", response_class=Response, tags=["sensores"],
            responses={200: {"content": {"text/csv": {}}}})
def export_parcel(
    parcel_id: int, from_: Optional[datetime] = ExportFrom, to: Optional[datetime] = ExportTo,
    fmt: str = ExportFormat, user: s.User = ANY,
):
    """Las lecturas de todos los sensores de la parcela en un solo CSV, ordenadas por sensor y fecha.
    Un lector no recibe los sensores dados de baja (igual que en la lista de sensores)."""
    parcel, _ = _visible_parcel(parcel_id, user)
    start, end = _export_window(from_, to)
    sensors = [x for x in repo.parcel_sensors(parcel_id) if x.is_active or parcel.puede_editar]
    rows = [row for x in sorted(sensors, key=lambda x: x.id) for row in export_service.sensor_rows(x, start, end)]
    return _csv_response(export_service.to_csv(rows, fmt),
                         export_service.filename(f"parcela{parcel_id}", start, end))


# Lo que se admite como hora de una lectura en vivo: algo de margen hacia atrás (una placa
# puede reenviar lo que no pudo mandar) y casi nada hacia delante (un reloj mal puesto).
MAX_PAST = timedelta(hours=24)
MAX_FUTURE = timedelta(minutes=5)
# El histórico puede ser tan antiguo como se quiera, pero no de antes de que existiera el sistema:
# las placas sin reloj arrancan en 1970 y eso es un error, no un dato.
OLDEST_HISTORY = datetime(2000, 1, 1, tzinfo=timezone.utc)


def _check_ingest_key(x_api_key: Optional[str]) -> None:
    if not x_api_key or not hmac.compare_digest(x_api_key.encode(), INGEST_KEY.encode()):
        raise HTTPException(401, "X-API-Key incorrecta")


def _utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _alert_event(row) -> dict:
    """El evento ``alert`` de una alerta recién abierta (se construye antes del ``commit``)."""
    alert = s.Alert(
        id=row.id, sensor_id=row.sensor_id, timestamp=row.opened_at, type=row.type, message=row.message,
        acknowledged=row.acknowledged, resolved_at=row.resolved_at, value=row.value, threshold=row.threshold,
    )
    return {"type": "alert", "data": alert.model_dump(mode="json")}


def _known_sensor(sensor_id: str) -> s.Sensor:
    sensor = repo.get_sensor(sensor_id)
    if sensor is None:
        raise HTTPException(404, "Sensor no encontrado")
    return sensor


@router.get("/ingest/sensors", response_model=s.IngestCatalog, tags=["ingesta"])
def ingest_catalog(x_api_key: Optional[str] = Header(default=None), user: s.User = ANY):
    """A qué se puede mandar lecturas: las fincas activas de la cuenta y los sensores activos de cada una.

    Es para una app que emite lecturas (la del móvil): en vez de llevar escritos los códigos, pregunta qué fincas
    tiene la cuenta y manda solo a los sensores de cada una. Pide **las dos cosas**: la clave de ingesta
    (``X-API-Key``) y la sesión de quien la usa (``Authorization: Bearer``, de ``POST /api/auth/login``). Salen las
    fincas que esa cuenta puede editar (las suyas y las de sus grupos donde es admin o técnico; el admin de la
    plataforma, todas); un lector no puede emitir por ellas. Solo devuelve lo que hace falta para emitir (código,
    tipo, unidad, umbrales); no hay coordenadas, superficies ni contornos. Las fincas y los sensores dados de
    baja no salen."""
    _check_ingest_key(x_api_key)
    editables = {a.parcel_id for a in repo.visible_parcels(user.id) if a.role in acceso.ROLES_QUE_EDITAN}
    fincas = []
    for p in repo.list_parcels():  # solo las activas
        if p.id not in editables:
            continue
        sensores = [
            s.IngestSensor(id=x.id, type=x.type, unit=x.unit, description=x.description,
                           threshold_low=x.threshold_low, threshold_high=x.threshold_high)
            for x in repo.parcel_sensors(p.id) if x.is_active
        ]
        fincas.append(s.IngestParcel(id=p.id, name=p.name, location=p.location, crop=p.crop, sensors=sensores))
    return s.IngestCatalog(parcels=fincas)


@router.post("/sensors/{sensor_id}/data", response_model=s.IngestResult, tags=["ingesta"])
def ingest(sensor_id: str, body: s.ReadingIn, background: BackgroundTasks,
           x_api_key: Optional[str] = Header(default=None)):
    """Entrada de lecturas en vivo (cabecera ``X-API-Key``).

    - Sin ``timestamp`` se usa la hora de llegada. Con él, debe estar entre 24 h atrás y 5 min
      por delante de la hora del servidor (si no, 422).
    - El valor debe estar dentro del rango físico del tipo de sensor (temperatura de -50 a 100 ºC,
      porcentajes de 0 a 100, luminosidad de 0 a 200 klx); si no, 422 y no se guarda nada.
    - ``battery`` (opcional, 0 a 100): % de batería del sensor. Quien no la manda no se entera; fuera de
      rango, 422. Se guarda con la lectura y viaja en el evento ``reading``.
    - Una lectura repetida (mismo sensor y hora) se ignora: ``stored=false, duplicate=true``.
    - La lectura y sus alertas se guardan en una sola transacción. Solo una lectura nueva y no
      atrasada puede abrir o cerrar alertas (lo decide el motor de alertas).
    - Una vez guardada, se avisa por WebSocket (``/ws/parcels/{id}``) con un evento ``reading`` y un
      evento ``alert`` por cada alerta que se haya abierto. Si hay SMTP configurado, también se avisa
      por correo (agrupado y sin repetir; ver ``services/avisos_correo.py``).
    """
    _check_ingest_key(x_api_key)
    now = datetime.now(timezone.utc)
    # al segundo, como el ejemplo del reto: lo que se guarda es lo que la API devuelve
    when = (_utc(body.timestamp) if body.timestamp else now).replace(microsecond=0)
    if when < now - MAX_PAST or when > now + MAX_FUTURE:
        raise HTTPException(
            422, "La hora de la lectura debe estar entre 24 h antes y 5 min después de la del servidor"
        )
    sensor = _known_sensor(sensor_id)
    problem = out_of_range(sensor.type, body.value)
    if problem:
        raise HTTPException(422, problem)
    events = []
    nuevas = []
    with conexion.open_session() as session:
        try:
            result = repo.save_reading(sensor_id, when, body.value, session=session, battery=body.battery)
        except repo.NotFoundError:
            raise HTTPException(404, "Sensor no encontrado")
        if result.stored:
            opened = evaluar_lectura(session, sensor_id, when, body.value)
            if sensor.is_active:  # un sensor dado de baja guarda, pero no se retransmite
                reading = s.Reading(sensor_id=sensor_id, timestamp=when, value=body.value,
                                    type=sensor.type, unit=sensor.unit, battery=body.battery)
                events = [{"type": "reading", "data": reading.model_dump(mode="json")}]
                events += [_alert_event(row) for row in opened]
                nuevas = [avisos_correo.AlertaNueva.de(row) for row in opened]
        session.commit()
    for event in events:  # después del commit: quien escucha ya puede leer la lectura de la BD
        eventos.publish(sensor.parcel_id, {**event, "parcel_id": sensor.parcel_id})
    if nuevas:  # el correo sale después de responder: la ingesta no espera al servidor SMTP
        background.add_task(avisos_correo.avisar, nuevas)
    return result


@router.post("/sensors/{sensor_id}/data/batch", response_model=s.BatchResult, tags=["ingesta"])
def ingest_history(
    sensor_id: str, body: s.ReadingBatchIn, x_api_key: Optional[str] = Header(default=None)
):
    """Carga de histórico (hasta 1000 lecturas por llamada), con ``X-API-Key``.

    Guarda todo o nada. **No genera alertas ni avisos por WebSocket**: es historia, no lo que pasa
    ahora. Las repetidas se cuentan en ``duplicates`` y no son un error. Las horas deben ser de 2000
    en adelante y no pasarse de 5 min del futuro, y los valores, estar dentro del rango físico del
    sensor: una sola lectura imposible rechaza todo el lote (422).
    """
    _check_ingest_key(x_api_key)
    limit = datetime.now(timezone.utc) + MAX_FUTURE
    points = [(_utc(p.timestamp).replace(microsecond=0), p.value) for p in body.readings]
    if any(t < OLDEST_HISTORY or t > limit for t, _ in points):
        raise HTTPException(422, "Hay lecturas con una hora anterior al año 2000 o en el futuro")
    sensor = _known_sensor(sensor_id)
    bad = [(when, p) for (when, value) in points if (p := out_of_range(sensor.type, value))]
    if bad:
        raise HTTPException(
            422, f"{len(bad)} de {len(points)} lecturas imposibles; la primera: {bad[0][1]}. No se guardó nada"
        )
    stored = 0
    with conexion.open_session() as session:
        try:
            for when, value in points:
                stored += repo.save_reading(sensor_id, when, value, session=session).stored
        except repo.NotFoundError:
            raise HTTPException(404, "Sensor no encontrado")
        session.commit()
    return s.BatchResult(
        sensor_id=sensor_id, received=len(points), stored=stored, duplicates=len(points) - stored
    )


# ---------------------------------------------------------------- dashboard, alertas, clima, agua


def _weather_or_none(parcel: s.Parcel) -> Optional[s.Weather]:
    if parcel.latitude is None or parcel.longitude is None:
        return None  # sin coordenadas no se puede pedir el clima
    return weather_service.get_weather(parcel.id, parcel.latitude, parcel.longitude)


def build_dashboard(parcel_id: int, user: s.User) -> s.DashboardSummary:
    """El resumen del dashboard de una parcela, tal y como lo ve ``user`` (lo usan GET y WebSocket)."""
    parcel, _ = _visible_parcel(parcel_id, user)
    now = datetime.now(timezone.utc)
    sensors = repo.parcel_sensors(parcel_id)
    if not parcel.puede_editar:
        sensors = [x for x in sensors if x.is_active]
    last = repo.last_readings(parcel_id)
    with conexion.open_session() as session:
        vigentes = umbrales_de_la_finca(session, parcel_id)
    snaps = []
    for sensor in sensors:
        reading = last.get(sensor.id)
        umbral = vigentes.get(sensor.id) or umbrales.Umbral(sensor.threshold_low, sensor.threshold_high,
                                                            umbrales.ORIGEN_SENSOR)
        snaps.append(s.SensorSnapshot(
            sensor=sensor,
            last=reading,
            status=card_status(
                reading.value if reading else None, reading.timestamp if reading else None,
                now, umbral.low, umbral.high,
            ),
            recent=[r.value for r in repo.readings(sensor.id, limit=RECENT_POINTS)],
            effective_low=umbral.low, effective_high=umbral.high, threshold_source=umbral.origen,
        ))
    # Las 5 más recientes, las activas primero y después las ya resueltas.
    alerts, _total = repo.list_alerts(parcel_id=parcel_id, active=True, limit=DASHBOARD_ALERTS)
    if len(alerts) < DASHBOARD_ALERTS:
        alerts += repo.list_alerts(
            parcel_id=parcel_id, active=False, limit=DASHBOARD_ALERTS - len(alerts)
        )[0]
    unread = repo.list_alerts(parcel_id=parcel_id, unread_only=True, limit=0)[1]
    return s.DashboardSummary(
        parcel=s.Parcel(**parcel.model_dump(exclude={"boundary"})),
        sensors=snaps, alerts=alerts, unread_alerts=unread,
        updated_at=now, weather=_weather_or_none(parcel), water=_water_summary(parcel_id),
    )


@router.get("/dashboard", response_model=s.DashboardSummary, tags=["dashboard"])
def dashboard(parcel_id: Optional[int] = Query(default=None), user: s.User = ANY):
    """Último valor de cada sensor, alertas recientes, clima y agua de la parcela.

    Sensores y alertas salen de la base de datos. ``water`` sigue siendo de ejemplo hasta que
    exista el endpoint de agua; ``weather`` es el clima real (o ``null`` si no se pudo obtener).
    Para recibirlo sin preguntar cada pocos segundos, ver el WebSocket ``/api/ws/dashboard``.
    """
    if parcel_id is None:  # sin finca: la primera que puede ver
        visibles = repo.visible_parcel_ids(user.id)
        if not visibles:
            raise HTTPException(404, "Parcela no encontrada")
        parcel_id = visibles[0]
    return build_dashboard(parcel_id, user)


@router.websocket("/ws/dashboard")
async def dashboard_ws(
    websocket: WebSocket,
    parcel_id: int = Query(default=1),
    token: str = Query(default=""),
    store: UserStore = Depends(get_user_store),
):
    """El dashboard en vivo: se envía al conectar y de nuevo cada vez que algo cambia.

    - Un navegador no puede poner cabeceras en un WebSocket, así que el token JWT del login va
      en la URL: ``/api/ws/dashboard?parcel_id=1&token=...``.
    - Cada mensaje es ``{"type": "dashboard", "data": <lo mismo que GET /api/dashboard>}``.
    - El servidor mira la BD cada ``WS_POLL_SECONDS`` y solo envía si cambió algo (no cuenta
      ``updated_at``). Si el cliente manda ``ping`` responde ``{"type": "pong"}``.
    - Se cierra con el código 1008 si el token falta o no vale, si la parcela no existe o no se
      puede ver, o si más tarde el token caduca o el usuario es dado de baja.
    """
    def current():
        return user_from_token(token, store)

    user = current()
    if user is None:
        raise WebSocketException(code=1008, reason="Token no válido")
    try:
        await asyncio.to_thread(build_dashboard, parcel_id, user)
    except HTTPException:
        raise WebSocketException(code=1008, reason="Parcela no encontrada")

    await websocket.accept()
    sent = None
    try:
        while True:
            user = current()
            if user is None:
                await websocket.close(code=1008, reason="Token caducado o usuario de baja")
                return
            try:
                summary = await asyncio.to_thread(build_dashboard, parcel_id, user)
            except HTTPException:  # la dieron de baja mientras tanto
                await websocket.close(code=1008, reason="Parcela no disponible")
                return
            snapshot = summary.model_dump_json(exclude={"updated_at"})
            if snapshot != sent:
                sent = snapshot
                await websocket.send_json(
                    {"type": "dashboard", "data": json.loads(summary.model_dump_json())}
                )
            try:
                # Esperar un mensaje del cliente hace de temporizador y a la vez avisa si se va.
                message = await asyncio.wait_for(websocket.receive_text(), WS_POLL_SECONDS)
                if message.strip() == "ping":
                    await websocket.send_json({"type": "pong"})
            except asyncio.TimeoutError:
                pass
    except WebSocketDisconnect:
        return


@router.websocket("/ws/parcels/{parcel_id}")
async def parcel_events_ws(
    websocket: WebSocket,
    parcel_id: int,
    token: str = Query(default=""),
    store: UserStore = Depends(get_user_store),
):
    """Eventos de una parcela en directo: cada lectura nueva y cada alerta que se abre.

    - El token JWT del login va en la URL (un navegador no puede poner cabeceras en un WebSocket):
      ``/api/ws/parcels/1?token=...``.
    - Al conectar llega ``{"type": "ready", "parcel_id": 1}``; a partir de ahí, por cada lectura
      guardada por la ingesta, ``{"type": "reading", "parcel_id": 1, "data": <Reading>}`` y, por cada
      alerta que esa lectura abre, ``{"type": "alert", "parcel_id": 1, "data": <Alert>}``. Llegan
      en cuanto la ingesta guarda (milisegundos), no por sondeo.
    - No se retransmiten el histórico (``/data/batch``) ni los sensores dados de baja.
    - Si el cliente manda ``ping`` responde ``{"type": "pong"}``.
    - Se cierra con el código 1008 si el token falta o no vale, si la parcela no existe o no se puede
      ver, o si más tarde el token caduca, el usuario es dado de baja o la parcela se desactiva.
    - Para el resumen completo del dashboard, ver ``/ws/dashboard``.
    """
    def current() -> Optional[s.User]:
        return user_from_token(token, store)

    def can_see(user: s.User) -> bool:
        try:
            _visible_parcel(parcel_id, user)
            return True
        except HTTPException:
            return False

    user = current()
    if user is None:
        raise WebSocketException(code=1008, reason="Token no válido")
    if not await asyncio.to_thread(can_see, user):
        raise WebSocketException(code=1008, reason="Parcela no encontrada")

    await websocket.accept()
    sub = eventos.subscribe(parcel_id)
    pending_event = asyncio.ensure_future(sub.queue.get())
    pending_message = asyncio.ensure_future(websocket.receive_text())
    try:
        await websocket.send_json({"type": "ready", "parcel_id": parcel_id})
        while True:
            done, _ = await asyncio.wait(
                {pending_event, pending_message}, timeout=WS_POLL_SECONDS,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if not done:  # nada nuevo: se aprovecha para ver si sigue valiendo el permiso
                user = current()
                if user is None or not await asyncio.to_thread(can_see, user):
                    await websocket.close(code=1008, reason="Sesión caducada o parcela no disponible")
                    return
                continue
            if pending_event in done:
                await websocket.send_json(pending_event.result())
                pending_event = asyncio.ensure_future(sub.queue.get())
            if pending_message in done:
                if pending_message.result().strip() == "ping":  # si se desconecta, lanza WebSocketDisconnect
                    await websocket.send_json({"type": "pong"})
                pending_message = asyncio.ensure_future(websocket.receive_text())
    except WebSocketDisconnect:
        return
    finally:
        pending_event.cancel()
        pending_message.cancel()
        eventos.unsubscribe(sub)


@router.get("/alerts", response_model=list[s.Alert], tags=["alertas"])
def list_alerts(
    response: Response,
    parcel_id: Optional[int] = None,
    unread_only: bool = False,
    type: Optional[s.AlertType] = None,
    sensor_id: Optional[str] = None,
    active: Optional[bool] = Query(default=None, description="true: activas; false: resueltas"),
    since: Optional[datetime] = Query(default=None, description="Solo las abiertas desde esta fecha (ISO 8601), p. ej. los últimos 7 días"),
    limit: int = Query(default=20, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: s.User = ANY,
):
    """Alertas, las más recientes primero. La cabecera ``X-Total-Count`` dice cuántas hay en total."""
    if parcel_id is not None:
        _visible_parcel(parcel_id, user)
    page, total = repo.list_alerts(
        parcel_id=parcel_id,
        parcel_ids=None if parcel_id is not None else repo.visible_parcel_ids(user.id, include_inactive=user.role == "admin"), unread_only=unread_only, alert_type=type, sensor_id=sensor_id,
        active=active, limit=limit, offset=offset, opened_since=since,
    )
    response.headers["X-Total-Count"] = str(total)
    return page


@router.post("/alerts/ack-all", response_model=s.AckAllResult, tags=["alertas"])
def acknowledge_all_alerts(parcel_id: int = Query(), user: s.User = EDITOR):
    """Marca como leídas todas las alertas sin leer de la parcela."""
    _exige_edicion(_visible_parcel(parcel_id, user)[0])
    return s.AckAllResult(updated=repo.acknowledge_all(parcel_id))


@router.patch("/alerts/{alert_id}", response_model=s.Alert, tags=["alertas"])
def update_alert(alert_id: int, body: s.AlertUpdate, user: s.User = EDITOR):
    parcel_id = repo.alert_parcel(alert_id)
    if parcel_id is None:
        raise HTTPException(404, "Alerta no encontrada")
    _exige_edicion(_visible_parcel(parcel_id, user)[0])
    alert = repo.set_acknowledged(alert_id, body.acknowledged)
    if alert is None:
        raise HTTPException(404, "Alerta no encontrada")
    return alert


@router.get("/parcels/{parcel_id}/weather", response_model=s.Weather, tags=["clima"])
def get_weather(parcel_id: int, user: s.User = ANY):
    """Clima real (Open-Meteo): tiempo actual y previsión de las próximas 24 h.

    Se guarda 10 min en memoria. Si no hay internet se devuelven los últimos datos conocidos con
    ``stale=true`` (hasta 6 h); si no hay ninguno, 503. Nunca se inventa un clima.
    """
    parcel, _ = _visible_parcel(parcel_id, user)
    weather = _weather_or_none(parcel)
    if weather is None:
        raise HTTPException(503, "No se pudo obtener el clima ahora mismo. Inténtalo en un minuto.")
    return weather


def _water_summary(parcel_id: int) -> s.WaterSummary:
    """Agua disponible de la parcela: depósitos con su nivel (último valor de su sensor) y una
    propuesta de reparto proporcional a la superficie de cultivo. El reparto de verdad, con el
    clima y la humedad del suelo, es el consejo de riego (``/irrigation``)."""
    tanks = repo.tanks(parcel_id)
    capacity = sum(x.capacity_l for x in tanks)
    available = round(sum(x.available_l or 0 for x in tanks), 1)
    terrain = repo.get_terrain(parcel_id)
    crop_zones = [z for z in (terrain.zones if terrain else []) if z.type == "crop"]
    crop_area = sum(z.area_m2 or 0 for z in crop_zones)
    shares = [
        s.WaterShare(
            zone_id=z.id, zone_name=z.name, liters=round(available * (z.area_m2 or 0) / crop_area, 1),
            share_pct=round(100 * (z.area_m2 or 0) / crop_area, 1),
            reason="Proporcional a la superficie de cultivo (m²)",
        )
        for z in crop_zones
    ] if crop_area else []
    parcel = repo.get_parcel(parcel_id)
    return s.WaterSummary(
        water_source=parcel.water_source if parcel else "deposito",
        parcel_id=parcel_id, total_capacity_l=capacity, available_l=available,
        level_pct=round(100 * available / capacity, 1) if capacity else 0.0,
        tanks=tanks, distribution=shares,
    )


@router.patch("/parcels/{parcel_id}/water-source", response_model=s.Parcel, tags=["agua"])
def set_water_source(parcel_id: int, body: s.WaterSourceUpdate, user: s.User = EDITOR):
    """De dónde sale el agua de riego: ``deposito`` (depósito o balsa propios) o ``red`` (agua pública o
    comunidad de regantes). Con ``red`` el riego no se limita por el agua guardada en depósitos."""
    _editable_parcel(parcel_id, user)
    repo.set_water_source(parcel_id, body.water_source)
    return _con_acceso(repo.get_parcel(parcel_id), user)


@router.patch("/parcels/{parcel_id}/soil-type", response_model=s.Parcel, tags=["agua"])
def set_soil_type(parcel_id: int, body: s.SoilTypeUpdate, user: s.User = EDITOR):
    """Tipo de suelo de la finca: ``arenoso``, ``franco`` o ``arcilloso``. Cambia el consejo de riego: en arena se
    riega antes y algo más; en arcilla, se espera más y se riega menos (ver ``demeter/services/irrigation.py``)."""
    _editable_parcel(parcel_id, user)
    repo.set_soil_type(parcel_id, body.soil_type)
    return _con_acceso(repo.get_parcel(parcel_id), user)


@router.post("/parcels/{parcel_id}/tanks", response_model=s.Tank, status_code=201, tags=["agua"])
def create_tank(parcel_id: int, body: s.TankCreate, user: s.User = EDITOR):
    """Da de alta un depósito o balsa con su tamaño en litros (y, si lo tiene, su sensor de nivel)."""
    _editable_parcel(parcel_id, user)
    try:
        return repo.create_tank(parcel_id, body)
    except ValueError as e:
        raise HTTPException(422, str(e))


def _editable_tank(tank_id: int, user: s.User) -> int:
    parcel_id = repo.tank_parcel(tank_id)
    if parcel_id is None:
        raise HTTPException(404, "Depósito no encontrado")
    _editable_parcel(parcel_id, user)
    return parcel_id


@router.patch("/tanks/{tank_id}", response_model=s.Tank, tags=["agua"])
def update_tank(tank_id: int, body: s.TankUpdate, user: s.User = EDITOR):
    """Cambia el nombre, el tamaño, la posición o el sensor de nivel de un depósito."""
    _editable_tank(tank_id, user)
    try:
        return repo.update_tank(tank_id, body.model_dump(exclude_unset=True))
    except ValueError as e:
        raise HTTPException(422, str(e))


@router.delete("/tanks/{tank_id}", status_code=204, tags=["agua"])
def delete_tank(tank_id: int, user: s.User = EDITOR):
    """Quita un depósito. Su sensor de nivel y sus lecturas se quedan."""
    _editable_tank(tank_id, user)
    repo.delete_tank(tank_id)


@router.get("/parcels/{parcel_id}/water", response_model=s.WaterSummary, tags=["agua"])
def get_water(parcel_id: int, user: s.User = ANY):
    """Depósitos y agua disponible. El nivel sale de la última lectura del sensor de cada depósito
    (``null`` si aún no hay lecturas: no se sabe, que no es lo mismo que vacío)."""
    _visible_parcel(parcel_id, user)
    return _water_summary(parcel_id)


# ---------------------------------------------------------------- insights (predicción y riego)

PREDICTION_HISTORY = timedelta(hours=72)  # cuánto histórico se le da al motor de predicción


@router.get("/sensors/{sensor_id}/prediction", response_model=s.SensorPrediction, tags=["insights"])
def sensor_prediction(sensor_id: str, user: s.User = ANY):
    """Predicción a 24 h con las lecturas guardadas. Sin datos suficientes, 404."""
    sensor = _readable_sensor(sensor_id, user)
    now = datetime.now(timezone.utc)
    history = repo.readings(sensor_id, since=now - PREDICTION_HISTORY, limit=5000)
    pred = predict_sensor(sensor, ((r.timestamp, r.value) for r in history), now)
    if pred is None:
        raise HTTPException(404, "No hay datos suficientes para predecir")
    return pred


@router.get("/parcels/{parcel_id}/irrigation", response_model=s.IrrigationAdvice, tags=["insights"])
def irrigation_advice(parcel_id: int, user: s.User = ANY):
    """Consejo de riego con zonas, humedad del suelo, depósitos y clima reales. Sin previsión del
    tiempo (sin internet y sin nada guardado) el consejo es esperar: no se riega a ciegas."""
    parcel, _ = _visible_parcel(parcel_id, user)
    terrain = repo.get_terrain(parcel_id)
    last = repo.last_readings(parcel_id)
    soil = [
        (x, last[x.id].value if x.id in last else None)
        for x in (terrain.sensors if terrain else [])
        if x.type == "humedad_suelo" and x.is_active
    ]
    weather = _weather_or_none(parcel)
    return recommend(
        parcel_id, terrain.zones if terrain else [], soil, weather.forecast if weather else [],
        repo.tanks(parcel_id), datetime.now(timezone.utc), latitude=parcel.latitude,
        agua_red=parcel.water_source == "red", soil_type=parcel.soil_type,
    )


@router.post("/parcels/{parcel_id}/irrigation/simulate", response_model=s.IrrigationSimulation, tags=["insights"])
def simulate_irrigation(parcel_id: int, body: s.IrrigationSimulationIn, user: s.User = ANY):
    """«Si riego X minutos, ¿cuántos litros gasto y qué humedad tendré?». Es una **estimación**.

    No guarda nada ni riega: solo calcula (por eso lo puede usar cualquier usuario). Con ``zone_id`` se
    simula esa zona de cultivo; sin él, todas las zonas de cultivo de la parcela a la vez. La humedad de
    antes es la media de los sensores de suelo dentro de la zona (o, si no hay ninguno dentro, de la
    parcela). Detalle del modelo en ``demeter/services/riego_simulacion.py``.
    """
    parcel, _ = _visible_parcel(parcel_id, user)
    terrain = repo.get_terrain(parcel_id)
    crop_zones = [z for z in terrain.zones if z.type == "crop"]
    if body.zone_id is not None:
        zones = [z for z in crop_zones if z.id == body.zone_id]
        if not zones:
            raise HTTPException(404, "Esa zona de cultivo no existe en la parcela")
    else:
        zones = crop_zones
    if not zones:
        raise HTTPException(422, "La parcela no tiene zonas de cultivo dibujadas: no hay nada que regar")
    area = sum(z.area_m2 or 0 for z in zones)

    last = repo.last_readings(parcel_id)
    soil_sensors = [x for x in terrain.sensors if x.type == "humedad_suelo" and x.is_active]
    soil = [(x, last[x.id].value) for x in soil_sensors if x.id in last]
    parcel_mean = round(sum(v for _, v in soil) / len(soil), 1) if soil else None

    def zone_moisture(zone: s.Zone) -> Optional[float]:
        inside = [v for x, v in soil if x.latitude is not None and x.longitude is not None
                  and point_in_polygon(x.longitude, x.latitude, zone.boundary)]
        return round(sum(inside) / len(inside), 1) if inside else parcel_mean

    values = [m for m in (zone_moisture(z) for z in zones) if m is not None]
    moisture = round(sum(values) / len(values), 1) if values else None
    lows = [x.threshold_low for x in soil_sensors if x.threshold_low is not None]
    highs = [x.threshold_high for x in soil_sensors if x.threshold_high is not None]
    low = max(lows) if lows else None
    high = min(highs) if highs and low is not None and min(highs) > low else None

    tanks = repo.tanks(parcel_id)
    available = round(sum(x.available_l or 0 for x in tanks), 1)
    capacity = sum(x.capacity_l for x in tanks)
    flow = body.flow_l_min or DEFAULT_FLOW_L_MIN
    try:
        sim = riego_simulacion.simulate(
            minutes=body.minutes, area_m2=area, moisture_before=moisture,
            threshold_low=low, threshold_high=high, available_l=available, capacity_l=capacity,
            flow_l_min=flow, agua_red=parcel.water_source == "red", soil_type=parcel.soil_type,
        )
    except ValueError as e:
        raise HTTPException(422, str(e))
    return s.IrrigationSimulation(
        parcel_id=parcel_id, zone_id=zones[0].id if len(zones) == 1 else None,
        zone_name=zones[0].name if len(zones) == 1 else "Todas las zonas de cultivo",
        area_m2=round(area, 1), minutes=sim.minutes, liters=sim.liters, mm=sim.mm,
        moisture_before_pct=sim.moisture_before_pct, moisture_after_pct=sim.moisture_after_pct,
        moisture_gain_pct=sim.moisture_gain_pct, target_pct=sim.target_pct,
        suggested_minutes=sim.suggested_minutes, available_l=sim.available_l,
        tank_after_l=sim.tank_after_l, tank_after_pct=sim.tank_after_pct,
        enough_water=sim.enough_water, warnings=sim.warnings,
        assumptions={"flow_l_min": sim.flow_l_min, "layer_mm": sim.layer_mm,
                     "efficiency": sim.efficiency},
    )


# ---------------------------------------------------------------- riego programado

# Los riegos programados se guardan en la tabla ``irrigations`` (``repo.DbIrrigationStore``). La versión
# en memoria (``riegos.InMemoryIrrigationStore``) sigue existiendo como modelo de la interfaz y para las
# pruebas; las reglas (estados, solapes, horas) están en ``demeter/services/riegos.py`` y en estas rutas.
_irrigation_store: riegos.IrrigationStore = repo.DbIrrigationStore()
MAX_SCHEDULE_AHEAD = timedelta(days=30)
START_GRACE = timedelta(minutes=5)  # margen para un reloj o una pantalla un poco atrasados


def get_irrigation_store() -> riegos.IrrigationStore:
    return _irrigation_store


def _plan_view(plan: s.IrrigationPlan, now: datetime) -> s.IrrigationPlan:
    return plan.model_copy(update={"is_due": plan.status == "programado" and _utc(plan.start_at) <= now})


def _plan_event(plan: s.IrrigationPlan, now: datetime) -> dict:
    return {"type": "irrigation", "parcel_id": plan.parcel_id,
            "data": _plan_view(plan, now).model_dump(mode="json")}


@router.post("/parcels/{parcel_id}/irrigations", response_model=s.IrrigationPlan, status_code=201, tags=["riego"])
def schedule_irrigation(
    parcel_id: int, body: s.IrrigationPlanCreate, user: s.User = EDITOR,
    store: riegos.IrrigationStore = Depends(get_irrigation_store),
):
    """Programa un riego (``programado``). Hay que dar la hora y los minutos; la zona es opcional.

    - La hora no puede haber pasado (más de 5 min) ni estar a más de 30 días.
    - La zona debe ser de cultivo y de esa parcela (404 si no).
    - No puede pisarse con otro riego ``programado`` de la misma zona o de toda la parcela (409).
    - Nada riega de verdad: avisa a quien esté escuchando por WebSocket (evento ``irrigation``) y
      cuando llega la hora, el riego sale con ``is_due: true`` para que alguien lo haga y lo confirme.
    """
    _editable_parcel(parcel_id, user)
    now = datetime.now(timezone.utc)
    start = _utc(body.start_at)
    if start < now - START_GRACE:
        raise HTTPException(422, "La hora de inicio ya ha pasado")
    if start > now + MAX_SCHEDULE_AHEAD:
        raise HTTPException(422, "No se puede programar un riego a más de 30 días")
    if body.zone_id is not None:
        found = repo.get_terrain(parcel_id)
        if not any(z.id == body.zone_id and z.type == "crop" for z in found.zones):
            raise HTTPException(404, "Esa zona de cultivo no existe en la parcela")
    pending, _ = store.list(parcel_id, status="programado", limit=1000)
    clash = riegos.overlapping(pending, body.zone_id, start, body.minutes)
    if clash:
        c = clash[0]
        raise HTTPException(409, f"Se pisa con el riego #{c.id} ({c.start_at:%d/%m %H:%M} UTC, {c.minutes:g} min)")
    try:
        plan = store.create(parcel_id, body.zone_id, start, body.minutes, user.id)
    except repo.NotFoundError as e:  # la parcela, la zona o el usuario desaparecieron entre la comprobación y el guardado
        raise HTTPException(404, str(e))
    eventos.publish(parcel_id, _plan_event(plan, now))
    return _plan_view(plan, now)


@router.get("/parcels/{parcel_id}/irrigations", response_model=list[s.IrrigationPlan], tags=["riego"])
def list_irrigations(
    parcel_id: int, response: Response,
    status: Optional[s.IrrigationStatus] = None,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: s.User = ANY,
    store: riegos.IrrigationStore = Depends(get_irrigation_store),
):
    """Los riegos de la parcela por hora de inicio (el más próximo primero). ``X-Total-Count`` trae el total."""
    _visible_parcel(parcel_id, user)
    plans, total = store.list(parcel_id, status=status, limit=limit, offset=offset)
    response.headers["X-Total-Count"] = str(total)
    now = datetime.now(timezone.utc)
    return [_plan_view(p, now) for p in plans]


@router.patch("/irrigations/{irrigation_id}", response_model=s.IrrigationPlan, tags=["riego"])
def close_irrigation(
    irrigation_id: int, body: s.IrrigationPlanUpdate, user: s.User = EDITOR,
    store: riegos.IrrigationStore = Depends(get_irrigation_store),
):
    """Marca un riego ``programado`` como ``hecho`` («ya he regado») o ``cancelado``.

    Solo se cierra uno ``programado`` (409 si ya estaba cerrado); un riego cerrado no se reabre.
    ``hecho`` exige que ya haya llegado la hora de inicio (409 si no: se cancela o se espera).
    """
    plan = store.get(irrigation_id)
    if plan is None:
        raise HTTPException(404, "Riego no encontrado")
    _editable_parcel(plan.parcel_id, user)
    now = datetime.now(timezone.utc)
    if plan.status != "programado":
        raise HTTPException(409, f"Ese riego ya está {plan.status}")
    if body.status == "hecho" and _utc(plan.start_at) > now:
        raise HTTPException(409, "Todavía no ha llegado la hora de inicio: espera o cancélalo")
    try:
        closed = store.close(irrigation_id, body.status, now, user.id)
    except repo.NotFoundError as e:
        raise HTTPException(404, str(e))
    if closed is None:  # lo borraron entre la lectura y el cierre
        raise HTTPException(404, "Riego no encontrado")
    eventos.publish(plan.parcel_id, _plan_event(closed, now))
    return _plan_view(closed, now)


# ---------------------------------------------------------------- terreno 3D


def _editable_parcel(parcel_id: int, user: s.User) -> s.ParcelDetail:
    """La parcela, solo si se puede editar: existe, la ve el usuario y no está dada de baja."""
    parcel, active = _visible_parcel(parcel_id, user)
    _exige_edicion(parcel)
    if not active:
        raise HTTPException(409, "La parcela está dada de baja: reactívala antes de editarla")
    return parcel


@router.get("/parcels/{parcel_id}/sensor-placement", response_model=s.SensorPlacement, tags=["terreno"])
def plan_sensor_placement(
    parcel_id: int,
    sensor_type: s.SensorType = Query(default="humedad_suelo", alias="type"),
    radius_m: Optional[float] = Query(default=None, gt=0, le=500, description="Alcance en metros (por defecto, el del tipo)"),
    target_pct: float = Query(default=sensor_placement.DEFAULT_TARGET_PCT, ge=1, le=100),
    max_new: int = Query(default=sensor_placement.MAX_NEW, ge=1, le=200),
    user: s.User = ANY,
):
    """Dónde poner sensores nuevos para cubrir las zonas de cultivo con los menos posibles (idea #57).

    Cuenta los sensores activos que ya hay. Solo calcula: no crea ni mueve nada (por eso lo puede
    pedir cualquier usuario); colocar los sensores sigue siendo cosa de un técnico o un admin."""
    _visible_parcel(parcel_id, user)
    terrain = repo.get_terrain(parcel_id)
    zones = terrain.zones if terrain else []
    sensors = terrain.sensors if terrain else []
    p = sensor_placement.plan(zones, sensors, sensor_type, radius_m=radius_m, target_pct=target_pct, max_new=max_new)
    return s.SensorPlacement(
        parcel_id=parcel_id, sensor_type=sensor_type, radius_m=p.radius_m, target_pct=p.target_pct,
        existing=p.existing, coverage_before_pct=p.coverage_before_pct, coverage_after_pct=p.coverage_after_pct,
        proposals=[s.SensorPlacementPoint(latitude=x.lat, longitude=x.lon, zone_id=x.zone_id, covers_pct=x.covers_pct)
                   for x in p.proposals],
    )


@router.get("/parcels/{parcel_id}/terrain", response_model=s.Terrain, tags=["terreno"])
def terrain(parcel_id: int, user: s.User = ANY):
    """Todo lo del editor 3D en una llamada. Un lector no ve los sensores dados de baja."""
    parcel, _ = _visible_parcel(parcel_id, user)
    found = repo.get_terrain(parcel_id)
    sensors = found.sensors if parcel.puede_editar else [x for x in found.sensors if x.is_active]
    return found.model_copy(update={"parcel": parcel, "sensors": sensors})


@router.post("/parcels/{parcel_id}/zones", response_model=s.Zone, status_code=201, tags=["terreno"])
def create_zone(parcel_id: int, body: s.ZoneCreate, user: s.User = EDITOR):
    _editable_parcel(parcel_id, user)
    try:
        area = polygon_area_m2(body.boundary)
    except ValueError as e:
        raise HTTPException(422, str(e))
    return repo.create_zone(parcel_id, body, area)


@router.post("/parcels/{parcel_id}/elements", response_model=s.TerrainElement, status_code=201, tags=["terreno"])
def create_element(parcel_id: int, body: s.ElementCreate, user: s.User = EDITOR):
    _editable_parcel(parcel_id, user)
    return repo.create_element(parcel_id, body)


@router.delete("/elements/{element_id}", status_code=204, tags=["terreno"])
def delete_element(element_id: int, user: s.User = EDITOR):
    """Borra un elemento del terreno (lo único que se borra de verdad: un árbol mal colocado no
    tiene historial que conservar)."""
    parcel_id = repo.element_parcel(element_id)
    if parcel_id is None:
        raise HTTPException(404, "Elemento no encontrado")
    _editable_parcel(parcel_id, user)
    if not repo.delete_element(element_id):
        raise HTTPException(404, "Elemento no encontrado")


# ---------------------------------------------------------------- cultivos y plantaciones (#175)


def _plantacion(p: cultivos.Plantacion, nombres_zonas: Optional[dict[int, str]] = None) -> s.Planting:
    if nombres_zonas is None:
        nombres_zonas = _nombres_de_zonas(p.parcel_id)
    return s.Planting(id=p.id, crop_id=p.crop_id, crop_name=p.crop_name, parcel_id=p.parcel_id,
                      zone_id=p.zone_id, zone_name=nombres_zonas.get(p.zone_id), planted_at=p.planted_at,
                      ended_at=p.ended_at)


def _nombres_de_zonas(parcel_id: int) -> dict[int, str]:
    """``{id: nombre}`` de las zonas de la finca, para ponerles nombre a las plantaciones sin una consulta por cada una."""
    with conexion.open_session() as session:
        return {i: n for i, n in session.exec(select(Zone.id, Zone.name).where(Zone.parcel_id == parcel_id)).all()}


@router.get("/crops", response_model=list[s.CropSummary], tags=["cultivos"])
def list_crops(_: s.User = ANY):
    """El catálogo de cultivos por orden alfabético, para elegir cuál plantar."""
    return [s.CropSummary(id=c.id, name=c.name, scientific_name=c.scientific_name) for c in cultivos.list_crops()]


@router.get("/crops/{crop_id}", response_model=s.CropDetail, tags=["cultivos"])
def get_crop(crop_id: int, _: s.User = ANY):
    """La ficha de un cultivo y sus rangos de aviso por tipo de sensor (orientativos, no el óptimo agronómico)."""
    c = cultivos.get_crop(crop_id)
    if c is None:
        raise HTTPException(404, "Cultivo no encontrado")
    rangos = [s.CropRangeOut(sensor_type=t, min_value=lo, max_value=hi)
              for t, (lo, hi) in sorted(cultivos.crop_ranges(crop_id).items())]
    return s.CropDetail(id=c.id, name=c.name, scientific_name=c.scientific_name, kc=c.kc,
                        description=c.description, ranges=rangos)


@router.get("/parcels/{parcel_id}/plantings", response_model=list[s.Planting], tags=["cultivos"])
def list_plantings(parcel_id: int, user: s.User = ANY):
    """Lo que hay plantado ahora en la finca: primero la finca entera y luego por zona."""
    _visible_parcel(parcel_id, user)
    nombres = _nombres_de_zonas(parcel_id)
    return [_plantacion(p, nombres) for p in cultivos.active_plantings(parcel_id)]


@router.post("/parcels/{parcel_id}/plantings", response_model=s.Planting, status_code=201, tags=["cultivos"])
def create_planting(parcel_id: int, body: s.PlantingCreate, user: s.User = EDITOR):
    """Apunta que se ha plantado un cultivo en la finca o en una de sus zonas. **Admin y técnico.**

    Cultivo, zona o finca inexistentes (o zona de otra finca): 404. El mismo cultivo ya plantado en el
    mismo sitio: 409. Parcela de baja: 409. Cultivos distintos en el mismo sitio sí se admiten.
    """
    _editable_parcel(parcel_id, user)
    try:
        return _plantacion(cultivos.create_planting(body.crop_id, parcel_id, body.planted_at, body.zone_id))
    except repo.NotFoundError as e:
        raise HTTPException(404, str(e))
    except repo.AlreadyExistsError as e:
        raise HTTPException(409, str(e))


@router.post("/plantings/{planting_id}/end", response_model=s.Planting, tags=["cultivos"])
def end_planting(planting_id: int, body: s.PlantingEnd, user: s.User = EDITOR):
    """Da por terminada una plantación (arrancada o cosechada). **Admin y técnico.**

    No se borra: queda con su fecha de fin. 404 si no existe; 422 si la fecha es anterior a la de
    plantación; 409 si ya estaba terminada o la parcela está de baja.
    """
    with conexion.open_session() as session:
        fila = session.get(Planting, planting_id)
        parcel_id = fila.parcel_id if fila else None
    if parcel_id is None:
        raise HTTPException(404, "Plantación no encontrada")
    _editable_parcel(parcel_id, user)
    try:
        hecha = cultivos.end_planting(planting_id, body.ended_at)
    except ValueError as e:
        raise HTTPException(409 if "ya terminó" in str(e) else 422, str(e))
    if hecha is None:
        raise HTTPException(404, "Plantación no encontrada")
    return _plantacion(hecha)


# ---------------------------------------------------------------- costes e ingresos


@router.get("/parcels/{parcel_id}/transactions", response_model=list[s.Transaction], tags=["costes"])
def list_transactions(parcel_id: int, user: s.User = ANY):
    _visible_parcel(parcel_id, user)
    return repo.transactions(parcel_id)


@router.post("/parcels/{parcel_id}/transactions", response_model=s.Transaction, status_code=201, tags=["costes"])
def create_transaction(parcel_id: int, body: s.TransactionCreate, user: s.User = EDITOR):
    _editable_parcel(parcel_id, user)
    return repo.create_transaction(parcel_id, body)


# ---------------------------------------------------------------- tareas propias del panel


@router.get("/parcels/{parcel_id}/tasks", response_model=list[s.Task], tags=["tareas"])
def list_tasks(parcel_id: int, desde: Optional[date] = None, user: s.User = ANY):
    _visible_parcel(parcel_id, user)
    return repo.tasks(parcel_id, desde)


@router.post("/parcels/{parcel_id}/tasks", response_model=s.Task, status_code=201, tags=["tareas"])
def create_task(parcel_id: int, body: s.TaskCreate, user: s.User = EDITOR):
    _editable_parcel(parcel_id, user)
    if not body.title.strip():
        raise HTTPException(422, "La tarea necesita un texto")
    return repo.create_task(parcel_id, body, user.id)


def _tarea_editable(task_id: int, user: s.User) -> s.Task:
    t = repo.task(task_id)
    if t is None:
        raise HTTPException(404, "Tarea no encontrada")
    _editable_parcel(t.parcel_id, user)
    return t


@router.patch("/tasks/{task_id}", response_model=s.Task, tags=["tareas"])
def update_task(task_id: int, body: s.TaskUpdate, user: s.User = EDITOR):
    _tarea_editable(task_id, user)
    return repo.update_task(task_id, body.done)


@router.delete("/tasks/{task_id}", status_code=204, tags=["tareas"])
def delete_task(task_id: int, user: s.User = EDITOR):
    _tarea_editable(task_id, user)
    repo.delete_task(task_id)


@router.get("/parcels/{parcel_id}/balance", response_model=s.Balance, tags=["costes"])
def get_balance(parcel_id: int, user: s.User = ANY):
    _visible_parcel(parcel_id, user)
    return repo.balance(parcel_id)
