"""solicitud de rol en users

Añade ``users.requested_role``: la solicitud «quiero ser técnico» que se marca al
registrarse (docs/modelo-datos.md v1.3, decisión 32).

Revision ID: e80324461796
Revises: b24fb090029b
Create Date: 2026-12-01 12:49:42.557152

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

# revision identifiers, used by Alembic.
revision: str = 'e80324461796'
down_revision: Union[str, Sequence[str], None] = 'b24fb090029b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    # Los usuarios que ya existen quedan con la columna vacía (sin solicitud): ninguno
    # incumple la restricción, así que no hay que tocar sus datos.
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('requested_role', sqlmodel.sql.sqltypes.AutoString(), nullable=True))
        # Alembic NO detecta las restricciones CHECK de una tabla que ya existe: se añade a mano
        # (como en ``ck_users_tiene_credencial``). Solo un lector puede pedir ser técnico.
        batch_op.create_check_constraint(
            'ck_users_solicitud_rol',
            "requested_role IS NULL OR (requested_role = 'tecnico' AND role = 'lector')",
        )


def downgrade() -> None:
    """Downgrade schema."""
    # Primero la restricción (que menciona la columna) y después la columna.
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_constraint('ck_users_solicitud_rol', type_='check')
        batch_op.drop_column('requested_role')
