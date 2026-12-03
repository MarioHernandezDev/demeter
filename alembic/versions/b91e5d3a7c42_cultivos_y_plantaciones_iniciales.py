"""cultivos iniciales del catálogo, sus rangos y las plantaciones de lo que ya hay

Revision ID: b91e5d3a7c42
Revises: f3b8c1d27a64
Create Date: 2026-12-04 09:00:00.000000

Issue #173, parte (b): la migración de DATOS. La anterior (f3b8c1d27a64) creó las tablas vacías.

1. Mete los cultivos de ``demeter.db.cultivos_datos.CULTIVOS`` con sus rangos. Son orientativos (ver ese
   módulo). Idempotente: un cultivo que ya exista (por su nombre normalizado) no se duplica, y a uno que
   exista solo se le añaden los rangos que falten, sin pisar los corregidos a mano.
2. Crea las plantaciones de lo que ya hay: una por finca (con el texto de ``parcels.crop``, en toda la
   finca) y otra por cada zona de cultivo (con ``zones.crop``). La fecha de plantación es la de alta de
   la finca, porque es lo único que se sabe. Un cultivo que no esté en la lista se da de alta en el
   catálogo SIN rangos, para no perderlo: su sensor seguirá con el umbral de siempre.

Una base de datos NUEVA (``reset_demo``) migra vacía, así que aquí solo entran los cultivos; sus
plantaciones las crea ``cultivos_datos.seed_cultivos`` justo después del seed.

Se escribe con SQLAlchemy «a pelo» (tablas mínimas definidas aquí) y no con los modelos: una migración
tiene que seguir funcionando aunque el modelo cambie dentro de seis meses.
"""
from datetime import date
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from demeter.db.cultivos_datos import CULTIVOS, crop_key

# revision identifiers, used by Alembic.
revision: str = 'b91e5d3a7c42'
down_revision: Union[str, Sequence[str], None] = 'f3b8c1d27a64'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Las tres tablas tal como las dejó la migración anterior, solo con las columnas que se usan.
_meta = sa.MetaData()
_crops = sa.Table(
    'crops', _meta,
    sa.Column('id', sa.Integer, primary_key=True),
    sa.Column('name', sa.String), sa.Column('key', sa.String),
    sa.Column('scientific_name', sa.String), sa.Column('kc', sa.Float), sa.Column('description', sa.String),
)
_ranges = sa.Table(
    'crop_ranges', _meta,
    sa.Column('id', sa.Integer, primary_key=True),
    sa.Column('crop_id', sa.Integer), sa.Column('sensor_type', sa.String),
    sa.Column('min_value', sa.Float), sa.Column('max_value', sa.Float),
)
_plantings = sa.Table(
    'plantings', _meta,
    sa.Column('id', sa.Integer, primary_key=True),
    sa.Column('crop_id', sa.Integer), sa.Column('parcel_id', sa.Integer), sa.Column('zone_id', sa.Integer),
    sa.Column('planted_at', sa.Date), sa.Column('ended_at', sa.Date),
)

# Si una finca no tiene fecha de alta legible (no debería pasar: la columna es obligatoria), esta.
_FECHA_POR_DEFECTO = date(2026, 1, 1)


def _fecha(valor) -> date:
    """El día de una fecha de alta, venga como texto (SQLite) o como fecha. Se lee tal cual con ``text()`` y se
    corta a los 10 primeros caracteres: así vale tanto «2026-03-05» como «2026-03-05 10:00:00.000000»."""
    try:
        return date.fromisoformat(str(valor)[:10])
    except ValueError:
        return _FECHA_POR_DEFECTO


def _nombre_de(texto: str) -> str:
    """Cómo se da de alta un cultivo desconocido: el texto limpio, con la primera en mayúscula, máx. 100."""
    limpio = " ".join(texto.split())
    return (limpio[:1].upper() + limpio[1:])[:100]


def upgrade() -> None:
    """Rellena el catálogo y crea las plantaciones de lo que ya existe."""
    con = op.get_bind()

    # --- 1. Cultivos y rangos
    id_por_clave = {k: i for i, k in con.execute(sa.select(_crops.c.id, _crops.c.key))}
    rango_hecho = {(c, t) for c, t in con.execute(sa.select(_ranges.c.crop_id, _ranges.c.sensor_type))}
    for dato in CULTIVOS:
        clave = crop_key(dato.nombre)
        if clave not in id_por_clave:
            res = con.execute(_crops.insert().values(
                name=dato.nombre, key=clave, scientific_name=dato.cientifico, kc=dato.kc, description=dato.grupo))
            id_por_clave[clave] = res.inserted_primary_key[0]
        for tipo, (minimo, maximo) in dato.rangos().items():
            if (id_por_clave[clave], tipo) not in rango_hecho:
                con.execute(_ranges.insert().values(
                    crop_id=id_por_clave[clave], sensor_type=tipo, min_value=minimo, max_value=maximo))

    # --- 2. Plantaciones de lo que ya hay: (finca, zona o None, texto del cultivo, fecha de alta de la finca)
    sitios = [(p, None, c, f) for p, c, f in con.execute(sa.text("SELECT id, crop, created_at FROM parcels"))]
    sitios += [(p, z, c, f) for p, z, c, f in con.execute(sa.text(
        "SELECT z.parcel_id, z.id, z.crop, p.created_at FROM zones z JOIN parcels p ON p.id = z.parcel_id "
        "WHERE z.type = 'crop' AND z.crop IS NOT NULL"))]
    plantado = {(c, p, z) for c, p, z in con.execute(
        sa.select(_plantings.c.crop_id, _plantings.c.parcel_id, _plantings.c.zone_id)
        .where(_plantings.c.ended_at.is_(None)))}

    for parcela, zona, texto, alta in sitios:
        nombre = _nombre_de(texto or "")
        clave = crop_key(nombre)
        if not clave:  # texto vacío: no hay cultivo que apuntar
            continue
        if clave not in id_por_clave:  # un cultivo que no está en la lista: se da de alta, sin rangos
            res = con.execute(_crops.insert().values(name=nombre, key=clave))
            id_por_clave[clave] = res.inserted_primary_key[0]
        if (id_por_clave[clave], parcela, zona) in plantado:
            continue
        con.execute(_plantings.insert().values(
            crop_id=id_por_clave[clave], parcel_id=parcela, zone_id=zona, planted_at=_fecha(alta)))
        plantado.add((id_por_clave[clave], parcela, zona))


def downgrade() -> None:
    """Vacía las tres tablas (las deja como las dejó la migración anterior).

    No distingue lo que puso esta migración de lo que se haya añadido después a mano: la bajada es para
    desarrollo, y la alternativa (adivinar qué filas son «de la migración») sería peor.
    """
    con = op.get_bind()
    con.execute(_plantings.delete())
    con.execute(_ranges.delete())
    con.execute(_crops.delete())
