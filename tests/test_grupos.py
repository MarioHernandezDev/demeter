"""Pruebas de los grupos y los permisos por finca (decisiones 39 a 43 de docs/modelo-datos.md).

Todas contra una base de datos en memoria. La regla que se prueba: quién ve cada finca, y con qué rol, se
CALCULA a partir de tres cosas (el rol en la plataforma, el propietario y el grupo), sin guardarlo en ningún
sitio. Si estas pruebas pasan, ``parcel_role`` y ``visible_parcels`` son una fuente de verdad fiable para la API.
"""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, SQLModel, select

from demeter.db import conexion, repositorio as repo
from demeter.models import Group, GroupInvitation, GroupMember, Parcel, User


@pytest.fixture
def db(monkeypatch):
    """Base de datos en memoria con cinco usuarios y NINGUNA finca ni grupo (cada prueba monta lo suyo).

    - ``admin``: administrador de la plataforma.
    - ``ana`` (técnico), ``beto`` y ``cris`` (lectores): cuentas normales.
    - ``baja``: un técnico con la cuenta dada de baja.
    """
    engine = conexion.make_engine("sqlite://")  # en memoria, con claves foráneas activas
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(conexion, "_engine", engine)
    with Session(engine) as session:
        for name, role, active in [
            ("admin", "admin", True), ("ana", "tecnico", True), ("beto", "lector", True),
            ("cris", "lector", True), ("baja", "tecnico", False),
        ]:
            session.add(User(username=name, email=f"{name}@x.es", password_hash="x", role=role, is_active=active))
        session.commit()
    return engine


def uid(nombre: str) -> int:
    return repo.get_user_by_username(nombre).id


def finca(propietario: str, nombre: str = "F", grupo: int | None = None, **extra) -> int:
    """Crea una finca y devuelve su ``id``."""
    return repo.create_parcel(
        uid(propietario), nombre, "Motril", "tomate", 36.0, -3.0, group_id=grupo, **extra
    ).id


def grupo_con(creador: str, **miembros: str) -> int:
    """Un grupo creado por ``creador`` (que queda de admin), con el resto ``nombre=rol``."""
    g = repo.create_group("Coop", uid(creador))
    for nombre, rol in miembros.items():
        repo.add_member(g.id, uid(nombre), rol)
    return g.id


# ---------------------------------------------------------------------------------------
# Quién ve qué: parcel_role
# ---------------------------------------------------------------------------------------


def test_una_finca_personal_solo_la_ve_su_propietario_y_con_control_total(db):
    f = finca("ana")
    assert repo.parcel_role(uid("ana"), f) == "admin"
    assert repo.parcel_role(uid("beto"), f) is None


def test_el_propietario_de_una_finca_personal_manda_aunque_su_rol_en_la_plataforma_sea_lector(db):
    # Es el efecto buscado: una cuenta nueva (lector en la plataforma) es administradora de SU espacio.
    f = finca("beto")
    assert repo.parcel_role(uid("beto"), f) == "admin"


def test_el_admin_de_la_plataforma_es_admin_de_todas_las_fincas(db):
    personal = finca("ana", "Personal")
    g = grupo_con("ana")
    de_grupo = finca("ana", "De grupo", grupo=g)
    assert repo.parcel_role(uid("admin"), personal) == "admin"
    assert repo.parcel_role(uid("admin"), de_grupo) == "admin"  # sin estar en el grupo


def test_en_una_finca_de_grupo_cada_miembro_tiene_su_rol_y_quien_no_esta_no_la_ve(db):
    g = grupo_con("ana", beto="lector")
    f = finca("ana", grupo=g)
    assert repo.parcel_role(uid("ana"), f) == "admin"
    assert repo.parcel_role(uid("beto"), f) == "lector"
    assert repo.parcel_role(uid("cris"), f) is None


def test_el_rol_del_grupo_manda_sobre_el_de_la_plataforma(db):
    # ana es TÉCNICO en la plataforma pero LECTOR en este grupo: aquí solo mira.
    g = grupo_con("beto", ana="lector")
    f = finca("beto", grupo=g)
    assert repo.parcel_role(uid("ana"), f) == "lector"


