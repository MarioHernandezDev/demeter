"""Pruebas de ``reset_demo`` (B8, issue #17).

No ejecutan migraciones de verdad (tardan y necesitan Reflex): se sustituyen por una función que
crea las tablas, y así se prueba todo lo demás: el orden, la seguridad y los fallos.
"""

from pathlib import Path

import pytest
from sqlmodel import Session, SQLModel, select

from demeter.db import conexion, reset_demo, seed
from demeter.models import Parcel, User


_PARCELA_REAL = reset_demo.parcela_por_defecto_database


@pytest.fixture(autouse=True)
def sin_parcela_por_defecto(monkeypatch):
    """La «Parcela por defecto» (API en proceso, gemelo con relieve de internet) tiene sus propias pruebas."""
    monkeypatch.setattr(reset_demo, "parcela_por_defecto_database", lambda dias: None)


@pytest.fixture
def base(monkeypatch, tmp_path):
    """Una carpeta de datos de mentira con la base de datos y otros ficheros que NO deben tocarse."""
    datos = tmp_path / "data"
    datos.mkdir()
    ruta = datos / "demeter.db"
    monkeypatch.setenv("DEMETER_DATABASE_URL", f"sqlite:///{ruta.as_posix()}")
    # El motor compartido se crea la primera vez que se pide: que cada prueba parta de cero.
    monkeypatch.setattr(conexion, "_engine", None)
    # bcrypt es lento a propósito; en las pruebas da igual la huella.
    monkeypatch.setattr(seed, "hash_password", lambda _password: "x")
    (datos / "clima_cache.json").write_text("{}")
    (datos / "gemelo").mkdir()
    (datos / "gemelo" / "parcela.json").write_text("{}")
    return ruta


def _crear_tablas():
    """Sustituye a ``reflex db migrate``: crea las tablas en la base de datos configurada."""
    SQLModel.metadata.create_all(conexion.make_engine())


def _poblar_con_un_usuario_viejo(ruta: Path):
    engine = conexion.make_engine(f"sqlite:///{ruta.as_posix()}")
    SQLModel.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(User(username="viejo", email="v@x.es", password_hash="x", role="lector"))
        session.commit()
    engine.dispose()


# --- sqlite_file: decide qué se puede borrar


def test_sqlite_file_resuelve_la_ruta_de_un_fichero(tmp_path):
    ruta = reset_demo.sqlite_file(f"sqlite:///{(tmp_path / 'a.db').as_posix()}")
    assert ruta == (tmp_path / "a.db").resolve()


