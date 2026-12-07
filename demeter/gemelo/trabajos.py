"""Trabajos en segundo plano del gemelo (detección de árboles): se lanzan, devuelven un ``job_id`` y se
consulta su progreso mientras el servidor sigue atendiendo.

shortcut: en memoria y en un hilo por trabajo (se pierden si se reinicia el servidor y no se reparten entre
varios procesos); pasar a una cola (RQ, Celery…) si se despliega con más de un worker.
"""

from __future__ import annotations

import threading
import time
import uuid
from typing import Any, Callable

MAX_TERMINADOS = 50  # los terminados más antiguos se olvidan
_trabajos: dict[str, dict[str, Any]] = {}
_lock = threading.Lock()


def _poner(job_id: str, **campos) -> None:
    with _lock:
        _trabajos[job_id].update(campos, cambiado=time.time())


def lanzar(user_id: int, fn: Callable[..., Any], error: Callable[[Exception], str], *args) -> str:
    """Corre ``fn(*args, progreso=...)`` en un hilo. ``error`` convierte una excepción en el texto del aviso."""
    job_id = uuid.uuid4().hex
    with _lock:
        terminados = sorted((t["cambiado"], k) for k, t in _trabajos.items() if t["estado"] != "en_curso")
        for _, k in terminados[:max(0, len(terminados) - MAX_TERMINADOS)]:
            del _trabajos[k]
        _trabajos[job_id] = {"user_id": user_id, "estado": "en_curso", "progreso": 0.0, "paso": "En cola",
                             "resultado": None, "error": None, "cambiado": time.time()}

    def correr():
        try:
            r = fn(*args, progreso=lambda paso, p: _poner(job_id, paso=paso, progreso=round(p, 2)))
            _poner(job_id, estado="listo", progreso=1.0, paso="Listo", resultado=r)
        except Exception as e:  # noqa: BLE001 — el error se enseña al usuario, el hilo no debe morir callado
            _poner(job_id, estado="error", paso="Error", error=error(e))

    threading.Thread(target=correr, daemon=True, name=f"gemelo-{job_id[:8]}").start()
    return job_id


def ver(job_id: str, user_id: int) -> dict[str, Any] | None:
    """El trabajo si es de ese usuario (si no, ``None``: como si no existiera)."""
    with _lock:
        t = _trabajos.get(job_id)
        return dict(t) if t and t["user_id"] == user_id else None
