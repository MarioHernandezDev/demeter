"""Pruebas de las migraciones de Alembic (la cadena de ``alembic/versions/``).

Las demás pruebas crean las tablas directamente desde los modelos (``create_all``), así que no se enteran
si una migración está mal escrita o si dos personas han colgado migraciones de la misma. Estas sí: ejecutan
las migraciones de verdad sobre un fichero SQLite temporal, como hace ``reflex db migrate``.

Se apunta la base de datos con ``DEMETER_DATABASE_URL``, que es la que leen ``rxconfig.py`` y ``alembic/env.py``.
"""

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlmodel import SQLModel

from demeter.db import conexion
import demeter.models  # noqa: F401  (registra todas las tablas en SQLModel.metadata)

# Las migraciones del catálogo de cultivos (issue #173): la estructura (CATALOGO), la anterior a ella, y los
# datos iniciales (DATOS), que cuelgan de la estructura.
CATALOGO = "f3b8c1d27a64"
ANTERIOR = "8d2f4a6c1b37"
DATOS = "b91e5d3a7c42"
TABLAS_CATALOGO = {"crops", "crop_ranges", "plantings"}

# La migración de los grupos (decisión 39): la que había justo antes (las tareas) y ella misma.
ANTES_DE_GRUPOS = "a7c3e5f9b210"
GRUPOS = "d6a2f8c4e175"
TABLAS_GRUPOS = {"groups", "group_members"}

# La migración de las invitaciones a un grupo (decisión 45), que Alex puso encima de la de los grupos.
INVITACIONES = "e3b7d9a15c28"
TABLAS_INVITACIONES = {"group_invitations"}

# La migración de la batería opcional en cada lectura (#178) y la que había justo antes (tipo de suelo).
ANTES_DE_BATERIA = "b4d1e8a63c07"
BATERIA = "c5a9e2d7b814"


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
    assert len(heads) == 1, f"Hay {len(heads)} cabezas: {heads}"


def test_catalogo_cuelga_de_la_anterior():
    script = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(CATALOGO)
    assert script.down_revision == ANTERIOR


def test_los_datos_cuelgan_de_la_estructura():
    script = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(DATOS)
    assert script.down_revision == CATALOGO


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

    # Solo hasta la estructura: la migración de datos (después) sí marca los que se apartan de la partida.
    command.upgrade(alembic_cfg, CATALOGO)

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
    # Hasta la ESTRUCTURA (sin los datos iniciales): así el cultivo 1 y su rango son los de esta prueba y
    # no los del catálogo, y se sabe exactamente qué choca con qué.
    command.upgrade(alembic_cfg, CATALOGO)
    with _engine(alembic_cfg).begin() as con:
        _usuario_y_finca(con)
        con.execute(sa.text("INSERT INTO crops (id, name, key) VALUES (1, 'Tomate', 'tomate')"))
        con.execute(sa.text(
            "INSERT INTO crop_ranges (crop_id, sensor_type, min_value, max_value) VALUES (1, 'temperatura', 12, 30)"))
    with _engine(alembic_cfg).begin() as con, pytest.raises(sa.exc.IntegrityError, match=restriccion):
        con.execute(sa.text(sql))


# ------------------------------------------------------------------ la migración de datos (parte b)


def _migracion_de_datos():
    """El módulo de la migración de datos, cargado desde su fichero (``alembic/versions`` no es un paquete)."""
    import importlib.util
    from pathlib import Path
    ruta = next(Path(__file__).resolve().parent.parent.joinpath("alembic", "versions").glob(f"{DATOS}_*.py"))
    espec = importlib.util.spec_from_file_location("migracion_datos", ruta)
    modulo = importlib.util.module_from_spec(espec)
    espec.loader.exec_module(modulo)
    return modulo, ruta


