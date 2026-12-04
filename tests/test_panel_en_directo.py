"""En directo del panel: una lectura que llega tarde por el bus no devuelve la tarjeta a un valor viejo."""

from demeter.state.parcela import ParcelaState

SENSOR = {"id": "t001", "parcel_id": 1, "type": "temperatura", "unit": "ºC", "description": "Estación norte",
          "threshold_low": 8, "threshold_high": 35}
DASH = {
    "parcel": {"id": 1, "name": "Finca La Costa", "location": "Carchuna, Motril"},
    "sensors": [{"sensor": SENSOR, "last": {"sensor_id": "t001", "timestamp": "2026-12-04T14:06:00Z", "value": 43.6}}],
    "alerts": [],
}


def lectura(hora: str, valor: float) -> dict:
    return {"sensor_id": "t001", "timestamp": f"2026-12-04T{hora}Z", "value": valor, "type": "temperatura", "unit": "ºC"}


def valor(st: ParcelaState) -> float:
    return st._dashboard.sensors[0].last.value


def test_la_lectura_vieja_no_pisa_la_nueva():
    st = ParcelaState(_reflex_internal_init=True)
    st._poner_dashboard(DASH)
    st._aplicar_lectura(lectura("14:05:59", 19.7))  # más vieja que la del dashboard: se ignora
    assert valor(st) == 43.6
    st._aplicar_lectura(lectura("14:06:00", 20.1))  # la misma hora tampoco
    assert valor(st) == 43.6
    st._aplicar_lectura(lectura("14:06:02", 44.0))  # más nueva: se pinta
    assert valor(st) == 44.0
