"""Límite de intentos en memoria (ventana deslizante) para el login y el registro.

Frena que alguien pruebe contraseñas a lo bruto o llene la base de datos de cuentas. Es sencillo a
propósito: vive en la memoria de este proceso (se reinicia con el servidor y no se comparte entre
varios), que es lo que hay en esta app. La clave suele ser la IP más el dato que se ataca.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

_lock = threading.Lock()
_hits: dict[str, deque[float]] = defaultdict(deque)


def _prune(key: str, window: float, now: float) -> deque[float]:
    hits = _hits[key]
    while hits and now - hits[0] > window:
        hits.popleft()
    return hits


def too_many(key: str, limit: int, window_seconds: float) -> bool:
    """``True`` si ya hubo ``limit`` intentos con esa clave en los últimos ``window_seconds``."""
    with _lock:
        return len(_prune(key, window_seconds, time.monotonic())) >= limit


def record(key: str, window_seconds: float = 3600.0) -> None:
    """Apunta un intento."""
    with _lock:
        now = time.monotonic()
        _prune(key, window_seconds, now).append(now)


def reset(key: str) -> None:
    """Borra los intentos de una clave (p. ej. tras un login correcto)."""
    with _lock:
        _hits.pop(key, None)


def clear() -> None:
    """Borra todo. Para las pruebas."""
    with _lock:
        _hits.clear()
