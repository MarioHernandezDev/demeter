"""``Gemelo3D``: visor 3D del gemelo digital de una parcela (fase 4, ``docs/plan-gemelo-digital.md``).

El componente React está en ``assets/gemelo/vista3d.jsx`` y usa three.js (como ``Cabina3D``). Pide
la escena y la ortofoto directamente a la API con el token del usuario (son binarios grandes que no
conviene pasar por el estado de Reflex):

- ``api``: dónde está la API (``rx.config.get_config().api_url``); ``token``: el del usuario.
- ``parcela``: id de la parcela; ``version``: al subir, vuelve a pedir la escena (tras guardar).
- ``on_alturas({alturas, cambios})``: cotas fijadas a mano (``[{punto: [lon, lat], cota_m}]``),
  para guardarlas con ``PUT /api/parcels/{id}/terreno``.
- ``on_resumen({bancales, desnivel_m})``: al cargar la escena.
- ``on_caducada()``: la API dijo 401 (sesión caducada).
"""

from __future__ import annotations

import reflex as rx
from reflex.vars import Var

THREE = "three@0.160.0"


class Gemelo3D(rx.Component):
    """Superficie escalonada de la finca con la ortofoto, órbita y edición de cotas por bancal."""

    library = rx.asset("gemelo/vista3d.jsx").importable_path
    tag = "Gemelo3D"
    lib_dependencies: list[str] = [THREE]

    api: Var[str]
    token: Var[str]
    parcela: Var[int]
    version: Var[int]
    # modo="panel" (centro de /dashboard): solo mirar, maqueta de líneas y sensores flotando
    modo: Var[str]
    capa: Var[str]  # panel: "color" (ortofoto, color real), "colores" (suelo verde liso) o "bn" (blanco y negro)
    sensores: Var[list[dict]]  # [{id, nombre, valor, clase, lon, lat}]
    sel: Var[str]  # sensor elegido (su etiqueta va resaltada)
    objetos: Var[list[dict]]  # elementos (árboles, invernaderos, tuberías) mientras se editan; sin él, los guardados

    on_sensor: rx.EventHandler[lambda sensor_id: [sensor_id]]
    on_alturas: rx.EventHandler[lambda datos: [datos]]
    on_resumen: rx.EventHandler[lambda datos: [datos]]
    on_caducada: rx.EventHandler[lambda: []]  # la API respondió 401
    # «Editar finca» (fase 3 del editor de fincas): tocar el terreno avisa con {lon, lat} en vez de elegir bancal
    on_suelo: rx.EventHandler[lambda datos: [datos]]
    colocar: Var[bool]  # cursor de colocar
    marca: Var[list]  # [lon, lat] del elemento elegido (anillo amarillo); vacío = ninguno


gemelo3d = Gemelo3D.create