def test_ser_dueno_de_una_finca_de_grupo_no_da_control_si_ya_no_estas_en_el_grupo(db):
    g = grupo_con("ana", beto="tecnico")
    f = finca("beto", grupo=g)  # la crea beto
    repo.remove_member(g, uid("beto"))
    assert repo.parcel_role(uid("beto"), f) is None


def test_finca_inexistente_y_finca_ajena_dan_lo_mismo_para_que_la_api_conteste_404_en_las_dos(db):
    f = finca("ana")
    assert repo.parcel_role(uid("beto"), f) is None
    assert repo.parcel_role(uid("beto"), 9999) is None
    assert repo.parcel_role(uid("admin"), 9999) is None  # ni el administrador inventa una finca


def test_usuario_inexistente_no_tiene_acceso(db):
    f = finca("ana")
    assert repo.parcel_role(9999, f) is None
    assert repo.visible_parcels(9999) == []


def test_una_cuenta_de_baja_no_tiene_acceso_a_nada(db):
    g = grupo_con("ana", baja="tecnico")
    f = finca("ana", grupo=g)
    assert repo.parcel_role(uid("baja"), f) is None
    assert repo.visible_parcels(uid("baja")) == []
    assert repo.group_role(uid("baja"), g) is None


# ---------------------------------------------------------------------------------------
# Quién ve qué: visible_parcels / visible_parcel_ids / parcel_group
# ---------------------------------------------------------------------------------------


def test_visible_parcels_junta_las_personales_y_las_de_sus_grupos_con_rol_y_grupo(db):
    g = grupo_con("beto", ana="tecnico")
    ajena = finca("beto", "Ajena")  # personal de beto: ana no la ve
    de_grupo = finca("beto", "Del grupo", grupo=g)
    propia = finca("ana", "Propia")
    vistas = repo.visible_parcels(uid("ana"))
    assert [(a.parcel_id, a.role) for a in vistas] == [(de_grupo, "tecnico"), (propia, "admin")]
    assert vistas[0].group == repo.GroupRef(g, "Coop")
    assert vistas[1].group is None  # personal
    assert ajena not in repo.visible_parcel_ids(uid("ana"))


def test_el_admin_de_la_plataforma_ve_todas_con_rol_admin_y_su_grupo(db):
    g = grupo_con("ana")
    personal = finca("ana", "Personal")
    de_grupo = finca("ana", "De grupo", grupo=g)
    vistas = repo.visible_parcels(uid("admin"))
    assert [(a.parcel_id, a.role, a.group is None) for a in vistas] == [
        (personal, "admin", True), (de_grupo, "admin", False)]


def test_visible_parcels_sale_ordenada_por_id(db):
    ids = [finca("ana", f"F{i}") for i in range(4)]
    assert repo.visible_parcel_ids(uid("ana")) == ids


def test_las_fincas_de_baja_solo_salen_si_se_piden_y_solo_entre_las_que_ya_ves(db):
    g = grupo_con("ana", beto="lector")
    activa = finca("ana", "Activa", grupo=g)
    de_baja = finca("ana", "De baja", grupo=g)
    ajena_de_baja = finca("cris", "Ajena de baja")
    repo.set_parcel_active(de_baja, False)
    repo.set_parcel_active(ajena_de_baja, False)
    assert repo.visible_parcel_ids(uid("beto")) == [activa]
    assert repo.visible_parcel_ids(uid("beto"), include_inactive=True) == [activa, de_baja]  # no la de cris


def test_una_persona_sin_fincas_ni_grupos_no_ve_ninguna(db):
    finca("ana")
    assert repo.visible_parcels(uid("cris")) == []


def test_visible_parcels_usa_una_sola_consulta(db):
    g = grupo_con("ana", beto="lector")
    for i in range(5):
        finca("ana", f"G{i}", grupo=g)
    beto = uid("beto")  # antes de empezar a contar
    consultas = []
    event.listen(db, "before_cursor_execute", lambda *a, **k: consultas.append(a[2]))
    assert len(repo.visible_parcels(beto)) == 5
    # una para la cuenta (``_active_user``) y una para las fincas: no una por finca
    assert len(consultas) == 2


