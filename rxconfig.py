"""Configuración de Reflex. Arranque en local: ``reflex run`` (ver README)."""

import os

import reflex as rx
from reflex.plugins.sitemap import SitemapPlugin

from demeter.entorno import cargar

# Lee el fichero .env (sin pisar lo que ya esté definido en el entorno) antes de configurar nada.
cargar()

# En el servidor la app cuelga de una carpeta (DEMETER_RUTA_BASE=/sites/demeter). En local, vacío.
from demeter.despliegue import RUTA  # noqa: E402  (después de leer el .env)

# En `reflex run`, Reflex reinicia el backend cuando cambia un archivo del proyecto. Ignora los
# *.db, pero no el demeter.db-journal que SQLite crea en data/ en cada escritura: cada lectura
# del simulador reiniciaba el backend y, con él, el secreto JWT aleatorio (se cerraban todas las
# sesiones). data/ solo guarda la base de datos, así que se saca de la vigilancia.
os.environ.setdefault("REFLEX_HOT_RELOAD_EXCLUDE_PATHS", "data")

config = rx.Config(
    app_name="demeter",
    # Base de datos: SQLite en local por defecto. Para otro motor basta con
    # definir DEMETER_DATABASE_URL (ya está en .env.example), sin tocar código.
    db_url=os.environ.get("DEMETER_DATABASE_URL", "sqlite:///data/demeter.db"),
    # El sitemap no hace falta: es una app privada salvo la portada.
    disable_plugins=[SitemapPlugin],
    frontend_path=RUTA,
)