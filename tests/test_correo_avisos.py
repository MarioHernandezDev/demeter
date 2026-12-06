"""Plantillas de correo con el diseño de la app y avisos por correo de las alertas."""

import email
import re
from email import policy

import pytest
from fastapi.testclient import TestClient

from demeter.api import routes
from demeter.api import schemas as s
from demeter.api.app import api
from demeter.db import conexion, repositorio as repo
from demeter.models import User
from demeter.services import avisos_correo, correo, correo_html
from demeter.services.avisos_correo import AlertaNueva
from demeter.services.correo_html import AlertaCorreo
from tests.conftest import al_grupo_demo

client = TestClient(api)
pytestmark = pytest.mark.usefixtures("api_db")


@pytest.fixture(autouse=True)
def _limpio(monkeypatch):
    avisos_correo.limpiar()
    for nombre in ("DEMETER_ALERT_EMAILS", "DEMETER_ALERT_EMAIL_COOLDOWN_MIN"):
        monkeypatch.delenv(nombre, raising=False)
    yield
    avisos_correo.limpiar()


@pytest.fixture
def smtp(monkeypatch):
    """SMTP «configurado» pero sin salir de verdad: cada envío queda en ``enviados``."""
    monkeypatch.setenv("DEMETER_SMTP_HOST", "smtp.prueba.local")
    enviados = []

    def falso(to, subject, body, raise_errors=False, html=None):
        enviados.append((to, subject, body, html))
        return True

    monkeypatch.setattr(correo, "send", falso)
    return enviados


def _nueva(sensor="h001", tipo="LOW", msg="19 % por debajo del umbral (25 %)"):
    return AlertaNueva(sensor, tipo, msg)


def _usuario(username, email_, role="tecnico", verificado=True, activo=True):
    with conexion.open_session() as session:
        session.add(User(username=username, email=email_, email_verified=verificado, is_active=activo,
                         password_hash="x", role=role))
        session.commit()


# ---------------------------------------------------------------- plantillas

def test_plantilla_de_cuenta_lleva_logo_boton_enlace_y_texto():
    url = "https://demeter.example.org/verificar?token=abc"
    p = correo_html.verificacion("ana", url)
    assert p.asunto == "Verifica tu correo en Demeter"
    assert "cid:logo" in p.html and f'href="{url}"' in p.html and "Verificar mi correo" in p.html
    assert "#b33a12" in p.html  # el terracota del tema
    assert url in p.texto and "Hola ana," in p.texto and "<" not in p.texto


def test_las_plantillas_escapan_el_html_de_los_nombres():
    p = correo_html.verificacion('<script>alert(1)</script>', "https://x.es/?a=1&b=2")
    assert "<script>" not in p.html and "&lt;script&gt;" in p.html
    assert "a=1&amp;b=2" in p.html
    fincas = {"<b>Finca</b>": [AlertaCorreo("<i>Bancal</i>", "h001", "LOW", "x < y")]}
    html = correo_html.avisos(fincas, "https://x.es").html
    assert "<b>Finca</b>" not in html and "<i>Bancal</i>" not in html and "x &lt; y" in html


@pytest.mark.parametrize("fabrica,asunto", [
    (lambda: correo_html.cambio_correo("ana", "https://x.es/c"), "Confirma tu nuevo correo en Demeter"),
    (lambda: correo_html.restablecer("ana", "https://x.es/r"), "Restablece tu contraseña de Demeter"),
    (lambda: correo_html.prueba("https://x.es"), "Prueba de correo de Demeter"),
])
def test_resto_de_plantillas_de_cuenta(fabrica, asunto):
    p = fabrica()
    assert p.asunto == asunto and "cid:logo" in p.html and p.html.startswith("<!doctype html>")


def test_asunto_y_cuerpo_de_los_avisos_segun_cuantos_hay():
    una = correo_html.avisos({"La Costa": [AlertaCorreo("Bancal 3", "h001", "LOW", "bajo")]}, "https://x.es")
    assert una.asunto == "Demeter: Bancal 3 en La Costa necesita atención"
    varias = correo_html.avisos({"La Costa": [AlertaCorreo("A", "t1", "HIGH", "alto"),
                                              AlertaCorreo("B", "t2", "OFFLINE", "sin datos")]}, "https://x.es")
    assert varias.asunto == "Demeter: 2 avisos en La Costa"
    assert "[Alto]" in varias.texto and "[Sin señal]" in varias.texto
    dos_fincas = correo_html.avisos({"A": [AlertaCorreo("s", "t1", "LOW", "m")],
                                     "B": [AlertaCorreo("s", "t2", "LOW", "m")]}, "https://x.es")
    assert dos_fincas.asunto == "Demeter: 2 avisos en 2 fincas"
    with pytest.raises(ValueError):
        correo_html.avisos({}, "https://x.es")


