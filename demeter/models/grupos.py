"""Modelos de las tablas ``groups`` y ``group_members`` (docs/modelo-datos.md, sección 3.6).

Un grupo es un conjunto de personas que comparten fincas, cada una con su rol DENTRO del grupo
(``admin``, ``tecnico`` o ``lector``). Es independiente de ``users.role``, que es el rol en la
plataforma entera (decisión 40): ser lector de un grupo no quita poder en tu propio espacio.
"""

from datetime import datetime

import sqlalchemy as sa
from sqlmodel import Field, SQLModel

from .base import ahora_utc

# Los tres roles que puede tener una persona dentro de un grupo. Lo comprueba la base de datos
# (``ck_group_members_rol``) y se repite aquí para que el repositorio valide ANTES de escribir y
# dé un mensaje claro en vez de un error de SQLite.
ROLES_DE_GRUPO = ("admin", "tecnico", "lector")


class Group(SQLModel, table=True):
    """Grupo de personas que comparten fincas."""

    __tablename__ = "groups"

    id: int | None = Field(default=None, primary_key=True)

    # No es único a propósito: dos grupos distintos pueden llamarse igual («Cooperativa») porque
    # nadie los ve juntos. Quien necesita un grupo concreto lo busca por ``id`` (o, el seed, por
    # nombre Y creador).
    name: str

    # Quién lo creó. RESTRICT: no se puede borrar a una persona que ha creado un grupo, igual que
    # no se puede borrar a un propietario de fincas. Lo que corresponde es darla de baja.
    created_by: int = Field(foreign_key="users.id", ondelete="RESTRICT")

    created_at: datetime = Field(default_factory=ahora_utc)


class GroupMember(SQLModel, table=True):
    """Una persona dentro de un grupo, con su rol en él.

    La clave primaria es la pareja (grupo, usuario): una persona está una sola vez en cada grupo, y
    no hace falta un ``id`` propio ni una restricción UNIQUE aparte.
    """

    __tablename__ = "group_members"

    # La base de datos obliga a que el rol sea uno de los tres: una errata («admn») no puede quedarse
    # guardada, y con ella una persona sin permisos que nadie sabría explicar.
    __table_args__ = (
        sa.CheckConstraint(
            "role IN ('admin', 'tecnico', 'lector')",
            name="ck_group_members_rol",
        ),
    )

    group_id: int = Field(foreign_key="groups.id", primary_key=True, ondelete="RESTRICT")

    # Con índice propio: la consulta más frecuente es «¿en qué grupos está esta persona?», y la
    # clave primaria (grupo, usuario) solo ayuda a la pregunta contraria («¿quién está en este grupo?»).
    user_id: int = Field(foreign_key="users.id", primary_key=True, index=True, ondelete="RESTRICT")

    role: str
    created_at: datetime = Field(default_factory=ahora_utc)


class GroupInvitation(SQLModel, table=True):
    """Invitación a un grupo: un código de un solo uso que un admin del grupo reparte (enlace, mensaje o correo).

    Quien la acepta entra en el grupo con el ``role`` de la invitación. Si lleva ``email``, solo la puede aceptar
    la cuenta con ese correo (verificado). Caduca (``expires_at``), se acepta una sola vez (``accepted_by``) y un
    admin puede anularla (``revoked_at``).
    """

    __tablename__ = "group_invitations"

    __table_args__ = (
        sa.CheckConstraint("role IN ('admin', 'tecnico', 'lector')", name="ck_group_invitations_rol"),
    )

    id: int | None = Field(default=None, primary_key=True)
    group_id: int = Field(foreign_key="groups.id", index=True, ondelete="RESTRICT")
    code: str = Field(sa_column_kwargs={"unique": True}, index=True)
    role: str
    email: str | None = None  # en minúsculas; sin él vale para cualquier cuenta con el correo verificado
    created_by: int = Field(foreign_key="users.id", ondelete="CASCADE")
    created_at: datetime = Field(default_factory=ahora_utc)
    expires_at: datetime
    accepted_by: int | None = Field(default=None, foreign_key="users.id", ondelete="SET NULL")
    accepted_at: datetime | None = None
    revoked_at: datetime | None = None