def test_parcel_group(db):
    g = grupo_con("ana")
    de_grupo = finca("ana", "De grupo", grupo=g)
    personal = finca("ana", "Personal")
    assert repo.parcel_group(de_grupo) == repo.GroupRef(g, "Coop")
    assert repo.parcel_group(personal) is None
    assert repo.parcel_group(9999) is None


# ---------------------------------------------------------------------------------------
# A quién avisar: destinatarios_de_finca
# ---------------------------------------------------------------------------------------


def nombres(usuarios) -> list[str]:
    return [u.username for u in usuarios]


def test_destinatarios_de_una_finca_de_grupo_son_los_admin_y_tecnicos_del_grupo_no_los_lectores(db):
    g = grupo_con("ana", beto="lector", cris="tecnico")
    f = finca("ana", grupo=g)
    assert nombres(repo.destinatarios_de_finca(f)) == ["ana", "cris"]


def test_destinatarios_de_una_finca_personal_es_su_propietario(db):
    assert nombres(repo.destinatarios_de_finca(finca("beto"))) == ["beto"]  # aunque sea lector en la plataforma


def test_el_admin_de_la_plataforma_no_recibe_los_avisos_de_fincas_que_no_son_suyas(db):
    g = grupo_con("ana")
    assert "admin" not in nombres(repo.destinatarios_de_finca(finca("ana", grupo=g)))
    assert "admin" not in nombres(repo.destinatarios_de_finca(finca("ana", "Personal")))


def test_destinatarios_descarta_las_cuentas_de_baja(db):
    g = grupo_con("ana", baja="tecnico")
    assert nombres(repo.destinatarios_de_finca(finca("ana", grupo=g))) == ["ana"]


def test_destinatarios_de_una_finca_inexistente_es_una_lista_vacia(db):
    assert repo.destinatarios_de_finca(9999) == []


# ---------------------------------------------------------------------------------------
# Grupos y miembros
# ---------------------------------------------------------------------------------------


def test_crear_un_grupo_deja_a_su_creador_como_admin_del_grupo(db):
    g = repo.create_group("  Cooperativa  ", uid("ana"))
    assert g.name == "Cooperativa"  # sin espacios de más
    assert repo.group_role(uid("ana"), g.id) == "admin"
    assert repo.group_members(g.id) == [repo.Membership(uid("ana"), "ana", "admin")]
    assert repo.get_group(g.id) == g


def test_crear_un_grupo_valida_el_nombre_y_el_creador(db):
    for malo in ("", "   ", "x" * 101):
        with pytest.raises(ValueError):
            repo.create_group(malo, uid("ana"))
    with pytest.raises(repo.NotFoundError):
        repo.create_group("Coop", 9999)
    with Session(conexion.get_engine()) as s:
        assert s.exec(select(Group)).all() == []  # ni a medias: no queda ningún grupo huérfano


def test_dos_grupos_pueden_llamarse_igual(db):
    assert repo.create_group("Coop", uid("ana")).id != repo.create_group("Coop", uid("beto")).id


def test_get_group_inexistente_es_none_y_user_groups_lista_con_rol(db):
    assert repo.get_group(9999) is None
    g1 = grupo_con("ana")
    g2 = repo.create_group("Otra", uid("beto")).id
    repo.add_member(g2, uid("ana"), "lector")
    assert [(u.group.id, u.role) for u in repo.user_groups(uid("ana"))] == [(g1, "admin"), (g2, "lector")]
    assert repo.user_groups(uid("cris")) == []


def test_group_role_y_group_members(db):
    g = grupo_con("ana", beto="lector")
    assert repo.group_role(uid("beto"), g) == "lector"
    assert repo.group_role(uid("cris"), g) is None
    assert repo.group_role(uid("beto"), 9999) is None
    assert repo.group_members(g) == [repo.Membership(uid("ana"), "ana", "admin"), repo.Membership(uid("beto"), "beto", "lector")]
    assert repo.group_members(9999) == []


def test_el_admin_de_la_plataforma_no_cuenta_como_miembro_de_un_grupo_al_que_no_pertenece(db):
    assert repo.group_role(uid("admin"), grupo_con("ana")) is None


