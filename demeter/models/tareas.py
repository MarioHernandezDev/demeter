"""Modelo de la tabla ``tasks``: tareas que apunta una persona en el panel, para el día que elija.

Las tareas que salen de las alertas no se guardan aquí: se calculan al vuelo (``parcelas_vista.tareas``).
"""

from datetime import date

from sqlmodel import Field, SQLModel


class Task(SQLModel, table=True):
    """Tarea propia de una parcela («Podar el bancal 3», el martes)."""

    __tablename__ = "tasks"

    id: int | None = Field(default=None, primary_key=True)
    parcel_id: int = Field(foreign_key="parcels.id", index=True)
    title: str
    # Solo el día, como los movimientos: se hace ese día, sin hora.
    due_on: date
    done: bool = Field(default=False)
    created_by: int = Field(foreign_key="users.id")
