"""Pruebas de las migraciones de Alembic (la cadena de ``alembic/versions/``).

Las demás pruebas crean las tablas directamente desde los modelos (``create_all``), así que no se enteran
si una migración está mal escrita o si dos personas han colgado migraciones de la misma. Estas sí: ejecutan
las migraciones de verdad sobre un fichero SQLite temporal, como hace ``reflex db migrate``.

Se apunta la base de datos con ``DEMETER_DATABASE_URL``, que es la que leen ``rxconfig.py`` y ``alembic/env.py``.
"""

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlmodel import SQLModel

import demeter.models  # noqa: F401  (registra todas las tablas en SQLModel.metadata)

# La migración del catálogo de cultivos y la anterior (issue #173).
CATALOGO = "f3b8c1d27a64"
ANTERIOR = "8d2f4a6c1b37"
TABLAS_CATALOGO = {"crops", "crop_ranges", "plantings"}


@pytest.fixture
def alembic_cfg(tmp_path, monkeypatch):
    """Configuración de Alembic apuntando a una base de datos vacía en un fichero temporal.

    ``alembic/env.py`` migra la base de datos que le da ``reflex.model.get_engine()``, y Reflex la calcula
    UNA vez por proceso y la guarda: cambiar ``DEMETER_DATABASE_URL`` entre una prueba y otra no basta
    (la segunda prueba migraría el fichero de la primera). Por eso se sustituye ``get_engine`` para que
    devuelva el motor de ESTA prueba. ``env.py`` vuelve a importarla en cada orden de Alembic, así que ve
    el cambio. La variable de entorno se pone también, por si algo más la consultara: así nunca se toca
    ``data/demeter.db``.
    """
    url = f"sqlite:///{tmp_path / 'migraciones.db'}"
    engine = sa.create_engine(url)
    monkeypatch.setenv("DEMETER_DATABASE_URL", url)
    monkeypatch.setattr("reflex.model.get_engine", lambda *_a, **_k: engine)
    cfg = Config("alembic.ini")
    cfg.attributes["url"] = url  # para que las pruebas abran la misma base de datos
    yield cfg
    engine.dispose()


def _engine(cfg) -> sa.Engine:
    return sa.create_engine(cfg.attributes["url"])


def _tablas(cfg) -> set[str]:
    return set(sa.inspect(_engine(cfg)).get_table_names())


def _columnas(cfg, tabla: str) -> set[str]:
    return {c["name"] for c in sa.inspect(_engine(cfg)).get_columns(tabla)}


def _usuario_y_finca(con) -> None:
    """Lo mínimo para colgar sensores y plantaciones: el usuario 1 y su finca 1. En SQL directo, porque
    los modelos son los de la ÚLTIMA versión y aquí la base de datos puede estar en una anterior."""
    con.execute(sa.text(
        "INSERT INTO users (id, username, email, email_verified, password_hash, role, is_active, created_at) "
        "VALUES (1, 'u', 'u@x.es', 1, 'x', 'admin', 1, '2026-01-01')"))
    con.execute(sa.text(
        "INSERT INTO parcels (id, owner_id, name, location, crop, latitude, longitude, is_active, created_at) "
        "VALUES (1, 1, 'F', 'Motril', 'Tomate', 36.7, -3.5, 1, '2026-01-01')"))


def test_una_sola_cabeza():
    """Si dos migraciones cuelgan de la misma, hay dos cabezas y ``reflex db migrate`` falla.
    La regla del equipo: quien añade una migración la cuelga de la última de main."""
    heads = ScriptDirectory.from_config(Config("alembic.ini")).get_heads()
    assert heads == [CATALOGO], f"Hay {len(heads)} cabezas: {heads}"


def test_catalogo_cuelga_de_la_anterior():
    script = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(CATALOGO)
    assert script.down_revision == ANTERIOR


def test_sube_y_baja_entera(alembic_cfg):
    """Toda la cadena sube desde cero y baja hasta cero sin errores."""
    command.upgrade(alembic_cfg, "head")
    assert TABLAS_CATALOGO <= _tablas(alembic_cfg)
    assert "custom_thresholds" in _columnas(alembic_cfg, "sensors")

    command.downgrade(alembic_cfg, "base")
    assert _tablas(alembic_cfg) <= {"alembic_version"}


def test_catalogo_baja_y_vuelve_a_subir(alembic_cfg):
    """Bajar solo esta migración deja la base de datos como estaba, y se puede volver a subir."""
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, ANTERIOR)
    assert not TABLAS_CATALOGO & _tablas(alembic_cfg)
    assert "custom_thresholds" not in _columnas(alembic_cfg, "sensors")

    command.upgrade(alembic_cfg, "head")
    assert TABLAS_CATALOGO <= _tablas(alembic_cfg)


