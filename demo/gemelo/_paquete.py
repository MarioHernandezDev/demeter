"""Puente de la demo con el motor de la app (``demeter.gemelo``).

El motor vivía aquí (``bancales_cv.py``, ``modelo.py``…) y ahora está en ``demeter/gemelo/``. Los
módulos de la demo con esos nombres son cuñas de una línea que importan este puente y se
sustituyen por el módulo del paquete (``sys.modules``): ``server.py`` y los scripts de
laboratorio (``evaluar.py``, ``entrenar.py``…) siguen funcionando sin cambios, y comparten estado
con el paquete (cambiar ``bancales_cv._PARAMS_FILE`` cambia ``deteccion._PARAMS_FILE``).

Antes de importar nada se apuntan las carpetas del motor a las de la demo (si no las ha fijado ya
quien la arranca): relieve MDT02, parámetros, modelo activo y ejemplos siguen en ``demo/gemelo/``.
La caché de descargas del IGN es la de la app (``data/gemelo/cache``).
"""
from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

os.environ.setdefault("DEMETER_MDT02_DIR", str(AQUI / "mdt02"))
os.environ.setdefault("DEMETER_GEMELO_PARAMS", str(AQUI / "params.json"))
os.environ.setdefault("DEMETER_GEMELO_MODELO", str(AQUI / "modelo_rf.joblib"))
os.environ.setdefault("DEMETER_DATASET", str(AQUI / "dataset"))


def enlazar(nombre_demo: str, modulo: str) -> None:
    """Hace que ``import <nombre_demo>`` devuelva ``demeter.gemelo.<modulo>``."""
    sys.modules[nombre_demo] = importlib.import_module(f"demeter.gemelo.{modulo}")
