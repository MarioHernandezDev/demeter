"""grupos de personas que comparten fincas

Revision ID: d6a2f8c4e175
Revises: a7c3e5f9b210
Create Date: 2026-12-05 10:00:00.000000

Crea ``groups`` y ``group_members``, añade ``parcels.group_id`` (vacío = finca personal) y, si la base de
datos ya tiene a los usuarios de la demo, crea el grupo «Demo» con ellos y le pasa sus fincas.

Esta migración NO importa nada de ``demeter``: los datos y las tablas que usa están copiados aquí, tal como
eran el día que se escribió. Una migración es una foto fija; si importara el modelo o el seed, cambiar estos
mañana cambiaría lo que hace una migración que ya corrió en otros servidores. Mismo criterio que
``b91e5d3a7c42`` (los datos del catálogo de cultivos).
"""
from datetime import datetime, timezone
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import sqlmodel

# revision identifiers, used by Alembic.
revision: str = 'd6a2f8c4e175'
down_revision: Union[str, Sequence[str], None] = 'a7c3e5f9b210'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# ---------------------------------------------------------------------------------------
# Datos congelados (no se importan de ningún sitio)
# ---------------------------------------------------------------------------------------

# Las tres cuentas de la demo. En un servidor ya en marcha solo ellas entran en el grupo «Demo»: el resto de
# personas registradas empiezan con su espacio personal vacío (acordado con Alex).
_USUARIOS_DEMO = ('admin', 'tecnico', 'lector')
_NOMBRE_GRUPO = 'Demo'
_ROLES = ('admin', 'tecnico', 'lector')

# Solo las columnas que esta migración toca, sin depender de los modelos.
_users = sa.table('users', sa.column('id', sa.Integer), sa.column('username', sa.String), sa.column('role', sa.String))
_parcels = sa.table('parcels', sa.column('owner_id', sa.Integer), sa.column('group_id', sa.Integer))
_groups = sa.table(
    'groups', sa.column('id', sa.Integer), sa.column('name', sa.String),
    sa.column('created_by', sa.Integer), sa.column('created_at', sa.DateTime))
_members = sa.table(
    'group_members', sa.column('group_id', sa.Integer), sa.column('user_id', sa.Integer),
    sa.column('role', sa.String), sa.column('created_at', sa.DateTime))


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('groups',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('created_by', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['created_by'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('group_members',
    sa.Column('group_id', sa.Integer(), nullable=False),
    sa.Column('user_id', sa.Integer(), nullable=False),
    sa.Column('role', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("role IN ('admin', 'tecnico', 'lector')", name='ck_group_members_rol'),
    sa.ForeignKeyConstraint(['group_id'], ['groups.id'], ondelete='RESTRICT'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='RESTRICT'),
    sa.PrimaryKeyConstraint('group_id', 'user_id')
    )
    with op.batch_alter_table('group_members', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_group_members_user_id'), ['user_id'], unique=False)

    # Las fincas que ya existen quedan SIN grupo (personales) hasta que el paso de datos de abajo diga otra cosa.
    with op.batch_alter_table('parcels', schema=None) as batch_op:
        batch_op.add_column(sa.Column('group_id', sa.Integer(), nullable=True))
        batch_op.create_index(batch_op.f('ix_parcels_group_id'), ['group_id'], unique=False)
        # SQLite no sabe añadir una clave foránea a una tabla existente: el modo batch la recrea entera.
        # Con nombre, para poder quitarla al bajar.
        batch_op.create_foreign_key('fk_parcels_group_id_groups', 'groups', ['group_id'], ['id'], ondelete='RESTRICT')

    _crear_grupo_demo()


def _crear_grupo_demo() -> None:
    """Si la base de datos ya tiene a los usuarios de la demo, crea el grupo «Demo» con ellos y le pasa sus fincas.

    - Cada uno entra con el rol que ya tenía en la plataforma (``users.role``): el administrador, administrador
      del grupo; el técnico, técnico; el lector, lector.
    - Solo se pasan al grupo las fincas de ESAS tres cuentas. Las de cualquier otra persona se quedan personales:
      siguen siendo suyas y solo las ve ella (y un administrador de la plataforma).
    - Un grupo sin administrador no tiene sentido (nadie podría gestionarlo): si ninguna de las tres cuentas es
      administrador, no se crea nada y todo queda personal. Es el caso de una base de datos vacía (la crea el seed)
      y de una instalación con otros nombres de usuario.
    """
    con = op.get_bind()
    filas = con.execute(
        sa.select(_users.c.id, _users.c.username, _users.c.role)
        .where(_users.c.username.in_(_USUARIOS_DEMO), _users.c.role.in_(_ROLES))
        .order_by(_users.c.id)
    ).all()
    # El creador es el administrador de la demo; si hubiera varias cuentas admin, la llamada «admin» manda.
    admins = [f for f in filas if f.role == 'admin']
    if not admins:
        return
    creador = next((f for f in admins if f.username == 'admin'), admins[0])

    ahora = datetime.now(timezone.utc).replace(tzinfo=None)  # UTC; SQLite guarda las fechas sin zona
    con.execute(sa.insert(_groups).values(name=_NOMBRE_GRUPO, created_by=creador.id, created_at=ahora))
    # La tabla de arriba es ligera y no sabe cuál es su clave primaria, así que el ``id`` recién asignado se lee.
    grupo_id = con.execute(sa.select(sa.func.max(_groups.c.id))).scalar_one()
    con.execute(sa.insert(_members), [
        {'group_id': grupo_id, 'user_id': f.id, 'role': f.role, 'created_at': ahora} for f in filas
    ])
    con.execute(
        sa.update(_parcels)
        .where(_parcels.c.owner_id.in_([f.id for f in filas]), _parcels.c.group_id.is_(None))
        .values(group_id=grupo_id)
    )


def downgrade() -> None:
    """Downgrade schema.

    Las fincas vuelven a ser personales de su propietario (no se pierde ninguna). Los grupos y quién estaba en
    cada uno sí se pierden: es lo que hay que deshacer.
    """
    with op.batch_alter_table('parcels', schema=None) as batch_op:
        batch_op.drop_constraint('fk_parcels_group_id_groups', type_='foreignkey')
        batch_op.drop_index(batch_op.f('ix_parcels_group_id'))
        batch_op.drop_column('group_id')

    with op.batch_alter_table('group_members', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_group_members_user_id'))

    op.drop_table('group_members')
    op.drop_table('groups')
