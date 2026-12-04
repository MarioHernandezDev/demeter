"""Pruebas del catálogo de cultivos (issue #173): modelos, restricciones y ``demeter/db/cultivos.py``.

Usan ``api_db`` (``conftest.py``): base de datos en memoria, nueva en cada prueba, con el seed (3 fincas
con sensores). El seed no trae cultivos: cada prueba crea los suyos.
"""

from datetime import date, datetime, timezone

import pytest
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from demeter.api import schemas as s
from demeter.db import cultivos, repositorio
from demeter.db.repositorio import AlreadyExistsError, NotFoundError
from demeter.models import Crop, CropRange, Planting, Sensor, Zone

CUADRADO = s.Polygon(coordinates=[[[-3.0, 36.0], [-3.0, 36.1], [-2.9, 36.1], [-2.9, 36.0], [-3.0, 36.0]]])


def _zona(engine, parcel_id: int, nombre: str = "Bancal 1") -> int:
    """Crea una zona de cultivo en la finca y devuelve su ``id``."""
    with Session(engine) as session:
        z = Zone(parcel_id=parcel_id, name=nombre, type="crop", crop="Tomate", boundary=CUADRADO.model_dump_json())
        session.add(z)
        session.commit()
        return z.id


# ------------------------------------------------------------------ crop_key


@pytest.mark.parametrize(
    "escrito, clave",
    [
        ("Aguacate", "aguacate"),
        ("  AGUACATE  ", "aguacate"),
        ("Maíz", "maiz"),
        ("Pimiento   del  Padrón", "pimiento del padron"),
        ("Pingüino", "pinguino"),  # diéresis fuera
        ("Piña", "piña"),  # la ñ se queda
        ("PIÑA", "piña"),
        ("Piña colada", "piña colada"),
    ],
)
def test_crop_key_normaliza(escrito, clave):
    assert cultivos.crop_key(escrito) == clave


def test_crop_key_distingue_pina_de_pina_con_enye():
    assert cultivos.crop_key("pina") != cultivos.crop_key("piña")


# ------------------------------------------------------------------ crops


def test_create_crop_guarda_y_devuelve_la_ficha(api_db):
    c = cultivos.create_crop("  Aguacate ", scientific_name="Persea americana", kc=0.85, description=" Tropical ")
    assert (c.name, c.key, c.scientific_name, c.kc, c.description) == (
        "Aguacate", "aguacate", "Persea americana", 0.85, "Tropical")
    assert cultivos.get_crop(c.id) == c


def test_create_crop_solo_con_nombre(api_db):
    c = cultivos.create_crop("Mango")
    assert (c.scientific_name, c.kc, c.description) == (None, None, None)


def test_create_crop_textos_vacios_se_guardan_como_none(api_db):
    c = cultivos.create_crop("Mango", scientific_name="  ", description="")
    assert (c.scientific_name, c.description) == (None, None)


@pytest.mark.parametrize("otro", ["aguacate", "AGUACATE", " Aguacate ", "Agüacate", "Aguacáte"])
def test_create_crop_repetido_aunque_se_escriba_distinto(api_db, otro):
    cultivos.create_crop("Aguacate")
    with pytest.raises(AlreadyExistsError, match="Aguacate"):
        cultivos.create_crop(otro)


def test_create_crop_pina_y_piña_son_distintos(api_db):
    cultivos.create_crop("Piña")
    cultivos.create_crop("Pina")  # no lanza
    assert len(cultivos.list_crops()) == 2


@pytest.mark.parametrize("nombre", ["", "   ", "x" * 101])
def test_create_crop_nombre_no_valido(api_db, nombre):
    with pytest.raises(ValueError, match="entre 1 y 100"):
        cultivos.create_crop(nombre)


def test_create_crop_nombre_de_100_vale(api_db):
    assert cultivos.create_crop("x" * 100).name == "x" * 100


