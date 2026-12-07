"""Modelo de la tabla ``gemelo_examples``: índice de las correcciones que la gente comparte para entrenar
el detector de bancales (fase 5 de ``docs/plan-gemelo-digital.md``).

Los ficheros del ejemplo (ortofoto, MDT, muros) van en disco (``demeter.gemelo.rutas.ejemplos()``); aquí solo
el índice y las cifras de corrección, que se guardan aunque los ficheros no se hayan podido descargar.
"""

from datetime import datetime

from sqlmodel import Field, SQLModel

from .base import ahora_utc


class GemeloExample(SQLModel, table=True):
    """Una corrección compartida: lo que detectó el modelo frente a lo que guardó la persona."""

    __tablename__ = "gemelo_examples"

    id: int | None = Field(default=None, primary_key=True)
    parcel_id: int = Field(foreign_key="parcels.id", index=True)
    user_id: int = Field(foreign_key="users.id")
    created_at: datetime = Field(default_factory=ahora_utc)
    # carpeta del ejemplo dentro de ``rutas.ejemplos()``; nulo si el IGN no respondió y solo hay cifras
    folder: str | None = Field(default=None)
    model_version: str | None = Field(default=None)  # la que dio /detectar; nulo = solo reglas
    walls_auto: int  # muros que propuso la detección
    walls_final: int  # muros guardados
    walls_added: int  # dibujados a mano
    walls_removed: int  # detectados que la persona borró
    area_ha: float
