"""Endpoints del gemelo digital: ``/api/gemelo/*`` (fase 2 de ``docs/plan-gemelo-digital.md``).

Fina capa HTTP sobre :mod:`demeter.gemelo.servicio`: valida el cuerpo, comprueba el rol y traduce
los errores del motor a códigos HTTP. Todo en GeoJSON ``[lon, lat]``.

| Ruta                               | Rol      | Qué hace                                               |
|------------------------------------|----------|--------------------------------------------------------|
| GET  ``/api/gemelo/capacidades``   | lector   | ¿hay relieve fino (MDT02) en la zona? ¿modelo activo?  |
| POST ``/api/gemelo/detectar``      | tecnico  | muros de bancal dentro de un contorno                  |
| POST ``/api/gemelo/ajustar``       | tecnico  | imán: pega muros al escalón real del MDT02             |
| POST ``/api/gemelo/arboles``       | tecnico  | árboles (copas) dentro de un contorno, en la ortofoto  |
| GET  ``/api/gemelo/ortofoto``      | lector   | JPEG de la ortofoto PNOA de una caja (textura 3D)      |
| GET  ``/api/gemelo/mdt``           | lector   | rejilla de alturas para la malla 3D                    |
| GET  ``/api/gemelo/relieve``       | lector   | PNG con los escalones del MDT02                        |

Los endpoints son ``def`` (no ``async``): FastAPI los ejecuta en su grupo de hilos, así un cálculo
de varios segundos no bloquea al resto de la app. El servicio limita cuántos van a la vez (503).

Errores: 422 contorno o caja no válidos o demasiado grandes; 409 se pide relieve fino y no hay
MDT02 para la zona (404 en las imágenes); 502 el IGN no responde; 503 el detector está ocupado.
"""

from __future__ import annotations

from typing import Literal

import asyncio

from fastapi import APIRouter, Depends, HTTPException, Query, Response, WebSocket, WebSocketDisconnect, WebSocketException
from pydantic import BaseModel, Field

from demeter.api import schemas
from demeter.api.auth import ANY, EDITOR, UserStore, get_user_store, user_from_token
from demeter.gemelo import servicio, trabajos

router = APIRouter(prefix="/api/gemelo", tags=["gemelo"])


# ---------------------------------------------------------------------------------- esquemas
class Capacidades(BaseModel):
    mdt02: bool = Field(description="Hay relieve fino (MDT02, 2 m) que cubre la zona: imán y detección por relieve")
    modelo: str | None = Field(description="Modelo entrenado que usa el detector (None = solo reglas)")
    lado_max_m: float = Field(description="Lado máximo de la zona que acepta el detector")
    pendiente_pct: float | None = Field(default=None, description="Pendiente media del terreno (%); casi plana (< 5 %) = probablemente sin bancales. None si el IGN no responde")


class ArbolesBody(BaseModel):
    boundary: schemas.Polygon
    separacion_m: float | None = Field(default=None, ge=1.5, le=10, description="Distancia mínima entre árboles (m)")


class ArbolDetectado(BaseModel):
    coordinates: list[float] = Field(description="[lon, lat] del centro de la copa")
    conf: float = Field(ge=0, le=1)


class ArbolesDetectados(BaseModel):
    arboles: list[ArbolDetectado]
    segundos: float


class DetectarBody(BaseModel):
    boundary: schemas.Polygon
    fuente: Literal["orto", "relieve"] = "orto"


class MuroDetectado(BaseModel):
    coordinates: list[list[float]] = Field(description="Polilínea [[lon, lat], ...]")
    conf: float = Field(ge=0, le=1, description="Confianza: por debajo de 0,7 conviene revisarlo")


class Deteccion(BaseModel):
    muros: list[MuroDetectado]
    segundos: float
    modelo: str | None
    fuente: Literal["orto", "relieve"]


class AjustarBody(BaseModel):
    boundary: schemas.Polygon
    muros: list[list[list[float]]] = Field(max_length=500, description="Polilíneas [[lon, lat], ...]")


class MuroAjustado(BaseModel):
    coordinates: list[list[float]]
    movido_m: float


class Ajuste(BaseModel):
    muros: list[MuroAjustado]
    movido_medio_m: float
    sin_escalon: int = Field(description="Muros sin escalón real cerca: no se han movido")


class RejillaMDT(BaseModel):
    ancho: int
    alto: int
    celda_m: float
    x0: float = Field(description="Esquina superior izquierda, UTM (EPSG:25830)")
    y1: float
    epsg: int
    fuente: Literal["MDT02", "MDT05"]
    min: float
    max: float
    datos: str = Field(description="float32 little-endian en base64, fila a fila de norte a sur")


