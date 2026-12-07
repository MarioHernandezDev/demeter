"""Textos y gráficas de «Datos de la finca» del panel (``demeter/state/datos_finca_vista.py``, #122)."""

from datetime import date, datetime, timedelta, timezone

from demeter.state.datos_finca_vista import (
    ALTO, ANCHO, desde_periodo, euros, grafica_prediccion, vista_cobertura, vista_economia, vista_riego,
)

T0 = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
SENSOR = {"id": "h001", "type": "humedad_suelo", "unit": "%", "description": "Bancal 3",
          "threshold_low": 25, "threshold_high": 60}


def iso(dt):
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def prediccion(valores, crossing=None, trend="falling"):
    return {"trend": trend, "crossing": crossing, "points": [
        {"time": iso(T0 + timedelta(hours=i + 1)), "value": v, "lower": v - 1, "upper": v + 1}
        for i, v in enumerate(valores)]}


# ---------------------------------------------------------------- gráfica


def test_grafica_traza_linea_y_banda_dentro_del_lienzo():
    g = grafica_prediccion(prediccion([40 - i for i in range(24)]), SENSOR, T0)
    assert g["hay"] and g["linea"].startswith("M0.0,") and g["banda"].endswith(" Z")
    coords = [c for parte in g["linea"][1:].split(" L") for c in [parte.split(",")]]
    assert all(0 <= float(x) <= ANCHO and 0 <= float(y) <= ALTO for x, y in coords)
    assert g["tendencia"] == "Baja" and g["flecha"] == "↘"
    assert g["ahora"] == "40 %" and g["dentro_24h"] == "17 %"


def test_umbral_fuera_de_lo_que_se_ve_no_se_dibuja():
    g = grafica_prediccion(prediccion([40] * 24, trend="stable"), SENSOR, T0)
    assert g["y_bajo"] == -1 and g["y_alto"] == -1  # 25 y 60 quedan lejos de 39–41


def test_cruce_de_umbral_se_marca_y_se_cuenta():
    vals = [30 - i for i in range(24)]
    cruce = {"type": "LOW", "at": iso(T0 + timedelta(hours=7)), "value": 24}
    g = grafica_prediccion(prediccion(vals, cruce), SENSOR, T0)
    assert g["cruce_x"] > 0 and g["cruce_y"] >= 0 and g["y_bajo"] >= 0
    assert g["tono"] == "alerta"
    assert "por debajo de su mínimo hoy a las 18:00" in g["aviso"]  # 17:00 UTC = 18:00 en Madrid


def test_si_ya_esta_fuera_de_margen_lo_dice():
    g = grafica_prediccion(prediccion([22 - i * 0.5 for i in range(24)]), SENSOR, T0)  # mínimo 25
    assert g["tono"] == "alerta" and g["aviso"].startswith("Ya está por debajo de su mínimo (25 %)")


def test_sin_puntos_avisa():
    g = grafica_prediccion({"points": []}, SENSOR, T0)
    assert not g["hay"] and "Sin datos" in g["aviso"]


def test_serie_plana_no_divide_entre_cero():
    assert grafica_prediccion(prediccion([20.0] * 24, trend="stable"), SENSOR, T0)["linea"]


# ---------------------------------------------------------------- riego


def test_consejo_de_regar_con_zonas_en_hora_local():
    v = vista_riego({
        "action": "irrigate", "summary": "Regar 14 150 L…", "total_liters": 14150, "available_l": 14150,
        "enough_water": True, "factors": {"soil_moisture_pct": 22.0, "rain_probability_pct": 35,
                                          "rain_mm_24h": 1.2, "tank_level_pct": 56.6},
        "zones": [{"zone_name": "Aguacates norte", "liters": 8613, "start_at": "2026-12-03T06:00:00Z",
                   "duration_min": 29, "reason": "Suelo al 22 %"}],
    })
    assert v["titulo"] == "Regar" and v["tono"] == "riego"
    assert v["litros"] == "14.150 L" and v["zonas"][0]["hora"] == "07:00"
    assert v["factores"][0] == {"k": "Humedad del suelo", "v": "22,0 %"}


def test_consejo_sin_datos_y_falta_de_agua():
    assert not vista_riego(None)["hay"]
    v = vista_riego({"action": "wait", "summary": "…", "total_liters": 0, "available_l": 0, "enough_water": False,
                     "factors": {}, "zones": []})
    assert v["factores"][0]["v"] == "—" and "no alcanzan" in v["agua"] and v["litros"] == ""


# ---------------------------------------------------------------- cobertura