# ---------------------------------------------------------------- el mensaje SMTP

def test_send_con_html_arma_multipart_con_logo_incrustado(monkeypatch):
    monkeypatch.setenv("DEMETER_SMTP_HOST", "smtp.prueba.local")
    monkeypatch.setenv("DEMETER_SMTP_USER", "app@correo.es")
    capturado = []

    class SMTPFalso:
        def __init__(self, *a, **k): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def starttls(self): pass
        def login(self, *a): pass
        def send_message(self, m): capturado.append(m)

    monkeypatch.setattr(correo.smtplib, "SMTP", SMTPFalso)
    p = correo_html.prueba("https://x.es")
    assert correo.send("ana@correo.es", p.asunto, p.texto, html=p.html)
    raw = email.message_from_bytes(capturado[0].as_bytes(), policy=policy.default)
    assert raw.get_body(("plain",)).get_content().strip() == p.texto.strip()
    assert "cid:logo" in raw.get_body(("html",)).get_content()
    logos = [parte for parte in raw.walk() if parte.get_content_type() == "image/png"]
    assert len(logos) == 1 and logos[0]["Content-ID"] == "<logo>"
    assert logos[0].get_content()[:4] == b"\x89PNG"


def test_el_logo_existe_y_es_un_png():
    assert correo.LOGO.is_file() and correo.LOGO.read_bytes()[:4] == b"\x89PNG"


def test_los_correos_de_cuenta_salen_con_html():
    r = client.post("/api/auth/register", json={"username": "ana", "email": "ana@correo.es",
                                                "password": "clave-segura-1"})
    assert r.status_code == 202
    mail = correo.OUTBOX[-1]
    assert mail.html and "cid:logo" in mail.html and re.search(r"/verificar\?token=\S+", mail.body)


# ---------------------------------------------------------------- destinatarios

def _en_demo(username, rol):
    al_grupo_demo(username=username, rol=rol)


def test_destinatarios_son_admin_y_tecnico_del_grupo_verificados_y_no_los_de_ejemplo():
    for nombre, correo_, rol_plataforma, kw in [
        ("tec2", "tec2@granja.es", "tecnico", {}), ("adm2", "Adm2@Granja.es", "admin", {}),
        ("lec2", "lec2@granja.es", "lector", {}), ("sinver", "sinver@granja.es", "tecnico", {"verificado": False}),
        ("baja", "baja@granja.es", "tecnico", {"activo": False}), ("loc", "loc@mi.localhost", "tecnico", {}),
        ("fuera", "fuera@granja.es", "tecnico", {}),  # técnico, pero no está en el grupo Demo
    ]:
        _usuario(nombre, correo_, rol_plataforma, **kw)
        if nombre != "fuera":
            _en_demo(nombre, "lector" if nombre == "lec2" else "tecnico")
    assert avisos_correo.destinatarios(1) == ["tec2@granja.es", "adm2@granja.es"]  # los demeter.example se saltan


def test_una_finca_personal_avisa_solo_a_su_dueno():
    _usuario("dueno", "dueno@granja.es", "lector")  # lector en la plataforma, pero dueño de su finca
    _usuario("otro", "otro@granja.es", "tecnico")
    finca = repo.create_parcel(repo.get_user_by_username("dueno").id, "Mi huerto", "Motril", "mango", 36.7, -3.5)
    assert avisos_correo.destinatarios(finca.id) == ["dueno@granja.es"]