@pytest.mark.parametrize("kc", [0, -0.5, 2.01, float("nan"), float("inf")])
def test_create_crop_kc_no_valido(api_db, kc):
    with pytest.raises(ValueError):
        cultivos.create_crop("Mango", kc=kc)


def test_create_crop_kc_en_el_limite(api_db):
    assert cultivos.create_crop("Mango", kc=2.0).kc == 2.0


def test_get_crop_inexistente(api_db):
    assert cultivos.get_crop(999) is None


def test_find_crop_por_nombre_escrito_de_cualquier_forma(api_db):
    c = cultivos.create_crop("Maíz")
    assert cultivos.find_crop("maiz") == c
    assert cultivos.find_crop("  MAÍZ ") == c
    assert cultivos.find_crop("Trigo") is None


@pytest.mark.parametrize("nombre", [None, "", "   "])
def test_find_crop_sin_nombre(api_db, nombre):
    cultivos.create_crop("Maíz")
    assert cultivos.find_crop(nombre) is None


def test_list_crops_en_orden_alfabetico(api_db):
    for n in ["Tomate", "Aguacate", "Ñora", "Mango"]:
        cultivos.create_crop(n)
    assert [c.name for c in cultivos.list_crops()] == ["Aguacate", "Mango", "Tomate", "Ñora"]


def test_list_crops_vacio(api_db):
    assert cultivos.list_crops() == []


# ------------------------------------------------------------------ crop_ranges


def test_set_crop_range_crea_y_sustituye(api_db):
    c = cultivos.create_crop("Tomate")
    assert cultivos.set_crop_range(c.id, "temperatura", 12, 30) == (12.0, 30.0)
    assert cultivos.set_crop_range(c.id, "temperatura", 10, 28) == (10.0, 28.0)
    assert cultivos.crop_ranges(c.id) == {"temperatura": (10.0, 28.0)}


def test_set_crop_range_un_solo_lado(api_db):
    c = cultivos.create_crop("Tomate")
    cultivos.set_crop_range(c.id, "nivel_deposito", 20, None)
    cultivos.set_crop_range(c.id, "luminosidad", None, 100)
    assert cultivos.crop_ranges(c.id) == {"nivel_deposito": (20.0, None), "luminosidad": (None, 100.0)}


def test_set_crop_range_minimo_igual_al_maximo_vale(api_db):
    c = cultivos.create_crop("Tomate")
    assert cultivos.set_crop_range(c.id, "temperatura", 20, 20) == (20.0, 20.0)


def test_set_crop_range_tipo_nuevo_sin_tocar_nada(api_db):
    """El pH (o cualquier tipo futuro) no necesita migración ni lista cerrada."""
    c = cultivos.create_crop("Tomate")
    cultivos.set_crop_range(c.id, "ph", 5.5, 6.8)
    assert cultivos.crop_range("Tomate", "ph") == (5.5, 6.8)


@pytest.mark.parametrize(
    "tipo, minimo, maximo, mensaje",
    [
        ("temperatura", None, None, "al menos un lado"),
        ("temperatura", 30, 10, "no puede ser mayor"),
        ("   ", 10, 30, "tipo de sensor"),
        ("temperatura", float("nan"), 30, "no válido"),
        ("temperatura", 10, float("inf"), "no válido"),
    ],
)
def test_set_crop_range_no_valido(api_db, tipo, minimo, maximo, mensaje):
    c = cultivos.create_crop("Tomate")
    with pytest.raises(ValueError, match=mensaje):
        cultivos.set_crop_range(c.id, tipo, minimo, maximo)
    assert cultivos.crop_ranges(c.id) == {}


def test_set_crop_range_cultivo_inexistente(api_db):
    with pytest.raises(NotFoundError):
        cultivos.set_crop_range(999, "temperatura", 10, 30)


def test_crop_ranges_de_cultivo_inexistente(api_db):
    assert cultivos.crop_ranges(999) == {}


# ------------------------------------------------------------------ crop_range (la del motor de alertas)