def test_la_migracion_de_datos_no_importa_nada_de_demeter():
    """Una migración ya aplicada tiene que hacer siempre lo mismo: sus datos están copiados dentro y no se
    leen de ``demeter`` (cuya lista de cultivos cambiará). Esto falla si alguien vuelve a importarlo."""
    import re
    _, ruta = _migracion_de_datos()
    importa = re.findall(r"^\s*(?:from|import)\s+demeter\b.*$", ruta.read_text(encoding="utf-8"), flags=re.M)
    assert importa == []


def _filas(cfg, sql: str) -> list[tuple]:
    with _engine(cfg).connect() as con:
        return [tuple(f) for f in con.execute(sa.text(sql))]


def test_los_datos_iniciales_llenan_el_catalogo(alembic_cfg):
    """En una base de datos vacía solo entran los cultivos y sus rangos: no hay fincas que plantar."""
    from demeter.db.cultivos_datos import TIPOS_CON_RANGO
    CULTIVOS = _migracion_de_datos()[0]._CULTIVOS  # los congelados en la migración, no los de ahora

    command.upgrade(alembic_cfg, "head")
    assert _filas(alembic_cfg, "SELECT count(*) FROM crops") == [(len(CULTIVOS),)]
    assert _filas(alembic_cfg, "SELECT count(*) FROM crop_ranges") == [(len(CULTIVOS) * len(TIPOS_CON_RANGO),)]
    assert _filas(alembic_cfg, "SELECT count(*) FROM plantings") == [(0,)]
    assert _filas(alembic_cfg, "SELECT min_value, max_value FROM crop_ranges r JOIN crops c ON c.id = r.crop_id "
                               "WHERE c.key = 'aguacate' AND r.sensor_type = 'temperatura'") == [(5.0, 35.0)]


def test_las_plantaciones_salen_de_lo_que_ya_hay(alembic_cfg):
    """Cada finca y cada zona de cultivo con texto de cultivo recibe su plantación, con la fecha de alta de la
    finca. Un cultivo que no casa con el catálogo se deja como estaba (ni cultivo ni plantación nuevos);
    un texto vacío y una zona de no cultivo tampoco plantan nada."""
    command.upgrade(alembic_cfg, CATALOGO)
    with _engine(alembic_cfg).begin() as con:
        _usuario_y_finca(con)  # finca 1: «Tomate», alta 2026-01-01
        for pid, nombre, cultivo, alta in [(2, 'G', ' aguacate ', '2026-03-05 10:00:00.000000'),
                                           (3, 'H', 'Fruta del dragón', '2026-04-01'), (4, 'I', '   ', '2026-05-01')]:
            con.execute(sa.text(
                "INSERT INTO parcels (id, owner_id, name, location, crop, latitude, longitude, is_active, created_at) "
                f"VALUES ({pid}, 1, '{nombre}', 'Motril', '{cultivo}', 36.7, -3.5, 1, '{alta}')"))
        for zid, pid, tipo, cultivo in [(1, 2, 'crop', 'MANGO'), (2, 2, 'no_crop', None), (3, 1, 'crop', 'tomate')]:
            con.execute(sa.text(
                "INSERT INTO zones (id, parcel_id, name, type, crop, boundary) "
                f"VALUES ({zid}, {pid}, 'Z{zid}', '{tipo}', {'NULL' if cultivo is None else repr(cultivo)}, '{{}}')"))

    command.upgrade(alembic_cfg, "head")

    plantado = _filas(alembic_cfg,
                      "SELECT p.parcel_id, p.zone_id, c.key, p.planted_at, p.ended_at FROM plantings p "
                      "JOIN crops c ON c.id = p.crop_id ORDER BY p.parcel_id, p.zone_id")
    assert plantado == [
        (1, None, 'tomate', '2026-01-01', None),
        (1, 3, 'tomate', '2026-01-01', None),
        (2, None, 'aguacate', '2026-03-05', None),
        (2, 1, 'mango', '2026-03-05', None),
    ]
    CULTIVOS = _migracion_de_datos()[0]._CULTIVOS
    # El cultivo desconocido NO se da de alta (issue #173: «se deja como estaba») y su texto sigue en la finca.
    assert _filas(alembic_cfg, "SELECT count(*) FROM crops") == [(len(CULTIVOS),)]
    assert _filas(alembic_cfg, "SELECT crop FROM parcels WHERE id = 3") == [('Fruta del dragón',)]


