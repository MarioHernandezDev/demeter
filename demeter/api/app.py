"""Aplicación FastAPI de Demeter.

Arrancar sola (para probar y ver ``/docs``)::

    uvicorn demeter.api.app:api --reload

Dentro de Reflex se engancha con ``rx.App(api_transformer=demeter.api.app.api)``
(se hace al integrar con el esqueleto de Reflex, ver docs/api-contrato.md).
"""

import asyncio
import contextlib
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.encoders import jsonable_encoder
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError

from demeter.api.gemelo import router as gemelo_router
from demeter.db import arranque
from demeter.api.gemelo_parcela import router as gemelo_parcela_router
from demeter.api.routes import VERSION, router
from demeter.services.alerts import vigilar_offline


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Al arrancar la API, lanza la comprobación de sensores OFFLINE cada 60 s
    (motor de alertas, D2). ``DEMETER_SIN_VIGILANCIA=1`` la desactiva (pruebas)."""
    tarea = None
    if os.environ.get("DEMETER_SIN_VIGILANCIA") != "1":
        tarea = asyncio.create_task(vigilar_offline())
    arranque.arrancar_demo()  # solo con DEMETER_DEMO=1: prepara la demo y, si se pide, los sensores simulados
    yield
    arranque.parar_simuladores()
    if tarea is not None:
        tarea.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await tarea


def origenes_cors(valor: str | None) -> list[str]:
    """Los orígenes de ``DEMETER_CORS_ORIGINS``: direcciones separadas por comas, sin barra final.

    Vacío o sin definir: lista vacía (CORS apagado). ``*`` permite cualquier origen.
    """
    if not valor:
        return []
    return [o.strip().rstrip("/") for o in valor.split(",") if o.strip()]


def activar_cors(app: FastAPI, valor: str | None) -> bool:
    """Deja que una web servida desde otro origen (p. ej. la app del móvil como PWA) llame a la API.

    Sin ``DEMETER_CORS_ORIGINS`` no se añade nada y el comportamiento no cambia. La API se autentica con la
    cabecera ``Authorization`` o ``X-API-Key``, nunca con cookies, así que no se permiten credenciales.
    """
    origenes = origenes_cors(valor)
    if not origenes:
        return False
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origenes,
        allow_methods=["*"],
        allow_headers=["*"],
        allow_credentials=False,
    )
    return True


api = FastAPI(
    lifespan=lifespan,
    title="Demeter API",
    version=VERSION,
    description=(
        "Contrato de la API de Demeter con **datos de ejemplo** (nada se guarda). "
        "Para probar en /docs: `POST /api/auth/login` con `admin` / `demo1234` y pega el "
        "`access_token` en «Authorize»."
    ),
)
api.include_router(router)
api.include_router(gemelo_router)
api.include_router(gemelo_parcela_router)
activar_cors(api, os.environ.get("DEMETER_CORS_ORIGINS"))


@api.exception_handler(OperationalError)
def database_not_ready(_: Request, __: OperationalError):
    """Sin tablas (o sin fichero) las rutas que usan la BD fallarían con un 500 sin explicación."""
    return JSONResponse(
        status_code=503,
        content={
            "detail": "La base de datos no está preparada. Ejecuta `reflex db migrate` y "
            "`python -m demeter.db.seed`."
        },
    )


@api.exception_handler(RequestValidationError)
def invalid_request(_: Request, exc: RequestValidationError):
    """Un 422 normal, pero sin devolver el valor recibido (``input``).

    Con ``NaN`` o ``Infinity`` en el cuerpo, el aviso de error de FastAPI repite ese valor y al
    convertirlo a JSON falla: el cliente recibía un 500 en vez de un 422.
    """
    errors = [{k: v for k, v in e.items() if k not in ("input", "ctx")} for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": jsonable_encoder(errors)})
