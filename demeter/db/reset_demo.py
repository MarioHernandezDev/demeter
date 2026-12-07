"""Rehace la base de datos de demostración con un solo comando (B8, issue #17).

Antes, volver a empezar de cero eran tres pasos que todo el equipo tuvo que repetir varias veces
(al cambiar el seed, al añadir una tabla...): borrar ``data/demeter.db``, ``reflex db migrate`` y
``python -m demeter.db.seed``. Este módulo los junta y, sobre todo, los hace SIN poder equivocarse
de fichero:

    python -m demeter.db.reset_demo                  # pide confirmación
    python -m demeter.db.reset_demo --si             # sin preguntar (para scripts)
    python -m demeter.db.reset_demo --historico      # y además 30 días de lecturas (la demo)
    python -m demeter.db.reset_demo --historico 7    # ... o los días que se quieran

Antes de ejecutarlo hay que cerrar la aplicación (``reflex run``) y la API: si tienen la base de
datos abierta, Windows no deja borrarla y el script avisa en vez de dejarla a medias.

Qué NO hace, a propósito:

- No borra la carpeta ``data/``, solo el fichero de la base de datos (y los que SQLite deja
  pegados a él). En esa carpeta viven también ``clima_cache.json`` (el clima sin internet) y
  ``data/gemelo/``, que no son de la base de datos y no se pueden volver a generar sin conexión.
- Al terminar crea la «Parcela por defecto» (gemelo 3D, árboles, riego, balsa, sensores y lecturas) con la API en
  este mismo proceso (``demeter.db.finca_demo.ApiLocal``): no hace falta la aplicación en marcha. El gemelo 3D baja
  el relieve del IGN; sin internet la finca sale igual, sin gemelo, y se avisa.
- No toca ninguna base de datos que no sea un fichero SQLite (si alguien apuntara
  ``DEMETER_DATABASE_URL`` a un servidor, esto se niega a borrar nada).
"""

import argparse
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

from sqlalchemy.engine import make_url

from demeter.db import conexion, cultivos_datos, seed


class ResetError(Exception):
    """No se puede rehacer la base de datos. El mensaje se le enseña tal cual al usuario."""


# Ficheros que SQLite puede dejar junto a la base de datos según su modo de diario. Si se borra
# solo el ``.db`` y se queda un ``-wal`` viejo, la base nueva podría arrancar con restos de la anterior.
_SUFIJOS_SQLITE = ("-journal", "-wal", "-shm")


DIAS_PARCELA = 7  # días de lecturas de la «Parcela por defecto» como mínimo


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
    """Rellena la base de datos recién migrada con los datos de ejemplo (``demeter.db.seed``).

    Después del seed, el catálogo de cultivos y lo plantado en cada finca (``cultivos_datos``): en la misma
    sesión y el mismo ``commit``. El resultado es el del seed, sin esas cifras: el resumen que se le enseña
    al usuario («3 usuarios, 3 fincas...») no cambia."""
    with conexion.open_session() as session:
        creados = seed.seed(session)
        cultivos_datos.seed_cultivos(session)
        session.commit()
    return creados


def historico_database(dias: int) -> int:
    """Carga ``dias`` días de lecturas inventadas (``simulator.historico``). Devuelve cuántas.

    Se importa aquí dentro y no arriba: el simulador depende de este paquete (usa su seed), y así
    este módulo no carga el simulador entero cuando no se pide el histórico.
    """
    from simulator.historico import cargar

    return cargar(dias)


def parcela_por_defecto_database(dias: int) -> None:
    """Crea la «Parcela por defecto» (árboles, riego, balsa, sensores, gemelo 3D y ``dias`` de lecturas).

    Va al final: usa la API en este mismo proceso (``finca_demo.ApiLocal``) y necesita el seed hecho. El gemelo 3D
    baja el relieve del IGN: sin internet la finca sale igual, sin gemelo, y se avisa."""
    from demeter.db import finca_demo

    try:
        r = finca_demo.crear_parcela_por_defecto(dias=dias)
    except finca_demo.ErrorFinca as error:
        raise ResetError(
            f"La base de datos está creada y sembrada, pero ha fallado la «Parcela por defecto»: {error}"
        ) from error
    print(f"«Parcela por defecto» lista: {r.arboles} árboles, {r.tuberias} tuberías, la balsa «{r.deposito}», "
          f"{len(r.sensores)} sensores y {r.lecturas} lecturas.")
    for aviso in r.avisos:
        print("Aviso:", aviso)