def test_cada_persona_recibe_solo_las_alertas_de_sus_fincas(smtp):
    _usuario("ana", "ana@granja.es", "tecnico")
    _usuario("beto", "beto@granja.es", "tecnico")
    _en_demo("ana", "tecnico")  # Ana: el grupo Demo; Beto: solo su finca personal
    finca = repo.create_parcel(repo.get_user_by_username("beto").id, "Huerto de Beto", "Motril", "mango", 36.7, -3.5)
    sensor = repo.create_sensor(finca.id, s.SensorCreate(type="humedad_suelo", description="Bancal B", latitude=36.7, longitude=-3.5), "%",
                                lambda existentes: "hb01")
    n = avisos_correo.avisar([_nueva("h001"), _nueva(sensor.id)])
    assert n == 2
    por_correo = {e[0]: e for e in smtp}
    assert set(por_correo) == {"ana@granja.es", "beto@granja.es"}
    assert "HUERTO DE BETO" not in por_correo["ana@granja.es"][2] and "FINCA LA COSTA" in por_correo["ana@granja.es"][2]
    assert "HUERTO DE BETO" in por_correo["beto@granja.es"][2] and "FINCA LA COSTA" not in por_correo["beto@granja.es"][2]


def test_la_lista_explicita_manda_sobre_los_usuarios(monkeypatch):
    _usuario("tec2", "tec2@granja.es")
    monkeypatch.setenv("DEMETER_ALERT_EMAILS", " Uno@x.es, dos@y.es ,uno@x.es, basura")
    assert avisos_correo.destinatarios(1) == ["uno@x.es", "dos@y.es"]


# ---------------------------------------------------------------- avisar()

def test_sin_smtp_no_se_avisa_ni_se_apunta_nada(monkeypatch):
    monkeypatch.setenv("DEMETER_ALERT_EMAILS", "a@x.es")
    assert avisos_correo.avisar([_nueva()]) == 0
    assert correo.OUTBOX == []


def test_un_correo_por_persona_agrupado_por_finca(smtp, monkeypatch):
    monkeypatch.setenv("DEMETER_ALERT_EMAILS", "a@x.es,b@x.es")
    n = avisos_correo.avisar([_nueva("h001"), _nueva("t001", "HIGH", "40 ºC por encima del umbral (35 ºC)"),
                              _nueva("h002")])
    assert n == 2 and [e[0] for e in smtp] == ["a@x.es", "b@x.es"]
    _, asunto, texto, html = smtp[0]
    assert asunto == "Demeter: 3 avisos en 2 fincas"
    assert "FINCA LA COSTA" in texto and "HUERTA DEL RÍO" in texto
    assert "Bancal 3" in html and "Estación norte" in html and "cid:logo" in html
    assert "b@x.es" not in html and "b@x.es" not in texto  # nadie ve las direcciones de las demás


def test_no_repite_la_misma_alerta_hasta_pasada_la_cooldown(smtp, monkeypatch):
    monkeypatch.setenv("DEMETER_ALERT_EMAILS", "a@x.es")
    assert avisos_correo.avisar([_nueva()], ahora=1000) == 1
    assert avisos_correo.avisar([_nueva()], ahora=1000 + 59 * 60) == 0
    # otro tipo de alerta del mismo sensor sí avisa, y la repetida se omite del correo
    assert avisos_correo.avisar([_nueva(), _nueva(tipo="OFFLINE", msg="Sin datos")], ahora=1000 + 59 * 60) == 1
    assert "Sin señal" in smtp[-1][2] and "[Bajo]" not in smtp[-1][2]
    assert avisos_correo.avisar([_nueva()], ahora=1000 + 61 * 60) == 1


def test_la_cooldown_se_puede_configurar(smtp, monkeypatch):
    monkeypatch.setenv("DEMETER_ALERT_EMAILS", "a@x.es")
    monkeypatch.setenv("DEMETER_ALERT_EMAIL_COOLDOWN_MIN", "5")
    assert avisos_correo.avisar([_nueva()], ahora=0) == 1
    assert avisos_correo.avisar([_nueva()], ahora=4 * 60) == 0
    assert avisos_correo.avisar([_nueva()], ahora=6 * 60) == 1


def test_sin_destinatarios_no_gasta_la_cooldown(smtp, monkeypatch):
    assert avisos_correo.avisar([_nueva()], ahora=0) == 0  # solo hay usuarios de ejemplo
    monkeypatch.setenv("DEMETER_ALERT_EMAILS", "a@x.es")
    assert avisos_correo.avisar([_nueva()], ahora=1) == 1


def test_sensor_desconocido_se_ignora_y_un_fallo_no_lanza(smtp, monkeypatch):
    monkeypatch.setenv("DEMETER_ALERT_EMAILS", "a@x.es")
    assert avisos_correo.avisar([_nueva("zzz9")]) == 0
    monkeypatch.setattr(correo_html, "avisos", lambda *a, **k: 1 / 0)
    assert avisos_correo.avisar([_nueva()]) == 0