def test_add_member_errores(db):
    g = grupo_con("ana")
    with pytest.raises(ValueError):
        repo.add_member(g, uid("beto"), "jefe")
    with pytest.raises(repo.NotFoundError):
        repo.add_member(9999, uid("beto"), "lector")
    with pytest.raises(repo.NotFoundError):
        repo.add_member(g, 9999, "lector")
    repo.add_member(g, uid("beto"), "lector")
    with pytest.raises(repo.AlreadyExistsError):
        repo.add_member(g, uid("beto"), "tecnico")  # para cambiar el rol hay otra función
    assert repo.group_role(uid("beto"), g) == "lector"  # el intento no lo cambió


def test_set_member_role_cambia_el_rol(db):
    g = grupo_con("ana", beto="lector")
    assert repo.set_member_role(g, uid("beto"), "tecnico") == repo.Membership(uid("beto"), "beto", "tecnico")
    assert repo.group_role(uid("beto"), g) == "tecnico"
    assert repo.set_member_role(g, uid("beto"), "tecnico").role == "tecnico"  # el mismo rol no es un cambio ni da error
    assert repo.set_member_role(g, uid("cris"), "lector") is None  # no está en el grupo
    with pytest.raises(ValueError):
        repo.set_member_role(g, uid("beto"), "jefe")


def test_el_ultimo_admin_no_se_puede_degradar_ni_sacar(db):
    g = grupo_con("ana", beto="tecnico")
    with pytest.raises(repo.LastAdminError):
        repo.set_member_role(g, uid("ana"), "tecnico")
    with pytest.raises(repo.LastAdminError):
        repo.remove_member(g, uid("ana"))
    assert repo.group_role(uid("ana"), g) == "admin"  # no se tocó nada


def test_con_otro_admin_el_primero_si_puede_irse_o_bajar_pero_el_segundo_ya_no(db):
    g = grupo_con("ana", beto="admin", cris="lector")
    assert repo.set_member_role(g, uid("ana"), "lector").role == "lector"  # quedan beto: bien
    with pytest.raises(repo.LastAdminError):
        repo.remove_member(g, uid("beto"))  # ahora beto es el último
    repo.set_member_role(g, uid("ana"), "admin")
    assert repo.remove_member(g, uid("beto")) is True


def test_sacar_a_quien_no_esta_devuelve_false_y_a_un_lector_no_da_problema(db):
    g = grupo_con("ana", beto="lector")
    assert repo.remove_member(g, uid("cris")) is False
    assert repo.remove_member(g, uid("beto")) is True
    assert repo.group_role(uid("beto"), g) is None


def test_el_error_del_ultimo_admin_es_un_in_use_error_para_que_la_api_lo_traduzca_igual(db):
    assert issubclass(repo.LastAdminError, repo.InUseError)


def test_sacar_a_alguien_del_grupo_no_toca_sus_fincas(db):
    g = grupo_con("ana", beto="tecnico")
    f = finca("beto", grupo=g)
    repo.remove_member(g, uid("beto"))
    assert repo.parcel_role(uid("ana"), f) == "admin"  # la finca sigue en el grupo
    assert repo.get_parcel(f) is not None


# ---------------------------------------------------------------------------------------
# Fincas en grupos: crear, nombre único por ámbito, reactivar
# ---------------------------------------------------------------------------------------


def test_create_parcel_en_un_grupo_que_no_existe_lanza_not_found_y_no_crea_nada(db):
    with pytest.raises(repo.NotFoundError):
        finca("ana", grupo=9999)
    with Session(conexion.get_engine()) as s:
        assert s.exec(select(Parcel)).all() == []


def test_el_nombre_es_unico_dentro_del_grupo_sea_quien_sea_el_propietario(db):
    g = grupo_con("ana", beto="tecnico")
    finca("ana", "Huerta", grupo=g)
    with pytest.raises(repo.AlreadyExistsError, match="en este grupo"):
        finca("beto", "  huerta ", grupo=g)  # otro propietario, mismo grupo, sin distinguir mayúsculas


def test_el_mismo_nombre_vale_en_otro_grupo_y_entre_un_grupo_y_el_espacio_personal(db):
    g1 = grupo_con("ana")
    g2 = repo.create_group("Otra", uid("ana")).id
    finca("ana", "Huerta", grupo=g1)
    finca("ana", "Huerta", grupo=g2)
    finca("ana", "Huerta")  # personal
    with pytest.raises(repo.AlreadyExistsError, match="en tu espacio"):
        finca("ana", "Huerta")  # segunda personal de la misma persona


