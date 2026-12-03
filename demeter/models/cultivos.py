"""Modelos del catálogo de cultivos (docs/modelo-datos.md, sección 4.6; issue #173).

Tres tablas:

- ``crops``: el catálogo. Qué cultivos conoce la aplicación y los datos de su ficha.
- ``crop_ranges``: el rango óptimo de cada cultivo para cada tipo de sensor. Es lo que usa el motor de
  alertas (``demeter/services/umbrales.py``) cuando el sensor no tiene umbral propio.
- ``plantings``: qué hay plantado, dónde (finca entera o una zona) y desde cuándo.

Las reglas que no se pueden saltar las vigila la propia base de datos con restricciones (``CHECK`` y
``UNIQUE``), igual que en ``irrigations``. Alembic NO detecta los ``CHECK`` al generar migraciones: por eso
están escritas a mano en la migración ``f3b8c1d27a64``. Si se cambia una aquí, hay que cambiarla allí.
"""

from datetime import date

import sqlalchemy as sa
from sqlmodel import Field, SQLModel


class Crop(SQLModel, table=True):
    """Un cultivo del catálogo («Aguacate», «Tomate»...)."""

    __tablename__ = "crops"

    id: int | None = Field(default=None, primary_key=True)

    # Cómo se muestra, tal cual lo escribió quien lo dio de alta: «Aguacate».
    name: str

    # El nombre normalizado (minúsculas, sin tildes ni espacios de más): «aguacate». Es ÚNICO, así
    # «Aguacate», «aguacate » y «AGUACATE» son el mismo cultivo y no se puede dar de alta dos veces.
    # También es por lo que se busca: el cultivo de las zonas y fincas es texto libre y puede venir
    # escrito de cualquier forma. Lo calcula ``demeter.db.cultivos.crop_key``, nunca se escribe a mano.
    key: str = Field(unique=True)

    # Datos de la ficha del cultivo (buscador de Nieto, #175). Todos opcionales: un cultivo puede darse
    # de alta solo con el nombre y completarse después.
    scientific_name: str | None = Field(default=None)

    # Coeficiente de cultivo (Kc) medio, para calcular cuánta agua necesita. Hoy el cálculo de riego usa
    # su propia tabla (``CROP_KC`` en ``demeter/services/irrigation.py``); tenerlo aquí permite que algún
    # día lo lea del catálogo. Opcional: si falta, el riego sigue con su valor por defecto.
    kc: float | None = Field(default=None)

    description: str | None = Field(default=None)


class CropRange(SQLModel, table=True):
    """Rango óptimo de un cultivo para un tipo de sensor: (mínimo, máximo).

    Una fila por cultivo y tipo, en vez de una columna por tipo en ``crops``: así añadir un tipo de
    sensor nuevo (el pH, por ejemplo) no obliga a otra migración, solo a añadir filas.
    """

    __tablename__ = "crop_ranges"

    __table_args__ = (
        # Un solo rango por cultivo y tipo: si hubiera dos, ¿cuál usaría el motor de alertas? Esta
        # restricción también sirve de índice para buscar los rangos de un cultivo.
        sa.UniqueConstraint("crop_id", "sensor_type", name="uq_crop_ranges_crop_tipo"),
        # Un rango sin ningún lado no dice nada (``umbrales.py`` lo trata como «no hay rango»): mejor
        # no guardarlo. Basta con quitar la fila.
        sa.CheckConstraint(
            "min_value IS NOT NULL OR max_value IS NOT NULL",
            name="ck_crop_ranges_algun_lado",
        ),
        # Con los dos lados, el mínimo no puede pasar del máximo (igual sí: un rango de un solo valor).
        sa.CheckConstraint(
            "min_value IS NULL OR max_value IS NULL OR min_value <= max_value",
            name="ck_crop_ranges_orden",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    crop_id: int = Field(foreign_key="crops.id")

    # Mismos valores que ``sensors.type`` (``temperatura``, ``humedad_suelo``...). No es lista cerrada
    # en la base de datos, igual que en ``sensors``: la valida la aplicación.
    sensor_type: str

    # Un lado en ``None`` es un lado sin límite, igual que los umbrales de los sensores y que
    # ``THRESHOLDS`` del seed (por ejemplo, el depósito solo tiene mínimo).
    min_value: float | None = Field(default=None)
    max_value: float | None = Field(default=None)


class Planting(SQLModel, table=True):
    """Una plantación: tal cultivo, en tal finca (o en una zona suya), desde tal fecha."""

    __tablename__ = "plantings"

    __table_args__ = (
        # No se puede arrancar antes de plantar. El mismo día sí (plantación que se deshace).
        sa.CheckConstraint(
            "ended_at IS NULL OR ended_at >= planted_at",
            name="ck_plantings_fechas",
        ),
    )

    id: int | None = Field(default=None, primary_key=True)
    crop_id: int = Field(foreign_key="crops.id")

    # La finca. Indexada: la consulta habitual es «qué hay plantado en esta finca».
    parcel_id: int = Field(foreign_key="parcels.id", index=True)

    # Vacío = toda la finca. Con valor, esa zona, que tiene que ser de ESTA finca: lo comprueba el
    # repositorio, la clave foránea sola no lo garantiza (igual que en ``irrigations``).
    # Indexada porque al quitar una zona en el editor hay que encontrar sus plantaciones.
    zone_id: int | None = Field(default=None, foreign_key="zones.id", index=True)

    # Fechas sin hora: en el campo se planta «el 3 de marzo», no «a las 10:14 UTC».
    planted_at: date

    # Cuándo se arrancó o se cosechó. Vacío = sigue plantado. Sin esta fecha, al replantar una zona no
    # habría forma segura de saber cuál de sus plantaciones es la de ahora.
    ended_at: date | None = Field(default=None)
