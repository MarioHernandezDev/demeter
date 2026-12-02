"""Cliente de la API para los estados de la interfaz.

El backend de Reflex llama a su propia API (la app FastAPI va montada en el mismo servidor,
ver ``demeter/demeter.py``), igual que hace el login en ``demeter/state/auth.py``. Así la
interfaz usa exactamente el contrato que documenta ``/docs`` y nada más.

Uso desde un estado::

    datos = await api.get("/api/dashboard", token, params={"parcel_id": 1})

Los errores se convierten en :class:`ApiError` con el código HTTP; ``status == 0`` significa
que no se pudo conectar. Un 401 quiere decir que el token ha caducado: el estado debe cerrar
la sesión (``ApiError.caducada``).

**Un solo cliente HTTP por bucle de eventos.** Crear un ``httpx.AsyncClient`` carga los
certificados SSL de forma síncrona (0,3 s o más en Windows) y bloquea a todo el servidor: con
el panel en directo pidiendo varias cosas a la vez, el login llegaba a quedarse sin respuesta.
Se crea una vez (:func:`_cliente`) y se reutiliza, con sus conexiones abiertas. La API es la
propia app (``http://localhost``): no hace falta verificar certificados.
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import reflex as rx

TIMEOUT_S = 8

_clientes: dict[int, httpx.AsyncClient] = {}  # id del bucle de eventos → su cliente


class ApiError(Exception):
    """Fallo al llamar a la API: ``status`` es el código HTTP (0 = sin conexión)."""

    def __init__(self, status: int, detail: str = ""):
        super().__init__(f"{status}: {detail}" if detail else str(status))
        self.status = status
        self.detail = detail

    @property
    def caducada(self) -> bool:
        """La sesión ya no vale (token caducado o usuario dado de baja)."""
        return self.status == 401

    @property
    def no_encontrado(self) -> bool:
        return self.status == 404


def base_url() -> str:
    """Dónde escucha la API (el backend de Reflex, puerto 8000 por defecto)."""
    return rx.config.get_config().api_url


def _cliente() -> httpx.AsyncClient:
    """El cliente compartido del bucle de eventos actual (se crea la primera vez)."""
    clave = id(asyncio.get_running_loop())
    cliente = _clientes.get(clave)
    if cliente is None or cliente.is_closed:
        cliente = httpx.AsyncClient(base_url=base_url(), timeout=TIMEOUT_S, verify=False)
        _clientes[clave] = cliente
    return cliente


def _cabeceras(token: str, ip: str = "") -> dict[str, str]:
    cabeceras = {"Authorization": f"Bearer {token}"} if token else {}
    if ip:  # la IP real del navegador, para que los límites de intentos sean por persona (ver _client_ip)
        cabeceras["X-Forwarded-For"] = ip
    return cabeceras


def _detalle(resp: httpx.Response) -> str:
    try:
        detail = resp.json().get("detail", "")
    except ValueError:
        return resp.text[:200]
    return detail if isinstance(detail, str) else str(detail)


async def _pedir(method: str, path: str, token: str, ip: str = "", **kwargs: Any) -> httpx.Response:
    try:
        return await _cliente().request(method, path, headers=_cabeceras(token, ip), **kwargs)
    except httpx.HTTPError as exc:
        raise ApiError(0, "No se puede conectar con el servidor") from exc


async def get(path: str, token: str, params: dict[str, Any] | None = None) -> Any:
    """``GET`` a la API con el token del usuario. Devuelve el JSON o lanza :class:`ApiError`."""
    resp = await _pedir("GET", path, token, params=params)
    if resp.status_code != 200:
        raise ApiError(resp.status_code, _detalle(resp))
    return resp.json()


async def get_text(path: str, token: str, params: dict[str, Any] | None = None) -> str:
    """``GET`` de algo que no es JSON (un CSV para descargar). Devuelve el texto o lanza :class:`ApiError`."""
    resp = await _pedir("GET", path, token, params=params)
    if resp.status_code != 200:
        raise ApiError(resp.status_code, _detalle(resp))
    return resp.text


async def get_many(token: str, *peticiones: tuple[str, dict[str, Any] | None]) -> list[Any]:
    """Varias peticiones ``GET`` a la vez. Cada resultado es el JSON o la :class:`ApiError`.

    No lanza: así un 404 de la predicción de un sensor no impide pintar los demás. Quien llama
    decide qué hacer con cada error.
    """
    tareas = [get(path, token, params) for path, params in peticiones]
    return list(await asyncio.gather(*tareas, return_exceptions=True))


async def send(
    method: str, path: str, token: str, json: dict[str, Any] | None = None, timeout: float | None = None,
    ip: str = "",
) -> Any:
    """``POST``/``PATCH``/``DELETE`` con el token. Devuelve el JSON (o ``None`` sin cuerpo).

    ``timeout`` (segundos) sustituye al de siempre (``TIMEOUT_S``) en llamadas que tardan, como
    la detección de bancales del gemelo digital. Sin sesión (registro, recuperar contraseña…) se
    pasa ``token=""``; ``ip`` es la del navegador (para los límites de intentos de la API)."""
    extra = {"timeout": timeout} if timeout is not None else {}
    if ip:
        extra["ip"] = ip
    resp = await _pedir(method, path, token, json=json, **extra)
    if resp.status_code >= 300:
        raise ApiError(resp.status_code, _detalle(resp))
    return resp.json() if resp.content else None


async def contar(path: str, token: str, params: dict[str, Any] | None = None) -> int:
    """El total de un listado paginado (cabecera ``X-Total-Count``) pidiendo un solo elemento."""
    resp = await _pedir("GET", path, token, params={**(params or {}), "limit": 1})
    if resp.status_code != 200:
        raise ApiError(resp.status_code, _detalle(resp))
    try:
        return int(resp.headers.get("X-Total-Count", "0"))
    except ValueError:
        return 0
