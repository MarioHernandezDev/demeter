"""cultivos iniciales del catálogo, sus rangos y las plantaciones de lo que ya hay

Revision ID: b91e5d3a7c42
Revises: f3b8c1d27a64
Create Date: 2026-12-04 09:00:00.000000

Issue #173, parte (b): la migración de DATOS. La anterior (f3b8c1d27a64) creó las tablas vacías.

1. Mete los 34 cultivos de ``_CULTIVOS`` (abajo) con sus rangos. Son orientativos (ver
   ``docs/catalogo-cultivos.md``). Idempotente: un cultivo que ya exista (por su nombre normalizado) no se duplica, y a uno que
   exista solo se le añaden los rangos que falten, sin pisar los corregidos a mano.
2. Crea las plantaciones de lo que ya hay: una por finca (con el texto de ``parcels.crop``, en toda la
   finca) y otra por cada zona de cultivo (con ``zones.crop``). La fecha de plantación es la de alta de
   la finca, porque es lo único que se sabe. Si el texto no casa con ningún cultivo del catálogo (ni por
   mayúsculas, tildes o espacios), se deja como estaba: no se crea ningún cultivo ni plantación y el
   texto sigue en ``parcels.crop`` / ``zones.crop`` (así lo pide la issue #173).
3. Marca ``sensors.custom_thresholds = True`` en los sensores cuyo umbral se aparta del de partida de su
   tipo (temperatura 8/35, humedad del suelo 25/60, humedad ambiente 30/85, luminosidad —/100, depósito
   20/—): alguien lo cambió a mano antes de que existiera la marca. El resto queda como estaba.

Una base de datos NUEVA (``reset_demo``) migra vacía, así que aquí solo entran los cultivos; sus
plantaciones las crea ``cultivos_datos.seed_cultivos`` justo después del seed.

Se escribe con SQLAlchemy «a pelo» (tablas mínimas definidas aquí) y con los datos COPIADOS aquí, sin
importar nada de ``demeter``: una migración tiene que hacer siempre lo mismo, aunque el modelo o la lista de
cultivos cambien dentro de seis meses.
"""
import unicodedata
from datetime import date
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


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

# ---------------------------------------------------------------------------------------------------------
# DATOS CONGELADOS. Una migración tiene que hacer siempre lo mismo, aunque dentro de seis meses cambie la
# lista de ``demeter/db/cultivos_datos.py``: por eso la lista, la normalización de nombres y los umbrales de
# partida están COPIADOS aquí y esta migración no importa nada de ``demeter``. Para añadir o corregir
# cultivos en bases ya migradas no se edita esto: se escribe una migración nueva.
# ---------------------------------------------------------------------------------------------------------