def test_dos_personas_pueden_tener_cada_una_su_finca_personal_con_el_mismo_nombre(db):
    finca("ana", "Huerta")
    finca("beto", "Huerta")


def test_una_finca_de_baja_libera_su_nombre_en_el_grupo(db):
    g = grupo_con("ana")
    vieja = finca("ana", "Huerta", grupo=g)
    repo.set_parcel_active(vieja, False)
    finca("ana", "Huerta", grupo=g)


def test_reactivar_comprueba_el_nombre_en_el_ambito_de_la_finca(db):
    g = grupo_con("ana", beto="tecnico")
    vieja = finca("ana", "Huerta", grupo=g)
    repo.set_parcel_active(vieja, False)
    finca("beto", "Huerta", grupo=g)  # otro miembro ocupa el nombre
    with pytest.raises(repo.AlreadyExistsError):
        repo.set_parcel_active(vieja, True)
    assert repo.get_parcel(vieja) is not None and repo.parcel_role(uid("ana"), vieja) == "admin"
    assert [a.parcel_id for a in repo.visible_parcels(uid("ana"), include_inactive=True)].count(vieja) == 1


# ---------------------------------------------------------------------------------------
# Borrar usuarios
# ---------------------------------------------------------------------------------------


def test_borrar_un_usuario_lo_saca_de_sus_grupos(db):
    g = grupo_con("ana", beto="lector")
    assert repo.delete_user(uid("beto")) is True
    assert [m.username for m in repo.group_members(g)] == ["ana"]


def test_no_se_borra_al_ultimo_admin_de_un_grupo_y_no_se_toca_nada(db):
    g = grupo_con("ana", beto="tecnico")
    with pytest.raises(repo.LastAdminError):
        repo.delete_user(uid("ana"))
    assert repo.get_user_by_username("ana") is not None
    assert repo.group_role(uid("ana"), g) == "admin"


def test_si_queda_otro_admin_el_que_no_creo_el_grupo_se_puede_borrar(db):
    g = grupo_con("beto", ana="admin")  # beto lo crea; ana es admin como él
    assert repo.delete_user(uid("ana")) is True
    assert [m.username for m in repo.group_members(g)] == ["beto"]


def test_no_se_borra_a_quien_creo_un_grupo_aunque_ya_no_sea_su_admin(db):
    g = grupo_con("ana", beto="admin")
    repo.set_member_role(g, uid("ana"), "lector")
    with pytest.raises(repo.InUseError, match="grupo"):
        repo.delete_user(uid("ana"))
    assert repo.get_user_by_username("ana") is not None
    assert repo.group_role(uid("ana"), g) == "lector"  # y no le ha quitado de nada


# ---------------------------------------------------------------------------------------
# Invitaciones: código de un solo uso para entrar en un grupo
# ---------------------------------------------------------------------------------------


def test_crear_una_invitacion_da_un_codigo_largo_el_rol_y_una_semana_de_vida(db):
    g = grupo_con("ana")
    inv = repo.create_invitation(g, uid("ana"), "tecnico", email="  BETO@x.es ")
    assert len(inv.code) >= 20 and inv.role == "tecnico"
    assert inv.email == "beto@x.es"  # se guarda en minúsculas y sin espacios
    assert inv.expires_at - inv.created_at == timedelta(days=repo.INVITATION_DAYS)
    assert repo.create_invitation(g, uid("ana"), "lector").code != inv.code  # códigos distintos


def test_crear_una_invitacion_valida_el_rol_y_el_grupo(db):
    g = grupo_con("ana")
    with pytest.raises(ValueError):
        repo.create_invitation(g, uid("ana"), "jefe")
    with pytest.raises(repo.NotFoundError):
        repo.create_invitation(9999, uid("ana"), "lector")