# ---------------------------------------------------------------------------------- errores
def _http(e: Exception, sin_relieve: int = 409) -> HTTPException:
    if isinstance(e, servicio.SinRelieve):
        return HTTPException(sin_relieve, str(e))
    if isinstance(e, servicio.ServicioIGN):
        return HTTPException(502, str(e))
    if isinstance(e, servicio.Ocupado):
        return HTTPException(503, str(e))
    if isinstance(e, ValueError):  # ZonaGrande es un ValueError
        return HTTPException(422, str(e))
    raise e


_ERRORES = (servicio.SinRelieve, servicio.ServicioIGN, servicio.Ocupado, ValueError)


def _caja(s_: float, w: float, n: float, e: float) -> tuple[float, float, float, float]:
    try:
        return servicio.caja_lonlat(s_, w, n, e)
    except ValueError as ex:
        raise HTTPException(422, str(ex))


S = Query(..., ge=-90, le=90, description="Latitud sur")
N = Query(..., ge=-90, le=90, description="Latitud norte")
W = Query(..., ge=-180, le=180, description="Longitud oeste")
E = Query(..., ge=-180, le=180, description="Longitud este")
CACHE_IMG = {"Cache-Control": "private, max-age=86400"}


# ---------------------------------------------------------------------------------- rutas
@router.get("/capacidades", response_model=Capacidades)
def capacidades(s: float = S, w: float = W, n: float = N, e: float = E, _: schemas.User = ANY):
    return servicio.capacidades(_caja(s, w, n, e))


@router.post("/arboles", response_model=ArbolesDetectados)
def detectar_arboles(body: ArbolesBody, _: schemas.User = EDITOR):
    """Busca los árboles dentro del contorno en la ortofoto (copas: manchas verdes y oscuras del tamaño de
    un árbol). No guarda nada: el editor los pone para revisarlos. Mismos errores que ``/detectar``."""
    try:
        return servicio.detectar_arboles(body.boundary.model_dump(), body.separacion_m)
    except _ERRORES as e:
        raise _http(e)


class TrabajoLanzado(BaseModel):
    job_id: str


class Trabajo(BaseModel):
    """Estado de un trabajo en segundo plano. ``resultado`` solo con ``estado = listo``."""

    job_id: str
    estado: Literal["en_curso", "listo", "error"]
    progreso: float = Field(description="0..1")
    paso: str
    resultado: ArbolesDetectados | None = None
    error: str | None = None


def _texto_error(e: Exception) -> str:
    try:
        return _http(e).detail
    except Exception:  # noqa: BLE001 — _http relanza lo que no conoce
        return "No se ha podido terminar la detección."


def _trabajo(job_id: str, t: dict) -> Trabajo:
    return Trabajo(job_id=job_id, **{k: t[k] for k in ("estado", "progreso", "paso", "resultado", "error")})


@router.post("/arboles/trabajos", response_model=TrabajoLanzado, status_code=202)
def lanzar_arboles(body: ArbolesBody, user: schemas.User = EDITOR):
    """Como ``/arboles`` pero en segundo plano: devuelve un ``job_id`` al momento. El progreso se consulta en
    ``GET /api/gemelo/trabajos/{job_id}`` o se escucha en ``/api/gemelo/trabajos/{job_id}/ws?token=...``."""
    servicio.zona(body.boundary.model_dump())  # contorno imposible o demasiado grande: 422 ya, no en el trabajo
    job_id = trabajos.lanzar(user.id, servicio.detectar_arboles, _texto_error, body.boundary.model_dump(), body.separacion_m)
    return TrabajoLanzado(job_id=job_id)


@router.get("/trabajos/{job_id}", response_model=Trabajo)
def ver_trabajo(job_id: str, user: schemas.User = ANY):
    """Estado de un trabajo propio (404 si no existe o es de otra persona)."""
    t = trabajos.ver(job_id, user.id)
    if t is None:
        raise HTTPException(404, "Trabajo no encontrado")
    return _trabajo(job_id, t)


@router.websocket("/trabajos/{job_id}/ws")
async def trabajo_ws(websocket: WebSocket, job_id: str, token: str = Query(default=""),
                     store: UserStore = Depends(get_user_store)):
    """Progreso de un trabajo en directo: un mensaje (como ``GET /trabajos/{id}``) cada vez que cambia; se cierra
    al terminar. 1008 si el token no vale o el trabajo no es suyo."""
    user = user_from_token(token, store)
    if user is None or trabajos.ver(job_id, user.id) is None:
        raise WebSocketException(code=1008, reason="Trabajo no encontrado")
    await websocket.accept()
    visto = None
    try:
        while True:
            t = trabajos.ver(job_id, user.id)
            if t is None:
                break
            if t["cambiado"] != visto:
                visto = t["cambiado"]
                await websocket.send_json(_trabajo(job_id, t).model_dump(mode="json"))
            if t["estado"] != "en_curso":
                break
            await asyncio.sleep(0.25)
        await websocket.close()
    except WebSocketDisconnect:
        return


