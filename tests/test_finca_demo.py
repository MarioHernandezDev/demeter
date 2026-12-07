"""«Finca Los Cerros»: la finca de demostración se crea completa, una sola vez y sin tocar las demás.

Se prueba contra la API real en una BD en memoria con el seed (``api_db``), con un día de histórico para ir deprisa.
"""

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

from demeter.api import schemas
from demeter.api.app import api
from demeter.db import finca_demo as fd
from demeter.services.irrigation import point_in_polygon

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)
CLAVE = "demo-ingest-key"


class ApiDePrueba:
    """Lo mismo que ``HttpApi``, pero contra la API en memoria."""

    def pedir(self, metodo, ruta, cuerpo=None, cabeceras=None):
        r = client.request(metodo, ruta, json=cuerpo, headers=cabeceras or {})
        try:
            return r.status_code, r.json()
        except ValueError:
            return r.status_code, None


def crear(usuario="admin", clave=CLAVE, **kw):
    kw.setdefault("dias", 1)
    kw.setdefault("con_terreno", False)  # el relieve del IGN necesita internet
    return fd.crear_finca(ApiDePrueba(), fd.cargar_datos(), usuario, "demo1234", clave, **kw)


def auth_de(usuario):
    r = client.post("/api/auth/login", json={"username": usuario, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def admin():
    return auth_de("admin")


# ---------------------------------------------------------------- los datos


def test_los_datos_estan_completos_y_dentro_de_la_finca():
    d = fd.cargar_datos()
    contorno = schemas.Polygon.model_validate(d["contorno"])
    assert d["nombre"] == "Finca Los Cerros" and d["cultivo"] == "aguacate" and d["agua"] == "deposito"
    assert len(d["arboles"]["puntos"]) == 222
    assert [t["tipo"] for t in d["tuberias"]].count("principal") == 1 and [t["tipo"] for t in d["tuberias"]].count("lateral") == 6
    assert [s["tipo"] for s in d["sensores"]] == ["humedad_suelo", "humedad_suelo", "temperatura", "humedad_ambiente", "nivel_deposito"]
    assert d["deposito"]["sensor_de_nivel"] in {s["tipo"] for s in d["sensores"]} and d["deposito"]["litros"] == 40000
    for x, y in d["arboles"]["puntos"]:
        assert point_in_polygon(x, y, contorno)
    for z in d["zonas"]:
        assert all(point_in_polygon(x, y, contorno) for x, y in z["contorno"]["coordinates"][0][:-1]), z["nombre"]
    for t in d["tuberias"]:
        assert all(point_in_polygon(x, y, contorno) for x, y in t["puntos"])
    for s in d["sensores"]:
        assert point_in_polygon(s["lon"], s["lat"], contorno)


# ---------------------------------------------------------------- el histórico


def test_el_historico_es_de_un_minuto_ordenado_reproducible_y_dentro_del_rango():
    fin = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
    a = list(fd.lecturas("h004", "humedad_suelo", 1, 7, fin))
    assert len(a) == 1440 and a[-1][0] == fin
    assert all(x[0] < y[0] for x, y in zip(a, a[1:]))
    assert a == list(fd.lecturas("h004", "humedad_suelo", 1, 7, fin))  # misma semilla, misma historia
    assert a != list(fd.lecturas("h004", "humedad_suelo", 1, 8, fin))
    assert all(0 <= v <= 100 for _, v in a)
    t = [v for _, v in fd.lecturas("t004", "temperatura", 2, 7, fin)]
    assert -50 <= min(t) and max(t) <= 100 and max(t) - min(t) > 4  # hay día y noche


# ---------------------------------------------------------------- crear la finca


def test_crea_la_finca_completa():
    antes = len(client.get("/api/parcels", headers=admin()).json())
    r = crear()
    assert not r.ya_existia and r.arboles == 222 and r.tuberias == 7 and r.zonas == 2
    assert sorted(r.sensores) == ["a004", "d004", "h004", "h005", "t004"]  # los siguientes a los del seed
    assert r.lecturas == 5 * 1440
    h = admin()
    fincas = client.get("/api/parcels", headers=h).json()
    assert len(fincas) == antes + 1
    finca = next(p for p in fincas if p["name"] == "Finca Los Cerros")
    assert finca["location"] == "Salobreña" and finca["crop"] == "aguacate" and 9500 < finca["area_m2"] < 9700
    assert finca["water_source"] == "deposito"
    elementos = client.get(f"/api/parcels/{finca['id']}/elementos", headers=h).json()
    elementos = elementos.get("elementos", elementos) if isinstance(elementos, dict) else elementos
    tipos = [e["type"] for e in elementos]
    assert tipos.count("tree") == 222 and tipos.count("pipe") == 7
    agua = client.get(f"/api/parcels/{finca['id']}/water", headers=h).json()
    assert [(t["name"], t["capacity_l"], t["level_sensor_id"]) for t in agua["tanks"]] == [("Balsa de riego", 40000, "d004")]
    zonas = client.get(f"/api/parcels/{finca['id']}/zonas", headers=h).json()
    assert sorted(z["name"] for z in zonas) == ["Sector norte", "Sector sur"]


def test_no_abre_alertas_ni_toca_las_otras_fincas():
    h = admin()
    alertas = client.get("/api/alerts?limit=500", headers=h).json()
    sensores_seed = {p["id"]: [s["id"] for s in client.get(f"/api/parcels/{p['id']}/sensors", headers=h).json()]
                     for p in client.get("/api/parcels", headers=h).json()}
    crear()
    assert client.get("/api/alerts?limit=500", headers=h).json() == alertas  # el histórico nunca abre alertas
    for pid, ids in sensores_seed.items():
        assert [s["id"] for s in client.get(f"/api/parcels/{pid}/sensors", headers=h).json()] == ids


def test_la_app_del_movil_la_ve_con_sus_sensores():
    crear()
    fincas = {p["name"]: p for p in client.get("/api/ingest/sensors", headers={"X-API-Key": CLAVE, **admin()}).json()["parcels"]}
    assert sorted(s["id"] for s in fincas["Finca Los Cerros"]["sensors"]) == ["a004", "d004", "h004", "h005", "t004"]
    assert "Finca La Costa" in fincas  # y las del seed siguen ahí


def test_no_duplica_si_ya_existe():
    primera = crear()
    n = len(client.get("/api/parcels", headers=admin()).json())
    segunda = crear()
    assert segunda.ya_existia and segunda.id_finca == primera.id_finca and not segunda.sensores
    assert len(client.get("/api/parcels", headers=admin()).json()) == n


# ---------------------------------------------------------------- cuando algo falla


def test_con_la_clave_de_ingesta_mala_deja_la_finca_de_baja_y_se_puede_repetir():
    with pytest.raises(fd.ErrorFinca, match="clave de ingesta"):
        crear(clave="otra-clave")
    assert "Finca Los Cerros" not in [p["name"] for p in client.get("/api/parcels", headers=admin()).json()]
    r = crear()  # el nombre quedó libre
    assert r.lecturas == 5 * 1440


def visibles(usuario):
    return [p["name"] for p in client.get("/api/parcels", headers=auth_de(usuario)).json()]


def test_la_finca_nace_en_el_grupo_demo_y_la_ven_el_tecnico_y_el_lector():
    r = crear()
    assert r.grupo == "Demo" and r.avisos == []
    for usuario in ("admin", "tecnico", "lector"):
        assert "Finca Los Cerros" in visibles(usuario)
    mia = next(p for p in client.get("/api/parcels", headers=auth_de("lector")).json() if p["name"] == "Finca Los Cerros")
    assert mia["grupo_nombre"] == "Demo" and mia["mi_rol"] == "lector" and mia["puede_editar"] is False


def test_un_lector_no_puede_crearla():
    with pytest.raises(fd.ErrorFinca, match="403"):
        crear(usuario="lector")
    assert "Finca Los Cerros" not in [p["name"] for p in client.get("/api/parcels", headers=admin()).json()]


def test_si_la_cuenta_no_esta_en_el_grupo_demo_la_finca_es_personal_y_lo_avisa():
    # Se saca al técnico del grupo: ya no hay un «Demo» donde pueda crear, y lo suyo es personal.
    from demeter.db import repositorio as repo

    tecnico = repo.get_user_by_username("tecnico").id
    (demo,) = [g.group.id for g in repo.user_groups(tecnico) if g.group.name == "Demo"]
    repo.remove_member(demo, tecnico)
    r = crear(usuario="tecnico")
    assert r.grupo is None and any("personal" in a for a in r.avisos)
    assert "Finca Los Cerros" in visibles("tecnico")
    assert "Finca Los Cerros" not in visibles("lector")


def test_el_nombre_del_grupo_coincide_con_el_del_seed():
    from demeter.db import seed

    assert fd.GRUPO_DEMO == seed.GRUPO_DEMO


def test_con_una_contrasena_mala_lo_dice():
    with pytest.raises(fd.ErrorFinca, match="No se puede entrar"):
        fd.crear_finca(ApiDePrueba(), fd.cargar_datos(), "admin", "mal", CLAVE, dias=1, con_terreno=False)


def test_sin_relieve_la_finca_se_crea_y_avisa(monkeypatch):
    from demeter.gemelo import servicio

    def sin_internet(*a, **k):
        raise servicio.ServicioIGN("sin conexión con el IGN")

    monkeypatch.setattr(servicio, "construir_gemelo", sin_internet)
    r = crear(con_terreno=True, con_historico=False)
    assert r.arboles == 222 and any("gemelo 3D" in a for a in r.avisos)


def test_la_parcela_por_defecto_son_los_mismos_datos_con_otro_nombre():
    """«Parcela por defecto» es Los Cerros con el nombre que ve quien entra por primera vez."""
    por_defecto = fd.cargar_datos(fd.FINCAS["parcela_por_defecto"])
    los_cerros = fd.cargar_datos(fd.FINCAS["los_cerros"])
    assert por_defecto["nombre"] == "Parcela por defecto"
    assert {k: v for k, v in por_defecto.items() if k != "nombre"} == {k: v for k, v in los_cerros.items() if k != "nombre"}


def test_la_finca_sale_con_ingresos_y_gastos_de_ejemplo_sin_fechas_futuras():
    from datetime import date

    movs = fd.movimientos_de_ejemplo(date(2026, 12, 7))
    assert len(movs) >= 8 and {m["kind"] for m in movs} == {"income", "expense"}
    assert all(m["occurred_on"] <= "2026-12-07" for m in movs)
    assert {m["category"] for m in movs} >= {"agua", "venta"}
    r = crear()
    h = auth_de("admin")
    guardados = client.get(f"/api/parcels/{r.id_finca}/transactions", headers=h).json()
    assert len(guardados) == len(fd.movimientos_de_ejemplo())
