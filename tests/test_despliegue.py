"""Demeter en una subcarpeta del servidor (``demeter/despliegue.py``, ver docs/despliegue.md)."""

import asyncio

import httpx
import pytest

from demeter import despliegue as d


@pytest.mark.parametrize("valor,esperado", [(None, ""), ("", ""), ("/", ""), ("sites/demeter/", "/sites/demeter"),
                                            ("/sites/demeter", "/sites/demeter")])
def test_normalizar(valor, esperado):
    assert d._normalizar(valor) == esperado


def test_ruta_solo_toca_lo_absoluto_y_propio():
    assert d.ruta("/proto/app.css", "/sites/demeter") == "/sites/demeter/proto/app.css"
    assert d.ruta("/sites/demeter/x", "/sites/demeter") == "/sites/demeter/x"
    for igual in ("https://x.es/a", "//cdn/a.js", "data:image/png", "relativo.css"):
        assert d.ruta(igual, "/sites/demeter") == igual
    assert d.ruta("/proto/app.css", "") == "/proto/app.css"  # en local, nada cambia


def _llamar(path, tipo="http"):
    visto = {}

    async def destino(scope, receive, send):
        visto.update(path=scope["path"], root=scope.get("root_path", ""))

    asyncio.run(d.quitar_prefijo(destino, "/sites/demeter")({"type": tipo, "path": path, "root_path": ""}, None, None))
    return visto


@pytest.mark.parametrize("path,esperado", [
    ("/sites/demeter/api/health", "/api/health"),
    ("/sites/demeter/_event/", "/_event/"),
    ("/sites/demeter/docs", "/docs"),
    ("/sites/demeter/openapi.json", "/openapi.json"),
    ("/sites/demeter/proto/app.css", "/sites/demeter/proto/app.css"),  # ficheros y páginas: los sirve Reflex
    ("/sites/demeter/alertas", "/sites/demeter/alertas"),
    ("/api/health", "/api/health"),
])
def test_quitar_prefijo(path, esperado):
    assert _llamar(path)["path"] == esperado


def test_quitar_prefijo_pone_root_path_para_docs():
    assert _llamar("/sites/demeter/docs")["root"] == "/sites/demeter"


def test_sin_ruta_base_la_app_queda_igual():
    app = object()
    assert d.quitar_prefijo(app, "") is app


def test_llamadas_internas_redirige_solo_la_api_publica(monkeypatch):
    monkeypatch.setattr(httpx.Client, "send", httpx.Client.send)
    monkeypatch.setattr(httpx.AsyncClient, "send", httpx.AsyncClient.send)
    assert not d.llamadas_internas("https://a.es/sites/demeter", "")
    assert d.llamadas_internas("https://a.es/sites/demeter", "http://127.0.0.1:3000/sites/demeter")
    vistos = []

    def transporte(request):
        vistos.append(str(request.url))
        return httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(transporte)) as c:
        c.get("https://a.es/sites/demeter/api/health")
        c.get("https://otro.es/api/x")
    assert vistos == ["http://127.0.0.1:3000/sites/demeter/api/health", "https://otro.es/api/x"]


def test_pagina_quita_el_prefijo_del_servidor_para_comparar_con_las_rutas_de_siempre():
    # Las tareas que refrescan datos paran si la ruta no es la suya: con el prefijo nunca coincidía.
    assert d.pagina("/sites/demeter/parcelas/", "/sites/demeter") == "/parcelas"
    assert d.pagina("/sites/demeter/dashboard", "/sites/demeter") == "/dashboard"
    assert d.pagina("/sites/demeter", "/sites/demeter") == ""
    assert d.pagina("/parcelas/", "") == "/parcelas"
    assert d.pagina("/sites/demeterx/parcelas", "/sites/demeter") == "/sites/demeterx/parcelas"


