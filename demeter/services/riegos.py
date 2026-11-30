"""Riego programado: la interfaz que necesita la API y una versión en memoria para usar y probar.

La API (``routes.py``) solo habla con un ``IrrigationStore``. Hoy hay una versión en memoria
(``InMemoryIrrigationStore``): sirve para la demo y para las pruebas, pero se pierde al reiniciar y
no se comparte entre procesos. Cuando exista la tabla en la base de datos (David), basta con
escribir otra clase con estos 4 métodos —en el repositorio, devolviendo ``s.IrrigationPlan``— y
devolverla desde ``get_irrigation_store``. Las reglas (estados, solapes, horas) no cambian: están
aquí y en la API, no en el almacén, que solo guarda.

Estados: ``programado`` → ``hecho`` o ``cancelado``. Una vez cerrado no se reabre. Nada riega de
verdad: ``hecho`` lo marca una persona («ya he regado»).
"""

from __future__ import annotations

import threading
from datetime import datetime, timedelta, timezone
from typing import Optional, Protocol

from demeter.api import schemas as s


class IrrigationStore(Protocol):
    def create(
        self, parcel_id: int, zone_id: Optional[int], start_at: datetime, minutes: float, created_by: int
    ) -> s.IrrigationPlan: ...

    def get(self, plan_id: int) -> Optional[s.IrrigationPlan]: ...

    def list(
        self, parcel_id: int, status: Optional[str] = None, limit: int = 50, offset: int = 0
    ) -> tuple[list[s.IrrigationPlan], int]:
        """Los riegos de la parcela por hora de inicio (el más próximo primero) y el total sin paginar."""

    def close(
        self, plan_id: int, status: str, closed_at: datetime, closed_by: int
    ) -> Optional[s.IrrigationPlan]:
        """Pasa un riego a ``hecho`` o ``cancelado``. ``None`` si no existe. No comprueba el estado anterior."""


class InMemoryIrrigationStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._plans: dict[int, s.IrrigationPlan] = {}
        self._next_id = 1

    def create(self, parcel_id, zone_id, start_at, minutes, created_by):
        with self._lock:
            plan = s.IrrigationPlan(
                id=self._next_id, parcel_id=parcel_id, zone_id=zone_id, start_at=start_at, minutes=minutes,
                status="programado", created_by=created_by, created_at=datetime.now(timezone.utc),
            )
            self._plans[plan.id] = plan
            self._next_id += 1
            return plan.model_copy()

    def get(self, plan_id):
        with self._lock:
            plan = self._plans.get(plan_id)
            return plan.model_copy() if plan else None

    def list(self, parcel_id, status=None, limit=50, offset=0):
        with self._lock:
            rows = [p for p in self._plans.values() if p.parcel_id == parcel_id and (status is None or p.status == status)]
        rows.sort(key=lambda p: (p.start_at, p.id))
        return [p.model_copy() for p in rows[offset:offset + limit]], len(rows)

    def close(self, plan_id, status, closed_at, closed_by):
        with self._lock:
            plan = self._plans.get(plan_id)
            if plan is None:
                return None
            plan = plan.model_copy(update={"status": status, "closed_at": closed_at, "closed_by": closed_by})
            self._plans[plan_id] = plan
            return plan.model_copy()


def ends_at(plan: s.IrrigationPlan) -> datetime:
    return plan.start_at + timedelta(minutes=plan.minutes)


def overlapping(plans: list[s.IrrigationPlan], zone_id: Optional[int], start_at: datetime, minutes: float) -> list[s.IrrigationPlan]:
    """Los riegos ``programado`` que se pisan con el nuevo. Un riego de toda la parcela (sin zona) se
    pisa con cualquiera; uno de una zona, solo con los de esa zona y con los de toda la parcela."""
    end = start_at + timedelta(minutes=minutes)
    return [
        p for p in plans
        if p.status == "programado"
        and (zone_id is None or p.zone_id is None or p.zone_id == zone_id)
        and p.start_at < end and start_at < ends_at(p)
    ]