def reset(
    url: str,
    *,
    migrate: Callable[[], None] = migrate_database,
    seed_fn: Callable[[], dict[str, int]] = seed_database,
    historico_fn: Callable[[int], int] = historico_database,
    parcela_fn: Callable[[int], None] | None = None,
    dias_historico: int = 0,
) -> dict[str, int]:
    """Borra la base de datos, la migra y la rellena, en ese orden. Devuelve lo que creó el seed.

    Con ``dias_historico`` > 0, después del seed carga esos días de lecturas y añade al resultado la
    clave ``lecturas`` con cuántas guardó. Va siempre DESPUÉS del seed: las lecturas necesitan que
    los sensores existan.

    ``migrate``, ``seed_fn`` e ``historico_fn`` se pueden cambiar para probar el orden y los fallos
    sin ejecutar migraciones de verdad (el simulador hace lo mismo con sus dependencias).
    """
    ruta = sqlite_file(url)  # antes de borrar: si la dirección no vale, no se toca nada
    delete_database(ruta)
    migrate()
    creados = seed_fn()
    if dias_historico > 0:
        try:
            creados = {**creados, "lecturas": historico_fn(dias_historico)}
        except Exception as error:  # noqa: BLE001 - se le explica al usuario qué queda hecho
            raise ResetError(
                f"La base de datos está creada y sembrada, pero ha fallado el histórico: {error}\n"
                "Se puede repetir sin rehacer nada con: python -m simulator.historico"
            ) from error
    if parcela_fn is not None:  # la última: necesita el seed (cuentas y grupo) y no la toca el histórico
        parcela_fn(max(dias_historico, DIAS_PARCELA))
    return creados


def _confirmar(ruta: Path, dias_historico: int = 0) -> bool:
    """Enseña qué se va a borrar y pide escribir «si». Sin teclado (EOF) cuenta como un no."""
    estado = "existe" if ruta.exists() else "todavía no existe"
    print("Se va a BORRAR y volver a crear la base de datos de demostración:")
    print(f"  {ruta}  ({estado})")
    print("Se pierde todo lo que tenga: lecturas, alertas, usuarios creados a mano...")
    if dias_historico:
        print(f"Después se cargarán {_dias(dias_historico)} de lecturas inventadas (tarda unos segundos).")
    try:
        respuesta = input("Escribe «si» para continuar: ")
    except EOFError:
        print("No hay teclado para confirmar: usa --si si es lo que quieres.")
        return False
    return respuesta.strip().lower() in ("si", "sí")


def _dias(n: int) -> str:
    return "1 día" if n == 1 else f"{n} días"


def pasos_siguientes() -> list[str]:
    """Las líneas que se le enseñan al usuario al terminar. Es una función aparte, y no un ``print`` suelto en
    ``main``, para poder probar el texto sin ejecutar nada."""
    return [
        "Ya solo falta arrancar la aplicación (en otra terminal):   reflex run",
        "  Opcional, para que las lecturas se muevan en directo:   python -m simulator --rapido",
    ]


def main(
    argv: list[str] | None = None,
    *,
    migrate: Callable[[], None] = migrate_database,
    seed_fn: Callable[[], dict[str, int]] = seed_database,
    historico_fn: Callable[[int], int] = historico_database,
    parcela_fn: Callable[[int], None] | None = None,
) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m demeter.db.reset_demo",
        description="Borra la base de datos de demostración y la deja como nueva: migra y siembra.",
        epilog="Cierra antes la aplicación (reflex run) y la API: con la base abierta no se puede borrar.",
    )
    parser.add_argument("--si", action="store_true", help="no preguntar antes de borrar")
    parser.add_argument(
        "--historico", nargs="?", type=int, const=30, default=None, metavar="DIAS",
        help="después del seed, cargar DIAS días de lecturas inventadas (30 si no se indica)",
    )
    args = parser.parse_args(argv)
    dias_historico = 0  # 0 = sin histórico (no se pidió ``--historico``)
    if args.historico is not None:
        from simulator.historico import MAX_DIAS  # import perezoso: ver ``historico_database``

        # Antes de borrar nada: un número imposible no debe costar la base de datos.
        if not 1 <= args.historico <= MAX_DIAS:
            parser.error(f"--historico tiene que estar entre 1 y {MAX_DIAS} días")
        dias_historico = args.historico

    if parcela_fn is None:
        parcela_fn = parcela_por_defecto_database  # se busca al llamar (no al definir): las pruebas lo cambian
    url = conexion.database_url()
    try:
        ruta = sqlite_file(url)
        if not args.si and not _confirmar(ruta, dias_historico):
            print("Cancelado: no se ha tocado nada.")
            return 1
        print(f"Rehaciendo {ruta} ...")
        creados = reset(
            url, migrate=migrate, seed_fn=seed_fn,
            historico_fn=historico_fn, parcela_fn=parcela_fn, dias_historico=dias_historico,
        )
    except ResetError as error:
        print(f"Error: {error}")
        return 1

    resumen = (
        f"Listo. Base de datos nueva con {creados['users']} usuarios, {creados['parcels']} fincas, "
        f"{creados['sensors']} sensores y {creados['tanks']} depósitos"
    )
    if "lecturas" in creados:
        lecturas = f"{creados['lecturas']:,}".replace(",", ".")  # 604.800, a la española
        resumen += f", más {_dias(dias_historico)} de histórico ({lecturas} lecturas)"
    print(resumen + ".")
    usuarios = ", ".join(username for username, _email, _rol in seed.USERS)
    print(f"Usuarios de prueba: {usuarios} (contraseña: {seed.DEMO_PASSWORD}).")
    # Solo cuando todo ha ido bien: si algo falla, arriba ya se ha devuelto 1 y estos pasos no tienen sentido.
    print()
    print("\n".join(pasos_siguientes()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
