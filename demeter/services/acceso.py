"""Qué puede hacer una persona sobre una finca: su rol en ella y si puede editarla.

Es el único sitio que decide el rol por finca (``mi_rol``), para que el resto de la API y el front lo lean de
aquí. **De momento sale del rol global** de la cuenta (admin, técnico o lector): es lo que valía hasta ahora, así
que nada cambia. Cuando existan los grupos (rol de cada persona en cada grupo, ver docs/modelo-datos.md), solo hay
que cambiar :func:`acceso_a_finca` para que mire la pertenencia a la finca; sus llamadas no se tocan.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

ROLES_QUE_EDITAN = ("admin", "tecnico")


class Acceso(NamedTuple):
    mi_rol: str  # admin | tecnico | lector
    puede_editar: bool  # admin y técnico editan; el lector solo ve
    grupo_id: Optional[int]  # None = finca personal
    grupo_nombre: Optional[str]


def acceso_a_finca(rol_global: str, parcel_id: Optional[int] = None) -> Acceso:
    """El acceso de alguien con ``rol_global`` a la finca ``parcel_id`` (sin grupos todavía: no depende de ella)."""
    rol = rol_global if rol_global in ("admin", "tecnico", "lector") else "lector"  # lo desconocido, lo mínimo
    return Acceso(mi_rol=rol, puede_editar=rol in ROLES_QUE_EDITAN, grupo_id=None, grupo_nombre=None)
