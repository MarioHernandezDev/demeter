"""Cliente de la API para los estados de la interfaz.

El backend de Reflex llama a su propia API (la app FastAPI va montada en el mismo servidor,
ver ``demeter/demeter.py``), igual que hace el login en ``demeter/state/auth.py``. Así la
interfaz usa exactamente el contrato que documenta ``/docs`` y nada más.

Uso desde un estado::

    datos = await api.get("/api/dashboard", token, params={"parcel_id": 1})

Los errores se convierten en :class:`ApiError` con el código HTTP; ``status == 0`` significa
que no se pudo conectar. Un 401 quiere decir que el token ha caducado: el estado debe cerrar
la sesión (``ApiError.caducada``).
"""

from __future__ import annotations

import asyncio
from typing import Any

import httpx
import reflex as rx

TIMEOUT_S = 8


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


def _detalle(resp: httpx.Response) -> str:
    try:
        detail = resp.json().get("detail", "")
    except ValueError:
        return resp.text[:200]
    return detail if isinstance(detail, str) else str(detail)


async def get(
    path: str,
    token: str,
    params: dict[str, Any] | None = None,
    client: httpx.AsyncClient | None = None,
) -> Any:
    """``GET`` a la API con el token del usuario. Devuelve el JSON o lanza :class:`ApiError`."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    try:
        if client is not None:
            resp = await client.get(path, params=params, headers=headers)
        else:
            async with httpx.AsyncClient(base_url=base_url(), timeout=TIMEOUT_S) as own:
                resp = await own.get(path, params=params, headers=headers)
    except httpx.HTTPError as exc:
        raise ApiError(0, "No se puede conectar con el servidor") from exc
    if resp.status_code != 200:
        raise ApiError(resp.status_code, _detalle(resp))
    return resp.json()


async def get_many(token: str, *peticiones: tuple[str, dict[str, Any] | None]) -> list[Any]:
    """Varias peticiones ``GET`` a la vez. Cada resultado es el JSON o la :class:`ApiError`.

    No lanza: así un 404 de la predicción de un sensor no impide pintar los demás. Quien llama
    decide qué hacer con cada error.
    """
    async with httpx.AsyncClient(base_url=base_url(), timeout=TIMEOUT_S) as client:
        tareas = [get(path, token, params, client=client) for path, params in peticiones]
        return list(await asyncio.gather(*tareas, return_exceptions=True))