@pytest.fixture
def tomate(api_db):
    c = cultivos.create_crop("Tomate")
    cultivos.set_crop_range(c.id, "temperatura", 12, 30)
    cultivos.set_crop_range(c.id, "humedad_suelo", 35, 70)
    return c


def test_crop_range_por_nombre_escrito_de_cualquier_forma(tomate):
    assert cultivos.crop_range("Tomate", "temperatura") == (12.0, 30.0)
    assert cultivos.crop_range(" TOMATE ", "humedad_suelo") == (35.0, 70.0)


@pytest.mark.parametrize("nombre", [None, "", "  ", "Lechuga"])
def test_crop_range_sin_cultivo_o_desconocido(tomate, nombre):
    assert cultivos.crop_range(nombre, "temperatura") is None


def test_crop_range_tipo_sin_rango(tomate):
    assert cultivos.crop_range("Tomate", "luminosidad") is None


def test_crop_range_no_mezcla_cultivos(tomate):
    pepino = cultivos.create_crop("Pepino")
    cultivos.set_crop_range(pepino.id, "temperatura", 18, 32)
    assert cultivos.crop_range("Tomate", "temperatura") == (12.0, 30.0)
    assert cultivos.crop_range("Pepino", "temperatura") == (18.0, 32.0)


def test_crop_range_encaja_con_umbral_efectivo(tomate):
    """Lo que devuelve va tal cual a ``umbrales.umbral_efectivo`` (el contrato con Alex)."""
    from demeter.services.umbrales import ORIGEN_CULTIVO, ORIGEN_SENSOR, umbral_efectivo

    u = umbral_efectivo(custom_thresholds=False, sensor_low=8, sensor_high=35,
                        rango_cultivo=cultivos.crop_range("Tomate", "temperatura"))
    assert (u.low, u.high, u.origen) == (12.0, 30.0, ORIGEN_CULTIVO)
    u = umbral_efectivo(custom_thresholds=False, sensor_low=8, sensor_high=35,
                        rango_cultivo=cultivos.crop_range("Lechuga", "temperatura"))
    assert (u.low, u.high, u.origen) == (8, 35, ORIGEN_SENSOR)


# ------------------------------------------------------------------ restricciones de la base de datos
# Por si el código fallara: se inserta saltándose el repositorio y la base de datos debe rechazarlo.


def _insertar(engine, fila):
    with Session(engine) as session:
        session.add(fila)
        session.commit()


def test_bd_rechaza_dos_rangos_del_mismo_cultivo_y_tipo(tomate, api_db):
    with pytest.raises(IntegrityError):
        _insertar(api_db, CropRange(crop_id=tomate.id, sensor_type="temperatura", min_value=1, max_value=2))


def test_bd_rechaza_rango_sin_lados(tomate, api_db):
    with pytest.raises(IntegrityError, match="ck_crop_ranges_algun_lado"):
        _insertar(api_db, CropRange(crop_id=tomate.id, sensor_type="luminosidad"))


def test_bd_rechaza_minimo_mayor_que_maximo(tomate, api_db):
    with pytest.raises(IntegrityError, match="ck_crop_ranges_orden"):
        _insertar(api_db, CropRange(crop_id=tomate.id, sensor_type="luminosidad", min_value=9, max_value=1))


def test_bd_rechaza_clave_de_cultivo_repetida(tomate, api_db):
    with pytest.raises(IntegrityError):
        _insertar(api_db, Crop(name="otro", key="tomate"))


def test_bd_rechaza_rango_de_cultivo_inexistente(api_db):
    with pytest.raises(IntegrityError):
        _insertar(api_db, CropRange(crop_id=999, sensor_type="temperatura", min_value=1))


def test_bd_rechaza_plantacion_que_acaba_antes_de_empezar(tomate, api_db):
    with pytest.raises(IntegrityError, match="ck_plantings_fechas"):
        _insertar(api_db, Planting(crop_id=tomate.id, parcel_id=1,
                                   planted_at=date(2026, 3, 1), ended_at=date(2026, 2, 1)))


