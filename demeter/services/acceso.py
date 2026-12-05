"""Qué puede hacer una persona sobre una finca: su rol en ella y si puede editarla.

Es el único sitio que decide el rol por finca (``mi_rol``). Sale del repositorio de grupos
(:func:`repositorio.parcel_role` y :func:`repositorio.visible_parcels`, ver docs/modelo-datos.md): el dueño de una
finca personal la controla entera, un miembro de grupo tiene el rol que le dieron en él y el admin de la
plataforma es admin de todas.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

from demeter.db import repositorio as repo

ROLES_QUE_EDITAN = ("admin", "tecnico")


class Acceso(NamedTuple):
    mi_rol: str  # admin | tecnico | lector
    puede_editar: bool  # admin y técnico editan; el lector solo ve
    grupo_id: Optional[int]  # None = finca personal
    grupo_nombre: Optional[str]
    es_propietario: bool = False  # la finca es suya (la creó), aunque sea de un grupo


def desde_acceso(a: repo.ParcelAccess) -> Acceso:
    """El :class:`Acceso` de una fila de ``visible_parcels``."""
    rol = a.role if a.role in ("admin", "tecnico", "lector") else "lector"  # lo desconocido, lo mínimo
    return Acceso(rol, rol in ROLES_QUE_EDITAN, a.group.id if a.group else None, a.group.name if a.group else None,
                  a.es_propietario)


def acceso_a_finca(user_id: int, parcel_id: int) -> Acceso:
    """El acceso de la cuenta ``user_id`` a la finca ``parcel_id``. Sin acceso, lo mínimo (lector, sin editar)."""
    rol = repo.parcel_role(user_id, parcel_id)
    grupo = repo.parcel_group(parcel_id)
    return desde_acceso(repo.ParcelAccess(parcel_id, rol or "lector", grupo, repo.parcel_owner(parcel_id) == user_id))
