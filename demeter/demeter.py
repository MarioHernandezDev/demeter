"""Punto de entrada de la app Reflex (``reflex run`` lo carga según ``rxconfig.py``).

- La interfaz: las páginas de ``demeter/pages`` con el tema de ``demeter/theme.py``; el modo
  oscuro (``demeter/components/tema.py``) va en el ``<head>`` de todas.
- La API REST: la app FastAPI de ``demeter/api`` se monta en el mismo servidor con
  ``api_transformer``, así que ``/api/...`` y ``/docs`` salen del backend de Reflex
  (puerto 8000 por defecto).
"""

import os

import reflex as rx

import demeter.pages  # noqa: F401  (registra todas las rutas con @rx.page)
from demeter.api.app import api
from demeter.components import tema
from demeter.components.layout import aviso_conexion
from demeter.despliegue import llamadas_internas, quitar_prefijo, ruta
from demeter.theme import GOOGLE_FONTS, css_global

# En el servidor, las llamadas de la app a su propia API van por 127.0.0.1 (ver despliegue.py).
llamadas_internas(rx.config.get_config().api_url, os.environ.get("DEMETER_API_INTERNA"))

app = rx.App(
    # quitar_prefijo: con DEMETER_RUTA_BASE, /sites/demeter/api/... llega como /api/... (ver despliegue.py)
    api_transformer=[api, quitar_prefijo],
    stylesheets=[GOOGLE_FONTS],
    head_components=[rx.el.style(css_global()), *tema.cabeza(),
        rx.el.link(rel="icon", type="image/png", href=ruta("/marca/logo-negro.png")),
    ],
    html_lang="es",
)
# El aviso de conexión en español en lugar del de Reflex, en el mismo hueco de la envoltura de la app (#224).
app.app_wraps[(5, "Overlay")] = lambda stateful: aviso_conexion() if stateful else None
