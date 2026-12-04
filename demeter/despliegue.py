"""Demeter colgado de una subcarpeta (p. ej. ``https://servidor/sites/demeter/``).

En local la app vive en la raíz (``http://localhost:3000/``) y aquí no cambia nada. En el servidor del
instituto solo nos dan una carpeta, así que ``DEMETER_RUTA_BASE=/sites/demeter`` hace tres cosas:

1. ``rxconfig.py`` la pone como ``frontend_path``: las páginas, los enlaces y las redirecciones de Reflex
   van con ese prefijo.
2. :func:`ruta` añade el prefijo a lo que el código escribe a mano (hojas de estilo, scripts, imágenes).
3. :func:`quitar_prefijo` (un ``api_transformer``) recibe ``/sites/demeter/api/...``, ``/sites/demeter/_event``
   y compañía y se los pasa a la app sin el prefijo, así la API y la conexión de Reflex no cambian.

Ver ``docs/despliegue.md``.
"""

from __future__ import annotations

import os
from typing import Any, Callable

ASGI = Callable[..., Any]


def _normalizar(valor: str | None) -> str:
    """``"sites/demeter/"`` → ``"/sites/demeter"``; vacío o ``"/"`` → ``""`` (la raíz)."""
    valor = (valor or "").strip().strip("/")
    return f"/{valor}" if valor else ""


RUTA = _normalizar(os.environ.get("DEMETER_RUTA_BASE"))

# Lo que sirve el backend (la API de Demeter y lo interno de Reflex). El resto son páginas y ficheros.
BACKEND = ("/api", "/docs", "/redoc", "/openapi.json", "/_event", "/_upload", "/ping", "/_health", "/_all_routes")


def ruta(camino: str, base: str | None = None) -> str:
    """``"/proto/app.css"`` → ``"/sites/demeter/proto/app.css"``. Lo externo (``https://``, ``//``, ``data:``)
    y lo relativo no se toca."""
    base = RUTA if base is None else _normalizar(base)
    if not base or not camino.startswith("/") or camino.startswith("//") or camino.startswith(base + "/"):
        return camino
    return base + camino


def pagina(camino: str, base: str | None = None) -> str:
    """La ruta de la página sin el prefijo del servidor: ``"/sites/demeter/parcelas/"`` → ``"/parcelas"``.

    ``router.url.path`` trae el prefijo de ``frontend_path``; el código compara con rutas sin él
    (``"/parcelas"``, ``"/dashboard"``...). Sin ruta base solo se quita la barra final.
    """
    base = RUTA if base is None else _normalizar(base)
    camino = camino.rstrip("/")
    if base and (camino == base or camino.startswith(base + "/")):
        camino = camino[len(base):]
    return camino


def es_backend(camino: str) -> bool:
    return any(camino == b or camino.startswith(b + "/") for b in BACKEND)


def quitar_prefijo(app: ASGI, base: str | None = None) -> ASGI:
    """Middleware ASGI: ``/sites/demeter/api/x`` llega a la app como ``/api/x`` (con ``root_path`` puesto,
    para que ``/docs`` sepa dónde está ``openapi.json``). Sin ruta base devuelve la app tal cual."""
    base = RUTA if base is None else _normalizar(base)
    if not base:
        return app

    async def asgi(scope, receive, send):
        if scope.get("type") in ("http", "websocket"):
            camino = scope.get("path", "")
            resto = camino[len(base):] if camino.startswith(base + "/") else ""
            if resto and es_backend(resto):
                scope = dict(scope, path=resto, raw_path=resto.encode(), root_path=scope.get("root_path", "") + base)
        await app(scope, receive, send)

    return asgi


def llamadas_internas(publica: str | None, interna: str | None) -> bool:
    """Las llamadas que el servidor se hace a sí mismo (``httpx`` a ``API_URL``) van por dentro.

    En el servidor ``API_URL`` es la dirección pública (la usa el navegador), pero la máquina no siempre llega
    a su propia dirección pública desde dentro. Con ``DEMETER_API_INTERNA=http://127.0.0.1:3000/sites/demeter``,
    toda petición de ``httpx`` que empiece por ``publica`` sale hacia ``interna``. Sin las dos, no hace nada.
    """
    publica, interna = (publica or "").rstrip("/"), (interna or "").rstrip("/")
    if not publica or not interna or publica == interna:
        return False
    import httpx

    def cambiar(request: httpx.Request) -> None:
        url = str(request.url)
        if url == publica or url.startswith(publica + "/") or url.startswith(publica + "?"):
            request.url = httpx.URL(interna + url[len(publica):])

    for clase in (httpx.AsyncClient, httpx.Client):
        original = clase.send
        if getattr(original, "_demeter_interna", False):
            continue

        def send(self, request, *args, _original=original, **kwargs):
            cambiar(request)
            return _original(self, request, *args, **kwargs)

        send._demeter_interna = True  # type: ignore[attr-defined]
        clase.send = send  # type: ignore[method-assign]
    return True
