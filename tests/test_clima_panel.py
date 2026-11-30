"""Tarjeta «7 días» del panel: formato de ``daily`` (``demeter/state/clima_panel.py``)."""

from datetime import date, datetime, timezone

from demeter.state.clima_panel import aviso_clima, dias_tarjeta, elegir_finca, etiqueta_dia, icono

HOY = date(2026, 11, 30)  # lunes


def _dia(fecha: str, **extra) -> dict:
    base = {
        "date": fecha,
        "temperature_max_c": 16.4,
        "temperature_min_c": 9.6,
        "rain_probability_pct": 10,
        "rain_mm": 0,
        "description": "Despejado",
        "condition": "sun",
    }
    return base | extra


def test_etiqueta_hoy_y_dias_de_la_semana():
    assert etiqueta_dia(HOY, HOY) == "Hoy"
    assert etiqueta_dia(date(2026, 12, 1), HOY) == "Mar"
    assert etiqueta_dia(date(2026, 12, 6), HOY) == "Dom"


def test_dias_redondea_y_formatea():
    [d] = dias_tarjeta([_dia("2026-11-30")], HOY)
    assert d["dia"] == "Hoy"
    assert (d["max"], d["min"], d["lluvia"]) == ("16º", "10º", "10 %")
    assert d["clase"] == ""
    assert "<circle" in d["icono"]  # sol


def test_lluvia_se_destaca_por_condicion_o_probabilidad():
    lluvia, probable, seco = dias_tarjeta(
        [
            _dia("2026-12-01", condition="drizzle", rain_probability_pct=20),
            _dia("2026-12-02", condition="cloud", rain_probability_pct=70),
            _dia("2026-12-03", condition="cloud", rain_probability_pct=20),
        ],
        HOY,
    )
    assert lluvia["clase"] == probable["clase"] == "is-rain"
    assert seco["clase"] == ""


def test_maximo_siete_dias_y_se_salta_fechas_rotas():
    daily = [_dia(f"2026-12-{n:02d}") for n in range(1, 10)]
    assert len(dias_tarjeta(daily, HOY)) == 7
    assert dias_tarjeta([{"date": "no-es-fecha"}, _dia("2026-12-01")], HOY)[0]["dia"] == "Mar"


def test_icono_desconocido_es_una_nube():
    assert icono(None) == icono("cloud") == icono("granizo")
    assert icono("storm") != icono("cloud")


def test_aviso_solo_con_datos_viejos():
    ahora = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
    assert aviso_clima({"stale": False, "updated_at": "2026-11-30T09:00:00Z"}, ahora) == ""
    assert aviso_clima({"stale": True, "updated_at": "2026-11-30T09:00:00Z"}, ahora) == (
        "Sin conexión · actualizado hace 3 h"
    )


def test_elegir_finca_del_panel():
    otra = {"id": 1, "name": "Huerta Motril", "is_active": True}
    costa = {"id": 3, "name": "Finca La Costa", "is_active": True}
    assert elegir_finca([otra, costa]) == costa
    assert elegir_finca([otra]) == otra
    assert elegir_finca([{**costa, "is_active": False}]) is None
    assert elegir_finca([]) is None
    assert elegir_finca([otra, costa], pedida=str(otra["id"])) == otra  # ?parcela= manda
    assert elegir_finca([otra, costa], pedida="999") == costa  # si no existe, la de siempre
