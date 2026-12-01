"""El lector de ``.env`` y el comando de prueba del correo (``python -m demeter.services.correo``)."""

import os
import smtplib

import pytest

from demeter import entorno
from demeter.services import correo


@pytest.fixture
def entorno_aislado(monkeypatch, tmp_path):
    """El entorno y la carpeta del proyecto de la prueba son los suyos: no se lee el .env de verdad ni se
    deja nada puesto en el entorno al terminar."""
    antes = dict(os.environ)
    monkeypatch.setattr(entorno, "RAIZ", tmp_path)
    yield tmp_path
    os.environ.clear()
    os.environ.update(antes)


# ---------------------------------------------------------------- el lector de .env


def test_lee_claves_valores_comentarios_comillas_y_export(tmp_path):
    f = tmp_path / ".env"
    f.write_text(
        "# un comentario\n\nA=uno\nB = dos con espacios \nC=\"entre comillas # no es comentario\"\n"
        "D='simple'\nexport E=cinco\nF=seis # comentario al final\nG=\nsin_igual\n1MALA CLAVE=x\nH=a=b\n",
        encoding="utf-8",
    )
    assert entorno.leer(f) == {
        "A": "uno", "B": "dos con espacios", "C": "entre comillas # no es comentario", "D": "simple",
        "E": "cinco", "F": "seis", "G": "", "H": "a=b",
    }


def test_un_fichero_que_no_existe_o_no_se_lee_da_un_diccionario_vacio(tmp_path):
    assert entorno.leer(tmp_path / "no-existe.env") == {}
    assert entorno.leer(tmp_path) == {}  # una carpeta, no un fichero


def test_una_contrasena_de_aplicacion_con_espacios_se_conserva(tmp_path):
    f = tmp_path / ".env"
    f.write_text("DEMETER_SMTP_PASSWORD=abcd efgh ijkl mnop\n", encoding="utf-8")
    assert entorno.leer(f)["DEMETER_SMTP_PASSWORD"] == "abcd efgh ijkl mnop"


def test_cargar_no_pisa_lo_que_ya_esta_definido(entorno_aislado, monkeypatch):
    (entorno_aislado / ".env").write_text("PRUEBA_UNO=del-fichero\nPRUEBA_DOS=del-fichero\n", encoding="utf-8")
    monkeypatch.setenv("PRUEBA_UNO", "de-la-terminal")
    monkeypatch.delenv("PRUEBA_DOS", raising=False)
    assert entorno.cargar() == ["PRUEBA_DOS"]
    assert os.environ["PRUEBA_UNO"] == "de-la-terminal" and os.environ["PRUEBA_DOS"] == "del-fichero"
    assert entorno.cargar() == []  # la segunda vez ya no hay nada nuevo


def test_el_env_real_del_proyecto_no_se_sube_a_git():
    texto = (entorno.Path(entorno.__file__).resolve().parent.parent / ".gitignore").read_text()
    assert ".env" in texto.split() and "!.env.example" in texto.split()


# ---------------------------------------------------------------- el comando de prueba


def correr(*args):
    return correo.main(list(args))


class SMTPFalso:
    llamadas: list = []
    fallo: Exception | None = None

    def __init__(self, host, port, timeout):
        if SMTPFalso.fallo and isinstance(SMTPFalso.fallo, OSError):
            raise SMTPFalso.fallo
        SMTPFalso.llamadas.append(("conecta", host, port))

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self):
        SMTPFalso.llamadas.append("starttls")

    def login(self, user, password):
        if SMTPFalso.fallo:
            raise SMTPFalso.fallo
        SMTPFalso.llamadas.append(("login", user))

    def send_message(self, message):
        SMTPFalso.llamadas.append(("envia", message["To"], message["Subject"]))


