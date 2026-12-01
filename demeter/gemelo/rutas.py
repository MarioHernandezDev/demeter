"""Dónde guarda y lee sus ficheros el motor del gemelo digital.

Todo cuelga de ``data/gemelo/`` (``data/`` no se sube a git) y cada ruta se puede cambiar con una
variable de entorno, sin tocar código:

| Variable                   | Por defecto                       | Qué hay                                         |
|----------------------------|-----------------------------------|-------------------------------------------------|
| ``DEMETER_GEMELO_DIR``     | ``data/gemelo``                   | raíz de todo lo demás                           |
| ``DEMETER_MDT02_DIR``      | ``<raíz>/mdt02``                  | hojas GeoTIFF del MDT02 (relieve fino, 2 m)     |
| ``DEMETER_GEMELO_CACHE``   | ``<raíz>/cache``                  | ortofotos y MDT ya descargados del IGN          |
| ``DEMETER_GEMELO_PARAMS``  | ``<raíz>/params.json``            | parámetros ajustados del detector (ajustar.py)  |
| ``DEMETER_GEMELO_MODELO``  | ``<raíz>/modelos/modelo_rf.joblib``| modelo activo (Random Forest, opcional)         |
| ``DEMETER_DATASET``        | ``<raíz>/ejemplos``               | ejemplos etiquetados para evaluar y entrenar    |

La demo (``demo/gemelo/``) apunta estas variables a sus propias carpetas antes de importar el
paquete, así que sigue funcionando con sus ficheros de siempre.

Las rutas se leen al importar cada módulo del motor (``deteccion._PARAMS_FILE``,
``modelo.MODELO_PATH``, ``mdt_fino.CARPETA``, ``dataset.DATASET``), como hacía la demo; las
pruebas las cambian con ``monkeypatch`` sobre esos nombres.
"""

from __future__ import annotations

import os
from pathlib import Path

RAIZ_REPO = Path(__file__).resolve().parents[2]


def _ruta(variable: str, defecto: Path) -> Path:
    valor = os.environ.get(variable, "").strip()
    return Path(valor) if valor else defecto


def raiz() -> Path:
    return _ruta("DEMETER_GEMELO_DIR", RAIZ_REPO / "data" / "gemelo")


def mdt02() -> Path:
    return _ruta("DEMETER_MDT02_DIR", raiz() / "mdt02")


def cache() -> Path:
    return _ruta("DEMETER_GEMELO_CACHE", raiz() / "cache")


def params() -> Path:
    return _ruta("DEMETER_GEMELO_PARAMS", raiz() / "params.json")


def modelo() -> Path:
    return _ruta("DEMETER_GEMELO_MODELO", raiz() / "modelos" / "modelo_rf.joblib")


def ejemplos() -> Path:
    return _ruta("DEMETER_DATASET", raiz() / "ejemplos")