# ------------------------------------------------------------------ plantings


def test_create_planting_en_toda_la_finca(tomate):
    p = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))
    assert (p.crop_id, p.crop_name, p.parcel_id, p.zone_id, p.planted_at, p.ended_at, p.activa) == (
        tomate.id, "Tomate", 1, None, date(2026, 3, 1), None, True)


def test_create_planting_en_una_zona(tomate, api_db):
    zid = _zona(api_db, 1)
    p = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1), zone_id=zid)
    assert p.zone_id == zid


def test_create_planting_zona_de_otra_finca(tomate, api_db):
    zid = _zona(api_db, 2)
    with pytest.raises(NotFoundError, match="no es de la finca 1"):
        cultivos.create_planting(tomate.id, 1, date(2026, 3, 1), zone_id=zid)


@pytest.mark.parametrize("crop_id, parcel_id, zone_id", [(999, 1, None), (None, 999, None), (None, 1, 999)])
def test_create_planting_algo_no_existe(tomate, crop_id, parcel_id, zone_id):
    with pytest.raises(NotFoundError):
        cultivos.create_planting(crop_id or tomate.id, parcel_id, date(2026, 3, 1), zone_id=zone_id)


@pytest.mark.parametrize("fecha", [datetime(2026, 3, 1, tzinfo=timezone.utc), "2026-03-01", None])
def test_create_planting_fecha_no_valida(tomate, fecha):
    with pytest.raises(ValueError, match="fecha sin hora"):
        cultivos.create_planting(tomate.id, 1, fecha)


def test_create_planting_repetida_y_activa(tomate, api_db):
    zid = _zona(api_db, 1)
    cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))
    cultivos.create_planting(tomate.id, 1, date(2026, 3, 1), zone_id=zid)  # otro sitio: vale
    with pytest.raises(AlreadyExistsError, match="Tomate"):
        cultivos.create_planting(tomate.id, 1, date(2026, 4, 1))
    with pytest.raises(AlreadyExistsError):
        cultivos.create_planting(tomate.id, 1, date(2026, 4, 1), zone_id=zid)


def test_create_planting_cultivos_distintos_en_el_mismo_sitio(tomate):
    pepino = cultivos.create_crop("Pepino")
    cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))
    cultivos.create_planting(pepino.id, 1, date(2026, 3, 1))
    assert len(cultivos.active_plantings(1)) == 2


def test_replantar_despues_de_terminar(tomate):
    p = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))
    cultivos.end_planting(p.id, date(2026, 7, 1))
    nueva = cultivos.create_planting(tomate.id, 1, date(2026, 9, 1))
    assert [x.id for x in cultivos.active_plantings(1)] == [nueva.id]


def test_end_planting(tomate):
    p = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))
    fin = cultivos.end_planting(p.id, date(2026, 7, 1))
    assert (fin.ended_at, fin.activa, fin.crop_name) == (date(2026, 7, 1), False, "Tomate")


def test_end_planting_el_mismo_dia_vale(tomate):
    p = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))
    assert cultivos.end_planting(p.id, date(2026, 3, 1)).ended_at == date(2026, 3, 1)


def test_end_planting_antes_de_plantar(tomate):
    p = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))
    with pytest.raises(ValueError, match="anterior"):
        cultivos.end_planting(p.id, date(2026, 2, 28))


def test_end_planting_ya_terminada(tomate):
    p = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))
    cultivos.end_planting(p.id, date(2026, 7, 1))
    with pytest.raises(ValueError, match="ya terminó"):
        cultivos.end_planting(p.id, date(2026, 8, 1))


def test_end_planting_inexistente(api_db):
    assert cultivos.end_planting(999, date(2026, 3, 1)) is None


def test_end_planting_fecha_con_hora(tomate):
    p = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))
    with pytest.raises(ValueError, match="fecha sin hora"):
        cultivos.end_planting(p.id, datetime(2026, 7, 1, tzinfo=timezone.utc))