def test_group_invitations_solo_lista_las_vigentes_y_las_mas_nuevas_primero(db):
    g = grupo_con("ana", beto="lector")
    vieja = repo.create_invitation(g, uid("ana"), "lector")
    gastada = repo.create_invitation(g, uid("ana"), "lector")
    anulada = repo.create_invitation(g, uid("ana"), "lector")
    caducada = repo.create_invitation(g, uid("ana"), "lector", days=-1)
    nueva = repo.create_invitation(g, uid("ana"), "tecnico")
    repo.accept_invitation(gastada.code, uid("cris"))
    assert repo.revoke_invitation(g, anulada.id) is True
    ids = [i.id for i in repo.group_invitations(g)]
    assert ids == [nueva.id, vieja.id]
    assert caducada.id not in ids and gastada.id not in ids and anulada.id not in ids


def test_anular_una_invitacion_solo_funciona_una_vez_y_solo_en_su_grupo(db):
    g = grupo_con("ana")
    otro = repo.create_group("Otro", uid("beto")).id
    inv = repo.create_invitation(g, uid("ana"), "lector")
    assert repo.revoke_invitation(otro, inv.id) is False  # es de otro grupo: no se toca
    assert [i.id for i in repo.group_invitations(g)] == [inv.id]
    assert repo.revoke_invitation(g, inv.id) is True
    assert repo.revoke_invitation(g, inv.id) is False  # ya no estaba vigente
    assert repo.revoke_invitation(g, 9999) is False


def test_aceptar_mete_a_la_persona_en_el_grupo_con_el_rol_de_la_invitacion(db):
    g = grupo_con("ana")
    inv = repo.create_invitation(g, uid("ana"), "tecnico")
    grupo, rol = repo.accept_invitation(inv.code, uid("cris"))
    assert (grupo.id, grupo.name, rol) == (g, "Coop", "tecnico")
    assert repo.group_role(uid("cris"), g) == "tecnico"
    assert repo.group_invitations(g) == []  # se ha gastado


def test_el_codigo_vale_una_sola_vez(db):
    g = grupo_con("ana")
    inv = repo.create_invitation(g, uid("ana"), "lector")
    repo.accept_invitation(inv.code, uid("beto"))
    with pytest.raises(repo.NotFoundError):
        repo.accept_invitation(inv.code, uid("cris"))
    assert repo.group_role(uid("cris"), g) is None


def test_el_codigo_sigue_gastado_aunque_se_borre_la_cuenta_de_quien_lo_acepto(db):
    # Regresión: accepted_by es ON DELETE SET NULL; si «gastada» se mirara ahí, borrar a quien entró reactivaría el código.
    g = grupo_con("ana")
    inv = repo.create_invitation(g, uid("ana"), "lector")
    repo.accept_invitation(inv.code, uid("beto"))
    repo.delete_user(uid("beto"))
    with Session(db) as s:
        fila = s.exec(select(GroupInvitation)).one()
        assert fila.accepted_by is None and fila.accepted_at is not None  # la FK sí se puso a NULL
    assert repo.group_invitations(g) == []
    with pytest.raises(repo.NotFoundError):
        repo.accept_invitation(inv.code, uid("cris"))


def test_una_invitacion_atada_a_un_correo_solo_la_acepta_esa_cuenta_y_no_se_gasta_si_falla(db):
    g = grupo_con("ana")
    inv = repo.create_invitation(g, uid("ana"), "lector", email="BETO@x.es")
    with pytest.raises(repo.NotFoundError):
        repo.accept_invitation(inv.code, uid("cris"))
    assert [i.id for i in repo.group_invitations(g)] == [inv.id]  # sigue vigente
    repo.accept_invitation(inv.code, uid("beto"))  # el correo se compara sin mayúsculas
    assert repo.group_role(uid("beto"), g) == "lector"


def test_aceptar_una_invitacion_a_un_grupo_donde_ya_estas_da_error_y_no_la_gasta(db):
    g = grupo_con("ana", beto="lector")
    inv = repo.create_invitation(g, uid("ana"), "tecnico")
    with pytest.raises(repo.AlreadyExistsError):
        repo.accept_invitation(inv.code, uid("beto"))
    assert repo.group_role(uid("beto"), g) == "lector"  # el rol no cambia
    assert [i.id for i in repo.group_invitations(g)] == [inv.id]