def test_las_plantillas_html_reciben_el_prefijo_del_servidor():
    from demeter.components.prototipo import con_prefijo

    html = ('<a href="/dashboard">a</a><img src="/proto/a.webp"><a href="/">h</a>'
            '<a href="//cdn/x">c</a><a href="https://e">e</a><a href="#a">n</a>')
    salida = con_prefijo(html, "/sites/demeter")
    assert 'href="/sites/demeter/dashboard"' in salida and 'src="/sites/demeter/proto/a.webp"' in salida
    assert 'href="/sites/demeter/"' in salida
    assert 'href="//cdn/x"' in salida and 'href="https://e"' in salida and 'href="#a"' in salida
    assert con_prefijo(html, "") == html  # en local no cambia nada


def test_con_ruta_base_ninguna_ruta_del_head_ni_de_las_pantallas_sale_sin_prefijo():
    """El nginx del servidor arregla las rutas sin prefijo mirando el Referer; no debe hacer falta."""
    import os
    import subprocess
    import sys
    from pathlib import Path

    raiz = Path(__file__).resolve().parent.parent
    codigo = (
        "import re\n"
        "from demeter.components import tema, prototipo\n"
        "from demeter.pages import login, parcelas, ajustes, alertas\n"
        "from demeter.state import parcelas_vista as v\n"
        "texto = ' '.join(str(c) for c in tema.cabeza())\n"
        "texto += ' ' + prototipo._arranque('app', True, ('app.js', 'mascota.js')) + parcelas.ARRANQUE_MOV\n"
        "texto += ' ' + ' '.join([parcelas.HOJA, parcelas.HOJA_MAPA, parcelas.HOJA_MOV, parcelas.DEMETREO, ajustes.HOJA, ajustes.SCRIPT, alertas.HOJA, v.FOTO_GENERICA, *v.FOTOS_CULTIVO.values()])\n"
        "rutas = re.findall(r'[\"\\'`(](/(?:proto|login|parcelas|ajustes|alertas|app|gemelo)/[^\"\\'`) ?]*)', texto)\n"
        "print('SIN_PREFIJO', sorted(set(rutas)))\n"
    )
    env = {**os.environ, "DEMETER_RUTA_BASE": "/sites/demeter", "DEMETER_SIN_VIGILANCIA": "1"}
    salida = subprocess.run([sys.executable, "-c", codigo], cwd=raiz, env=env, capture_output=True, text=True, timeout=120)
    assert salida.returncode == 0, salida.stderr[-500:]
    ultima = salida.stdout.strip().splitlines()[-1]
    assert ultima == "SIN_PREFIJO []", ultima


def test_el_servidor_no_arranca_ni_reinicia_el_simulador():
    from pathlib import Path

    despliegue = Path(__file__).resolve().parent.parent / "despliegue"
    for nombre in ("actualizar.sh", "supervisor-demeter.conf", "auto-actualizar.sh"):
        assert "simulador" not in (despliegue / nombre).read_text(encoding="utf-8").lower().replace("; el simulador de sensores no corre", ""), nombre


# ---------------------------------------------------------------- despliegue/auto-actualizar.sh


def _git(cwd, *args):
    import subprocess

    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t.t", *args], cwd=cwd, check=True,
                          capture_output=True, text=True).stdout.strip()