def test_active_plantings_orden_y_filtro(tomate, api_db):
    z1, z2 = _zona(api_db, 1, "A"), _zona(api_db, 1, "B")
    pepino = cultivos.create_crop("Pepino")
    en_z2 = cultivos.create_planting(tomate.id, 1, date(2026, 1, 1), zone_id=z2)
    en_z1 = cultivos.create_planting(tomate.id, 1, date(2026, 5, 1), zone_id=z1)
    finca = cultivos.create_planting(pepino.id, 1, date(2026, 6, 1))
    terminada = cultivos.create_planting(pepino.id, 1, date(2026, 2, 1), zone_id=z1)
    cultivos.end_planting(terminada.id, date(2026, 4, 1))
    cultivos.create_planting(tomate.id, 2, date(2026, 1, 1))  # otra finca

    assert [p.id for p in cultivos.active_plantings(1)] == [finca.id, en_z1.id, en_z2.id]


def test_active_plantings_finca_sin_nada(api_db):
    assert cultivos.active_plantings(1) == []


# ------------------------------------------------------------------ el editor puede quitar zonas plantadas


def _como_en_el_editor(engine, parcel_id: int, conservar: list[int]) -> list[tuple[s.ZonaEditor, float]]:
    """Las zonas de ``conservar`` tal y como las mandaría el editor al guardar."""
    with Session(engine) as session:
        zonas = session.exec(select(Zone).where(Zone.id.in_(conservar))).all()
        return [(s.ZonaEditor(id=z.id, name=z.name, kind="cultivo", crop=z.crop, boundary=CUADRADO), 100.0)
                for z in zonas]


def test_quitar_zona_con_plantacion_borra_sus_plantaciones(tomate, api_db):
    queda, se_va = _zona(api_db, 1, "Queda"), _zona(api_db, 1, "Se va")
    p_queda = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1), zone_id=queda)
    cultivos.create_planting(tomate.id, 1, date(2026, 3, 1), zone_id=se_va)
    p_finca = cultivos.create_planting(tomate.id, 1, date(2026, 3, 1))

    zonas = repositorio.replace_crop_zones(1, _como_en_el_editor(api_db, 1, [queda]))

    assert [z.id for z in zonas] == [queda]
    assert [p.id for p in cultivos.active_plantings(1)] == [p_finca.id, p_queda.id]


def test_quitar_zona_con_riego_sigue_bloqueado_y_no_borra_plantaciones(tomate, api_db):
    """La protección de los riegos va primero: si salta, no se toca nada, tampoco las plantaciones."""
    from demeter.models import Irrigation

    zid = _zona(api_db, 1)
    cultivos.create_planting(tomate.id, 1, date(2026, 3, 1), zone_id=zid)
    _insertar(api_db, Irrigation(parcel_id=1, zone_id=zid, start_at=datetime(2026, 12, 4, tzinfo=timezone.utc),
                                 minutes=10, created_by=1))
    with pytest.raises(repositorio.ZoneInUseError):
        repositorio.replace_crop_zones(1, [])
    assert len(cultivos.active_plantings(1)) == 1


# ------------------------------------------------------------------ sensors.custom_thresholds


def test_sensor_nace_sin_umbral_propio(api_db):
    with Session(api_db) as session:
        assert all(not x.custom_thresholds for x in session.exec(select(Sensor)).all())


def test_custom_thresholds_tiene_valor_por_defecto_en_la_base_de_datos(api_db):
    """Un INSERT que no la nombra (otra herramienta, SQL a mano) también recibe ``False``."""
    from sqlalchemy import text

    with Session(api_db) as session:
        session.exec(text("INSERT INTO sensors (id, parcel_id, type, unit, description, is_active) "
                          "VALUES ('x999', 1, 'temperatura', 'ºC', '', 1)"))
        session.commit()
        assert session.get(Sensor, "x999").custom_thresholds is False