@pytest.mark.parametrize("caso", ["caducada", "anulada", "inexistente", "cuenta de baja"])
def test_un_codigo_no_valido_siempre_da_el_mismo_error(db, caso):
    g = grupo_con("ana")
    if caso == "caducada":
        codigo, quien = repo.create_invitation(g, uid("ana"), "lector", days=-1).code, "cris"
    elif caso == "anulada":
        inv = repo.create_invitation(g, uid("ana"), "lector")
        repo.revoke_invitation(g, inv.id)
        codigo, quien = inv.code, "cris"
    elif caso == "inexistente":
        codigo, quien = "no-existe", "cris"
    else:
        codigo, quien = repo.create_invitation(g, uid("ana"), "lector").code, "baja"
    with pytest.raises(repo.NotFoundError, match="Invitación no válida"):
        repo.accept_invitation(codigo, uid(quien))
    assert repo.group_role(uid(quien), g) is None


# ---------------------------------------------------------------------------------------
# Lo que impone la base de datos por sí sola
# ---------------------------------------------------------------------------------------


def test_la_base_de_datos_rechaza_un_rol_de_grupo_que_no_existe(db):
    g = grupo_con("ana")
    with Session(db) as s, pytest.raises(IntegrityError):
        s.add(GroupMember(group_id=g, user_id=uid("beto"), role="jefe"))
        s.commit()


def test_la_base_de_datos_rechaza_meter_dos_veces_a_la_misma_persona_en_un_grupo(db):
    g = grupo_con("ana", beto="lector")
    with Session(db) as s, pytest.raises(IntegrityError):
        s.add(GroupMember(group_id=g, user_id=uid("beto"), role="tecnico"))
        s.commit()


def test_la_base_de_datos_rechaza_miembros_de_un_grupo_o_un_usuario_que_no_existen(db):
    g = grupo_con("ana")
    for group_id, user_id in [(9999, uid("beto")), (g, 9999)]:
        with Session(db) as s, pytest.raises(IntegrityError):
            s.add(GroupMember(group_id=group_id, user_id=user_id, role="lector"))
            s.commit()


def test_la_base_de_datos_no_deja_borrar_un_grupo_con_fincas_ni_con_miembros(db):
    g = grupo_con("ana", beto="lector")
    finca("ana", grupo=g)
    with Session(db) as s, pytest.raises(IntegrityError):
        s.delete(s.get(Group, g))
        s.commit()
    # tampoco uno que solo tiene miembros
    g2 = grupo_con("beto")
    with Session(db) as s, pytest.raises(IntegrityError):
        s.delete(s.get(Group, g2))
        s.commit()


def test_la_base_de_datos_rechaza_una_finca_en_un_grupo_que_no_existe(db):
    with Session(db) as s, pytest.raises(IntegrityError):
        s.add(Parcel(owner_id=uid("ana"), group_id=9999, name="F", location="M", crop="c", latitude=0, longitude=0))
        s.commit()


def _invitacion_directa(session, grupo, creador, codigo="abc", rol="lector", **extra):
    ahora = datetime.now(timezone.utc)
    fila = GroupInvitation(group_id=grupo, code=codigo, role=rol, created_by=creador, created_at=ahora,
                           expires_at=ahora + timedelta(days=1), **extra)
    session.add(fila)
    session.commit()
    return fila


def test_la_base_de_datos_rechaza_dos_invitaciones_con_el_mismo_codigo(db):
    g = grupo_con("ana")
    with Session(db) as s:
        _invitacion_directa(s, g, uid("ana"), "mismo")
        with pytest.raises(IntegrityError):
            _invitacion_directa(s, g, uid("ana"), "mismo")


def test_la_base_de_datos_rechaza_una_invitacion_con_un_rol_que_no_existe(db):
    g = grupo_con("ana")
    with Session(db) as s, pytest.raises(IntegrityError):
        _invitacion_directa(s, g, uid("ana"), rol="jefe")


def test_la_base_de_datos_rechaza_una_invitacion_a_un_grupo_o_de_un_usuario_que_no_existen(db):
    g = grupo_con("ana")
    with Session(db) as s, pytest.raises(IntegrityError):
        _invitacion_directa(s, 9999, uid("ana"))
    with Session(db) as s, pytest.raises(IntegrityError):
        _invitacion_directa(s, g, 9999)


