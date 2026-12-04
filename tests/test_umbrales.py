"""Qué umbral vale para un sensor (``demeter/services/umbrales.py``, issue #176).

Son reglas puras: no hace falta base de datos. Cubren las tres reglas (el del sensor si lo cambió alguien,
el del cultivo si no, el del sensor si no hay cultivo) y cómo se sabe en qué cultivo está un sensor.
"""

import pytest

from demeter.api import schemas as s
from demeter.api.geo import offset, rectangle
from demeter.services import sensores_catalogo as catalogo
from demeter.services.umbrales import (
    ORIGEN_CULTIVO,
    ORIGEN_SENSOR,
    Umbral,
    cultivo_del_sensor,
    es_umbral_propio,
    umbral_de_partida,
    umbral_efectivo,
    zona_del_sensor,
)

LAT, LON = 36.7174, -3.4301
TOMATE = (60.0, 80.0)


def zona(id, crop, w=100, h=50, dx=0, dy=0):
    return s.Zone(id=id, parcel_id=1, name=f"Zona {id}", type="crop", crop=crop,
                  boundary=rectangle(LAT, LON, w, h, dx, dy), area_m2=w * h)


def punto(dx=0, dy=0):
    lon, lat = offset(LAT, LON, dx, dy)
    return lat, lon


# ---------------------------------------------------------------- el umbral de partida de un tipo


@pytest.mark.parametrize("tipo", list(catalogo.CATALOGO))
def test_el_umbral_de_partida_es_el_del_catalogo(tipo):
    datos = catalogo.CATALOGO[tipo]
    assert umbral_de_partida(tipo) == (datos["umbral_bajo"], datos["umbral_alto"])


def test_un_tipo_desconocido_no_tiene_umbral_de_partida():
    assert umbral_de_partida("presion") == (None, None)


@pytest.mark.parametrize("tipo", list(catalogo.CATALOGO))
def test_el_valor_de_partida_no_es_un_umbral_propio(tipo):
    assert es_umbral_propio(tipo, *umbral_de_partida(tipo)) is False


def test_cambiar_un_lado_si_es_un_umbral_propio():
    bajo, alto = umbral_de_partida("humedad_suelo")
    assert es_umbral_propio("humedad_suelo", bajo + 5, alto) is True
    assert es_umbral_propio("humedad_suelo", bajo, alto - 5) is True


def test_vaciar_un_lado_es_un_umbral_propio():
    # quitar el máximo es una decisión de quien guarda, no el valor de partida
    bajo, _ = umbral_de_partida("humedad_suelo")
    assert es_umbral_propio("humedad_suelo", bajo, None) is True


def test_un_umbral_de_un_solo_lado_sigue_sin_ser_propio_si_no_se_toca():
    # la luminosidad nace solo con máximo (100): guardarlo igual no cambia nada, cambiarlo o ponerle mínimo sí
    assert umbral_de_partida("luminosidad") == (None, 100.0)
    assert es_umbral_propio("luminosidad", None, 100.0) is False
    assert es_umbral_propio("luminosidad", None, 80.0) is True
    assert es_umbral_propio("luminosidad", 10.0, 100.0) is True


# ---------------------------------------------------------------- el umbral que vale


def test_si_alguien_cambio_el_umbral_manda_el_del_sensor_aunque_haya_cultivo():
    u = umbral_efectivo(custom_thresholds=True, sensor_low=40.0, sensor_high=70.0, rango_cultivo=TOMATE)
    assert u == Umbral(40.0, 70.0, ORIGEN_SENSOR)


def test_si_nadie_lo_cambio_manda_el_del_cultivo():
    u = umbral_efectivo(custom_thresholds=False, sensor_low=25.0, sensor_high=60.0, rango_cultivo=TOMATE)
    assert u == Umbral(60.0, 80.0, ORIGEN_CULTIVO)


def test_sin_cultivo_manda_el_del_sensor():
    u = umbral_efectivo(custom_thresholds=False, sensor_low=25.0, sensor_high=60.0, rango_cultivo=None)
    assert u == Umbral(25.0, 60.0, ORIGEN_SENSOR)


def test_un_rango_vacio_cuenta_como_si_no_hubiera_cultivo():
    u = umbral_efectivo(custom_thresholds=False, sensor_low=25.0, sensor_high=60.0, rango_cultivo=(None, None))
    assert u.origen == ORIGEN_SENSOR and (u.low, u.high) == (25.0, 60.0)


def test_el_cultivo_puede_dar_solo_un_lado():
    u = umbral_efectivo(custom_thresholds=False, sensor_low=25.0, sensor_high=60.0, rango_cultivo=(10.0, None))
    assert u == Umbral(10.0, None, ORIGEN_CULTIVO)


def test_el_sensor_sin_umbrales_y_sin_cultivo_no_genera_margen():
    u = umbral_efectivo(custom_thresholds=False, sensor_low=None, sensor_high=None)
    assert u == Umbral(None, None, ORIGEN_SENSOR)


# ---------------------------------------------------------------- en qué zona está el sensor


def test_el_sensor_dentro_de_una_zona_toma_su_cultivo():
    zonas = [zona(1, "tomate", dx=-100), zona(2, "olivo", dx=100)]
    assert zona_del_sensor(*punto(-100), zonas).id == 1
    assert zona_del_sensor(*punto(100), zonas).id == 2


def test_el_sensor_fuera_de_toda_zona_no_tiene_zona():
    assert zona_del_sensor(*punto(500, 500), [zona(1, "tomate")]) is None


def test_un_sensor_sin_coordenadas_no_tiene_zona():
    zonas = [zona(1, "tomate")]
    assert zona_del_sensor(None, None, zonas) is None
    assert zona_del_sensor(LAT, None, zonas) is None
    assert zona_del_sensor(None, LON, zonas) is None


def test_las_zonas_sin_cultivo_no_cuentan():
    # un camino o una balsa no plantan nada: el sensor que cae encima cae a la finca
    assert zona_del_sensor(*punto(), [zona(1, None)]) is None


def test_si_cae_en_varias_zonas_vale_la_mas_pequena():
    grande = zona(1, "olivo", w=200, h=100)
    pequena = zona(2, "tomate", w=40, h=20)
    assert zona_del_sensor(*punto(), [grande, pequena]).id == 2
    assert zona_del_sensor(*punto(), [pequena, grande]).id == 2


# ---------------------------------------------------------------- el cultivo del sensor


def test_el_cultivo_del_sensor_es_el_de_su_zona_aunque_la_finca_tenga_otro():
    assert cultivo_del_sensor(*punto(), [zona(1, "tomate")], "olivo") == "tomate"


def test_sin_zona_vale_el_cultivo_de_la_finca():
    assert cultivo_del_sensor(*punto(500, 500), [zona(1, "tomate")], "olivo") == "olivo"
    assert cultivo_del_sensor(None, None, [zona(1, "tomate")], "olivo") == "olivo"


def test_sin_zona_ni_cultivo_de_finca_no_hay_cultivo():
    assert cultivo_del_sensor(None, None, [], None) is None
    assert cultivo_del_sensor(None, None, [], "") is None