# ---------------------------------------------------------------- de punta a punta

def test_una_lectura_fuera_de_umbral_avisa_por_correo(smtp, monkeypatch):
    from datetime import datetime, timedelta, timezone

    monkeypatch.setenv("DEMETER_ALERT_EMAILS", "a@x.es")
    cabecera = {"X-API-Key": routes.INGEST_KEY}
    ahora = datetime.now(timezone.utc).replace(microsecond=0)

    def mandar(valor, segundos_antes):
        # La API guarda la hora al segundo y una lectura repetida (mismo sensor y segundo) se ignora: cada una
        # lleva su propio segundo, como las de un sensor de verdad.
        hora = (ahora - timedelta(seconds=segundos_antes)).strftime("%Y-%m-%dT%H:%M:%SZ")
        return client.post("/api/sensors/h001/data", json={"value": valor, "timestamp": hora}, headers=cabecera)

    ok = mandar(40, 6)  # en rango
    assert ok.status_code == 200 and smtp == []
    r = mandar(5, 4)  # por debajo de 25
    assert r.status_code == 200 and r.json()["stored"] is True
    assert len(smtp) == 1 and smtp[0][0] == "a@x.es" and "Bancal 3" in smtp[0][3]
    # otra lectura mala no vuelve a avisar (la alerta ya estaba abierta, y además hay cooldown)
    mandar(4, 2)
    assert len(smtp) == 1


def test_dos_lecturas_en_el_mismo_segundo_cuentan_como_repetida():
    """Quien mande lecturas (como el móvil del simulador) debe dejar al menos un segundo entre dos del mismo sensor."""
    from datetime import datetime, timezone

    cabecera = {"X-API-Key": routes.INGEST_KEY}
    hora = datetime.now(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")
    primera = client.post("/api/sensors/h001/data", json={"value": 40, "timestamp": hora}, headers=cabecera).json()
    segunda = client.post("/api/sensors/h001/data", json={"value": 41, "timestamp": hora}, headers=cabecera).json()
    assert primera["stored"] is True
    assert segunda["stored"] is False and segunda["duplicate"] is True


# ---------------------------------------------------------------- logo nuevo y correos personalizados por tipo
def test_el_logo_de_los_correos_es_el_de_la_barra_de_la_app():
    from demeter.services import correo

    assert correo.LOGO.name == "logo-negro.png" and correo.LOGO.parent.name == "marca" and correo.LOGO.is_file()


def test_cada_correo_dice_de_que_trata_y_lleva_firma_y_lema():
    from demeter.services import correo_html as ch

    cuentas = {
        "Bienvenida · verifica tu correo": ch.verificacion("marta", "https://x/v"),
        "Tu cuenta · cambio de correo": ch.cambio_correo("marta", "https://x/c"),
        "Seguridad · contraseña": ch.restablecer("marta", "https://x/r"),
        "Prueba · configuración del correo": ch.prueba("https://x"),
    }
    for etiqueta, p in cuentas.items():
        assert etiqueta in p.html and "El equipo de Demeter" in p.html and "Costa Tropical" in p.html
        assert "El equipo de Demeter" in p.texto


def test_los_avisos_dicen_que_hacer_segun_lo_que_ha_pasado():
    from demeter.services import correo_html as ch

    A = ch.AlertaCorreo
    solo_bajo = ch.avisos({"La Costa": [A("Bancal 1", "h001", "LOW", "19 % por debajo del umbral (25 %)")]})
    assert "Aviso de sensor" in solo_bajo.html and "en tu finca" in solo_bajo.html
    assert "Un valor bajo" in solo_bajo.html and "Un sensor sin señal" not in solo_bajo.html
    assert "Qué hacer:" in solo_bajo.texto and "El equipo de Demeter" in solo_bajo.texto
    varias = ch.avisos({"La Costa": [A("a", "t1", "OFFLINE", "x"), A("b", "h1", "HIGH", "y")], "El Río": [A("c", "h2", "LOW", "z")]})
    assert "Avisos de tus fincas" in varias.html and "en tus fincas" in varias.html
    assert varias.html.index("Un valor bajo") < varias.html.index("Un valor alto") < varias.html.index("Un sensor sin señal")
