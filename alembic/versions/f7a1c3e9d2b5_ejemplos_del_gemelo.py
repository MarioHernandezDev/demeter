"""ejemplos del gemelo para entrenar el detector (fase 5 del plan del gemelo)

Revision ID: f7a1c3e9d2b5
Revises: c5a9e2d7b814
Create Date: 2026-12-07 12:00:00

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

revision: str = 'f7a1c3e9d2b5'
down_revision: Union[str, Sequence[str], None] = 'c5a9e2d7b814'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table('gemelo_examples',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('parcel_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('folder', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('model_version', sqlmodel.sql.sqltypes.AutoString(), nullable=True),
    sa.Column('walls_auto', sa.Integer(), nullable=False),
    sa.Column('walls_final', sa.Integer(), nullable=False),
    sa.Column('walls_added', sa.Integer(), nullable=False),
    sa.Column('walls_removed', sa.Integer(), nullable=False),
    sa.Column('area_ha', sa.Float(), nullable=False),
    sa.ForeignKeyConstraint(['parcel_id'], ['parcels.id'], ),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ),
    sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('gemelo_examples', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_gemelo_examples_parcel_id'), ['parcel_id'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('gemelo_examples', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_gemelo_examples_parcel_id'))
    op.drop_table('gemelo_examples')
