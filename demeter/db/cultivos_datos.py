"""Datos iniciales del catálogo de cultivos (issue #173, parte b).

Un solo sitio con los cultivos, sus rangos y su Kc, para que los usen la migración que rellena el catálogo
(``alembic/versions/b91e5d3a7c42_...``), el ``reset_demo`` y las pruebas, sin copiar el catálogo en tres
sitios que acabarían diciendo cosas distintas.

**AVISO: son valores ORIENTATIVOS.** Los he puesto de conocimiento general (el Kc, a partir de las tablas
de la FAO-56 y del ``CROP_KC`` que ya usa el riego) y NINGÚN agrónomo los ha validado. Sirven para la demo
y para probar el mecanismo; para decisiones reales de cultivo hay que revisarlos con quien sepa.

**Qué significa un rango aquí.** Es el margen DE AVISO: fuera de él, la alerta salta. No es el óptimo
agronómico. Si fuera el óptimo (un aguacate rinde mejor entre 20 y 28 ºC), la demo estaría todo el día
dando alertas, porque el simulador oscila entre 9 y 29 ºC. Por eso la temperatura mínima es la de «aquí ya
hay riesgo de daño por frío» (5 ºC para el aguacate) y no la de «aquí crece cómodo».

Solo hay rangos de ``temperatura``, ``humedad_suelo`` y ``humedad_ambiente``. La luminosidad y el nivel
del depósito no dependen del cultivo: esos sensores siguen con su propio umbral.

Los rangos de los tres cultivos del seed (aguacate, mango y tomate) están comprobados contra el simulador
en ``tests/test_cultivos_datos.py``: el histórico de 30 días queda dentro y cada escenario los cruza.
Si se tocan, hay que volver a pasar esas pruebas.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from sqlmodel import Session, select

from demeter.db.cultivos import KC_MAXIMO, crop_key  # noqa: F401  (se reexportan: los usa la migración)
from demeter.models import Crop, CropRange, Parcel, Planting

# Los tipos de sensor que dependen del cultivo, y por tanto los únicos con rango en el catálogo.
TIPOS_CON_RANGO = ("temperatura", "humedad_suelo", "humedad_ambiente")

Rango = tuple[float, float]

# Fecha de plantación de las fincas del seed. Es inventada (nadie sabe cuándo se plantó una finca de
# demostración) y fija, para que dos ``reset_demo`` den exactamente lo mismo.
PLANTADO_EN_DEMO = date(2026, 1, 1)


@dataclass(frozen=True)
class CultivoDato:
    """Un cultivo del catálogo inicial: su ficha y sus tres rangos de aviso."""

    nombre: str
    cientifico: str
    kc: float
    temperatura: Rango  # ºC
    humedad_suelo: Rango  # %
    humedad_ambiente: Rango  # %
    grupo: str  # va a ``crops.description``: una etiqueta corta para la ficha

    def rangos(self) -> dict[str, Rango]:
        """Los rangos por tipo de sensor, tal como los guarda ``crop_ranges``."""
        return {tipo: getattr(self, tipo) for tipo in TIPOS_CON_RANGO}


_SUBTROPICAL = "Frutal subtropical"
_CITRICO = "Cítrico"
_FRUTAL = "Frutal y cultivo leñoso"
_HORTALIZA = "Hortícola"
_INDUSTRIAL = "Cultivo industrial"
_HUESO = "Frutal de hueso"
_PEPITA = "Frutal de pepita"
_SECO = "Fruto seco"
_ROJOS = "Frutos rojos"
_HOJA = "Hortaliza de hoja"
_COL = "Col y crucífera"
_RAIZ = "Hortaliza de raíz, bulbo o tallo"
_LEGUMINOSA = "Leguminosa"
_CEREAL = "Cereal y forraje"
_AROMATICA = "Aromática y medicinal"

# Orden: los de la Costa Tropical primero. Columnas: nombre, científico, Kc, temperatura, humedad del suelo,
# humedad ambiente, grupo. El Kc de aguacate, mango, chirimoya y tomate es el de ``CROP_KC``
# (``demeter/services/irrigation.py``); una prueba obliga a que coincidan mientras existan las dos tablas.
CULTIVOS: tuple[CultivoDato, ...] = (
    # --- Frutales subtropicales
    CultivoDato("Aguacate", "Persea americana", 0.75, (5, 35), (28, 60), (35, 90), _SUBTROPICAL),
    CultivoDato("Mango", "Mangifera indica", 0.70, (6, 36), (25, 60), (30, 85), _SUBTROPICAL),
    CultivoDato("Chirimoya", "Annona cherimola", 0.80, (5, 36), (28, 60), (40, 85), _SUBTROPICAL),
    CultivoDato("Papaya", "Carica papaya", 1.00, (10, 38), (30, 65), (40, 90), _SUBTROPICAL),
    CultivoDato("Guayaba", "Psidium guajava", 0.85, (8, 38), (25, 60), (30, 85), _SUBTROPICAL),
    CultivoDato("Lichi", "Litchi chinensis", 0.85, (5, 35), (28, 60), (40, 90), _SUBTROPICAL),
    CultivoDato("Níspero", "Eriobotrya japonica", 0.85, (-2, 36), (25, 60), (30, 85), _SUBTROPICAL),
    CultivoDato("Caqui", "Diospyros kaki", 0.85, (-5, 38), (25, 60), (30, 85), _SUBTROPICAL),
    CultivoDato("Platanera", "Musa acuminata", 1.10, (12, 38), (35, 70), (50, 90), _SUBTROPICAL),
    CultivoDato("Caña de azúcar", "Saccharum officinarum", 1.25, (10, 40), (30, 70), (40, 90), _INDUSTRIAL),
    # --- Cítricos y leñosos clásicos
    CultivoDato("Limonero", "Citrus limon", 0.70, (0, 38), (25, 60), (30, 85), _CITRICO),
    CultivoDato("Naranjo", "Citrus sinensis", 0.70, (0, 38), (25, 60), (30, 85), _CITRICO),
    CultivoDato("Mandarino", "Citrus reticulata", 0.65, (0, 38), (25, 60), (30, 85), _CITRICO),
    CultivoDato("Olivo", "Olea europaea", 0.70, (-3, 38), (20, 55), (25, 85), _FRUTAL),
    CultivoDato("Almendro", "Prunus dulcis", 0.90, (-2, 38), (20, 55), (25, 80), _FRUTAL),
    CultivoDato("Vid", "Vitis vinifera", 0.70, (0, 38), (20, 55), (30, 80), _FRUTAL),
    # --- Hortícolas (aire libre e invernadero) y otros cultivos anuales
    CultivoDato("Tomate", "Solanum lycopersicum", 1.05, (5, 35), (30, 65), (35, 85), _HORTALIZA),
    CultivoDato("Pimiento", "Capsicum annuum", 1.05, (8, 35), (30, 65), (40, 85), _HORTALIZA),
    CultivoDato("Pepino", "Cucumis sativus", 1.00, (10, 35), (35, 70), (45, 90), _HORTALIZA),
    CultivoDato("Calabacín", "Cucurbita pepo", 0.95, (8, 35), (30, 65), (40, 85), _HORTALIZA),
    CultivoDato("Berenjena", "Solanum melongena", 1.05, (10, 35), (30, 65), (40, 85), _HORTALIZA),
    CultivoDato("Judía verde", "Phaseolus vulgaris", 1.05, (8, 32), (30, 65), (40, 85), _HORTALIZA),
    CultivoDato("Lechuga", "Lactuca sativa", 1.00, (2, 28), (35, 70), (40, 85), _HORTALIZA),
    CultivoDato("Fresa", "Fragaria x ananassa", 0.85, (2, 30), (35, 70), (40, 85), _HORTALIZA),
    CultivoDato("Melón", "Cucumis melo", 1.05, (10, 36), (28, 60), (35, 80), _HORTALIZA),
    CultivoDato("Sandía", "Citrullus lanatus", 1.00, (10, 36), (28, 60), (35, 80), _HORTALIZA),
    CultivoDato("Patata", "Solanum tuberosum", 1.15, (4, 30), (35, 70), (40, 85), _HORTALIZA),
    CultivoDato("Cebolla", "Allium cepa", 1.05, (0, 30), (30, 60), (35, 80), _HORTALIZA),
    CultivoDato("Ajo", "Allium sativum", 1.00, (0, 30), (25, 55), (30, 80), _HORTALIZA),
    CultivoDato("Zanahoria", "Daucus carota", 1.05, (2, 30), (30, 65), (35, 85), _HORTALIZA),
    CultivoDato("Maíz", "Zea mays", 1.20, (8, 38), (30, 65), (35, 85), _HORTALIZA),
    CultivoDato("Espinaca", "Spinacia oleracea", 1.00, (0, 26), (35, 70), (40, 85), _HORTALIZA),
    CultivoDato("Brócoli", "Brassica oleracea var. italica", 1.05, (2, 28), (35, 70), (40, 85), _HORTALIZA),
    CultivoDato("Coliflor", "Brassica oleracea var. botrytis", 1.05, (2, 28), (35, 70), (40, 85), _HORTALIZA),
    # --- Ampliación del catálogo (orientativos, como los demás). Los frutales subtropicales y otros leñosos
    CultivoDato("Chumbera", "Opuntia ficus-indica", 0.50, (-2, 42), (10, 45), (20, 80), _SUBTROPICAL),
    CultivoDato("Higuera", "Ficus carica", 0.70, (-8, 40), (20, 55), (25, 80), _FRUTAL),
    CultivoDato("Granado", "Punica granatum", 0.75, (-8, 42), (20, 55), (25, 80), _FRUTAL),
    CultivoDato("Palmera datilera", "Phoenix dactylifera", 0.90, (-3, 45), (20, 55), (15, 75), _SUBTROPICAL),
    CultivoDato("Maracuyá", "Passiflora edulis", 0.90, (8, 36), (30, 65), (45, 90), _SUBTROPICAL),
    CultivoDato("Pitaya", "Hylocereus undatus", 0.60, (8, 38), (15, 50), (40, 85), _SUBTROPICAL),
    CultivoDato("Feijoa", "Acca sellowiana", 0.80, (-8, 36), (25, 60), (35, 85), _SUBTROPICAL),
    CultivoDato("Kiwi", "Actinidia deliciosa", 1.05, (-10, 36), (35, 70), (45, 90), _FRUTAL),
    CultivoDato("Macadamia", "Macadamia integrifolia", 0.80, (0, 36), (28, 60), (40, 90), _SUBTROPICAL),
    CultivoDato("Pomelo", "Citrus x paradisi", 0.70, (0, 38), (25, 60), (30, 85), _CITRICO),
    CultivoDato("Lima", "Citrus aurantiifolia", 0.70, (3, 38), (25, 60), (35, 85), _CITRICO),
    # --- Frutales de hueso y de pepita
    CultivoDato("Melocotonero", "Prunus persica", 0.90, (-15, 38), (25, 60), (30, 80), _HUESO),
    CultivoDato("Albaricoquero", "Prunus armeniaca", 0.85, (-15, 38), (22, 58), (30, 80), _HUESO),
    CultivoDato("Ciruelo", "Prunus domestica", 0.90, (-15, 36), (25, 60), (30, 80), _HUESO),
    CultivoDato("Cerezo", "Prunus avium", 0.90, (-15, 34), (28, 62), (35, 85), _HUESO),
    CultivoDato("Manzano", "Malus domestica", 0.95, (-15, 34), (28, 62), (35, 85), _PEPITA),
    CultivoDato("Peral", "Pyrus communis", 0.95, (-15, 34), (28, 62), (35, 85), _PEPITA),
    CultivoDato("Membrillo", "Cydonia oblonga", 0.90, (-15, 36), (25, 60), (30, 85), _PEPITA),
    # --- Frutos secos
    CultivoDato("Nogal", "Juglans regia", 1.05, (-15, 36), (28, 62), (35, 85), _SECO),
    CultivoDato("Avellano", "Corylus avellana", 0.90, (-15, 34), (28, 62), (40, 90), _SECO),
    CultivoDato("Pistachero", "Pistacia vera", 0.80, (-10, 42), (15, 50), (20, 75), _SECO),
    CultivoDato("Castaño", "Castanea sativa", 0.90, (-15, 34), (30, 65), (40, 90), _SECO),
    CultivoDato("Algarrobo", "Ceratonia siliqua", 0.65, (-4, 42), (15, 50), (20, 80), _SECO),
    # --- Frutos rojos
    CultivoDato("Arándano", "Vaccinium corymbosum", 0.85, (-15, 32), (35, 70), (45, 90), _ROJOS),
    CultivoDato("Frambuesa", "Rubus idaeus", 0.85, (-15, 32), (35, 70), (45, 90), _ROJOS),
    # --- Hortalizas de fruto
    CultivoDato("Calabaza", "Cucurbita maxima", 0.95, (8, 36), (30, 65), (40, 85), _HORTALIZA),
    CultivoDato("Guindilla", "Capsicum frutescens", 1.00, (10, 38), (25, 60), (35, 80), _HORTALIZA),
    # --- Hortalizas de hoja
    CultivoDato("Acelga", "Beta vulgaris var. cicla", 1.00, (0, 30), (35, 70), (40, 85), _HOJA),
    CultivoDato("Rúcula", "Eruca vesicaria", 0.95, (0, 28), (35, 70), (40, 85), _HOJA),
    CultivoDato("Escarola", "Cichorium endivia", 1.00, (-2, 28), (35, 70), (40, 85), _HOJA),
    CultivoDato("Apio", "Apium graveolens", 1.05, (2, 28), (40, 75), (45, 90), _HOJA),
    CultivoDato("Canónigo", "Valerianella locusta", 0.90, (-8, 25), (35, 70), (45, 90), _HOJA),
    # --- Coles y crucíferas
    CultivoDato("Col", "Brassica oleracea var. capitata", 1.05, (-2, 28), (35, 70), (40, 85), _COL),
    CultivoDato("Col rizada", "Brassica oleracea var. sabellica", 1.00, (-8, 28), (35, 70), (40, 85), _COL),
    CultivoDato("Coles de Bruselas", "Brassica oleracea var. gemmifera", 1.05, (-5, 26), (35, 70), (40, 85), _COL),
    CultivoDato("Lombarda", "Brassica oleracea var. capitata f. rubra", 1.05, (-2, 28), (35, 70), (40, 85), _COL),
    CultivoDato("Nabo", "Brassica rapa subsp. rapa", 0.95, (-2, 28), (30, 65), (40, 85), _COL),
    CultivoDato("Rábano", "Raphanus sativus", 0.90, (0, 28), (35, 70), (40, 85), _COL),
    # --- Raíz, bulbo y tallo
    CultivoDato("Remolacha", "Beta vulgaris", 1.05, (0, 30), (30, 65), (35, 85), _RAIZ),
    CultivoDato("Puerro", "Allium porrum", 1.05, (-5, 30), (30, 65), (40, 85), _RAIZ),
    CultivoDato("Boniato", "Ipomoea batatas", 1.05, (10, 38), (25, 60), (40, 85), _RAIZ),
    CultivoDato("Espárrago", "Asparagus officinalis", 0.95, (-5, 36), (25, 60), (35, 80), _RAIZ),
    CultivoDato("Alcachofa", "Cynara cardunculus var. scolymus", 0.95, (-3, 34), (30, 65), (40, 85), _RAIZ),
    CultivoDato("Hinojo", "Foeniculum vulgare", 1.00, (0, 32), (28, 62), (35, 80), _RAIZ),
    # --- Leguminosas
    CultivoDato("Haba", "Vicia faba", 1.00, (-5, 28), (30, 65), (40, 85), _LEGUMINOSA),
    CultivoDato("Guisante", "Pisum sativum", 1.00, (-3, 28), (30, 65), (40, 85), _LEGUMINOSA),
    CultivoDato("Garbanzo", "Cicer arietinum", 0.90, (0, 34), (20, 55), (30, 80), _LEGUMINOSA),
    CultivoDato("Lenteja", "Lens culinaris", 0.90, (-2, 32), (20, 55), (30, 80), _LEGUMINOSA),
    CultivoDato("Alfalfa", "Medicago sativa", 0.95, (-10, 38), (25, 60), (30, 85), _LEGUMINOSA),
    # --- Cereales y forrajes
    CultivoDato("Trigo", "Triticum aestivum", 1.05, (-10, 34), (25, 60), (30, 85), _CEREAL),
    CultivoDato("Cebada", "Hordeum vulgare", 1.00, (-10, 34), (25, 60), (30, 85), _CEREAL),
    CultivoDato("Avena", "Avena sativa", 1.00, (-10, 32), (25, 60), (35, 85), _CEREAL),
    CultivoDato("Arroz", "Oryza sativa", 1.20, (12, 38), (60, 95), (50, 95), _CEREAL),
    CultivoDato("Sorgo", "Sorghum bicolor", 1.00, (8, 40), (20, 55), (25, 80), _CEREAL),
    # --- Industriales
    CultivoDato("Girasol", "Helianthus annuus", 1.05, (2, 38), (25, 60), (30, 80), _INDUSTRIAL),
    CultivoDato("Algodón", "Gossypium hirsutum", 1.10, (12, 42), (25, 60), (30, 80), _INDUSTRIAL),
    CultivoDato("Remolacha azucarera", "Beta vulgaris subsp. vulgaris", 1.05, (0, 32), (30, 65), (35, 85), _INDUSTRIAL),
    # --- Aromáticas y medicinales
    CultivoDato("Albahaca", "Ocimum basilicum", 1.00, (10, 35), (30, 65), (40, 85), _AROMATICA),
    CultivoDato("Romero", "Salvia rosmarinus", 0.55, (-10, 40), (12, 45), (20, 75), _AROMATICA),
    CultivoDato("Tomillo", "Thymus vulgaris", 0.60, (-12, 40), (12, 45), (20, 75), _AROMATICA),
    CultivoDato("Orégano", "Origanum vulgare", 0.60, (-10, 38), (12, 45), (20, 75), _AROMATICA),
    CultivoDato("Menta", "Mentha spicata", 1.00, (-5, 34), (40, 75), (45, 90), _AROMATICA),
    CultivoDato("Perejil", "Petroselinum crispum", 0.90, (-3, 30), (30, 65), (40, 85), _AROMATICA),
    CultivoDato("Cilantro", "Coriandrum sativum", 0.90, (0, 30), (30, 65), (35, 85), _AROMATICA),
    CultivoDato("Lavanda", "Lavandula angustifolia", 0.60, (-12, 38), (12, 45), (20, 75), _AROMATICA),
    CultivoDato("Salvia", "Salvia officinalis", 0.65, (-8, 38), (12, 45), (20, 75), _AROMATICA),
    CultivoDato("Manzanilla", "Matricaria chamomilla", 0.85, (-5, 32), (25, 60), (30, 80), _AROMATICA),
)



def sembrar_catalogo(session: Session) -> dict[str, int]:
    """Mete en el catálogo los cultivos y rangos de ``CULTIVOS`` que falten. Devuelve cuántos ha creado.

    Idempotente: se puede llamar las veces que se quiera. Un cultivo que ya está (se busca por su nombre
    normalizado) no se toca, y a uno que ya está le añade solo los rangos que le falten, SIN pisar los que
    alguien haya corregido a mano. No hace ``commit``: quien la llama decide cuándo guardar.
    """
    creados = {"cultivos": 0, "rangos": 0}
    for dato in CULTIVOS:
        clave = crop_key(dato.nombre)
        cultivo = session.exec(select(Crop).where(Crop.key == clave)).first()
        if cultivo is None:
            cultivo = Crop(
                name=dato.nombre, key=clave, scientific_name=dato.cientifico, kc=dato.kc, description=dato.grupo
            )
            session.add(cultivo)
            session.flush()  # los rangos necesitan el ``id`` del cultivo
            creados["cultivos"] += 1
        existentes = set(session.exec(select(CropRange.sensor_type).where(CropRange.crop_id == cultivo.id)).all())
        for tipo, (minimo, maximo) in dato.rangos().items():
            if tipo not in existentes:
                session.add(CropRange(crop_id=cultivo.id, sensor_type=tipo, min_value=minimo, max_value=maximo))
                creados["rangos"] += 1
    session.flush()
    return creados


def plantar_fincas_del_seed(session: Session) -> int:
    """Apunta qué hay plantado en cada finca del seed (su cultivo, en toda la finca). Devuelve cuántas creó.

    Idempotente: si la finca ya tiene esa plantación sin terminar, no la repite. Una finca o un cultivo
    que no estén (porque falte el seed o el catálogo) se saltan en silencio: aquí no se inventa nada.
    """
    from demeter.db.seed import PARCELS  # aquí dentro: el seed no tiene por qué cargar el catálogo

    creadas = 0
    for nombre, _municipio, cultivo_texto, _lat, _lon in PARCELS:
        finca = session.exec(select(Parcel).where(Parcel.name == nombre)).first()
        cultivo = session.exec(select(Crop).where(Crop.key == crop_key(cultivo_texto))).first()
        if finca is None or cultivo is None:
            continue
        ya_plantado = session.exec(
            select(Planting.id).where(
                Planting.crop_id == cultivo.id,
                Planting.parcel_id == finca.id,
                Planting.zone_id.is_(None),
                Planting.ended_at.is_(None),
            )
        ).first()
        if ya_plantado is None:
            session.add(Planting(crop_id=cultivo.id, parcel_id=finca.id, planted_at=PLANTADO_EN_DEMO))
            creadas += 1
    session.flush()
    return creadas


def seed_cultivos(session: Session) -> dict[str, int]:
    """El catálogo y las plantaciones de las fincas del seed: lo que ``reset_demo`` añade tras ``seed``.

    Va APARTE de ``seed.seed`` a propósito: ``seed`` lo usan las pruebas de todo el equipo (``api_db``) y
    meterles de repente 34 cultivos cambiaría lo que ven. Se llama después de ``seed``, en la misma
    sesión. Sin ``commit``.
    """
    catalogo = sembrar_catalogo(session)
    return {**catalogo, "plantaciones": plantar_fincas_del_seed(session)}