def test_cobertura_textos():
    v = vista_cobertura({"coverage_before_pct": 6.8, "coverage_after_pct": 95.9, "existing": 1,
                         "proposals": [{}] * 20})
    assert v["antes"] == "7 %" and v["ancho_despues"] == "96%"
    assert "20 sensores de suelo más" in v["texto"]
    assert "ya vigilan" in vista_cobertura({"coverage_before_pct": 100, "coverage_after_pct": 100, "existing": 2,
                                            "proposals": []})["texto"]
    assert "Dibuja las zonas" in vista_cobertura({"coverage_before_pct": 0, "coverage_after_pct": 0, "proposals": []})["texto"]
    assert not vista_cobertura(None)["hay"]


# ---------------------------------------------------------------- economía

HOY = date(2026, 12, 2)
MOVS = [
    {"id": 1, "kind": "income", "category": "venta", "amount": 1850.0, "occurred_on": "2026-10-28", "description": "Venta de aguacate"},
    {"id": 2, "kind": "expense", "category": "agua", "amount": 126.40, "occurred_on": "2026-10-31", "description": None},
    {"id": 3, "kind": "expense", "category": "abono", "amount": 310.0, "occurred_on": "2026-11-03", "description": None},
    {"id": 4, "kind": "expense", "category": "agua", "amount": 98.75, "occurred_on": "2026-12-01", "description": "Recarga"},
    {"id": 5, "kind": "income", "category": "venta", "amount": 920.0, "occurred_on": "2027-01-05", "description": "Futuro"},
]


def test_euros():
    assert euros(1850) == "1.850,00 €" and euros(-98.75) == "−98,75 €" and euros(0) == "0,00 €"


def test_periodos():
    assert desde_periodo("mes", HOY) == date(2026, 12, 1)
    assert desde_periodo("anio", HOY) == date(2026, 1, 1)
    assert desde_periodo("trimestre", HOY) == HOY - timedelta(days=90)
    assert desde_periodo("todo", HOY) is None


def test_balance_de_todo_ignora_lo_futuro():
    v = vista_economia(MOVS, "todo", HOY)
    assert v["ingresos"] == "1.850,00 €" and v["gastos"] == "−535,15 €" and v["saldo"] == "1.314,85 €"
    assert v["tono_saldo"] == "ok" and v["agua"] == "−225,15 €" and v["agua_pct"] == "42 % de los gastos"
    assert [m["fecha"] for m in v["movimientos"]] == ["1/12/2026", "3/11/2026", "31/10/2026", "28/10/2026"]


def test_balance_del_mes_y_saldo_negativo():
    v = vista_economia(MOVS, "mes", HOY)
    assert v["ingresos"] == "0,00 €" and v["saldo"] == "−98,75 €" and v["tono_saldo"] == "alerta"
    assert len(v["movimientos"]) == 1 and v["movimientos"][0]["concepto"] == "Recarga"


def test_categorias_ordenadas_y_barras_proporcionales():
    cats = vista_economia(MOVS, "todo", HOY)["categorias"]
    assert cats[0] == {"nombre": "Ventas", "importe": "1.850,00 €", "ancho": "100%", "tipo": "ingreso"}
    assert {c["nombre"] for c in cats} == {"Ventas", "Abono", "Agua"}


def test_periodo_vacio():
    v = vista_economia([], "mes", HOY)
    assert v["vacio"] and v["categorias"] == [] and v["agua_pct"] == ""


# ---------------------------------------------------------------- agua estimada y recomendaciones

HOY = date(2026, 12, 7)


def mov(kind, cat, importe, dia, mes=12):
    return {"kind": kind, "category": cat, "amount": importe, "occurred_on": f"2026-{mes:02d}-{dia:02d}", "id": dia}


def titulos(recs):
    return [r["titulo"] for r in recs]


def test_agua_estimada_con_riego_y_sin_el():
    from demeter.state.datos_finca_vista import PRECIO_AGUA_M3, vista_agua_estimada

    v = vista_agua_estimada({"total_liters": 5000})
    assert v["hay"] and v["hoy"] == euros(5 * PRECIO_AGUA_M3) and v["mes"] == euros(5 * PRECIO_AGUA_M3 * 30)
    assert not vista_agua_estimada({"total_liters": 0})["hay"] and "0" in vista_agua_estimada({"total_liters": 0})["texto"]
    assert not vista_agua_estimada(None)["hay"]


