"""Estado de la interfaz compartido por el layout (C2, issue #29).

Lo que no es de la sesión ni de una página concreta: por ahora, el contador de
alertas sin leer que se ve en la barra y en las pestañas.
"""

from __future__ import annotations

import reflex as rx


class UIState(rx.State):
    """Estado del layout."""

    # Vale 2 (las de la maqueta) hasta que llega el dato de la API (``GET /api/alerts?unread_only=true``,
    # cabecera X-Total-Count): lo pone el panel (/dashboard) con :meth:`poner_alertas` y, en todas las
    # pantallas con sesión, la vigilancia de alertas del layout (``state/avisos.py``) cada 10 s.
    alertas_sin_leer: int = 2

    # Invitaciones a grupos que me han hecho y no he contestado (las pone la vigilancia de ``avisos.py``).
    invitaciones_pendientes: int = 0

    @rx.var
    def texto_invitaciones(self) -> str:
        """La burbuja del icono «Grupos»: nada si no hay invitaciones."""
        n = self.invitaciones_pendientes
        return "" if n <= 0 else "9+" if n > 9 else str(n)

    @rx.event
    def poner_alertas(self, n: int):
        """Lo llaman otras páginas: ``yield UIState.poner_alertas(n)``."""
        self.alertas_sin_leer = max(0, int(n))

    @rx.var
    def texto_alertas(self) -> str:
        """Lo que se pinta en la burbuja: nada si no hay, y «99+» a partir de 100."""
        n = self.alertas_sin_leer
        return "" if n <= 0 else "99+" if n > 99 else str(n)
