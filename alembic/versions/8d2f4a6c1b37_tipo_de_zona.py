"""tipo de zona de cultivo (cultivo, árboles o invernadero)

Revision ID: 8d2f4a6c1b37
Revises: 5c1e9b7a2f40
Create Date: 2026-12-02 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

# revision identifiers, used by Alembic.
revision: str = '8d2f4a6c1b37'
down_revision: Union[str, Sequence[str], None] = '5c1e9b7a2f40'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Las zonas de antes se quedan sin tipo: se deduce de su cultivo."""
    with op.batch_alter_table('zones', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('zones', schema=None) as batch_op:
        batch_op.drop_column('kind')