def test_sensores_editados_antes_de_migrar_se_marcan_como_propios(alembic_cfg):
    """La estructura dejó ``custom_thresholds`` en falso en todos. La migración marca como propio el sensor
    cuyo umbral se aparta del de partida de su tipo, y deja en falso los que coinciden (incluidos los
    de luminosidad sin mínimo y depósito sin máximo) y los de un tipo desconocido."""
    command.upgrade(alembic_cfg, CATALOGO)
    with _engine(alembic_cfg).begin() as con:
        _usuario_y_finca(con)
        # (id, tipo, bajo, alto): los tres primeros son de partida; el resto, cambiados a mano.
        sensores = [("t001", "temperatura", 8, 35), ("l001", "luminosidad", None, 100),
                    ("d001", "nivel_deposito", 20, None),
                    ("t002", "temperatura", 5, 38),          # otro máximo y otro mínimo
                    ("h001", "humedad_suelo", 25, 70),       # solo cambia el máximo
                    ("l002", "luminosidad", 10, 100),        # le pusieron un mínimo a la luz
                    ("d002", "nivel_deposito", 20, 90),      # le pusieron un máximo al depósito
                    ("a001", "humedad_ambiente", None, None),  # le quitaron los dos
                    ("x001", "otro_tipo", 1, 2)]             # tipo que no está en la partida: no se toca
        for sid, tipo, bajo, alto in sensores:
            con.execute(sa.text(
                "INSERT INTO sensors (id, parcel_id, type, unit, description, threshold_low, threshold_high, "
                "custom_thresholds, is_active) VALUES (:i, 1, :t, 'u', '', :b, :a, 0, 1)"), {"i": sid, "t": tipo, "b": bajo, "a": alto})

    command.upgrade(alembic_cfg, "head")

    marcados = _filas(alembic_cfg, "SELECT id FROM sensors WHERE custom_thresholds = 1 ORDER BY id")
    assert marcados == [("a001",), ("d002",), ("h001",), ("l002",), ("t002",)]


def test_los_datos_no_pisan_lo_que_ya_habia(alembic_cfg):
    """Si alguien ya había dado de alta «Tomate» y corregido su rango, la migración no lo duplica ni lo
    sobrescribe; solo le añade los rangos que le faltaban."""
    command.upgrade(alembic_cfg, CATALOGO)
    with _engine(alembic_cfg).begin() as con:
        con.execute(sa.text("INSERT INTO crops (id, name, key) VALUES (1, 'Tomate (el mío)', 'tomate')"))
        con.execute(sa.text("INSERT INTO crop_ranges (crop_id, sensor_type, min_value, max_value) "
                            "VALUES (1, 'temperatura', 11, 29)"))

    command.upgrade(alembic_cfg, "head")

    assert _filas(alembic_cfg, "SELECT count(*) FROM crops WHERE key = 'tomate'") == [(1,)]
    assert _filas(alembic_cfg, "SELECT name FROM crops WHERE key = 'tomate'") == [('Tomate (el mío)',)]
    assert _filas(alembic_cfg, "SELECT sensor_type, min_value, max_value FROM crop_ranges WHERE crop_id = 1 "
                               "ORDER BY sensor_type") == [
        ('humedad_ambiente', 35.0, 85.0), ('humedad_suelo', 30.0, 65.0), ('temperatura', 11.0, 29.0)]


