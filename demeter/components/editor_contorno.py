"""``EditorContorno``: el mapa donde se dibuja el contorno de una parcela nueva.

Fase 1 del gemelo digital (``docs/plan-gemelo-digital.md``). El componente React está en
``assets/gemelo/contorno.jsx`` (librería local, como ``MapaParcelas``) y usa MapLibre GL.

- ``paso``: ``"ubicar"`` (solo se mueve el mapa), ``"contorno"`` (se dibuja y se edita),
  ``"datos"`` y ``"listo"`` (se ve el contorno, sin editarlo).
- ``on_contorno(datos)``: cada vez que cambia el dibujo, con ``boundary`` (GeoJSON ``[lon, lat]``
  o ``None`` si aún no vale), ``area_m2``, ``perimetro_m``, ``lado_max_m``, ``valido`` y ``motivo``.
- ``on_vista(datos)``: al mover el mapa, con el ``zoom``.
- ``on_lugar(texto)``: el municipio donde cae el contorno (OpenStreetMap), para proponerlo.
"""

from __future__ import annotations

import reflex as rx
from reflex.vars import Var

from demeter.components.mapa_parcelas import MAPLIBRE


class EditorContorno(rx.Component):
    """Mapa con ortofoto PNOA, buscador, Catastro y herramientas para dibujar el contorno."""

    library = rx.asset("gemelo/contorno.jsx").importable_path
    tag = "EditorContorno"
    lib_dependencies: list[str] = [MAPLIBRE]

    paso: Var[str]

    on_contorno: rx.EventHandler[lambda datos: [datos]]
    on_vista: rx.EventHandler[lambda datos: [datos]]
    on_lugar: rx.EventHandler[lambda texto: [texto]]


editor_contorno = EditorContorno.create
