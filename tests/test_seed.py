"""Pruebas del seed (B3, issue #14) contra una base de datos en memoria."""

import pytest
from sqlmodel import Session, SQLModel, select

from demeter.db import conexion, repositorio as repo, seed
from demeter.models import Group, GroupMember, Parcel, Sensor, Tank, User


@pytest.fixture
def engine(monkeypatch):
    engine = conexion.make_engine("sqlite://")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(conexion, "_engine", engine)
    # bcrypt es lento a propósito; en las pruebas da igual la huella.
    monkeypatch.setattr(seed, "hash_password", lambda _password: "x")
    return engine


def _run(engine) -> dict[str, int]:
    with Session(engine) as session:
        created = seed.seed(session)
        session.commit()
    return created


def test_seed_crea_todo_la_primera_vez(engine):
    assert _run(engine) == {"users": 3, "parcels": 3, "sensors": 14, "tanks": 3}


def test_seed_se_puede_repetir_sin_duplicar(engine):
    _run(engine)
    assert _run(engine) == {"users": 0, "parcels": 0, "sensors": 0, "tanks": 0}
    with Session(engine) as session:
        assert len(session.exec(select(Tank)).all()) == 3


def test_seed_cada_deposito_esta_en_su_finca_y_enlazado_a_su_sensor_de_nivel(engine):
    _run(engine)
    with Session(engine) as session:
        for tank in session.exec(select(Tank)).all():
            sensor = session.get(Sensor, tank.level_sensor_id)
            assert sensor.type == "nivel_deposito"
            assert sensor.parcel_id == tank.parcel_id  # el sensor es de la misma finca


def test_seed_un_deposito_por_finca(engine):
    _run(engine)
    with Session(engine) as session:
        for parcel in session.exec(select(Parcel)).all():
            assert len(session.exec(select(Tank).where(Tank.parcel_id == parcel.id)).all()) == 1


def test_seed_completa_lo_que_falta_en_una_base_de_datos_antigua(engine):
    # Una base de datos sembrada antes de que existieran los depósitos: el seed solo añade estos.
    _run(engine)
    with Session(engine) as session:
        for tank in session.exec(select(Tank)).all():
            session.delete(tank)
        session.commit()
    assert _run(engine) == {"users": 0, "parcels": 0, "sensors": 0, "tanks": 3}


def test_seed_usuarios_verificados(engine):
    _run(engine)
    with Session(engine) as session:
        assert all(u.email_verified for u in session.exec(select(User)).all())


# --- el grupo Demo ---------------------------------------------------------------------
# Sin él, el técnico y el lector no verían ninguna finca: cada finca la ve su dueño o los miembros de su grupo.


def _grupo_demo(session) -> Group:
    return session.exec(select(Group).where(Group.name == seed.GRUPO_DEMO)).one()


def test_seed_crea_el_grupo_demo_con_los_tres_usuarios_cada_uno_con_su_rol(engine):
    _run(engine)
    with Session(engine) as session:
        grupo = _grupo_demo(session)
        assert grupo.created_by == session.exec(select(User).where(User.username == "admin")).one().id
    miembros = {m.username: m.role for m in repo.group_members(grupo.id)}
    assert miembros == {"admin": "admin", "tecnico": "tecnico", "lector": "lector"}


def test_seed_las_tres_fincas_son_del_grupo_demo(engine):
    _run(engine)
    with Session(engine) as session:
        grupo = _grupo_demo(session)
        assert [p.group_id for p in session.exec(select(Parcel)).all()] == [grupo.id] * 3


def test_con_el_seed_cada_usuario_de_prueba_ve_las_tres_fincas_con_su_rol_y_un_extrano_ninguna(engine):
    _run(engine)
    with Session(engine) as session:
        session.add(User(username="extrano", email="e@x.es", password_hash="x", role="lector"))
        session.commit()
    for username, rol in [("admin", "admin"), ("tecnico", "tecnico"), ("lector", "lector")]:
        vistas = repo.visible_parcels(repo.get_user_by_username(username).id)
        assert [(a.role, a.group.name) for a in vistas] == [(rol, "Demo")] * 3
    assert repo.visible_parcels(repo.get_user_by_username("extrano").id) == []


def test_seed_repetido_no_duplica_el_grupo_ni_los_miembros(engine):
    _run(engine)
    _run(engine)
    with Session(engine) as session:
        assert len(session.exec(select(Group)).all()) == 1
        assert len(session.exec(select(GroupMember)).all()) == 3


def test_seed_completa_a_los_miembros_que_faltan_sin_tocar_a_los_que_estan(engine):
    _run(engine)
    with Session(engine) as session:
        grupo = _grupo_demo(session)
        lector = session.exec(select(User).where(User.username == "lector")).one()
        session.delete(session.get(GroupMember, (grupo.id, lector.id)))
        tecnico = session.exec(select(User).where(User.username == "tecnico")).one()
        session.get(GroupMember, (grupo.id, tecnico.id)).role = "lector"  # alguien le bajó el rol: se respeta
        session.commit()
    _run(engine)
    with Session(engine) as session:
        miembros = {m.username: m.role for m in repo.group_members(_grupo_demo(session).id)}
    assert miembros == {"admin": "admin", "tecnico": "lector", "lector": "lector"}


def test_seed_no_cambia_de_grupo_una_finca_que_ya_existia(engine):
    # Una base de datos sembrada antes de los grupos: sus fincas no tienen grupo y el seed solo crea lo que falta.
    _run(engine)
    with Session(engine) as session:
        finca = session.exec(select(Parcel).where(Parcel.name == "Finca La Costa")).one()
        finca.group_id = None
        session.commit()
    _run(engine)
    with Session(engine) as session:
        assert session.exec(select(Parcel).where(Parcel.name == "Finca La Costa")).one().group_id is None


def test_seed_no_se_apropia_de_un_grupo_demo_que_no_creo_el_admin(engine):
    # Una persona cualquiera ha creado un grupo llamado «Demo» antes de que se siembre la base de datos.
    with Session(engine) as session:
        session.add(User(username="pepe", email="pepe@x.es", password_hash="x", role="tecnico"))
        session.commit()
        pepe = session.exec(select(User).where(User.username == "pepe")).one().id
    ajeno = repo.create_group("Demo", pepe)
    _run(engine)
    assert [m.username for m in repo.group_members(ajeno.id)] == ["pepe"]  # los usuarios de prueba no entran ahí
    with Session(engine) as session:
        assert len(session.exec(select(Group)).all()) == 2  # y el seed creó el suyo