def test_los_datos_se_pueden_repetir(alembic_cfg):
    """Bajar y volver a subir deja lo mismo: ni duplicados ni errores (la bajada vacía las tres tablas)."""
    command.upgrade(alembic_cfg, CATALOGO)
    with _engine(alembic_cfg).begin() as con:
        _usuario_y_finca(con)
    command.upgrade(alembic_cfg, "head")
    antes = [_filas(alembic_cfg, f"SELECT count(*) FROM {t}") for t in sorted(TABLAS_CATALOGO)]

    command.downgrade(alembic_cfg, CATALOGO)
    assert [_filas(alembic_cfg, f"SELECT count(*) FROM {t}") for t in sorted(TABLAS_CATALOGO)] == [[(0,)]] * 3
    command.upgrade(alembic_cfg, "head")
    assert [_filas(alembic_cfg, f"SELECT count(*) FROM {t}") for t in sorted(TABLAS_CATALOGO)] == antes


def test_la_migracion_coincide_con_los_modelos(alembic_cfg):
    """Tras migrar, Alembic no ve ninguna diferencia entre la base de datos y los modelos de las tablas del
    catálogo, las de los grupos y sus invitaciones, ``parcels`` y ``sensors``. Si alguien cambia un modelo sin migración (o al revés), esto falla."""
    command.upgrade(alembic_cfg, "head")
    with _engine(alembic_cfg).connect() as con:
        diferencias = compare_metadata(MigrationContext.configure(con), SQLModel.metadata)

    def tabla_de(d) -> str | None:
        # Cada diferencia es una tupla (o una lista de tuplas para cambios de columna); se busca el nombre
        # de la tabla en ella para quedarse solo con las que tocan a esta migración.
        partes = d[0] if isinstance(d, list) else d
        for p in partes:
            nombre = getattr(p, "name", None) if not isinstance(p, str) else p
            if nombre in TABLAS_CATALOGO | TABLAS_GRUPOS | TABLAS_INVITACIONES | {"sensors", "parcels"}:
                return nombre
            tabla = getattr(p, "table", None)
            if tabla is not None and tabla.name in TABLAS_CATALOGO | TABLAS_GRUPOS | TABLAS_INVITACIONES | {"sensors", "parcels"}:
                return tabla.name
        return None

    nuestras = [d for d in diferencias if tabla_de(d)]
    assert nuestras == []


# ---------------------------------------------------------------------------------------
# Grupos (decisión 39)
# ---------------------------------------------------------------------------------------


def test_grupos_cuelga_de_la_ultima_migracion_anterior():
    script = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(GRUPOS)
    assert script.down_revision == ANTES_DE_GRUPOS


def test_la_migracion_de_grupos_no_importa_nada_de_demeter():
    """Igual que la de los datos del catálogo: es una foto fija y no lee el modelo ni el seed de hoy."""
    import re
    ruta = next(Path("alembic/versions").glob(f"{GRUPOS}_*.py"))
    importa = re.findall(r"^\s*(?:from|import)\s+demeter\b.*$", ruta.read_text(encoding="utf-8"), flags=re.M)
    assert importa == []