class ZonaRecomendar(BaseModel):
    nombre: str = Field(default="", max_length=60)
    tipo: schemas.ZoneKind
    cultivo: str = Field(default="", max_length=40)
    boundary: schemas.Polygon


class SensorPuesto(BaseModel):
    tipo: schemas.SensorType
    codigo: str = ""
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)


class DepositoSinSensor(BaseModel):
    nombre: str = Field(default="Depósito", max_length=60)
    lon: float = Field(ge=-180, le=180)
    lat: float = Field(ge=-90, le=90)


class RecomendarBody(BaseModel):
    boundary: schemas.Polygon
    cultivo: str = Field(default="", max_length=40)
    zonas: list[ZonaRecomendar] = Field(default_factory=list, max_length=100)
    arboles: list[list[float]] = Field(default_factory=list, max_length=20000)
    sensores: list[SensorPuesto] = Field(default_factory=list, max_length=500)
    depositos: list[DepositoSinSensor] = Field(default_factory=list, max_length=50)


class SensorRecomendado(BaseModel):
    tipo: schemas.SensorType
    coordinates: list[float] = Field(description="[lon, lat]")
    zona: str
    prioridad: Literal["alta", "media", "baja"]
    motivo: str
    colocacion: str
    cota_m: float | None = None
    representa_m2: float | None = None
    ya_hay: str | None = Field(default=None, description="Código del sensor que ya cubre ese sitio")


class Recomendacion(BaseModel):
    recomendaciones: list[SensorRecomendado]
    relieve: str | None = Field(description="MDT02, MDT05 o null si se calculó sin relieve")
    avisos: list[str]
    segundos: float


@router.post("/sensores-recomendados", response_model=Recomendacion)
def sensores_recomendados(body: RecomendarBody, _: schemas.User = EDITOR):
    """Dónde poner los sensores: humedad del suelo por sectores homogéneos (k-means con cota y forma del
    terreno), temperatura donde primero hiela, estación en cada invernadero y nivel en los depósitos sin
    sensor. Solo calcula; no guarda nada. Algoritmo en ``demeter/gemelo/sensores_sitio.py``."""
    try:
        return servicio.recomendar_sensores(
            body.boundary.model_dump(), [z.model_dump() | {"boundary": z.boundary.model_dump()} for z in body.zonas],
            body.arboles, [s_.model_dump() for s_ in body.sensores], [d.model_dump() for d in body.depositos],
            body.cultivo,
        )
    except _ERRORES as e:
        raise _http(e)


@router.post("/detectar", response_model=Deteccion)
def detectar(body: DetectarBody, _: schemas.User = EDITOR):
    """Detecta los muros de bancal dentro del contorno (ortofoto + MDT; tarda unos segundos).

    No guarda nada: el editor enseña los muros para que el usuario los revise."""
    try:
        return servicio.detectar(body.boundary.model_dump(), body.fuente)
    except _ERRORES as e:
        raise _http(e)


@router.post("/ajustar", response_model=Ajuste)
def ajustar(body: AjustarBody, _: schemas.User = EDITOR):
    """Pega cada muro a la arista superior del escalón real más cercano (hasta 3 m). Necesita MDT02."""
    if any(len(m) < 2 for m in body.muros):
        raise HTTPException(422, "Cada muro necesita al menos 2 puntos")
    try:
        return servicio.ajustar(body.boundary.model_dump(), body.muros)
    except _ERRORES as e:
        raise _http(e)


@router.get("/ortofoto", response_class=Response, responses={200: {"content": {"image/jpeg": {}}}})
def ortofoto(s: float = S, w: float = W, n: float = N, e: float = E,
             ancho: int = Query(1024, ge=64, le=servicio.ANCHO_ORTO_MAX), _: schemas.User = ANY):
    """Ortofoto PNOA de la caja en proyección UTM (norte arriba): textura para el gemelo 3D."""
    try:
        return Response(servicio.ortofoto_jpeg(s, w, n, e, ancho), media_type="image/jpeg", headers=CACHE_IMG)
    except _ERRORES as ex:
        raise _http(ex)


@router.get("/mdt", response_model=RejillaMDT)
def mdt(s: float = S, w: float = W, n: float = N, e: float = E, _: schemas.User = ANY):
    """Alturas del terreno de la caja (MDT02 si lo hay, si no el MDT de 5 m del IGN)."""
    try:
        return servicio.rejilla_mdt(s, w, n, e)
    except _ERRORES as ex:
        raise _http(ex)


@router.get("/relieve", response_class=Response, responses={200: {"content": {"image/png": {}}}})
def relieve(s: float = S, w: float = W, n: float = N, e: float = E, _: schemas.User = ANY):
    """Escalones del terreno (MDT02) en cian sobre un sombreado suave. 404 si no hay MDT02."""
    try:
        return Response(servicio.relieve_png(s, w, n, e), media_type="image/png", headers=CACHE_IMG)
    except _ERRORES as ex:
        raise _http(ex, sin_relieve=404)