# (nombre, nombre científico, Kc, grupo, temperatura, humedad del suelo, humedad ambiente). Cada rango es
# (mínimo, máximo) y es un margen de aviso orientativo, no el óptimo agronómico.
_CULTIVOS = (
    ('Aguacate', 'Persea americana', 0.75, 'Frutal subtropical',
     (5, 35), (28, 60), (35, 90)),
    ('Mango', 'Mangifera indica', 0.7, 'Frutal subtropical',
     (6, 36), (25, 60), (30, 85)),
    ('Chirimoya', 'Annona cherimola', 0.8, 'Frutal subtropical',
     (5, 36), (28, 60), (40, 85)),
    ('Papaya', 'Carica papaya', 1.0, 'Frutal subtropical',
     (10, 38), (30, 65), (40, 90)),
    ('Guayaba', 'Psidium guajava', 0.85, 'Frutal subtropical',
     (8, 38), (25, 60), (30, 85)),
    ('Lichi', 'Litchi chinensis', 0.85, 'Frutal subtropical',
     (5, 35), (28, 60), (40, 90)),
    ('Níspero', 'Eriobotrya japonica', 0.85, 'Frutal subtropical',
     (-2, 36), (25, 60), (30, 85)),
    ('Caqui', 'Diospyros kaki', 0.85, 'Frutal subtropical',
     (-5, 38), (25, 60), (30, 85)),
    ('Platanera', 'Musa acuminata', 1.1, 'Frutal subtropical',
     (12, 38), (35, 70), (50, 90)),
    ('Caña de azúcar', 'Saccharum officinarum', 1.25, 'Cultivo industrial',
     (10, 40), (30, 70), (40, 90)),
    ('Limonero', 'Citrus limon', 0.7, 'Cítrico',
     (0, 38), (25, 60), (30, 85)),
    ('Naranjo', 'Citrus sinensis', 0.7, 'Cítrico',
     (0, 38), (25, 60), (30, 85)),
    ('Mandarino', 'Citrus reticulata', 0.65, 'Cítrico',
     (0, 38), (25, 60), (30, 85)),
    ('Olivo', 'Olea europaea', 0.7, 'Frutal y cultivo leñoso',
     (-3, 38), (20, 55), (25, 85)),
    ('Almendro', 'Prunus dulcis', 0.9, 'Frutal y cultivo leñoso',
     (-2, 38), (20, 55), (25, 80)),
    ('Vid', 'Vitis vinifera', 0.7, 'Frutal y cultivo leñoso',
     (0, 38), (20, 55), (30, 80)),
    ('Tomate', 'Solanum lycopersicum', 1.05, 'Hortícola',
     (5, 35), (30, 65), (35, 85)),
    ('Pimiento', 'Capsicum annuum', 1.05, 'Hortícola',
     (8, 35), (30, 65), (40, 85)),
    ('Pepino', 'Cucumis sativus', 1.0, 'Hortícola',
     (10, 35), (35, 70), (45, 90)),
    ('Calabacín', 'Cucurbita pepo', 0.95, 'Hortícola',
     (8, 35), (30, 65), (40, 85)),
    ('Berenjena', 'Solanum melongena', 1.05, 'Hortícola',
     (10, 35), (30, 65), (40, 85)),
    ('Judía verde', 'Phaseolus vulgaris', 1.05, 'Hortícola',
     (8, 32), (30, 65), (40, 85)),
    ('Lechuga', 'Lactuca sativa', 1.0, 'Hortícola',
     (2, 28), (35, 70), (40, 85)),
    ('Fresa', 'Fragaria x ananassa', 0.85, 'Hortícola',
     (2, 30), (35, 70), (40, 85)),
    ('Melón', 'Cucumis melo', 1.05, 'Hortícola',
     (10, 36), (28, 60), (35, 80)),
    ('Sandía', 'Citrullus lanatus', 1.0, 'Hortícola',
     (10, 36), (28, 60), (35, 80)),
    ('Patata', 'Solanum tuberosum', 1.15, 'Hortícola',
     (4, 30), (35, 70), (40, 85)),
    ('Cebolla', 'Allium cepa', 1.05, 'Hortícola',
     (0, 30), (30, 60), (35, 80)),
    ('Ajo', 'Allium sativum', 1.0, 'Hortícola',
     (0, 30), (25, 55), (30, 80)),
    ('Zanahoria', 'Daucus carota', 1.05, 'Hortícola',
     (2, 30), (30, 65), (35, 85)),
    ('Maíz', 'Zea mays', 1.2, 'Hortícola',
     (8, 38), (30, 65), (35, 85)),
    ('Espinaca', 'Spinacia oleracea', 1.0, 'Hortícola',
     (0, 26), (35, 70), (40, 85)),
    ('Brócoli', 'Brassica oleracea var. italica', 1.05, 'Hortícola',
     (2, 28), (35, 70), (40, 85)),
    ('Coliflor', 'Brassica oleracea var. botrytis', 1.05, 'Hortícola',
     (2, 28), (35, 70), (40, 85)),
)
_TIPOS = ('temperatura', 'humedad_suelo', 'humedad_ambiente')

# Umbrales de partida de cada tipo de sensor al migrar (los del seed y los de «Usar recomendado» de Ajustes):
# (mínimo, máximo), ``None`` = sin límite por ese lado. Un sensor con otros valores los puso alguien a mano.
_PARTIDA = {
    'temperatura': (8.0, 35.0),
    'humedad_suelo': (25.0, 60.0),
    'humedad_ambiente': (30.0, 85.0),
    'luminosidad': (None, 100.0),
    'nivel_deposito': (20.0, None),
}

_TILDE_DE_LA_ENYE = "\u0303"  # tilde combinante: detrás de una «n» forma la «ñ», y esa se conserva