def test_recomienda_rellenar_si_falta_agua_o_queda_poca():
    from demeter.state.datos_finca_vista import recomendaciones

    falta = recomendaciones({"action": "irrigate", "total_liters": 9000, "available_l": 4000, "enough_water": False}, None, [], HOY)
    assert "Falta agua para regar hoy" in titulos(falta) and falta[0]["tono"] == "aviso"
    poca = recomendaciones({"action": "irrigate", "total_liters": 4000, "available_l": 6000, "enough_water": True}, None, [], HOY)
    assert next(r for r in poca if r["titulo"] == "Autonomía del depósito")["tono"] == "aviso"  # 1,5 días
    bien = recomendaciones({"action": "irrigate", "total_liters": 1000, "available_l": 9000, "enough_water": True}, None, [], HOY)
    assert next(r for r in bien if r["titulo"] == "Autonomía del depósito")["tono"] == "ok"


def test_recomienda_no_regar_si_va_a_llover_y_avisa_del_deposito_bajo():
    from demeter.state.datos_finca_vista import recomendaciones

    llueve = recomendaciones({"action": "skip", "total_liters": 0, "available_l": 100, "factors": {"tank_level_pct": 10}}, None, [], HOY)
    assert "Va a llover: no riegues" in titulos(llueve) and "Depósito bajo" in titulos(llueve)


def test_recomienda_sensores_solo_si_el_plan_propone_y_nunca_con_plan_vacio():
    from demeter.state.datos_finca_vista import recomendaciones

    uno = recomendaciones(None, {"proposals": [{"covers_pct": 30}], "coverage_before_pct": 40, "coverage_after_pct": 70}, [], HOY)
    assert any("vigilas el 40 %" in x for x in titulos(uno)) and "1 sensor más" in uno[0]["texto"] and "70 %" in uno[0]["texto"]
    quince = [{"covers_pct": 10}] * 15
    muchos = recomendaciones(None, {"proposals": quince, "coverage_before_pct": 17, "coverage_after_pct": 97}, [], HOY)
    assert "3 sensores más" in muchos[0]["texto"] and "47 %" in muchos[0]["texto"] and "15 posiciones" in muchos[0]["texto"]
    bien = recomendaciones(None, {"proposals": [], "coverage_before_pct": 90, "coverage_after_pct": 90}, [], HOY)
    assert "Sensores bien repartidos" in titulos(bien)
    assert not [r for r in recomendaciones(None, {"proposals": [], "coverage_after_pct": 0}, [{"kind": "income", "category": "venta", "amount": 1, "occurred_on": "2026-12-01"}], HOY) if "ensor" in r["titulo"]]


def test_recomienda_apuntar_si_no_hay_movimientos_y_avisa_si_el_agua_sube_o_el_saldo_es_negativo():
    from demeter.state.datos_finca_vista import recomendaciones

    assert "Apunta tus gastos" in titulos(recomendaciones(None, None, [], HOY))
    sube = recomendaciones(None, None, [mov("expense", "agua", 400, 5, 11), mov("expense", "agua", 560, 3)], HOY)
    assert "El gasto de agua sube" in titulos(sube) and "Saldo negativo este mes" in titulos(sube)
    igual = recomendaciones(None, None, [mov("expense", "agua", 400, 5, 11), mov("expense", "agua", 410, 3), mov("income", "venta", 900, 4)], HOY)
    assert "El gasto de agua sube" not in titulos(igual) and "Saldo negativo este mes" not in titulos(igual)


def test_resumen_24h_por_tipo_con_huecos_y_sin_lecturas():
    from demeter.state.datos_finca_vista import resumen_24h
    p = lambda t, mn, av, mx, n: {"time": t, "min": mn, "avg": av, "max": mx, "count": n}  # noqa: E731
    sensores = [{"type": "temperatura", "unit": "°C"}, {"type": "temperatura", "unit": "°C"}, {"type": "humedad_suelo", "unit": "%"}]
    historias = [
        {"points": [p("2026-12-07T05:00:00Z", 2.0, 4.0, 6.0, 10), p("2026-12-07T13:00:00Z", 15.0, 18.0, 21.0, 10)]},
        {"points": [p("2026-12-07T14:00:00Z", 16.0, 20.0, 23.0, 20)]},
        None,  # falló la petición: ese tipo no sale
    ]
    filas = resumen_24h(sensores, historias)
    assert len(filas) == 1
    f = filas[0]
    assert f["min"].startswith("2") and f["max"].startswith("23")
    assert f["media"].startswith("15,5") or f["media"].startswith("15.5")  # (4·10 + 18·10 + 20·20) / 40
    assert f["min_hora"] and f["max_hora"]
    assert resumen_24h([], []) == []
