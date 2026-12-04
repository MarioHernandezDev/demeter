"""catálogo de cultivos (crops, crop_ranges, plantings) y sensors.custom_thresholds

Revision ID: f3b8c1d27a64
Revises: 8d2f4a6c1b37
Create Date: 2026-12-03 19:00:00.000000

Issue #173 (estructura). Solo crea las tablas, vacías: los cultivos y las plantaciones llegan en la
siguiente migración (datos), para que Alex (#176) y Nieto (#175) puedan trabajar ya sobre la estructura.

Las restricciones ``CHECK`` y ``UNIQUE`` se escriben a mano porque Alembic no las detecta al generar.
Son las mismas que ``__table_args__`` en ``demeter/models/cultivos.py``: si se cambia una, las dos.

``sensors.custom_thresholds`` nace a ``False`` en TODOS los sensores que ya existen, sin calcular nada:
ningún umbral se ha puesto a mano todavía (Ajustes aún no permite editarlos), y los umbrales del seed no
coinciden con los de partida de ``sensores_catalogo``, así que compararlos marcaría como «propios» a los
sensores de la demo y el cultivo nunca se les aplicaría.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

# revision identifiers, used by Alembic.
revision: str = 'f3b8c1d27a64'
down_revision: Union[str, Sequence[str], None] = '8d2f4a6c1b37'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Crea las tres tablas del catálogo y añade la marca de umbral propio a los sensores."""
    # --- crops: el catálogo. ``key`` es el nombre normalizado y es único.
    op.create_table(
        'crops',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('key', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('scientific_name', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.Column('kc', sa.Float(), nullable=True),
        sa.Column('description', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('key'),
    )

    # --- crop_ranges: un rango por cultivo y tipo de sensor.
    op.create_table(
        'crop_ranges',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('crop_id', sa.Integer(), nullable=False),
        sa.Column('sensor_type', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
        sa.Column('min_value', sa.Float(), nullable=True),
        sa.Column('max_value', sa.Float(), nullable=True),
        sa.ForeignKeyConstraint(['crop_id'], ['crops.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('crop_id', 'sensor_type', name='uq_crop_ranges_crop_tipo'),
        sa.CheckConstraint(
            'min_value IS NOT NULL OR max_value IS NOT NULL',
            name='ck_crop_ranges_algun_lado',
        ),
        sa.CheckConstraint(
            'min_value IS NULL OR max_value IS NULL OR min_value <= max_value',
            name='ck_crop_ranges_orden',
        ),
    )

    # --- plantings: qué hay plantado, dónde y desde cuándo.
    op.create_table(
        'plantings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('crop_id', sa.Integer(), nullable=False),
        sa.Column('parcel_id', sa.Integer(), nullable=False),
        sa.Column('zone_id', sa.Integer(), nullable=True),
        sa.Column('planted_at', sa.Date(), nullable=False),
        sa.Column('ended_at', sa.Date(), nullable=True),
        sa.ForeignKeyConstraint(['crop_id'], ['crops.id']),
        sa.ForeignKeyConstraint(['parcel_id'], ['parcels.id']),
        sa.ForeignKeyConstraint(['zone_id'], ['zones.id']),
        sa.PrimaryKeyConstraint('id'),
        sa.CheckConstraint(
            'ended_at IS NULL OR ended_at >= planted_at',
            name='ck_plantings_fechas',
        ),
    )
    op.create_index(op.f('ix_plantings_parcel_id'), 'plantings', ['parcel_id'], unique=False)
    op.create_index(op.f('ix_plantings_zone_id'), 'plantings', ['zone_id'], unique=False)

    # --- sensors.custom_thresholds: obligatoria, ``False`` por defecto.
    # En SQLite, añadir una columna NOT NULL a una tabla con filas exige un valor por defecto en la
    # propia base de datos (``server_default``): es el que reciben los sensores que ya existían.
    with op.batch_alter_table('sensors', schema=None) as batch_op:
        batch_op.add_column(
            sa.Column('custom_thresholds', sa.Boolean(), server_default=sa.false(), nullable=False)
        )


def downgrade() -> None:
    """Deshace todo en orden inverso: primero lo que apunta a otras tablas."""
    with op.batch_alter_table('sensors', schema=None) as batch_op:
        batch_op.drop_column('custom_thresholds')

    op.drop_index(op.f('ix_plantings_zone_id'), table_name='plantings')
    op.drop_index(op.f('ix_plantings_parcel_id'), table_name='plantings')
    op.drop_table('plantings')
    op.drop_table('crop_ranges')
    op.drop_table('crops')
