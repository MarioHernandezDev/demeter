"""Rehace la base de datos de demostración con un solo comando (B8, issue #17).

Antes, volver a empezar de cero eran tres pasos que todo el equipo tuvo que repetir varias veces
(al cambiar el seed, al añadir una tabla...): borrar ``data/demeter.db``, ``reflex db migrate`` y
``python -m demeter.db.seed``. Este módulo los junta y, sobre todo, los hace SIN poder equivocarse
de fichero:

    python -m demeter.db.reset_demo          # pide confirmación
    python -m demeter.db.reset_demo --si     # sin preguntar (para scripts)

Antes de ejecutarlo hay que cerrar la aplicación (``reflex run``) y la API: si tienen la base de
datos abierta, Windows no deja borrarla y el script avisa en vez de dejarla a medias.

Qué NO hace, a propósito:

- No borra la carpeta ``data/``, solo el fichero de la base de datos (y los que SQLite deja
  pegados a él). En esa carpeta viven también ``clima_cache.json`` (el clima sin internet) y
  ``data/gemelo/``, que no son de la base de datos y no se pueden volver a generar sin conexión.
- No toca ninguna base de datos que no sea un fichero SQLite (si alguien apuntara
  ``DEMETER_DATABASE_URL`` a un servidor, esto se niega a borrar nada).
"""

import argparse
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.engine import make_url

from demeter.db import conexion, seed


class ResetError(Exception):
    """No se puede rehacer la base de datos. El mensaje se le enseña tal cual al usuario."""


# Ficheros que SQLite puede dejar junto a la base de datos según su modo de diario. Si se borra
# solo el ``.db`` y se queda un ``-wal`` viejo, la base nueva podría arrancar con restos de la anterior.
_SUFIJOS_SQLITE = ("-journal", "-wal", "-shm")


def sqlite_file(url: str) -> Path:
    """Ruta absoluta del fichero SQLite al que apunta ``url``.

    Es el único sitio que decide si se puede borrar algo: una base de datos que no sea un fichero
    SQLite (un servidor, o la memoria) se rechaza aquí, antes de tocar nada. La ruta relativa de la
    dirección por defecto (``data/demeter.db``) se resuelve desde donde se ejecuta el comando, igual
    que hacen ``reflex db migrate`` y el resto del proyecto.
    """
    destino = make_url(url)
    if destino.get_backend_name() != "sqlite":
        raise ResetError(
            f"La base de datos no es un fichero SQLite ({destino.get_backend_name()}): "
            "no la borro. Este comando es solo para la base de datos de demostración."
        )
    if destino.database in (None, "", ":memory:"):
        raise ResetError("La base de datos está en memoria: no hay ningún fichero que rehacer.")
    return Path(destino.database).resolve()


def delete_database(path: Path) -> list[Path]:
    """Borra el fichero de la base de datos y los que SQLite deja a su lado. Devuelve los borrados.

    Que no exista no es un error: es lo que pasa la primera vez, y así el comando sirve también
    para crear la base de datos desde cero.
    """
    borrados = []
    for candidato in (path, *(path.with_name(path.name + sufijo) for sufijo in _SUFIJOS_SQLITE)):
        try:
            candidato.unlink()
        except FileNotFoundError:
            continue
        except OSError as error:
            # En Windows, un fichero abierto por otro programa no se puede borrar. Lo normal es
            # que sea ``reflex run`` o la API: se dice claro en vez de enseñar el error técnico.
            raise ResetError(
                f"No se puede borrar {candidato.name}: está en uso. Cierra la aplicación "
                "(`reflex run`) y la API, y vuelve a intentarlo."
            ) from error
        borrados.append(candidato)
    return borrados


def migrate_database() -> None:
    """Crea las tablas con ``reflex db migrate``, el mismo comando que ya usa todo el equipo.

    Se ejecuta como proceso aparte, y no llamando a Alembic desde aquí, por dos razones: así se
    comporta exactamente igual que en el PC de cada compañero, y este proceso no abre la base de
    datos antes de tiempo (el seed, justo después, parte de una conexión limpia).
    """
    resultado = subprocess.run(
        [sys.executable, "-m", "reflex", "db", "migrate"], capture_output=True, text=True
    )
    if resultado.returncode != 0:
        salida = (resultado.stdout + resultado.stderr).strip()
        raise ResetError(f"Han fallado las migraciones (`reflex db migrate`):\n{salida}")


def seed_database() -> dict[str, int]:
    """Rellena la base de datos recién migrada con los datos de ejemplo (``demeter.db.seed``)."""
    with conexion.open_session() as session:
        creados = seed.seed(session)
        session.commit()
    return creados


def reset(
    url: str,
    *,
    migrate: Callable[[], None] = migrate_database,
    seed_fn: Callable[[], dict[str, int]] = seed_database,
) -> dict[str, int]:
    """Borra la base de datos, la migra y la rellena, en ese orden. Devuelve lo que creó el seed.

    ``migrate`` y ``seed_fn`` se pueden cambiar para probar el orden y los fallos sin ejecutar
    migraciones de verdad (el simulador hace lo mismo con sus dependencias).
    """
    ruta = sqlite_file(url)  # antes de borrar: si la dirección no vale, no se toca nada
    delete_database(ruta)
    migrate()
    return seed_fn()


def _confirmar(ruta: Path) -> bool:
    """Enseña qué se va a borrar y pide escribir «si». Sin teclado (EOF) cuenta como un no."""
    estado = "existe" if ruta.exists() else "todavía no existe"
    print("Se va a BORRAR y volver a crear la base de datos de demostración:")
    print(f"  {ruta}  ({estado})")
    print("Se pierde todo lo que tenga: lecturas, alertas, usuarios creados a mano...")
    try:
        respuesta = input("Escribe «si» para continuar: ")
    except EOFError:
        print("No hay teclado para confirmar: usa --si si es lo que quieres.")
        return False
    return respuesta.strip().lower() in ("si", "sí")


def main(
    argv: list[str] | None = None,
    *,
    migrate: Callable[[], None] = migrate_database,
    seed_fn: Callable[[], dict[str, int]] = seed_database,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m demeter.db.reset_demo",
        description="Borra la base de datos de demostración y la deja como nueva: migra y siembra.",
        epilog="Cierra antes la aplicación (reflex run) y la API: con la base abierta no se puede borrar.",
    )
    parser.add_argument("--si", action="store_true", help="no preguntar antes de borrar")
    args = parser.parse_args(argv)

    url = conexion.database_url()
    try:
        ruta = sqlite_file(url)
        if not args.si and not _confirmar(ruta):
            print("Cancelado: no se ha tocado nada.")
            return 1
        print(f"Rehaciendo {ruta} ...")
        creados = reset(url, migrate=migrate, seed_fn=seed_fn)
    except ResetError as error:
        print(f"Error: {error}")
        return 1

    print(
        f"Listo. Base de datos nueva con {creados['users']} usuarios, {creados['parcels']} fincas, "
        f"{creados['sensors']} sensores y {creados['tanks']} depósitos."
    )
    usuarios = ", ".join(username for username, _email, _rol in seed.USERS)
    print(f"Usuarios de prueba: {usuarios} (contraseña: {seed.DEMO_PASSWORD}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
