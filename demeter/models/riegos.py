"""Modelo de la tabla ``irrigations`` (docs/modelo-datos.md, sección 4.5).

Nada riega de verdad: un riego programado es un RECORDATORIO con estado. Una persona lo programa
(``programado``), llega la hora, alguien riega y lo marca ``hecho`` («ya he regado») o lo
``cancelado``. Las reglas (que no se pisen dos riegos, que la hora no haya pasado...) las aplica la
API; la base de datos solo se asegura de que no pueda quedar una fila contradictoria.
"""

from datetime import datetime

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from .base import ahora_utc


class Irrigation(SQLModel, table=True):
    """Riego programado de una parcela, o de una zona suya."""

    __tablename__ = "irrigations"

    # Restricciones que vigila la propia base de datos, en vez de confiar en que el código
    # nunca falle. Alembic NO las detecta al generar la migración: se escriben a mano en ella.
    __table_args__ = (
        # Las tres listas cerradas del estado (docs/modelo-datos.md, sección 5).
        sa.CheckConstraint(
            "status IN ('programado', 'hecho', 'cancelado')",
            name="ck_irrigations_status",
        ),
        # Un riego de 0 minutos o negativo no tiene sentido. El tope (720) NO se repite aquí: lo
        # fija la API, y así cambiarlo no obliga a otra migración.
        sa.CheckConstraint("minutes > 0", name="ck_irrigations_minutes"),
        # Coherencia del cierre: un riego ``programado`` no se ha cerrado (sin fecha ni persona) y
        # uno ``hecho`` o ``cancelado`` sí. Así no existe un "hecho" sin saber quién ni cuándo.
        sa.CheckConstraint(
            "(status = 'programado' AND closed_at IS NULL AND closed_by IS NULL)"
            " OR (status <> 'programado' AND closed_at IS NOT NULL AND closed_by IS NOT NULL)",
            name="ck_irrigations_cierre",
        ),
        # La consulta habitual es «los riegos de esta parcela por hora de inicio»: un índice
        # sobre las dos columnas la resuelve sin ordenar a mano.
        sa.Index("ix_irrigations_parcel_start", "parcel_id", "start_at"),
    )

    id: int | None = Field(default=None, primary_key=True)
    parcel_id: int = Field(foreign_key="parcels.id")

    # Vacío = se riega toda la parcela. Con valor, esa zona (que debe ser de ESTA parcela:
    # lo comprueba el repositorio, la clave foránea sola no lo garantiza).
    zone_id: int | None = Field(default=None, foreign_key="zones.id")

    # Cuándo toca regar. UTC con zona horaria, como todas las fechas.
    start_at: datetime

    # Duración en minutos. ``float`` porque así lo define la API.
    minutes: float

    # ``programado`` | ``hecho`` | ``cancelado``. Un riego cerrado no se reabre (lo vigila la API).
    status: str = Field(default="programado")

    # Quién lo programó. Un usuario con riegos NO se puede borrar: ``delete_user`` lanza
    # ``InUseError`` y hay que darlo de baja (``is_active``). Así un riego nunca queda
    # apuntando a un usuario que ya no existe.
    created_by: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=ahora_utc)

    # Cuándo y quién lo marcó hecho o cancelado. Vacíos mientras esté ``programado``.
    closed_at: datetime | None = Field(default=None)
    closed_by: int | None = Field(default=None, foreign_key="users.id")
