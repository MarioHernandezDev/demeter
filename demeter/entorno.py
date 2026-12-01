"""Lee el fichero ``.env`` (variables de configuración) sin dependencias.

Se llama al arrancar (``rxconfig.py``) y desde el comando de prueba del correo, así que basta con copiar
``.env.example`` a ``.env`` y rellenarlo. **No pisa** lo que ya esté definido en el entorno (lo que se
escribe en la terminal manda sobre el fichero). ``.env`` no se sube a git.

Formato: ``CLAVE=valor``, una por línea; ``#`` al principio de línea es un comentario; el valor puede ir
entre comillas simples o dobles (necesario si lleva `` #`` o empieza por espacio); admite ``export CLAVE=valor``.
"""

from __future__ import annotations

import os
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent


def _valor(texto: str) -> str:
    texto = texto.strip()
    if len(texto) >= 2 and texto[0] == texto[-1] and texto[0] in "\"'":
        return texto[1:-1]
    cortado = texto.split(" #", 1)[0]  # comentario al final de una línea sin comillas
    return cortado.strip()


def leer(ruta: Path | str) -> dict[str, str]:
    """Las variables de un fichero ``.env``. Si no existe o no se puede leer, un diccionario vacío."""
    try:
        lineas = Path(ruta).read_text(encoding="utf-8").splitlines()
    except OSError:
        return {}
    variables: dict[str, str] = {}
    for linea in lineas:
        linea = linea.strip()
        if not linea or linea.startswith("#") or "=" not in linea:
            continue
        if linea.startswith("export "):
            linea = linea[len("export "):]
        clave, _, resto = linea.partition("=")
        clave = clave.strip()
        if clave and all(c.isalnum() or c == "_" for c in clave):
            variables[clave] = _valor(resto)
    return variables


def cargar(ruta: Path | str | None = None) -> list[str]:
    """Pone en el entorno las variables del ``.env`` que aún no estén definidas. Devuelve sus nombres."""
    nuevas = []
    for clave, valor in leer(ruta or RAIZ / ".env").items():
        if clave not in os.environ:
            os.environ[clave] = valor
            nuevas.append(clave)
    return nuevas