def test_grupos_baja_y_vuelve_a_subir(alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    assert TABLAS_GRUPOS <= _tablas(alembic_cfg) and "group_id" in _columnas(alembic_cfg, "parcels")

    command.downgrade(alembic_cfg, ANTES_DE_GRUPOS)
    assert not TABLAS_GRUPOS & _tablas(alembic_cfg)
    assert "group_id" not in _columnas(alembic_cfg, "parcels")

    command.upgrade(alembic_cfg, "head")
    assert TABLAS_GRUPOS <= _tablas(alembic_cfg) and "group_id" in _columnas(alembic_cfg, "parcels")


def test_la_migracion_crea_las_restricciones_de_los_grupos(alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    with _engine(alembic_cfg).begin() as con:
        _usuario_y_finca(con)
        con.execute(sa.text("INSERT INTO groups (id, name, created_by, created_at) VALUES (1, 'G', 1, '2026-01-01')"))
        con.execute(sa.text(
            "INSERT INTO group_members (group_id, user_id, role, created_at) VALUES (1, 1, 'admin', '2026-01-01')"))
    for sql in [
        # un rol que no existe
        "INSERT INTO group_members (group_id, user_id, role, created_at) VALUES (1, 2, 'jefe', '2026-01-01')",
        # la misma persona dos veces en el mismo grupo
        "INSERT INTO group_members (group_id, user_id, role, created_at) VALUES (1, 1, 'lector', '2026-01-01')",
    ]:
        with pytest.raises(sa.exc.IntegrityError), _engine(alembic_cfg).begin() as con:
            con.execute(sa.text(sql))


def _base_con_los_usuarios_de_la_demo(cfg, usuarios=(("admin", "admin"), ("tecnico", "tecnico"), ("lector", "lector"))):
    """Una base de datos justo ANTES de los grupos, con esos usuarios (ids 1, 2, 3...) más ``pepe`` (otra persona real),
    y fincas, un sensor y una zona de cada una para comprobar que migrar no estropea lo que cuelga de ellas."""
    command.upgrade(cfg, ANTES_DE_GRUPOS)
    nombres = [*usuarios, ("pepe", "tecnico")]
    with _engine(cfg).begin() as con:
        for i, (nombre, rol) in enumerate(nombres, start=1):
            con.execute(sa.text(
                "INSERT INTO users (id, username, email, email_verified, password_hash, role, is_active, created_at) "
                "VALUES (:id, :n, :e, 1, 'x', :r, 1, '2026-01-01')"), {"id": i, "n": nombre, "e": f"{nombre}@x.es", "r": rol})
        # (id, propietario, activa): dos del admin (una de baja), una del técnico y una de pepe
        for pid, owner, activa in [(1, 1, 1), (2, 1, 0), (3, 2, 1), (4, len(nombres), 1)]:
            con.execute(sa.text(
                "INSERT INTO parcels (id, owner_id, name, location, crop, latitude, longitude, is_active, created_at) "
                "VALUES (:p, :o, :n, 'Motril', 'Tomate', 36.7, -3.5, :a, '2026-01-01')"),
                {"p": pid, "o": owner, "n": f"F{pid}", "a": activa})
            con.execute(sa.text(
                "INSERT INTO sensors (id, parcel_id, type, unit, description, custom_thresholds, is_active) "
                "VALUES (:s, :p, 'temperatura', 'ºC', '', 0, 1)"), {"s": f"t00{pid}", "p": pid})
            con.execute(sa.text(
                "INSERT INTO zones (parcel_id, name, type, boundary) VALUES (:p, 'Z', 'crop', '{}')"), {"p": pid})


def test_una_base_con_los_usuarios_de_la_demo_recibe_el_grupo_demo_con_sus_fincas(alembic_cfg):
    _base_con_los_usuarios_de_la_demo(alembic_cfg)
    command.upgrade(alembic_cfg, "head")

    assert _filas(alembic_cfg, "SELECT id, name, created_by FROM groups") == [(1, "Demo", 1)]
    assert _filas(alembic_cfg, "SELECT user_id, role FROM group_members ORDER BY user_id") == [
        (1, "admin"), (2, "tecnico"), (3, "lector")]  # cada uno con el rol que ya tenía; pepe NO entra
    # Las fincas del admin (también la de baja) y del técnico pasan al grupo; la de pepe sigue siendo suya y personal.
    assert _filas(alembic_cfg, "SELECT id, group_id FROM parcels ORDER BY id") == [(1, 1), (2, 1), (3, 1), (4, None)]


def test_migrar_con_grupos_no_estropea_lo_que_cuelga_de_las_fincas(alembic_cfg):
    """SQLite recrea la tabla ``parcels`` para añadir la clave foránea: sensores y zonas tienen que seguir ahí
    y apuntando a su finca, y ninguna clave foránea puede quedar rota."""
    _base_con_los_usuarios_de_la_demo(alembic_cfg)
    antes = (_filas(alembic_cfg, "SELECT id, parcel_id FROM sensors ORDER BY id"),
             _filas(alembic_cfg, "SELECT parcel_id FROM zones ORDER BY id"))
    command.upgrade(alembic_cfg, "head")
    assert (_filas(alembic_cfg, "SELECT id, parcel_id FROM sensors ORDER BY id"),
            _filas(alembic_cfg, "SELECT parcel_id FROM zones ORDER BY id")) == antes
    assert _filas(alembic_cfg, "PRAGMA foreign_key_check") == []


def test_si_ninguna_de_las_cuentas_de_la_demo_es_admin_no_se_crea_grupo(alembic_cfg):
    """Un grupo sin administrador no tendría quien lo gestionara: todo se queda personal."""
    _base_con_los_usuarios_de_la_demo(alembic_cfg, usuarios=(("admin", "tecnico"), ("tecnico", "tecnico"), ("lector", "lector")))
    command.upgrade(alembic_cfg, "head")
    assert _filas(alembic_cfg, "SELECT count(*) FROM groups") == [(0,)]
    assert _filas(alembic_cfg, "SELECT count(*) FROM parcels WHERE group_id IS NOT NULL") == [(0,)]


def test_una_instalacion_sin_las_cuentas_de_la_demo_no_recibe_grupo(alembic_cfg):
    _base_con_los_usuarios_de_la_demo(alembic_cfg, usuarios=(("jefa", "admin"), ("ayudante", "tecnico")))
    command.upgrade(alembic_cfg, "head")
    assert _filas(alembic_cfg, "SELECT count(*) FROM groups") == [(0,)]
    assert _filas(alembic_cfg, "SELECT count(*) FROM parcels WHERE group_id IS NOT NULL") == [(0,)]


def test_una_base_vacia_no_recibe_grupo_porque_lo_crea_el_seed(alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    assert _filas(alembic_cfg, "SELECT count(*) FROM groups") == [(0,)]


def test_bajar_de_grupos_conserva_todas_las_fincas_con_su_propietario(alembic_cfg):
    _base_con_los_usuarios_de_la_demo(alembic_cfg)
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, ANTES_DE_GRUPOS)
    assert _filas(alembic_cfg, "SELECT id, owner_id FROM parcels ORDER BY id") == [(1, 1), (2, 1), (3, 2), (4, 4)]
    assert _filas(alembic_cfg, "SELECT count(*) FROM sensors") == [(4,)]
    assert _filas(alembic_cfg, "PRAGMA foreign_key_check") == []
    command.upgrade(alembic_cfg, "head")  # y se puede volver a subir
    assert _filas(alembic_cfg, "SELECT count(*) FROM group_members") == [(3,)]


# ---------------------------------------------------------------------------------------
# Invitaciones a un grupo (decisión 45)
# ---------------------------------------------------------------------------------------


def test_invitaciones_cuelga_de_la_migracion_de_grupos():
    script = ScriptDirectory.from_config(Config("alembic.ini")).get_revision(INVITACIONES)
    assert script.down_revision == GRUPOS


def test_la_migracion_de_invitaciones_no_importa_nada_de_demeter():
    # Una migración es una foto fija: si importara los modelos, cambiaría con ellos y dejaría de ser reproducible.
    ruta = next(Path("alembic/versions").glob(f"{INVITACIONES}_*.py"))
    fuente = ruta.read_text(encoding="utf-8")
    assert "demeter" not in fuente.replace("# ", "")


def test_invitaciones_baja_y_vuelve_a_subir(alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    assert TABLAS_INVITACIONES <= _tablas(alembic_cfg)
    command.downgrade(alembic_cfg, GRUPOS)
    assert not TABLAS_INVITACIONES & _tablas(alembic_cfg)
    assert TABLAS_GRUPOS <= _tablas(alembic_cfg)  # bajar una no se lleva por delante la anterior
    command.upgrade(alembic_cfg, "head")
    assert TABLAS_INVITACIONES <= _tablas(alembic_cfg)


def test_la_migracion_crea_las_restricciones_de_las_invitaciones(alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    with _engine(alembic_cfg).begin() as con:
        _usuario_y_finca(con)
        con.execute(sa.text("INSERT INTO groups (id, name, created_by, created_at) VALUES (1, 'G', 1, '2026-01-01')"))
        con.execute(sa.text(
            "INSERT INTO group_invitations (group_id, code, role, created_by, created_at, expires_at) "
            "VALUES (1, 'abc', 'lector', 1, '2026-01-01', '2026-01-08')"))
    for sql in [
        # un rol que no existe
        "INSERT INTO group_invitations (group_id, code, role, created_by, created_at, expires_at) "
        "VALUES (1, 'otro', 'jefe', 1, '2026-01-01', '2026-01-08')",
        # el mismo código dos veces
        "INSERT INTO group_invitations (group_id, code, role, created_by, created_at, expires_at) "
        "VALUES (1, 'abc', 'lector', 1, '2026-01-01', '2026-01-08')",
    ]:
        with pytest.raises(sa.exc.IntegrityError), _engine(alembic_cfg).begin() as con:
            con.execute(sa.text(sql))
    # un grupo que no existe: SQLite solo comprueba las claves foráneas si se le pide, y ``_engine`` no lo pide;
    # el motor de la aplicación (``conexion.make_engine``) sí
    with pytest.raises(sa.exc.IntegrityError), conexion.make_engine(alembic_cfg.attributes["url"]).begin() as con:
        con.execute(sa.text(
            "INSERT INTO group_invitations (group_id, code, role, created_by, created_at, expires_at) "
            "VALUES (99, 'x', 'lector', 1, '2026-01-01', '2026-01-08')"))


def test_las_invitaciones_tienen_el_indice_unico_del_codigo(alembic_cfg):
    command.upgrade(alembic_cfg, "head")
    indices = {i["name"]: i for i in sa.inspect(_engine(alembic_cfg)).get_indexes("group_invitations")}
    assert indices["ix_group_invitations_code"]["unique"]
    assert "ix_group_invitations_group_id" in indices


def test_la_bateria_se_anade_sin_tocar_las_lecturas_que_ya_hay(alembic_cfg):
    """#178: la columna es nueva y admite nulos, así que las lecturas antiguas se quedan con la batería vacía
    y siguen enteras, y al bajar de versión se pierde la columna pero no las lecturas."""
    command.upgrade(alembic_cfg, ANTES_DE_BATERIA)
    assert "battery" not in _columnas(alembic_cfg, "sensor_data")
    with _engine(alembic_cfg).begin() as con:
        _usuario_y_finca(con)
        con.execute(sa.text(
            "INSERT INTO sensors (id, parcel_id, type, unit, description, is_active, custom_thresholds) "
            "VALUES ('t001', 1, 'temperatura', 'ºC', 'Estación norte', 1, 0)"))
        con.execute(sa.text("INSERT INTO sensor_data (sensor_id, recorded_at, value) "
                            "VALUES ('t001', '2026-12-01 10:00:00.000000', 21.5)"))

    command.upgrade(alembic_cfg, BATERIA)
    assert "battery" in _columnas(alembic_cfg, "sensor_data")
    assert _filas(alembic_cfg, "SELECT sensor_id, value, battery FROM sensor_data") == [("t001", 21.5, None)]

    command.downgrade(alembic_cfg, ANTES_DE_BATERIA)
    assert "battery" not in _columnas(alembic_cfg, "sensor_data")
    assert _filas(alembic_cfg, "SELECT sensor_id, value FROM sensor_data") == [("t001", 21.5)]
    # el índice único de (sensor, hora) sobrevive a la reconstrucción de la tabla
    assert any(i["unique"] and i["column_names"] == ["sensor_id", "recorded_at"]
               for i in sa.inspect(_engine(alembic_cfg)).get_indexes("sensor_data"))
