"""``MapaParcelas``: el mapa de ``/parcelas`` (C4, issue #31).

El componente React está en ``assets/parcelas/mapa.jsx`` (librería local, como ``Cabina3D``) y
usa MapLibre GL (BSD-3), instalado como dependencia npm. Recibe las tarjetas que arma
:mod:`demeter.state.parcelas_vista` y avisa con ``on_seleccionar(id)`` cuando se pulsa una finca.

Los marcadores y la ficha se actualizan por diferencia (no se recrean cada refresco) y el componente emite
los eventos DOM ``parc:mapa-listo`` y ``parc:marcadores`` para el JS de animaciones de la página.
"""

from __future__ import annotations

import reflex as rx
from reflex.vars import Var

MAPLIBRE = "maplibre-gl@5.24.1"


class MapaParcelas(rx.Component):
    """Mapa de las fincas con capas (estado, humedad, depósitos, sin señal), fondo OSM o PNOA y relieve 3D."""

    library = rx.asset("parcelas/mapa.jsx").importable_path
    tag = "MapaParcelas"
    lib_dependencies: list[str] = [MAPLIBRE]

    fincas: Var[list[dict]]
    destacada: Var[int]  # finca con la ficha abierta (puede cambiar sola al reordenar); no mueve la cámara
    seleccionada: Var[int]  # elección del usuario (0 = ninguna); solo al cambiar, la cámara vuela hasta ella
    resaltada: Var[int]  # finca resaltada desde la lista (contorno más grueso y marcador elevado); no mueve la cámara
    capa: Var[str]
    fondo: Var[str]
    tresd: Var[bool]  # relieve levantado y cámara inclinada
    colocando: Var[bool]  # modo «colocar» del alta: mira, aviso flotante y un clic fija la chincheta (las fincas no se eligen)
    pin: Var[list[float]]  # [lat, lon] de la chincheta del alta (vacío = sin chincheta); se mueve si se editan las coordenadas

    on_seleccionar: rx.EventHandler[lambda finca_id: [finca_id]]
    on_colocar: rx.EventHandler[lambda lat, lon: [lat, lon]]  # clic en modo colocar (6 decimales)


mapa_parcelas = MapaParcelas.create
