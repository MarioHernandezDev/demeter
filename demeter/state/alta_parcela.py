"""Lógica de «Añadir parcela» de ``/parcelas`` (C7, issue #31), sin estado de Reflex.

Aquí vive lo que se puede probar sin navegador ni red: leer los números que escribe la persona,
validar el formulario, hablar con ``POST /api/parcels`` y traducir sus errores a mensajes claros.
:class:`demeter.state.parcelas.ParcelasState` solo guarda las variables del formulario y llama a esto.

Todo el formulario se valida aquí (obligatorios y rangos) antes de molestar al servidor, con los
mismos límites que ``ParcelCreate`` (``demeter/api/schemas.py``); el servidor sigue siendo quien decide.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from demeter.state import api

MAX_NOMBRE = 100
MAX_MUNICIPIO = 100
MAX_CULTIVO = 60
DECIMALES = 6  # ≈ 11 cm: de sobra para situar una finca

ROLES_QUE_CREAN = ("admin", "tecnico")  # un lector no crea parcelas (403 en la API)

MSG_LECTOR = "Tu cuenta es de solo lectura: solo un técnico o un administrador puede añadir parcelas."
MSG_SIN_CONEXION = "No se puede conectar con el servidor. Comprueba la conexión e inténtalo de nuevo."
MSG_REVISA = "Revisa los campos marcados."


def puede_crear(rol: str) -> bool:
    return rol in ROLES_QUE_CREAN


def leer_numero(texto: Any) -> float | None:
    """Un número escrito a mano (acepta coma decimal, «36,7412»); ``None`` si no es un número."""
    if isinstance(texto, (int, float)) and not isinstance(texto, bool):
        valor = float(texto)
    else:
        limpio = str(texto or "").strip().replace(",", ".")
        try:
            valor = float(limpio)
        except ValueError:
            return None
    if valor != valor or valor in (float("inf"), float("-inf")):  # NaN o infinito
        return None
    return valor


def formatear_coordenada(valor: float) -> str:
    """Coordenada para el campo del formulario: punto decimal, hasta 6 decimales y sin ceros de sobra."""
    return f"{round(valor, DECIMALES):.{DECIMALES}f}".rstrip("0").rstrip(".") or "0"


def redondear(valor: float) -> float:
    return round(float(valor), DECIMALES)


@dataclass
class Validacion:
    """Resultado de validar el formulario: los datos para la API o, si no, un error por campo."""

    datos: dict[str, Any] = field(default_factory=dict)
    errores: dict[str, str] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.errores


def validar(nombre: str, municipio: str, cultivo: str, lat: Any, lon: Any, cultivos_existentes: list[str] | None = None) -> Validacion:
    """Valida el formulario. Las claves de ``errores`` son ``nombre``, ``municipio``, ``cultivo`` y ``coords``."""
    errores: dict[str, str] = {}
    nombre, municipio, cultivo = (str(x or "").strip() for x in (nombre, municipio, cultivo))

    if not nombre:
        errores["nombre"] = "Ponle un nombre a la finca."
    elif len(nombre) > MAX_NOMBRE:
        errores["nombre"] = f"El nombre admite hasta {MAX_NOMBRE} letras."
    if not municipio:
        errores["municipio"] = "Indica el municipio o el paraje."
    elif len(municipio) > MAX_MUNICIPIO:
        errores["municipio"] = f"Admite hasta {MAX_MUNICIPIO} letras."
    if not cultivo:
        errores["cultivo"] = "Indica el cultivo."
    elif len(cultivo) > MAX_CULTIVO:
        errores["cultivo"] = f"Admite hasta {MAX_CULTIVO} letras."

    la, lo = leer_numero(lat), leer_numero(lon)
    if not str(lat or "").strip() and not str(lon or "").strip():
        errores["coords"] = "Falta situar la finca: haz clic en el mapa o escribe la latitud y la longitud."
    elif la is None or lo is None:
        errores["coords"] = "La latitud y la longitud tienen que ser números, por ejemplo 36,7412 y -3,5210."
    elif not -90 <= la <= 90:
        errores["coords"] = "La latitud va de -90 a 90."
    elif not -180 <= lo <= 180:
        errores["coords"] = "La longitud va de -180 a 180."

    if errores:
        return Validacion(errores=errores)
    # Si ya hay un cultivo igual (sin mirar mayúsculas), se usa su escritura para no duplicar «Aguacate» y «aguacate».
    for existente in cultivos_existentes or []:
        if existente.strip().lower() == cultivo.lower():
            cultivo = existente.strip()
            break
    return Validacion(datos={"name": nombre, "location": municipio, "crop": cultivo, "latitude": redondear(la), "longitude": redondear(lo)})


@dataclass
class Resultado:
    """Qué pasó al llamar a la API: la parcela creada o los mensajes para enseñar."""

    parcela: dict | None = None
    error: str = ""  # mensaje general (vacío si fue bien)
    errores: dict[str, str] = field(default_factory=dict)  # por campo
    caducada: bool = False  # 401: hay que volver a entrar

    @property
    def ok(self) -> bool:
        return self.parcela is not None


def traducir_error(exc: api.ApiError) -> Resultado:
    """Convierte el fallo de la API en un mensaje en español (y en el campo que toca, si se sabe)."""
    if exc.status == 0:
        return Resultado(error=MSG_SIN_CONEXION)
    if exc.status == 401:
        return Resultado(error="La sesión ha caducado. Vuelve a entrar.", caducada=True)
    if exc.status == 403:
        return Resultado(error=MSG_LECTOR)
    if exc.status == 409:
        return Resultado(
            error="Ya tienes una parcela activa con ese nombre.",
            errores={"nombre": "Ya tienes una parcela activa con ese nombre. Elige otro."},
        )
    if exc.status == 422:
        detalle = (exc.detail or "").lower()
        errores: dict[str, str] = {}
        if "latitude" in detalle or "longitude" in detalle or "centro" in detalle or "contorno" in detalle:
            errores["coords"] = "El servidor no acepta esas coordenadas: revisa la latitud y la longitud."
        if "'name'" in detalle:
            errores["nombre"] = "El servidor no acepta ese nombre."
        if "'location'" in detalle:
            errores["municipio"] = "El servidor no acepta ese municipio."
        if "'crop'" in detalle:
            errores["cultivo"] = "El servidor no acepta ese cultivo."
        return Resultado(error="El servidor no ha aceptado los datos." + (" " + MSG_REVISA if errores else " Revísalos e inténtalo de nuevo."), errores=errores)
    return Resultado(error=f"El servidor no ha podido crear la parcela (error {exc.status}). Inténtalo de nuevo en unos segundos.")


async def enviar(token: str, datos: dict[str, Any]) -> Resultado:
    """``POST /api/parcels`` con el token de la persona. Nunca lanza: devuelve un :class:`Resultado`."""
    try:
        parcela = await api.send("POST", "/api/parcels", token, json=datos)
    except api.ApiError as exc:
        return traducir_error(exc)
    if not isinstance(parcela, dict) or "id" not in parcela:
        return Resultado(error="El servidor ha respondido algo inesperado. Recarga la página para ver si la finca se creó.")
    return Resultado(parcela=parcela)
