"""origen del agua de la parcela (depósito o red)

Revision ID: 5c1e9b7a2f40
Revises: e80324461796
Create Date: 2026-12-02 10:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

# revision identifiers, used by Alembic.
revision: str = '5c1e9b7a2f40'
down_revision: Union[str, Sequence[str], None] = 'e80324461796'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Las parcelas que ya existen se quedan con depósito, como hasta ahora."""
    with op.batch_alter_table('parcels', schema=None) as batch_op:
        batch_op.add_column(sa.Column('water_source', sqlmodel.sql.sqltypes.AutoString(),
                                      nullable=False, server_default='deposito'))


def downgrade() -> None:
    with op.batch_alter_table('parcels', schema=None) as batch_op:
        batch_op.drop_column('water_source')
