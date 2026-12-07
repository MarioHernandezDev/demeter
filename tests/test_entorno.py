"""El lector de ``.env``."""

import os

import pytest

from demeter import entorno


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


def test_un_valor_con_espacios_se_conserva(tmp_path):
    f = tmp_path / ".env"
    f.write_text("CLAVE_CON_ESPACIOS=abcd efgh ijkl mnop\n", encoding="utf-8")
    assert entorno.leer(f)["CLAVE_CON_ESPACIOS"] == "abcd efgh ijkl mnop"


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