def test_sqlite_file_una_ruta_relativa_se_resuelve_desde_donde_se_ejecuta(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert reset_demo.sqlite_file("sqlite:///data/demeter.db") == (tmp_path / "data" / "demeter.db").resolve()


@pytest.mark.parametrize("url", ["sqlite://", "sqlite:///:memory:"])
def test_sqlite_file_rechaza_la_base_de_datos_en_memoria(url):
    with pytest.raises(reset_demo.ResetError, match="memoria"):
        reset_demo.sqlite_file(url)


def test_sqlite_file_rechaza_lo_que_no_es_sqlite():
    with pytest.raises(reset_demo.ResetError, match="SQLite"):
        reset_demo.sqlite_file("postgresql://usuario:clave@servidor/demeter")


# --- delete_database: borra lo justo


def test_delete_database_borra_la_base_y_los_ficheros_que_sqlite_deja_al_lado(base):
    for sufijo in ("", "-journal", "-wal", "-shm"):
        Path(str(base) + sufijo).write_text("x")
    borrados = reset_demo.delete_database(base)
    assert sorted(p.name for p in borrados) == ["demeter.db", "demeter.db-journal", "demeter.db-shm", "demeter.db-wal"]
    assert not base.exists() and not Path(str(base) + "-wal").exists()


def test_delete_database_no_toca_el_resto_de_la_carpeta_data(base):
    base.write_text("x")
    reset_demo.delete_database(base)
    assert (base.parent / "clima_cache.json").exists()
    assert (base.parent / "gemelo" / "parcela.json").exists()


def test_delete_database_que_no_exista_no_es_un_error(base):
    assert reset_demo.delete_database(base) == []


def test_delete_database_en_uso_da_un_mensaje_claro_y_no_el_error_tecnico(base, monkeypatch):
    base.write_text("x")

    def en_uso(self, *args, **kwargs):
        raise PermissionError("[WinError 32] El proceso no tiene acceso al archivo")

    monkeypatch.setattr(Path, "unlink", en_uso)
    with pytest.raises(reset_demo.ResetError, match="reflex run"):
        reset_demo.delete_database(base)


# --- reset: el orden y los fallos


def test_reset_borra_migra_y_siembra_en_ese_orden(base):
    base.write_text("x")
    pasos = []

    def migrar():
        pasos.append(("migrar", base.exists()))  # al migrar, la base vieja ya no está

    def sembrar():
        pasos.append(("sembrar", None))
        return {"users": 3, "parcels": 3, "sensors": 14, "tanks": 3}

    creados = reset_demo.reset(conexion.database_url(), migrate=migrar, seed_fn=sembrar)
    assert pasos == [("migrar", False), ("sembrar", None)]
    assert creados["sensors"] == 14


def test_reset_con_una_direccion_que_no_vale_no_borra_ni_migra_nada(base, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "demeter").write_text("no me toques")  # mismo nombre que la «base» de la dirección
    llamadas = []
    with pytest.raises(reset_demo.ResetError):
        reset_demo.reset(
            "postgresql://usuario:clave@servidor/demeter",
            migrate=lambda: llamadas.append("migrar"),
            seed_fn=lambda: llamadas.append("sembrar"),
        )
    assert llamadas == []
    assert (tmp_path / "demeter").read_text() == "no me toques"


def test_reset_si_falla_la_migracion_no_se_siembra(base):
    llamadas = []

    def migrar():
        raise reset_demo.ResetError("Han fallado las migraciones")

    with pytest.raises(reset_demo.ResetError):
        reset_demo.reset(conexion.database_url(), migrate=migrar, seed_fn=lambda: llamadas.append("sembrar"))
    assert llamadas == []


# --- main: la confirmación y la salida


def _sin_preguntar(*_args):
    raise AssertionError("no debería preguntar")


def test_main_con_si_no_pregunta_y_deja_la_base_nueva_con_el_seed_de_verdad(base, monkeypatch, capsys):
    _poblar_con_un_usuario_viejo(base)
    monkeypatch.setattr("builtins.input", _sin_preguntar)

    assert reset_demo.main(["--si"], migrate=_crear_tablas) == 0

    with Session(conexion.get_engine()) as session:
        assert sorted(session.exec(select(User.username)).all()) == ["admin", "lector", "tecnico"]  # sin «viejo»
        assert len(session.exec(select(Parcel)).all()) == 3
    salida = capsys.readouterr().out
    assert "Listo" in salida and "14 sensores" in salida and "admin" in salida and seed.DEMO_PASSWORD in salida


@pytest.mark.parametrize("respuesta", ["si", "SI", " sí "])
def test_main_continua_si_se_confirma(base, monkeypatch, respuesta):
    monkeypatch.setattr("builtins.input", lambda _msg: respuesta)
    assert reset_demo.main([], migrate=_crear_tablas) == 0


@pytest.mark.parametrize("respuesta", ["no", "", "s", "vale", "quizá"])
def test_main_cualquier_cosa_que_no_sea_si_cancela_y_no_toca_nada(base, monkeypatch, respuesta, capsys):
    base.write_text("datos importantes")
    monkeypatch.setattr("builtins.input", lambda _msg: respuesta)
    assert reset_demo.main([], migrate=_sin_preguntar, seed_fn=_sin_preguntar) == 1
    assert base.read_text() == "datos importantes"
    assert "Cancelado" in capsys.readouterr().out


def test_main_sin_teclado_cancela_y_sugiere_si(base, monkeypatch, capsys):
    base.write_text("datos importantes")

    def sin_teclado(_msg):
        raise EOFError

    monkeypatch.setattr("builtins.input", sin_teclado)
    assert reset_demo.main([], migrate=_sin_preguntar, seed_fn=_sin_preguntar) == 1
    assert base.read_text() == "datos importantes"
    assert "--si" in capsys.readouterr().out


def test_main_enseña_que_va_a_borrar_antes_de_preguntar(base, monkeypatch, capsys):
    base.write_text("x")
    monkeypatch.setattr("builtins.input", lambda _msg: "no")
    reset_demo.main([])
    salida = capsys.readouterr().out
    assert str(base.resolve()) in salida and "BORRAR" in salida


def test_main_con_una_base_que_no_es_sqlite_se_niega_sin_preguntar(monkeypatch, capsys):
    monkeypatch.setenv("DEMETER_DATABASE_URL", "postgresql://usuario:clave@servidor/demeter")
    monkeypatch.setattr("builtins.input", _sin_preguntar)
    assert reset_demo.main(["--si"], migrate=_sin_preguntar, seed_fn=_sin_preguntar) == 1
    assert "SQLite" in capsys.readouterr().out


def test_main_si_fallan_las_migraciones_lo_dice_y_no_siembra(base, capsys):
    def migrar():
        raise reset_demo.ResetError("Han fallado las migraciones (`reflex db migrate`):\nboom")

    assert reset_demo.main(["--si"], migrate=migrar, seed_fn=_sin_preguntar) == 1
    salida = capsys.readouterr().out
    assert "Error" in salida and "boom" in salida and "Listo" not in salida


def test_main_la_primera_vez_sin_base_de_datos_tambien_funciona(base):
    assert not base.exists()
    assert reset_demo.main(["--si"], migrate=_crear_tablas) == 0
    assert base.exists()


# --- --historico (issue #16): 30 días de lecturas después del seed

DATOS_SEED = {"users": 3, "parcels": 3, "sensors": 14, "tanks": 3}


def test_reset_con_historico_lo_carga_despues_del_seed_y_cuenta_las_lecturas(base):
    pasos = []

    def sembrar():
        pasos.append("sembrar")
        return dict(DATOS_SEED)

    def historico(dias):
        pasos.append(("historico", dias))
        return 1234

    creados = reset_demo.reset(
        conexion.database_url(), migrate=lambda: pasos.append("migrar"), seed_fn=sembrar,
        historico_fn=historico, dias_historico=7,
    )
    assert pasos == ["migrar", "sembrar", ("historico", 7)]  # las lecturas necesitan los sensores
    assert creados["lecturas"] == 1234 and creados["sensors"] == 14


def test_reset_sin_historico_no_lo_pide_ni_añade_la_clave(base):
    creados = reset_demo.reset(
        conexion.database_url(), migrate=lambda: None, seed_fn=lambda: dict(DATOS_SEED),
        historico_fn=_sin_preguntar,
    )
    assert "lecturas" not in creados


def test_reset_si_falla_el_historico_lo_explica_y_la_base_queda_sembrada(base):
    def historico(_dias):
        raise RuntimeError("disco lleno")

    with pytest.raises(reset_demo.ResetError) as error:
        reset_demo.reset(
            conexion.database_url(), migrate=_crear_tablas, seed_fn=reset_demo.seed_database,
            historico_fn=historico, dias_historico=30,
        )
    texto = str(error.value)
    assert "disco lleno" in texto and "python -m simulator.historico" in texto
    with Session(conexion.get_engine()) as session:
        assert len(session.exec(select(User)).all()) == 3  # lo anterior se conserva


def test_reset_si_falla_la_migracion_no_se_carga_el_historico(base):
    def migrar():
        raise reset_demo.ResetError("Han fallado las migraciones")

    with pytest.raises(reset_demo.ResetError):
        reset_demo.reset(
            conexion.database_url(), migrate=migrar, seed_fn=_sin_preguntar,
            historico_fn=_sin_preguntar, dias_historico=30,
        )


@pytest.mark.parametrize("argumentos, dias", [(["--historico"], 30), (["--historico", "7"], 7), (["--historico", "1"], 1)])
def test_main_historico_sin_numero_son_30_dias_y_con_numero_los_que_sean(base, capsys, argumentos, dias):
    recibidos = []

    def historico(n):
        recibidos.append(n)
        return 1234567

    assert reset_demo.main(
        ["--si", *argumentos], migrate=_crear_tablas, historico_fn=historico
    ) == 0
    assert recibidos == [dias]
    texto = "1 día" if dias == 1 else f"{dias} días"
    assert f"más {texto} de histórico (1.234.567 lecturas)." in capsys.readouterr().out


def test_main_sin_historico_no_lo_carga_y_el_mensaje_no_cambia(base, capsys):
    assert reset_demo.main(["--si"], migrate=_crear_tablas, historico_fn=_sin_preguntar) == 0
    salida = capsys.readouterr().out
    assert "3 depósitos." in salida and "histórico" not in salida


@pytest.mark.parametrize("dias", ["0", "-5", "91", "1000"])
def test_main_un_numero_de_dias_imposible_se_rechaza_ANTES_de_borrar_nada(base, dias, capsys):
    base.write_text("la base de datos que no se debe tocar")
    with pytest.raises(SystemExit) as salida:
        reset_demo.main(["--si", "--historico", dias], migrate=_sin_preguntar, seed_fn=_sin_preguntar)
    assert salida.value.code == 2 and "--historico" in capsys.readouterr().err
    assert base.read_text() == "la base de datos que no se debe tocar"


def test_main_la_confirmacion_avisa_del_historico(base, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _p: "si")
    reset_demo.main(["--historico", "7"], migrate=_crear_tablas, historico_fn=lambda _n: 0)
    assert "7 días de lecturas" in capsys.readouterr().out


def test_main_si_falla_el_historico_lo_dice_y_no_dice_listo(base, capsys):
    def historico(_dias):
        raise RuntimeError("boom")

    assert reset_demo.main(["--si", "--historico"], migrate=_crear_tablas, historico_fn=historico) == 1
    salida = capsys.readouterr().out
    assert "Error" in salida and "boom" in salida and "Listo" not in salida


def test_main_con_historico_de_verdad_deja_la_base_con_lecturas_y_sensores_con_senal(base, capsys):
    """De punta a punta, sin sustituir nada salvo las migraciones: base nueva, seed y 1 día real."""
    from demeter.models import Sensor, SensorData

    assert reset_demo.main(["--si", "--historico", "1"], migrate=_crear_tablas) == 0
    assert "más 1 día de histórico (20.160 lecturas)." in capsys.readouterr().out  # 14 x 1.440
    with Session(conexion.get_engine()) as session:
        assert len(session.exec(select(SensorData.id)).all()) == 14 * 1440
        assert all(s.last_seen_at is not None for s in session.exec(select(Sensor)))


# --- los pasos siguientes (issue #131)


def test_pasos_siguientes_solo_piden_arrancar_la_app():
    """La finca ya está hecha: ya no hay que lanzar ``finca_demo`` aparte."""
    texto = "\n".join(reset_demo.pasos_siguientes())
    assert "reflex run" in texto and "finca_demo" not in texto


def test_los_comandos_de_los_pasos_existen_de_verdad():
    """Si alguien renombra ``finca_demo`` o el simulador, el texto no puede quedarse mintiendo."""
    import importlib.util

    assert importlib.util.find_spec("demeter.db.finca_demo") is not None
    assert importlib.util.find_spec("simulator.__main__") is not None


def test_main_al_terminar_bien_enseña_los_pasos_siguientes(base, capsys):
    assert reset_demo.main(["--si"], migrate=_crear_tablas) == 0
    salida = capsys.readouterr().out
    assert "reflex run" in salida and "finca_demo" not in salida
    assert salida.index("Listo.") < salida.index("reflex run")  # después del resumen, no antes


def test_main_si_falla_no_enseña_los_pasos_siguientes(base, capsys):
    def migrar():
        raise reset_demo.ResetError("boom")

    assert reset_demo.main(["--si"], migrate=migrar, seed_fn=_sin_preguntar) == 1
    assert "finca_demo" not in capsys.readouterr().out


def test_main_si_se_cancela_no_enseña_los_pasos_siguientes(base, monkeypatch, capsys):
    monkeypatch.setattr("builtins.input", lambda _p: "no")
    assert reset_demo.main([], migrate=_sin_preguntar, seed_fn=_sin_preguntar) == 1
    assert "finca_demo" not in capsys.readouterr().out


# --- la «Parcela por defecto» sale con el despliegue


def test_reset_crea_la_parcela_por_defecto_despues_del_historico_y_con_al_menos_7_dias(base):
    orden = []
    reset_demo.reset(
        conexion.database_url(), migrate=lambda: orden.append("migrar"), seed_fn=lambda: orden.append("seed") or {},
        historico_fn=lambda d: orden.append(f"historico{d}") or 1, parcela_fn=lambda d: orden.append(f"parcela{d}"),
        dias_historico=2,
    )
    assert orden == ["migrar", "seed", "historico2", "parcela7"]


def test_la_parcela_por_defecto_se_crea_de_verdad_dentro_del_grupo_demo(base, monkeypatch):
    from demeter.api.security import hash_password
    from demeter.db import finca_demo

    monkeypatch.setattr(seed, "hash_password", hash_password)  # el login de la API necesita la huella de verdad
    monkeypatch.setattr(reset_demo, "parcela_por_defecto_database", _PARCELA_REAL)
    real = finca_demo.crear_parcela_por_defecto
    monkeypatch.setattr(finca_demo, "crear_parcela_por_defecto", lambda dias: real(dias=1, con_terreno=False))
    assert reset_demo.main(["--si"], migrate=_crear_tablas) == 0
    with Session(conexion.get_engine()) as session:
        parcela = session.exec(select(Parcel).where(Parcel.name == "Parcela por defecto")).one()
        assert parcela.group_id is not None and parcela.is_active
