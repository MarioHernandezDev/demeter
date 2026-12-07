"""batería opcional en cada lectura (sensor_data.battery), issue #178

Revision ID: c5a9e2d7b814
Revises: b4d1e8a63c07
Create Date: 2026-12-07 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'c5a9e2d7b814'
down_revision: Union[str, Sequence[str], None] = 'b4d1e8a63c07'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Columna nueva y con nulos permitidos: las lecturas que ya hay se quedan sin batería.

    Se usa ``add_column`` directo y no ``batch_alter_table``: en SQLite, añadir una columna con nulos
    es instantáneo, mientras que el modo «batch» copiaría la tabla entera (``sensor_data`` es la que
    más filas tiene) para nada.
    """
    op.add_column('sensor_data', sa.Column('battery', sa.Float(), nullable=True))


def downgrade() -> None:
    # Aquí sí hace falta ``batch``: quitar una columna en SQLite reconstruye la tabla. Se conservan
    # los índices (el único de sensor y hora) porque el batch los vuelve a crear.
    with op.batch_alter_table('sensor_data', schema=None) as batch_op:
        batch_op.drop_column('battery')
