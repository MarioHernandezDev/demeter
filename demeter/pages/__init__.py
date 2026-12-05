"""Páginas de Demeter. Cada módulo registra su ruta con ``@rx.page``.

Importar este paquete (lo hace ``demeter/demeter.py``) basta para dar de alta todas,
incluida la 404.
"""

from demeter.pages import (
    ajustes, alertas, cuenta, cultivos, dashboard, editar_finca, grupos, inicio, login, no_encontrada, parcela, parcela_nueva,
    parcelas, unirse, usuarios,
)

__all__ = [
    "ajustes", "alertas", "cuenta", "cultivos", "dashboard", "editar_finca", "grupos", "inicio", "login", "no_encontrada", "parcela", "parcela_nueva",
    "parcelas", "unirse", "usuarios",
]
