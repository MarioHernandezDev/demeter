"""tipo de suelo de la parcela (arenoso, franco o arcilloso), issue #128

Revision ID: b4d1e8a63c07
Revises: e3b7d9a15c28
Create Date: 2026-12-06 14:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

# revision identifiers, used by Alembic.
revision: str = 'b4d1e8a63c07'
down_revision: Union[str, Sequence[str], None] = 'e3b7d9a15c28'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Las parcelas que ya existen se quedan con suelo franco: el riego les sale igual que hasta ahora."""
    with op.batch_alter_table('parcels', schema=None) as batch_op:
        batch_op.add_column(sa.Column('soil_type', sqlmodel.sql.sqltypes.AutoString(),
                                      nullable=False, server_default='franco'))


def downgrade() -> None:
    with op.batch_alter_table('parcels', schema=None) as batch_op:
        batch_op.drop_column('soil_type')
