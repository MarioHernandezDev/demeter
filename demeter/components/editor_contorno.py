"""``EditorContorno``: el mapa donde se dibuja el contorno de una parcela nueva.

Fase 1 del gemelo digital (``docs/plan-gemelo-digital.md``). El componente React está en
``assets/gemelo/contorno.jsx`` (librería local, como ``MapaParcelas``) y usa MapLibre GL.

- ``paso``: ``"contorno"`` (se dibuja y se edita; sin dibujo, el mapa se centra en ``lugar``);
  en el resto el contorno se ve, sin editarlo.
- ``lugar``: el municipio o paraje de los datos.
- ``on_contorno(datos)``: cada vez que cambia el dibujo, con ``boundary`` (GeoJSON ``[lon, lat]``
  o ``None`` si aún no vale), ``area_m2``, ``perimetro_m``, ``lado_max_m``, ``valido`` y ``motivo``.
- ``on_vista(datos)``: al mover el mapa, con el ``zoom`` y el ``centro`` ``[lon, lat]``.

En el paso ``"bancales"`` monta además el editor de muros (``assets/gemelo/muros.jsx``): recibe
los muros que manda el estado (``muros`` + ``version``), deja revisarlos, dibujarlos y borrarlos,
y devuelve cada cambio con ``on_muros``; ``on_iman(ids)`` pide pegarlos al relieve.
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
    lugar: Var[str]
    forma: Var[list]  # modo manual: esquinas [lon, lat] que pasan a ser el contorno…
    version_forma: Var[int]  # …cada vez que sube
    contorno: Var[dict]  # contorno de la parcela ya creada: el editor lo usa si se recarga la página

    # Paso «bancales» (fase 3, assets/gemelo/muros.jsx)
    parcela: Var[int]  # id de la parcela creada: clave del borrador de muros en el navegador
    muros: Var[list[dict]]  # muros que manda el estado (detección, imán)…
    actuales: Var[list[dict]]  # los muros que tiene ahora el estado: de aquí arranca el editor al montarse
    version: Var[int]  # …cada vez que sube, el editor los toma como nuevos (con deshacer)
    iman: Var[bool]  # hay MDT02 en la zona: enseñar el imán
    ocupado: Var[bool]
    detectando: Var[bool]
    dibujar: Var[int]  # al subir, el editor de muros pasa a la herramienta Dibujar («Dibujar a mano»)

    # Editor por capas (fase 6, assets/gemelo/elementos.jsx)
    capa: Var[str]  # «bancales» o la capa de elementos que se edita (arboles…)
    elementos: Var[list[dict]]  # elementos que manda el estado…
    elementos_actuales: Var[list[dict]]  # …los que tiene ahora (de aquí arranca al montarse)
    version_elementos: Var[int]
    defecto_elemento: Var[dict]  # subtype y height_m de los nuevos (p. ej. el cultivo de la parcela)
    marco_plantacion: Var[dict]  # {entre, calle} en metros, para «Fila» y «Rellenar» (fase 7)
    zonas: Var[list]  # anillos [[lon, lat]...] de los bancales guardados: lo que «Rellenar» llena
    rellenar_todo: Var[int]  # al subir, rellena todos los bancales de una vez (fase 7b)

    on_contorno: rx.EventHandler[lambda datos: [datos]]
    on_vista: rx.EventHandler[lambda datos: [datos]]
    on_muros: rx.EventHandler[lambda datos: [datos]]  # {muros, metros} tras cada cambio
    on_iman: rx.EventHandler[lambda ids: [ids]]  # ids de los muros a pegar (vacío = todos)
    on_elementos: rx.EventHandler[lambda datos: [datos]]  # {elementos} tras cada cambio


editor_contorno = EditorContorno.create