def test_no_se_borra_un_grupo_con_invitaciones_y_borrar_a_quien_invito_borra_sus_invitaciones(db):
    g = grupo_con("ana")
    repo.create_invitation(g, uid("beto"), "lector")  # creada por un usuario que no es miembro (la API lo impide)
    with Session(db) as s:
        with pytest.raises(IntegrityError):
            s.exec(Group.__table__.delete().where(Group.id == g))  # RESTRICT: el grupo tiene invitaciones
            s.commit()
    repo.delete_user(uid("beto"))  # created_by es CASCADE: sus invitaciones se van con él
    assert repo.group_invitations(g) == []


# ---------------------------------------------------------------------------------------
# Pasar una finca personal a un grupo: set_parcel_group
# ---------------------------------------------------------------------------------------


def test_set_parcel_group_pasa_la_finca_al_grupo_sin_cambiar_el_dueno(db):
    g = grupo_con("ana", cris="lector")
    f = finca("ana", "Mía")
    assert repo.parcel_role(uid("cris"), f) is None  # personal: solo la ve su dueña
    movida = repo.set_parcel_group(f, g)
    assert movida.name == "Mía" and repo.parcel_group(f).id == g and repo.parcel_owner(f) == uid("ana")
    assert repo.parcel_role(uid("cris"), f) == "lector" and repo.parcel_role(uid("ana"), f) == "admin"


def test_set_parcel_group_solo_va_en_un_sentido_y_valida(db):
    g, g2 = grupo_con("ana"), repo.create_group("Otra", uid("ana")).id
    en_grupo = finca("ana", "Del grupo", grupo=g)
    with pytest.raises(ValueError):
        repo.set_parcel_group(en_grupo, g2)  # ya es de un grupo
    assert repo.set_parcel_group(9999, g) is None  # finca inexistente
    with pytest.raises(repo.NotFoundError):
        repo.set_parcel_group(finca("ana", "Suelta"), 9999)  # grupo inexistente


def test_set_parcel_group_respeta_el_nombre_unico_del_grupo_y_las_de_baja_no_lo_ocupan(db):
    g = grupo_con("ana")
    finca("ana", "Huerta", grupo=g)
    repetida = finca("ana", "  huerta ")
    with pytest.raises(repo.AlreadyExistsError):
        repo.set_parcel_group(repetida, g)
    repo.set_parcel_active(repetida, False)  # de baja no ocupa nombre
    assert repo.set_parcel_group(repetida, g).name == "huerta"


def test_set_parcel_group_de_una_finca_de_baja_la_mueve_y_al_reactivarla_se_comprueba_el_nombre(db):
    g = grupo_con("ana")
    finca("ana", "Huerta", grupo=g)
    baja = finca("ana", "Huerta")  # personal: el mismo nombre en otro ámbito no choca
    repo.set_parcel_active(baja, False)
    assert repo.set_parcel_group(baja, g).name == "Huerta"  # de baja no ocupa nombre: se mueve
    with pytest.raises(repo.AlreadyExistsError):
        repo.set_parcel_active(baja, True)  # ahora sí hay otra activa igual en el grupo
    assert repo.get_parcel(baja).is_active is False  # y no ha cambiado nada


def test_visible_parcels_marca_es_propietario_solo_en_las_fincas_creadas_por_quien_pregunta(db):
    g = grupo_con("ana", beto="tecnico")
    suya = finca("ana", "Suya")  # personal de ana
    de_beto = finca("beto", "De beto", grupo=g)  # del grupo, creada por beto
    ajena = finca("cris", "Ajena")  # personal de cris
    ana = {a.parcel_id: a.es_propietario for a in repo.visible_parcels(uid("ana"))}
    assert ana == {suya: True, de_beto: False}
    beto = {a.parcel_id: a.es_propietario for a in repo.visible_parcels(uid("beto"))}
    assert beto == {de_beto: True}  # beto es admin/técnico del grupo, pero la de ana es personal y no la ve
    admin = {a.parcel_id: a.es_propietario for a in repo.visible_parcels(uid("admin"))}
    assert {suya, de_beto, ajena} <= set(admin)  # el admin de la plataforma las ve todas…
    assert not any(admin[p] for p in (suya, de_beto, ajena))  # …pero no es propietario de ninguna

