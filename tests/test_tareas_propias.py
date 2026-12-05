"""Reparto de las tareas propias del panel en «hoy» (con atrasadas) y «próximas» (``parcela_vista.tareas_propias``)."""

from datetime import date

from demeter.state.parcela_vista import dia_corto, tareas_propias

HOY = date(2026, 12, 4)  # viernes


def t(i, dia, done=False):
    return {"id": i, "title": f"t{i}", "due_on": dia, "done": done}


def test_reparto_hoy_atrasadas_y_proximas():
    de_hoy, proximas = tareas_propias(
        [t(1, "2026-12-04"), t(2, "2026-12-02"), t(3, "2026-12-08"), t(4, "2026-12-05"), t(5, "2026-12-06", done=True)], HOY,
    )
    assert [x["propia_id"] for x in de_hoy] == [1, 2]
    assert de_hoy[1]["cuando"].startswith("atrasada")
    assert all(x["alerta_id"] == 0 and x["n"] == 1 for x in de_hoy)
    assert [(p["id"], p["cuando"]) for p in proximas] == [(4, "mañana"), (3, "mar 8 dic")]  # la hecha no sale


def test_fecha_rota_se_ignora():
    assert tareas_propias([t(1, "nada")], HOY) == ([], [])


def test_dia_corto():
    assert dia_corto(date(2026, 12, 5), HOY) == "mañana"
    assert dia_corto(date(2027, 1, 1), HOY) == "vie 1 ene"