@pytest.fixture
def servidor(tmp_path):
    """Un «GitHub» (repo desnudo) y una carpeta de código clonada de él, con un actualizar.sh de mentira que solo
    trae el código y apunta que se ha ejecutado."""
    import os
    from pathlib import Path

    raiz = Path(__file__).resolve().parent.parent
    origen, trabajo, codigo = tmp_path / "origen.git", tmp_path / "trabajo", tmp_path / "codigo"
    _git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origen))
    _git(tmp_path, "clone", "-q", str(origen), str(trabajo))
    (trabajo / "despliegue").mkdir()
    (trabajo / "despliegue" / "auto-actualizar.sh").write_text((raiz / "despliegue" / "auto-actualizar.sh").read_text())
    (trabajo / "despliegue" / "actualizar.sh").write_text(
        "cd \"$(dirname \"$0\")/..\" && git pull -q --ff-only && echo x >> \"$(dirname \"$0\")/../../ejecutado\"\n")
    (trabajo / "app.txt").write_text("v1")
    _git(trabajo, "add", "-A")
    _git(trabajo, "commit", "-qm", "v1")
    _git(trabajo, "push", "-q", "origin", "HEAD:main")
    _git(tmp_path, "clone", "-q", "-b", "main", str(origen), str(codigo))

    class S:
        marca = tmp_path / "ejecutado"

        def nuevo_commit(self, texto="v2"):
            (trabajo / "app.txt").write_text(texto)
            _git(trabajo, "commit", "-qam", texto)
            _git(trabajo, "push", "-q", "origin", "HEAD:main")

        def ejecutar(self, vueltas=1):
            import subprocess

            env = {**os.environ, "DEMETER_DIR": str(codigo), "DEMETER_AUTOUPDATE_SEGUNDOS": "0",
                   "DEMETER_AUTOUPDATE_VUELTAS": str(vueltas)}
            return subprocess.run(["sh", str(codigo / "despliegue" / "auto-actualizar.sh")], env=env,
                                  capture_output=True, text=True, timeout=60)

        def veces(self):
            return len(self.marca.read_text().split()) if self.marca.exists() else 0

        codigo_dir = codigo

    return S()


def test_auto_actualizar_no_hace_nada_si_main_no_ha_cambiado(servidor):
    r = servidor.ejecutar()
    assert r.returncode == 0 and servidor.veces() == 0


def test_auto_actualizar_actualiza_una_vez_cuando_main_avanza(servidor):
    servidor.nuevo_commit()
    r = servidor.ejecutar(vueltas=3)  # tres miradas, una sola actualización
    assert r.returncode == 0 and servidor.veces() == 1
    assert (servidor.codigo_dir / "app.txt").read_text() == "v2" and "actualizado a" in r.stdout


def test_auto_actualizar_no_reintenta_en_bucle_una_actualizacion_que_falla(servidor):
    (servidor.codigo_dir / "despliegue" / "actualizar.sh").write_text("echo x >> \"$(dirname \"$0\")/../../ejecutado\"; exit 1\n")
    _git(servidor.codigo_dir, "update-index", "--assume-unchanged", "despliegue/actualizar.sh")
    servidor.nuevo_commit()
    r = servidor.ejecutar(vueltas=4)
    assert servidor.veces() == 1 and "ha fallado" in r.stdout  # lo intenta una vez y espera a un commit nuevo


def test_auto_actualizar_no_toca_una_carpeta_que_no_esta_en_main(servidor):
    _git(servidor.codigo_dir, "checkout", "-q", "-b", "otra")
    servidor.nuevo_commit()
    r = servidor.ejecutar()
    assert servidor.veces() == 0 and "no en main" in r.stdout


def test_auto_actualizar_no_pisa_commits_locales(servidor):
    (servidor.codigo_dir / "local.txt").write_text("a mano")
    _git(servidor.codigo_dir, "add", "-A")
    _git(servidor.codigo_dir, "commit", "-qm", "cambio a mano en el servidor")
    servidor.nuevo_commit()
    r = servidor.ejecutar()
    assert servidor.veces() == 0 and "commits que no" in r.stdout


def test_el_servicio_de_auto_actualizar_esta_en_supervisor_y_arranca_con_el_servidor():
    from pathlib import Path

    conf = (Path(__file__).resolve().parent.parent / "despliegue" / "supervisor-demeter.conf").read_text(encoding="utf-8")
    bloque = conf.split("[program:demeter-autoupdate]")[1]
    assert "auto-actualizar.sh" in bloque and "autostart=true" in bloque


def test_nginx_obliga_al_navegador_a_preguntar_si_cambiaron_las_hojas_y_los_scripts():
    from pathlib import Path

    conf = (Path(__file__).resolve().parent.parent / "despliegue" / "nginx-demeter.conf").read_text(encoding="utf-8")
    bloque = conf.split("location ^~ /sites/demeter/")[1]
    assert 'add_header Cache-Control "no-cache" always;' in bloque
