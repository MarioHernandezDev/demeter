"""Pruebas de los datos iniciales del catálogo de cultivos (issue #173, parte b): ``demeter/db/cultivos_datos.py``.

Tres grupos:

1. Que los datos tengan sentido (sin duplicados, rangos posibles, Kc razonable).
2. Que ``sembrar_catalogo`` y ``seed_cultivos`` funcionen y se puedan repetir.
3. **La demo**: con los rangos de aguacate, mango y tomate, el histórico de 30 días del simulador no abre
   ninguna alerta y cada escenario (helada, ola de calor, fallo de riego, sequía) sí. Es la comprobación que
   evita que, el día que el motor de alertas use los rangos del cultivo, la demo se llene de avisos falsos
   o los escenarios dejen de avisar.

Usan ``api_db`` (``conftest.py``): base de datos en memoria con el seed, que NO trae cultivos.
"""

from datetime import date, datetime, timezone

import pytest
from sqlmodel import Session, select

from demeter.api.ranges import PHYSICAL_RANGE
from demeter.db import cultivos, cultivos_datos as datos
from demeter.db.seed import PARCELS, SENSORS
from demeter.models import Crop, CropRange, Parcel, Planting
from demeter.services.irrigation import CROP_KC
from simulator import historico
from simulator.escenarios import ESCENARIOS

# ------------------------------------------------------------------ 1. los datos


def test_hay_entre_100_y_150_cultivos():
    assert 100 <= len(datos.CULTIVOS) <= 150


def test_ningun_cultivo_se_repite_ni_siquiera_normalizado():
    claves = [cultivos.crop_key(c.nombre) for c in datos.CULTIVOS]
    assert len(claves) == len(set(claves))


@pytest.mark.parametrize("c", datos.CULTIVOS, ids=lambda c: c.nombre)
def test_los_datos_de_cada_cultivo_son_validos(c):
    assert 1 <= len(c.nombre) <= 100 and c.cientifico and c.grupo
    assert 0 < c.kc <= cultivos.KC_MAXIMO
    assert set(c.rangos()) == set(datos.TIPOS_CON_RANGO)  # todos tienen los tres, ni más ni menos
    for tipo, (minimo, maximo) in c.rangos().items():
        fisico_min, fisico_max = PHYSICAL_RANGE[tipo]
        assert fisico_min <= minimo < maximo <= fisico_max, (tipo, minimo, maximo)


def test_el_kc_del_catalogo_coincide_con_el_del_riego():
    """Mientras el riego tenga su propia tabla (``CROP_KC``), las dos no pueden contradecirse."""
    del_catalogo = {cultivos.crop_key(c.nombre): c.kc for c in datos.CULTIVOS}
    for nombre, kc in CROP_KC.items():
        assert del_catalogo[cultivos.crop_key(nombre)] == kc, nombre


def test_estan_los_cultivos_del_seed_y_de_los_cerros():
    """Los cultivos que ya usan las fincas (el seed y Los Cerros, que es de aguacate) están en el catálogo."""
    claves = {cultivos.crop_key(c.nombre) for c in datos.CULTIVOS}
    assert {cultivos.crop_key(cultivo) for _n, _m, cultivo, _la, _lo in PARCELS} <= claves
    assert "aguacate" in claves


def test_el_catalogo_esta_documentado():
    """``docs/catalogo-cultivos.md`` lista todos los cultivos y avisa de que los valores son orientativos."""
    texto = open("docs/catalogo-cultivos.md", encoding="utf-8").read()
    assert "orientativ" in texto.lower()
    faltan = [c.nombre for c in datos.CULTIVOS if c.nombre not in texto]
    assert faltan == []


# ------------------------------------------------------------------ 2. sembrar


def test_sembrar_catalogo_crea_los_cultivos_y_sus_rangos(api_db):
    with Session(api_db) as s:
        creados = datos.sembrar_catalogo(s)
        s.commit()
    assert creados == {"cultivos": len(datos.CULTIVOS), "rangos": 3 * len(datos.CULTIVOS)}
    assert len(cultivos.list_crops()) == len(datos.CULTIVOS)


def test_sembrar_catalogo_se_puede_repetir(api_db):
    with Session(api_db) as s:
        datos.sembrar_catalogo(s)
        assert datos.sembrar_catalogo(s) == {"cultivos": 0, "rangos": 0}


def test_sembrar_catalogo_no_pisa_un_rango_corregido_a_mano(api_db):
    with Session(api_db) as s:
        datos.sembrar_catalogo(s)
        s.commit()
    aguacate = cultivos.find_crop("aguacate")
    cultivos.set_crop_range(aguacate.id, "temperatura", 1, 2)
    with Session(api_db) as s:
        assert datos.sembrar_catalogo(s)["rangos"] == 0
    assert cultivos.crop_range("aguacate", "temperatura") == (1.0, 2.0)


def test_sembrar_catalogo_completa_un_cultivo_a_medias(api_db):
    """Si alguien dio de alta «Mango» solo con el nombre, se le añaden sus rangos sin duplicar el cultivo."""
    mango = cultivos.create_crop("Mango")
    with Session(api_db) as s:
        creados = datos.sembrar_catalogo(s)
        s.commit()
    assert creados["cultivos"] == len(datos.CULTIVOS) - 1
    assert cultivos.find_crop("mango").id == mango.id
    assert cultivos.crop_range("mango", "temperatura") == (6.0, 36.0)