def test_los_sensores_que_ya_existian_quedan_sin_umbral_propio(alembic_cfg):
    """Al migrar una base de datos con sensores, todos quedan con ``custom_thresholds = False``:
    nadie ha puesto un umbral a mano todavía, y así el rango del cultivo se les puede aplicar."""
    command.upgrade(alembic_cfg, ANTERIOR)
    with _engine(alembic_cfg).begin() as con:
        _usuario_y_finca(con)
        for codigo, bajo, alto in [("t001", 8, 35), ("t002", 5, 38), ("l001", None, None)]:
            con.execute(sa.text(
                "INSERT INTO sensors (id, parcel_id, type, unit, description, threshold_low, threshold_high,"
                " is_active) VALUES (:id, 1, 'temperatura', 'ºC', '', :lo, :hi, 1)"),
                {"id": codigo, "lo": bajo, "hi": alto})

    command.upgrade(alembic_cfg, "head")

    with _engine(alembic_cfg).connect() as con:
        filas = con.execute(sa.text("SELECT id, custom_thresholds, threshold_low FROM sensors ORDER BY id")).all()
    assert [(f[0], f[1]) for f in filas] == [("l001", 0), ("t001", 0), ("t002", 0)]
    assert [f[2] for f in filas] == [None, 8, 5]  # y los umbrales no se tocan


@pytest.mark.parametrize(
    "sql, restriccion",
    [
        ("INSERT INTO crops (name, key) VALUES ('Otro', 'tomate')", "UNIQUE"),
        ("INSERT INTO crop_ranges (crop_id, sensor_type, min_value) VALUES (1, 'temperatura', 1)", "UNIQUE"),
        ("INSERT INTO crop_ranges (crop_id, sensor_type) VALUES (1, 'luminosidad')", "ck_crop_ranges_algun_lado"),
        ("INSERT INTO crop_ranges (crop_id, sensor_type, min_value, max_value) VALUES (1, 'luminosidad', 9, 1)",
         "ck_crop_ranges_orden"),
        ("INSERT INTO plantings (crop_id, parcel_id, planted_at, ended_at) VALUES (1, 1, '2026-03-01', '2026-02-01')",
         "ck_plantings_fechas"),
    ],
)
def test_la_migracion_crea_las_restricciones(alembic_cfg, sql, restriccion):
    """Las restricciones ``CHECK`` y ``UNIQUE`` las escribe a mano la migración (Alembic no las detecta): se
    comprueba que de verdad están en la base de datos MIGRADA. Las de ``test_cultivos.py`` usan las tablas
    creadas desde los modelos, así que no verían una restricción olvidada en la migración."""
    command.upgrade(alembic_cfg, "head")
    with _engine(alembic_cfg).begin() as con:
        _usuario_y_finca(con)
        con.execute(sa.text("INSERT INTO crops (id, name, key) VALUES (1, 'Tomate', 'tomate')"))
        con.execute(sa.text(
            "INSERT INTO crop_ranges (crop_id, sensor_type, min_value, max_value) VALUES (1, 'temperatura', 12, 30)"))
    with _engine(alembic_cfg).begin() as con, pytest.raises(sa.exc.IntegrityError, match=restriccion):
        con.execute(sa.text(sql))


def test_la_migracion_coincide_con_los_modelos(alembic_cfg):
    """Tras migrar, Alembic no ve ninguna diferencia entre la base de datos y los modelos de las tablas del
    catálogo y de ``sensors``. Si alguien cambia un modelo sin migración (o al revés), esto falla."""
    command.upgrade(alembic_cfg, "head")
    with _engine(alembic_cfg).connect() as con:
        diferencias = compare_metadata(MigrationContext.configure(con), SQLModel.metadata)

    def tabla_de(d) -> str | None:
        # Cada diferencia es una tupla (o una lista de tuplas para cambios de columna); se busca el nombre
        # de la tabla en ella para quedarse solo con las que tocan a esta migración.
        partes = d[0] if isinstance(d, list) else d
        for p in partes:
            nombre = getattr(p, "name", None) if not isinstance(p, str) else p
            if nombre in TABLAS_CATALOGO | {"sensors"}:
                return nombre
            tabla = getattr(p, "table", None)
            if tabla is not None and tabla.name in TABLAS_CATALOGO | {"sensors"}:
                return tabla.name
        return None

    nuestras = [d for d in diferencias if tabla_de(d)]
    assert nuestras == []