def _clave(nombre: str) -> str:
    """Nombre de cultivo normalizado para compararlo: sin espacios de más, sin mayúsculas ni tildes
    («Maíz» = «maiz»), pero «piña» y «pina» siguen siendo distintos. Copia de ``cultivos.crop_key``."""
    texto = unicodedata.normalize("NFD", " ".join(nombre.split()).casefold())
    letras: list[str] = []
    for c in texto:
        if unicodedata.combining(c) and not (c == _TILDE_DE_LA_ENYE and letras and letras[-1] == "n"):
            continue
        letras.append(c)
    return unicodedata.normalize("NFC", "".join(letras))


_sensors = sa.Table(
    'sensors', _meta,
    sa.Column('id', sa.String, primary_key=True), sa.Column('type', sa.String),
    sa.Column('threshold_low', sa.Float), sa.Column('threshold_high', sa.Float),
    sa.Column('custom_thresholds', sa.Boolean),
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


def _igual(dos: tuple, partida: tuple) -> bool:
    """¿Son iguales los dos umbrales (mínimo, máximo)? ``None`` solo es igual a ``None``; los números, con una
    tolerancia mínima por si se guardaron como 35.0000001."""
    for a, b in zip(dos, partida):
        if (a is None) != (b is None) or (a is not None and abs(a - b) > 1e-9):
            return False
    return True


def upgrade() -> None:
    """Rellena el catálogo y crea las plantaciones de lo que ya existe."""
    con = op.get_bind()

    # --- 1. Cultivos y rangos
    id_por_clave = {k: i for i, k in con.execute(sa.select(_crops.c.id, _crops.c.key))}
    rango_hecho = {(c, t) for c, t in con.execute(sa.select(_ranges.c.crop_id, _ranges.c.sensor_type))}
    for nombre, cientifico, kc, grupo, *rangos in _CULTIVOS:
        clave = _clave(nombre)
        if clave not in id_por_clave:
            res = con.execute(_crops.insert().values(
                name=nombre, key=clave, scientific_name=cientifico, kc=kc, description=grupo))
            id_por_clave[clave] = res.inserted_primary_key[0]
        for tipo, (minimo, maximo) in zip(_TIPOS, rangos):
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
        clave = _clave(texto or "")
        # Texto vacío o que no casa con ningún cultivo del catálogo: se deja como estaba. No se inventa un
        # cultivo sin rangos, porque el catálogo es curado y una plantación sin cultivo conocido no sirve.
        if clave not in id_por_clave:
            continue
        if (id_por_clave[clave], parcela, zona) in plantado:
            continue
        con.execute(_plantings.insert().values(
            crop_id=id_por_clave[clave], parcel_id=parcela, zone_id=zona, planted_at=_fecha(alta)))
        plantado.add((id_por_clave[clave], parcela, zona))

    # --- 3. Sensores cuyo umbral alguien cambió antes de esta migración. La estructura (f3b8c1d27a64) dejó
    # ``custom_thresholds`` en falso en todos; sin esto, uno editado a mano pasaría a seguir el rango del
    # cultivo sin que nadie lo decida. Se marca como propio el que se aparta de la partida de su tipo.
    # Un tipo que no está en ``_PARTIDA`` no se toca: no se sabe cuál sería su umbral de partida.
    propios = [
        id_sensor for id_sensor, tipo, bajo, alto in con.execute(
            sa.select(_sensors.c.id, _sensors.c.type, _sensors.c.threshold_low, _sensors.c.threshold_high)
            .where(_sensors.c.custom_thresholds.is_(False)))
        if tipo in _PARTIDA and not _igual((bajo, alto), _PARTIDA[tipo])
    ]
    for id_sensor in propios:
        con.execute(_sensors.update().where(_sensors.c.id == id_sensor).values(custom_thresholds=True))


def downgrade() -> None:
    """Vacía las tres tablas (las deja como las dejó la migración anterior).

    No distingue lo que puso esta migración de lo que se haya añadido después a mano: la bajada es para
    desarrollo, y la alternativa (adivinar qué filas son «de la migración») sería peor. Tampoco devuelve a
    falso los ``custom_thresholds`` que marcó la subida: un sensor con un umbral distinto del de partida
    sigue siendo un sensor con umbral propio, y volver a subir daría el mismo resultado.
    """
    con = op.get_bind()
    con.execute(_plantings.delete())
    con.execute(_ranges.delete())
    con.execute(_crops.delete())