@pytest.fixture
def smtp(monkeypatch, entorno_aislado):
    SMTPFalso.llamadas, SMTPFalso.fallo = [], None
    monkeypatch.setattr(correo.smtplib, "SMTP", SMTPFalso)
    monkeypatch.setenv("DEMETER_SMTP_HOST", "smtp.example.org")
    monkeypatch.setenv("DEMETER_SMTP_USER", "demeter@example.org")
    monkeypatch.setenv("DEMETER_SMTP_PASSWORD", "clave-de-app")
    return SMTPFalso


def test_sin_argumentos_o_con_un_destino_raro_enseña_como_se_usa(capsys, entorno_aislado):
    assert correr() == 2 and "Uso:" in capsys.readouterr().out
    assert correr("sin-arroba") == 2
    assert correr("a@b.es", "otro@b.es") == 2


def test_sin_smtp_configurado_explica_que_poner_y_no_envia(capsys, entorno_aislado, monkeypatch):
    monkeypatch.delenv("DEMETER_SMTP_HOST", raising=False)
    assert correr("yo@correo.es") == 1
    salida = capsys.readouterr().out
    assert "DEMETER_SMTP_HOST" in salida and "smtp.gmail.com" in salida and "NO saldría" in salida


def test_envia_de_verdad_y_enseña_la_configuracion_sin_la_contrasena(capsys, smtp):
    assert correr("yo@correo.es") == 0
    salida = capsys.readouterr().out
    assert "✅" in salida and "smtp.example.org:587" in salida and "demeter@example.org" in salida
    assert "clave-de-app" not in salida and "definida" in salida
    assert smtp.llamadas == [("conecta", "smtp.example.org", 587), "starttls", ("login", "demeter@example.org"),
                             ("envia", "yo@correo.es", "Prueba de correo de Demeter")]


def test_lee_la_configuracion_del_env_del_proyecto(capsys, entorno_aislado, monkeypatch):
    for nombre in ("DEMETER_SMTP_HOST", "DEMETER_SMTP_USER", "DEMETER_SMTP_PASSWORD"):
        monkeypatch.delenv(nombre, raising=False)
    (entorno_aislado / ".env").write_text(
        "DEMETER_SMTP_HOST=smtp.del-env.org\nDEMETER_SMTP_PASSWORD=abcd efgh ijkl mnop\n", encoding="utf-8")
    SMTPFalso.llamadas, SMTPFalso.fallo = [], None
    monkeypatch.setattr(correo.smtplib, "SMTP", SMTPFalso)
    assert correr("yo@correo.es") == 0
    assert ("conecta", "smtp.del-env.org", 587) in SMTPFalso.llamadas and "DEMETER_SMTP_HOST" in capsys.readouterr().out


def test_una_contrasena_mala_se_explica_con_gmail(capsys, smtp):
    smtp.fallo = smtplib.SMTPAuthenticationError(535, b"Username and Password not accepted")
    assert correr("yo@correo.es") == 1
    salida = capsys.readouterr().out
    assert "❌" in salida and "contraseña de aplicación" in salida and "535" in salida


def test_un_servidor_inalcanzable_se_explica(capsys, smtp):
    smtp.fallo = ConnectionRefusedError("conexión rechazada")
    assert correr("yo@correo.es") == 1
    assert "DEMETER_SMTP_HOST" in capsys.readouterr().out


def test_un_destinatario_rechazado_se_explica(capsys, smtp):
    smtp.fallo = smtplib.SMTPRecipientsRefused({"yo@correo.es": (550, b"no existe")})
    assert correr("yo@correo.es") == 1
    assert "destinatario" in capsys.readouterr().out


def test_send_con_raise_errors_propaga_el_error_y_sin_el_no(monkeypatch, entorno_aislado):
    monkeypatch.setenv("DEMETER_SMTP_HOST", "smtp.example.org")
    SMTPFalso.llamadas, SMTPFalso.fallo = [], OSError("caído")
    monkeypatch.setattr(correo.smtplib, "SMTP", SMTPFalso)
    assert correo.send("a@b.es", "x", "y") is False  # lo normal: no lanza
    with pytest.raises(OSError):
        correo.send("a@b.es", "x", "y", raise_errors=True)
