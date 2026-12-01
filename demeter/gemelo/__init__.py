"""Motor del gemelo digital: detección de muros de bancal y relieve (fase 2 del plan).

Viene de la demo (``demo/gemelo/``) y se usa desde la API (``demeter/api/gemelo.py``):

- :mod:`.servicio` — la cara que ve la API: habla GeoJSON ``[lon, lat]`` y traduce a la rejilla
  UTM (EPSG:25830) del motor. **Empieza por aquí.**
- :mod:`.deteccion` — detector por visión (antes ``bancales_cv.py``) y descargas del IGN.
- :mod:`.modelo` — clasificador por píxel opcional (Random Forest), si hay un modelo activo.
- :mod:`.mdt_fino` / :mod:`.relieve` — relieve fino MDT02 (capa de escalones e imán).
- :mod:`.dataset` — ejemplos etiquetados para evaluar y entrenar (antes ``dataset_io.py``).
- :mod:`.cache` / :mod:`.rutas` — caché en disco de las descargas y carpetas configurables.

Los módulos pesados (numpy, scipy) solo se importan al usarlos: importar este paquete no cuesta nada.
"""
