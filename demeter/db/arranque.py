"""Prepara solo la demo en local: base de datos, datos de ejemplo, «Parcela por defecto» y sensores en directo.

Quien clona el repositorio y ejecuta ``reflex run`` no tiene que lanzar nada más. Al arrancar la API
(``demeter/api/app.py``, ``lifespan``) se llama a :func:`arrancar_demo`, que en un hilo aparte:

1. Si el modo demo está activado (``DEMETER_DEMO=1``) y la base de datos no tiene ningún usuario (no existe, no
   tiene tablas o está vacía), la migra, la siembra, carga 7 días de lecturas y crea la «Parcela por defecto».
   Es lo mismo que ``python -m demeter.db.reset_demo --si --historico 7``, pero sin borrar nada: si la base ya
   tiene usuarios, no toca nada.
2. Si ``DEMETER_MOVIL=1``, sirve la app del móvil de sensores (``movil/``) en ``http://localhost:8080`` (puerto
   ``DEMETER_MOVIL_PUERTO``). Para que pueda llamar a la API, ``.env.example`` trae ``DEMETER_CORS_ORIGINS``.
3. Si ``DEMETER_SIMULADOR=1``, lanza los simuladores de sensores (``--rapido``) para que las lecturas se muevan en
   directo: el de los sensores del seed y el de los de la «Parcela por defecto». Se paran con la app.

Nunca se ejecuta en las pruebas ni en un servidor (``DEMETER_DEMO`` apagado). Si falla algo, lo cuenta por la
terminal y la app sigue arrancando: se puede arreglar con ``python -m demeter.db.reset_demo``.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

DIAS_HISTORICO = 7
NOMBRE_PARCELA = "Parcela por defecto"
_VERDADERO = ("1", "true", "yes", "si", "sí", "on")
_procesos: list[subprocess.Popen] = []


def _activo(variable: str) -> bool:
    return os.environ.get(variable, "0").strip().lower() in _VERDADERO


def _en_pruebas() -> bool:
    return "pytest" in sys.modules


def base_vacia() -> bool:
    """``True`` si la base de datos no tiene ningún usuario (también si no existe o no tiene tablas)."""
    from sqlalchemy.exc import OperationalError
    from sqlmodel import select

    from demeter.db import conexion
    from demeter.models import User

    try:
        with conexion.open_session() as session:
            return session.exec(select(User.id).limit(1)).first() is None
    except OperationalError:
        return True


def preparar_demo() -> bool:
    """Migra, siembra y crea la «Parcela por defecto» si la base está vacía. ``True`` si ha hecho algo."""
    from demeter.db import reset_demo

    if not base_vacia():
        return False
    print("Demeter: primera vez en este equipo. Preparando la demo (1 minuto, con internet para el relieve 3D)...", flush=True)
    reset_demo.migrate_database()
    reset_demo.seed_database()
    reset_demo.historico_database(DIAS_HISTORICO)
    reset_demo.parcela_por_defecto_database(DIAS_HISTORICO)
    print("Demeter: demo lista. Entra en http://localhost:3000 con el usuario de prueba de la pantalla de entrada.", flush=True)
    return True


def _api_url() -> str:
    return os.environ.get("DEMETER_API_URL", "http://127.0.0.1:8000").rstrip("/")


def _esperar_api(segundos: int = 180) -> bool:
    fin = time.monotonic() + segundos
    while time.monotonic() < fin:
        try:
            with urllib.request.urlopen(_api_url() + "/api/health", timeout=2):
                return True
        except OSError:
            time.sleep(2)
    return False


def sensores_de_la_parcela() -> list[str]:
    """Los códigos de los sensores de la «Parcela por defecto» (los que el simulador del seed no mueve)."""
    from sqlmodel import select

    from demeter.db import conexion
    from demeter.models import Parcel, Sensor

    with conexion.open_session() as session:
        finca = session.exec(select(Parcel).where(Parcel.name == NOMBRE_PARCELA)).first()
        if finca is None:
            return []
        return sorted(s.id for s in session.exec(select(Sensor).where(Sensor.parcel_id == finca.id)).all())


def lanzar_simuladores() -> None:
    """Arranca los simuladores como procesos aparte. Hay que esperar a la API: sin ella no pueden mandar nada."""
    if not _esperar_api():
        print("Demeter: la API no ha respondido a tiempo; no se arrancan los simuladores.", flush=True)
        return
    orden = [[sys.executable, "-m", "simulator", "--rapido"]]
    codigos = sensores_de_la_parcela()
    if codigos:
        orden.append([sys.executable, "-m", "simulator.nuevos", *codigos, "--rapido"])
    for comando in orden:
        _procesos.append(subprocess.Popen(comando, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
    print(f"Demeter: sensores simulados en directo ({len(orden)} simuladores). Se paran al cerrar la app.", flush=True)


def lanzar_app_movil() -> bool:
    """Sirve la carpeta ``movil/`` con el servidor web de Python, en otro proceso. ``False`` si no existe la carpeta."""
    carpeta = Path(__file__).resolve().parents[2] / "movil"
    if not (carpeta / "index.html").exists():
        return False
    puerto = os.environ.get("DEMETER_MOVIL_PUERTO", "8080").strip() or "8080"
    _procesos.append(subprocess.Popen(
        [sys.executable, "-m", "http.server", puerto, "--directory", str(carpeta)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ))
    print(f"Demeter: app del móvil de sensores en http://localhost:{puerto} (clave de ingesta: DEMETER_INGEST_KEY).", flush=True)
    return True


def parar_simuladores() -> None:
    while _procesos:
        proceso = _procesos.pop()
        if proceso.poll() is None:
            proceso.terminate()


def _hilo() -> None:
    try:
        if _activo("DEMETER_MOVIL"):
            lanzar_app_movil()
        preparar_demo()
        if _activo("DEMETER_SIMULADOR"):
            lanzar_simuladores()
    except Exception as error:  # noqa: BLE001 - la app debe seguir arrancando aunque la demo no se prepare
        print(f"Demeter: no se ha podido preparar la demo ({error}). Prueba: python -m demeter.db.reset_demo --si --historico 7",
              flush=True)


def arrancar_demo() -> threading.Thread | None:
    """Punto de entrada del ``lifespan``: lanza el hilo si procede. Devuelve el hilo (o ``None``)."""
    if _en_pruebas() or not _activo("DEMETER_DEMO"):
        return None
    candado = Path(os.environ.get("DEMETER_ARRANQUE_CANDADO", "data/.arranque-demo"))
    try:  # una sola vez por arranque: ``reflex run`` reinicia el backend al cambiar ficheros
        candado.parent.mkdir(parents=True, exist_ok=True)
        if candado.exists() and time.time() - candado.stat().st_mtime < 120 and not _procesos:
            return None
        candado.touch()
    except OSError:
        pass
    hilo = threading.Thread(target=_hilo, name="demeter-arranque-demo", daemon=True)
    hilo.start()
    return hilo