def test_seed_cultivos_planta_las_fincas_del_seed(api_db):
    with Session(api_db) as s:
        resultado = datos.seed_cultivos(s)
        s.commit()
    assert resultado["plantaciones"] == len(PARCELS)
    with Session(api_db) as s:
        filas = s.exec(
            select(Parcel.name, Crop.name, Planting.zone_id, Planting.planted_at, Planting.ended_at)
            .join(Planting, Planting.parcel_id == Parcel.id).join(Crop, Crop.id == Planting.crop_id)
            .order_by(Parcel.id)
        ).all()
    assert filas == [("Finca La Costa", "Aguacate", None, datos.PLANTADO_EN_DEMO, None),
                     ("Huerta del Río", "Mango", None, datos.PLANTADO_EN_DEMO, None),
                     ("Vega de Motril", "Tomate", None, datos.PLANTADO_EN_DEMO, None)]


def test_seed_cultivos_se_puede_repetir(api_db):
    with Session(api_db) as s:
        datos.seed_cultivos(s)
        assert datos.seed_cultivos(s) == {"cultivos": 0, "rangos": 0, "plantaciones": 0}


def test_seed_cultivos_sin_catalogo_no_inventa_plantaciones(api_db):
    with Session(api_db) as s:
        assert datos.plantar_fincas_del_seed(s) == 0  # sin cultivos en el catálogo no hay nada que plantar


def test_lo_plantado_se_consulta_con_el_repositorio(api_db):
    with Session(api_db) as s:
        datos.seed_cultivos(s)
        s.commit()
    finca = next(p for p in PARCELS if p[0] == "Huerta del Río")
    with Session(api_db) as s:
        pid = s.exec(select(Parcel.id).where(Parcel.name == finca[0])).one()
    activas = cultivos.active_plantings(pid)
    assert [(p.crop_name, p.zone_id, p.planted_at) for p in activas] == [("Mango", None, date(2026, 1, 1))]


def test_reset_demo_siembra_el_catalogo(api_db):
    """``seed_database`` (lo que ejecuta ``reset_demo``) deja el catálogo y las plantaciones puestos, sin
    cambiar lo que devuelve (el resumen de usuarios, fincas, sensores y depósitos)."""
    from demeter.db import reset_demo

    # ``api_db`` ya tiene el seed hecho: lo único nuevo que puede crear ``seed_database`` es el catálogo.
    assert reset_demo.seed_database() == {"users": 0, "parcels": 0, "sensors": 0, "tanks": 0}
    assert len(cultivos.list_crops()) == len(datos.CULTIVOS)
    with Session(api_db) as s:
        assert len(s.exec(select(Planting)).all()) == len(PARCELS)


# ------------------------------------------------------------------ 3. la demo

# Cada finca del seed con su cultivo y los códigos de sus sensores que dependen del cultivo.
FINCAS = [
    pytest.param(
        finca, cultivo,
        [(codigo, tipo) for codigo, f, tipo, _d in SENSORS if f == finca and tipo in datos.TIPOS_CON_RANGO],
        id=finca,
    )
    for finca, _municipio, cultivo, _lat, _lon in PARCELS
]


@pytest.fixture
def catalogo(api_db):
    with Session(api_db) as s:
        datos.sembrar_catalogo(s)
        s.commit()


@pytest.mark.parametrize("finca, cultivo, sensores", FINCAS)
def test_el_historico_de_30_dias_queda_dentro_del_rango_del_cultivo(catalogo, finca, cultivo, sensores):
    """Si el histórico de la demo se saliera del rango del cultivo, saldrían tramos «fuera de margen» y
    alertas falsas sin que haya pasado nada. Se mira con la semilla de la demo (42) y con otra."""
    fin = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
    tipo_de = dict(sensores)
    peores: dict[str, list[float]] = {c: [float("inf"), float("-inf")] for c in tipo_de}
    for semilla in (historico.SEMILLA_POR_DEFECTO, 7):
        for codigo, _hora, valor in historico.generar(30, fin, semilla, sensores=list(tipo_de)):
            peor = peores[codigo]
            peor[0], peor[1] = min(peor[0], valor), max(peor[1], valor)
    for codigo, (minimo_visto, maximo_visto) in peores.items():
        minimo, maximo = cultivos.crop_range(cultivo, tipo_de[codigo])
        assert minimo <= minimo_visto and maximo_visto <= maximo, (
            f"{finca} / {cultivo} / {codigo}: el simulador llega a {minimo_visto}..{maximo_visto} "
            f"y el rango del cultivo es {minimo}..{maximo}")


@pytest.mark.parametrize("nombre", list(ESCENARIOS))
@pytest.mark.parametrize("finca, cultivo, sensores", FINCAS)
def test_cada_escenario_cruza_el_rango_del_cultivo(catalogo, nombre, finca, cultivo, sensores):
    """El valor objetivo del escenario queda FUERA del rango del cultivo y con margen (1 unidad como mínimo:
    el ruido y la histéresis del motor de alertas no deben poder taparlo). Los tipos que no dependen del
    cultivo (el depósito) no se miran: siguen con su umbral."""
    for tipo, objetivo in ESCENARIOS[nombre].objetivos.items():
        if tipo not in datos.TIPOS_CON_RANGO:
            continue
        minimo, maximo = cultivos.crop_range(cultivo, tipo)
        assert objetivo <= minimo - 1 or objetivo >= maximo + 1, (
            f"{nombre} / {finca} / {cultivo}: {tipo} llega a {objetivo} y el rango es {minimo}..{maximo}")


@pytest.mark.parametrize("finca, cultivo, sensores", FINCAS)
def test_la_luz_y_el_deposito_no_dependen_del_cultivo(catalogo, finca, cultivo, sensores):
    c = cultivos.find_crop(cultivo)
    assert set(cultivos.crop_ranges(c.id)) == set(datos.TIPOS_CON_RANGO)
    assert cultivos.crop_range(cultivo, "luminosidad") is None
    assert cultivos.crop_range(cultivo, "nivel_deposito") is None
