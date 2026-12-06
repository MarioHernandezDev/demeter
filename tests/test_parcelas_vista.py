"""Pruebas de las tarjetas de la pantalla de parcelas (C4, issue #31).

Las tarjetas se arman con las respuestas reales de la API sobre el seed (3 fincas, 14 sensores),
así que si alguien cambia un campo de la API estas pruebas lo notan.
"""

from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from demeter.api.app import api
from demeter.state import parcelas_vista as v

pytestmark = pytest.mark.usefixtures("api_db")

client = TestClient(api)
KEY = {"X-API-Key": "demo-ingest-key"}
AHORA = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)


def auth(role="admin"):
    r = client.post("/api/auth/login", json={"username": role, "password": "demo1234"})
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def post(sensor, value, minutos=1):
    when = datetime.now(timezone.utc) - timedelta(minutes=minutos)
    body = {"value": value, "timestamp": when.isoformat()}
    assert client.post(f"/api/sensors/{sensor}/data", json=body, headers=KEY).status_code == 200


def fincas(ahora=None):
    """Lo mismo que hace ``cargar_fincas``, pero con el cliente de pruebas."""
    h = auth()
    ahora = ahora or datetime.now(timezone.utc)
    out = []
    for p in client.get("/api/parcels", headers=h).json():
        det = client.get(f"/api/parcels/{p['id']}", headers=h)
        dash = client.get("/api/dashboard", params={"parcel_id": p["id"]}, headers=h)
        rie = client.get(f"/api/parcels/{p['id']}/irrigation", headers=h)
        ok = lambda r: r.json() if r.status_code == 200 else None  # noqa: E731
        out.append(v.finca(p, ok(det), ok(dash), ok(rie), ahora))
    return v.ordenar(out)


# ---------------------------------------------------------------- con la API


def test_sale_una_tarjeta_por_finca_con_sus_datos():
    fs = fincas()
    assert {f["nombre"] for f in fs} == {"Finca La Costa", "Huerta del Río", "Vega de Motril"}
    costa = next(f for f in fs if f["nombre"] == "Finca La Costa")
    assert costa["cultivo"] == "aguacate" and costa["municipio"] == "Carchuna, Motril"
    assert costa["n_sensores"] == 5 and len(costa["puntos"]) == 5
    assert costa["lat"] and costa["lon"]
    assert costa["foto"].startswith("/proto/img/")


def test_sin_lecturas_todo_espera_datos():
    for f in fincas():
        assert f["estado"] == "sin_datos"
        assert f["hace_txt"] == "sin datos"
        assert f["accion_titulo"] == "Esperando datos"


def test_una_humedad_baja_pone_la_finca_primera_y_dice_que_falta_agua():
    for i, valor in enumerate((34, 30, 26, 22, 19)):
        post("h001", valor, minutos=10 - i)
    fs = fincas()
    assert fs[0]["nombre"] == "Finca La Costa"
    costa = fs[0]
    assert costa["estado"] == "alerta" and costa["n_fuera"] == 1
    assert costa["critico_nombre"] == "Humedad del suelo" and costa["critico_valor"] == "19 %"
    assert costa["critico_alerta"] is True
    assert costa["spark"].count(",") == 5  # cinco puntos en la mini gráfica
    assert costa["accion_tono"] == "alerta"
    assert "19 %" in costa["accion_texto"] or "Regar" in costa["accion_titulo"]
    assert costa["hace_txt"].startswith("hace ")


def test_el_deposito_sale_de_su_sensor():
    post("d001", 71)
    costa = next(f for f in fincas() if f["nombre"] == "Finca La Costa")
    assert costa["deposito"] == 71 and costa["deposito_txt"] == "Depósito · 71 %"


# ---------------------------------------------------------------- piezas sueltas


def _snap(sid, tipo, status, valor=None, lo=None, hi=None, ts="2026-11-26T09:58:00Z", desc="Bancal 3"):
    last = {"sensor_id": sid, "timestamp": ts, "value": valor} if valor is not None else None
    return {
        "sensor": {"id": sid, "type": tipo, "unit": "%", "description": desc, "threshold_low": lo, "threshold_high": hi},
        "last": last, "status": status, "recent": [valor] * 3 if valor is not None else [],
    }


def test_el_peor_estado_manda():
    assert v.estado_finca(["ok", "sin_senal", "alerta"]) == "alerta"
    assert v.estado_finca(["ok", "sin_senal"]) == "sin_senal"
    assert v.estado_finca([]) == "sin_datos"


def test_ordenar_por_urgencia_y_las_de_baja_al_final():
    base = {"n_fuera": 0, "n_sin_senal": 0, "activa": True}
    fs = [
        {**base, "nombre": "B", "urgencia": 3},
        {**base, "nombre": "A", "urgencia": 1, "n_sin_senal": 1},
        {**base, "nombre": "C", "urgencia": 0, "n_fuera": 1, "activa": False},
        {**base, "nombre": "D", "urgencia": 0, "n_fuera": 2},
    ]
    assert [f["nombre"] for f in v.ordenar(fs)] == ["D", "A", "B", "C"]


def test_filtros():
    fs = [
        {"nombre": "La Costa", "municipio": "Almuñécar", "cultivo": "aguacate", "estado": "alerta"},
        {"nombre": "Vega", "municipio": "Motril", "cultivo": "tomate", "estado": "ok"},
    ]
    assert [f["nombre"] for f in v.filtrar(fs, "avisos")] == ["La Costa"]
    assert [f["nombre"] for f in v.filtrar(fs, "margen")] == ["Vega"]
    assert [f["nombre"] for f in v.filtrar(fs, cultivo="Tomate")] == ["Vega"]
    assert [f["nombre"] for f in v.filtrar(fs, texto="almu")] == ["La Costa"]


def test_accion_sin_senal_y_en_margen():
    a = v.accion([_snap("a003", "humedad_ambiente", "offline", 50, ts="2026-11-26T09:46:00Z")], None, AHORA)
    assert a["tono"] == "sin_senal" and "14 min" in a["texto"]
    assert a["texto"].startswith("El sensor de humedad ambiente (Bancal 3) no envía datos") and "a003" not in a["texto"]
    a = v.accion([_snap("h002", "humedad_suelo", "ok", 41, 25, 60)], None, AHORA)
    assert a == {"titulo": "Todo en margen.", "texto": "No hace falta hacer nada ahora.", "tono": "ok"}


def test_accion_usa_el_consejo_de_riego_si_lo_hay():
    snaps = [_snap("h001", "humedad_suelo", "LOW", 19, 25, 60)]
    riego = {"action": "irrigate", "summary": "Riega 2.400 L en 25 min antes de las 11:00."}
    a = v.accion(snaps, riego, AHORA)
    assert a["titulo"] == "Regar Bancal 3" and a["texto"] == riego["summary"]


def test_hace():
    assert v.hace("2026-11-26T09:59:20Z", AHORA) == "hace 40 s"
    assert v.hace("2026-11-26T09:57:00Z", AHORA) == "hace 3 min"
    assert v.hace("2026-11-26T07:00:00+00:00", AHORA) == "hace 3 h"
    assert v.hace(None, AHORA) == "sin datos"


def test_lluvia():
    hora = lambda h, mm=0.0, p=0: {"time": (AHORA + timedelta(hours=h)).isoformat(), "rain_mm": mm, "rain_probability_pct": p}  # noqa: E731
    assert v.lluvia(None, AHORA) == ""
    assert v.lluvia({"forecast": [hora(h) for h in range(72)]}, AHORA) == "Sin lluvia en 3 días"
    assert v.lluvia({"forecast": [hora(3, mm=2)]}, AHORA) == "Lluvia hoy hacia las 14:00"
    # 26-nov-2026 es jueves: +48 h es sábado
    assert v.lluvia({"forecast": [hora(1), hora(48, p=80)]}, AHORA) == "Lluvia el sábado"


def test_spark():
    s = v.spark([34, 30, 26, 22, 19], 25, 60)
    assert len(s["puntos"].split()) == 5 and s["umbral_y"] > 0
    assert v.spark([19]) == {"puntos": "", "umbral_y": -1, "hueco": ""}


def test_foto_por_cultivo():
    assert v.foto_cultivo("Aguacate") == v.FOTOS_CULTIVO["aguacate"]
    assert v.foto_cultivo(None) == v.FOTO_GENERICA


# ---------------------------------------------------------------- agenda del día


SUELO = {"id": "h001", "type": "humedad_suelo", "description": "Bancal 3", "threshold_low": 25, "threshold_high": 60}
TEMP = {"id": "t001", "type": "temperatura", "description": "Estación norte", "threshold_low": 8, "threshold_high": 35}


def _lect(horas_atras: float, valor: float) -> dict:
    return {"timestamp": (AHORA - timedelta(hours=horas_atras)).isoformat(), "value": valor}


def _tramo(horas_atras: float, mn: float, mx: float | None = None, avg: float | None = None, count: int = 6) -> dict:
    """Un tramo de ``/history``: su ``time`` es cuando empieza."""
    mx = mn if mx is None else mx
    return {"time": (AHORA - timedelta(hours=horas_atras)).isoformat(), "min": mn, "avg": mn if avg is None else avg, "max": mx, "count": count}


def test_tira_hora_a_hora():
    historico = {
        "h001": [_tramo(23.5, 40), _tramo(2.5, 27), _tramo(0.5, 19)],  # bien → cerca → fuera
        "t001": [_tramo(23.5, 20), _tramo(2.5, 21), _tramo(0.5, 22)],
    }
    casillas = v.tira([SUELO, TEMP], historico, AHORA)
    assert len(casillas) == 24
    assert casillas[0]["estado"] == "ok"
    assert casillas[21]["estado"] == "cerca"  # 27 % está a menos de un 10 % del mínimo (25 + 3,5)
    assert casillas[23]["estado"] == "alerta" and casillas[23]["titulo"].startswith("La última hora")
    assert casillas[10]["estado"] == "sin_datos"


def test_tira_sensor_callado():
    historico = {"h001": [_tramo(0.5, 40)], "t001": []}
    assert v.tira([SUELO, TEMP], historico, AHORA)[23]["estado"] == "sin_senal"


def test_tira_7d_y_30d_reparten_los_tramos_en_24_casillas():
    # 7 días: casillas de 7 h; tramos de 1 h. El último empieza hace 1 h (casilla 23); AHORA es jueves 26-nov.
    h7 = {"h001": [_tramo(h, 40) for h in range(1, 169)] + [_tramo(2, 19)], "t001": [_tramo(h, 20) for h in range(1, 169)]}
    c7 = v.tira([SUELO, TEMP], h7, AHORA, "7d")
    assert len(c7) == 24 and c7[23]["estado"] == "alerta" and c7[22]["estado"] == "ok"
    assert c7[0]["hm"] == "jue 11:00" and c7[0]["cuando"] == c7[0]["hm"]  # 19-nov 10:00 UTC = 11:00 en Madrid
    assert c7[23]["titulo"].startswith(f"{c7[23]['hm']}: fuera de margen")
    c30 = v.tira([SUELO, TEMP], {"h001": [_tramo(24 * 29 + 1, 40)]}, AHORA, "30d")
    assert c30[0]["estado"] == "sin_senal" and c30[0]["hm"] == "27 oct"
    assert c30[23]["hm"] == "25 nov"


def test_tira_el_peor_de_min_y_max_y_el_dato_pondera_por_count():
    historico = {"h001": [_tramo(0.5, mn=19, mx=40, avg=30)]}  # la media está bien, el mínimo no
    assert v.tira([SUELO], historico, AHORA)[23]["estado"] == "alerta"
    historico = {"h001": [_tramo(0.9, 40, avg=40, count=1), _tramo(0.4, 40, avg=20, count=3)]}
    assert v.tira([{**SUELO, "unit": "%"}], historico, AHORA)[23]["dato"] == "25 %"  # (40·1 + 20·3) / 4


def test_tira_rango_desconocido_cuenta_como_24h():
    historico = {"h001": [_tramo(0.5, 40)]}
    assert v.tira([SUELO], historico, AHORA, "1y") == v.tira([SUELO], historico, AHORA, "24h")


def test_marcas_de_la_tira_equiespaciadas():
    assert v.MARCAS_TIRA["24h"] == ["hace 24 h", "hace 12 h", "ahora"]
    assert v.MARCAS_TIRA["7d"] == [*(f"hace {d} d" for d in range(7, 0, -1)), "ahora"]
    assert v.MARCAS_TIRA["30d"] == ["hace 30 d", "hace 20 d", "hace 10 d", "ahora"]


def test_tareas_una_por_alerta_activa():
    panel = {
        "sensors": [{"sensor": SUELO}, {"sensor": {"id": "a003", "type": "humedad_ambiente", "description": "Invernadero"}}],
        "alerts": [
            {"id": 7, "sensor_id": "h001", "type": "LOW", "acknowledged": False, "resolved_at": None},
            {"id": 8, "sensor_id": "a003", "type": "OFFLINE", "acknowledged": True, "resolved_at": None},
            {"id": 9, "sensor_id": "h001", "type": "LOW", "acknowledged": False, "resolved_at": "2026-11-26T08:00:00Z"},
        ],
    }
    ts = v.tareas("Finca La Costa", 1, panel, {"action": "irrigate", "summary": "Riega 2.400 L antes de las 11:00."})
    assert [t["alerta_id"] for t in ts] == [7, 8]  # la resuelta no es tarea
    assert ts[0]["texto"] == "Regar Bancal 3 · Finca La Costa" and ts[0]["cuando"].startswith("Riega")
    assert ts[1]["texto"].startswith("Revisar el sensor de humedad ambiente (Invernadero)") and "a003" not in ts[1]["texto"]
    assert ts[1]["hecha"] is True
    assert [t["alerta_id"] for t in v.ordenar_tareas(list(reversed(ts)))] == [7, 8]


def test_la_api_da_tira_y_tareas():
    post("h001", 19)
    h = auth()
    costa = next(p for p in client.get("/api/parcels", headers=h).json() if p["name"] == "Finca La Costa")
    dash = client.get("/api/dashboard", params={"parcel_id": costa["id"]}, headers=h).json()
    desde = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    lect = {s["sensor"]["id"]: client.get(f"/api/sensors/{s['sensor']['id']}/data", params={"since": desde, "limit": 1000}, headers=h).json() for s in dash["sensors"]}
    hist = {s["sensor"]["id"]: client.get(f"/api/sensors/{s['sensor']['id']}/history", params={"range": "24h"}, headers=h).json()["points"] for s in dash["sensors"]}
    f = v.finca(costa, None, dash, None, datetime.now(timezone.utc), lect, hist)
    assert len(f["tira"]) == 24 and f["tira"][-1]["estado"] in ("alerta", "sin_senal")
    assert any(t["texto"].startswith("Regar") for t in f["tareas"])


def test_tira_lleva_la_hora_local_y_el_dato_de_cada_hora():
    historico = {"h001": [_tramo(23.5, 40), _tramo(0.5, 19)], "t001": [_tramo(23.5, 20), _tramo(0.5, 22)]}
    casillas = v.tira([{**SUELO, "unit": "%"}, {**TEMP, "unit": "ºC"}], historico, AHORA)
    # AHORA son las 10:00 UTC = 11:00 en Madrid en noviembre; la última casilla empieza una hora antes.
    assert casillas[23]["hm"] == "10:00" and casillas[0]["hm"] == "11:00"
    assert casillas[23]["dato"] == "19 %"  # el sensor que peor estaba esa hora (humedad del suelo, fuera de margen)
    assert casillas[0]["dato"] == "40 %"  # todo en margen: el primer sensor
    assert casillas[10]["dato"] == "" and "sin lecturas" in casillas[10]["titulo"]
    assert "(10:00)" in casillas[23]["titulo"] and casillas[23]["titulo"].endswith("19 %")
    assert casillas[23]["cuando"] == "La última hora" and casillas[0]["cuando"] == "Hace 24 h"


def test_una_finca_sin_ninguna_lectura_en_el_rango_tiene_la_tira_vacia():
    h = auth()
    p = client.get("/api/parcels", headers=h).json()[0]
    dash = client.get("/api/dashboard", params={"parcel_id": p["id"]}, headers=h).json()
    sin = v.finca(p, None, dash, None, AHORA, historico={})
    assert sin["tira_vacia"] is True and all(t["estado"] == "sin_datos" for t in sin["tira"])
    con = v.finca(p, None, dash, None, AHORA, historico={"h001": [_tramo(0.5, 40)]})
    assert con["tira_vacia"] is False
    assert v.finca(p, None, dash, None, AHORA)["tira_vacia"] is True  # sin pedir el histórico


def _riego_zonas(**kw):
    zonas = [{"zone_name": "Bancal 3", "liters": 1234.4, "start_at": "2026-12-01T09:35:00Z"}]
    return {"action": "irrigate", "zones": zonas, "total_liters": 1234.4, "factors": {"soil_moisture_pct": 18}, **kw}


def _marca(riego, snaps=(), activa=True):
    """La finca entera: ficha (``riego_tipo``) y mapa (``riego_marca``) salen del mismo consejo."""
    panel = {"sensors": list(snaps), "weather": None, "alerts": []}
    p = {"id": 1, "name": "F", "crop": "olivo", "location": "X", "is_active": activa}
    return v.finca(p, None, panel, riego, datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc))


def test_riego_hoy_para_la_capa_del_mapa():
    previsto = {"rain_probability_pct": 10.0, "rain_mm_24h": 0.0}
    f = _marca(_riego_zonas())
    assert (f["riego_marca"], f["riego_marca_litros"], f["riego_marca_txt"]) == ("regar", 1234, "1.234 L")
    skip = {"action": "skip", "summary": "x", "zones": [], "factors": {"rain_probability_pct": 80, "rain_mm_24h": 6.5}}
    assert _marca(skip)["riego_marca"] == "no_regar" and _marca(skip)["riego_marca_txt"] == "No regar"
    espera = {"action": "wait", "total_liters": 0, "zones": [], "factors": {"soil_moisture_pct": 48, **previsto}}
    assert _marca(espera)["riego_marca"] == "no_regar"
    # «Esperar» sin humedad del suelo o sin previsión es que la API no sabe: no se presenta como «no hace falta».
    assert _marca({**espera, "factors": {"soil_moisture_pct": None, **previsto}})["riego_marca"] == "sin_dato"
    assert _marca({**espera, "factors": {"soil_moisture_pct": 48}})["riego_marca"] == "sin_dato"
    assert _marca(None)["riego_marca"] == "sin_dato"
    assert _marca(_riego_zonas(), activa=False)["riego_marca"] == "sin_dato"


def test_ficha_y_mapa_dicen_lo_mismo_del_riego():
    """Misma finca, mismo criterio: lo que la ficha manda regar, el mapa lo marca «regar»; lo que no, «no regar»."""
    humedad = {"sensor": {"id": "h1", "type": "humedad_suelo", "unit": "%"}, "status": "offline",
               "last": {"value": 20, "timestamp": "2026-12-01T09:59:00Z"}}
    # Sin señal en el sensor de suelo no se aconseja nada: ni bloque en la ficha ni «regar» en el mapa.
    ciego = _marca(_riego_zonas(), [humedad])
    assert ciego["riego_tipo"] == "" and ciego["riego_marca"] == "sin_dato"
    ciego_wait = _marca({"action": "wait", "zones": [], "factors": {"soil_moisture_pct": 48, "rain_mm_24h": 0.0}}, [humedad])
    assert ciego_wait["riego_marca"] == "sin_dato"
    regar = _marca(_riego_zonas())
    assert regar["riego_tipo"] == "regar" and regar["riego_marca"] == "regar" and "1.234" in regar["riego_txt"]
    skip = _marca({"action": "skip", "summary": "x", "zones": [], "factors": {"rain_mm_24h": 6.0}})
    assert skip["riego_tipo"] == "no_regar" and skip["riego_marca"] == "no_regar"


def test_el_agricultor_no_ve_codigos_de_sensor():
    """Fichas, «Hoy toca» y avisos hablan de la zona o del tipo («Humedad del suelo»); el código (a001) solo va al final del `title` de los puntos."""
    sin_nombre = _snap("a001", "humedad_ambiente", "offline", 50, ts="2026-11-26T09:46:00Z", desc="")
    a = v.accion([sin_nombre], None, AHORA)
    assert a["texto"].startswith("El sensor de humedad ambiente no envía datos") and "a001" not in a["texto"]
    fuera = v.accion([_snap("t001", "temperatura", "HIGH", 40, 5, 35, desc="")], None, AHORA)
    assert fuera["titulo"] == "Temperatura alta" and "t001" not in fuera["titulo"] + fuera["texto"]
    agua = v.accion([_snap("h001", "humedad_suelo", "LOW", 19, 25, 60, desc="")], None, AHORA)
    assert agua["titulo"] == "Falta agua en el suelo"
    ts = v.tareas("F", 1, {"sensors": [{"sensor": {"id": "a001", "type": "humedad_ambiente", "description": ""}}],
                           "alerts": [{"id": 1, "sensor_id": "a001", "type": "OFFLINE", "acknowledged": False, "resolved_at": None}]}, None)
    assert ts[0]["texto"].startswith("Revisar el sensor de humedad ambiente") and "a001" not in ts[0]["texto"]
    f = v.finca({"id": 1, "name": "F"}, None, {"sensors": [_snap("t001", "temperatura", "ok", 21, 5, 35, desc="Estación norte")]}, None, AHORA)
    assert f["puntos"][0]["titulo"] == "Temperatura · Estación norte · 21 % · t001"  # el código, al final


def test_el_limite_se_llama_margen_en_lo_que_ve_el_usuario():
    """«Margen» es la única palabra visible: nada de «umbral», «tramo» ni «límite» como sinónimo en /parcelas ni en la portada."""
    from pathlib import Path

    raiz = Path(__file__).resolve().parent.parent
    assert v.TEXTO_HORA["cerca"] == "cerca del margen"
    for ruta in ("demeter/pages/parcelas.py", "assets/parcelas/mapa.jsx", "demeter/pages/plantillas/inicio.html"):
        texto = (raiz / ruta).read_text(encoding="utf-8").lower()
        assert "cerca del límite" not in texto and "su umbral" not in texto, ruta


def test_un_nombre_igual_que_el_tipo_no_cuenta_como_nombre():
    from demeter.state.parcela_vista import nombre_propio

    assert nombre_propio("humedad_suelo", "Humedad del suelo") == ""
    assert nombre_propio("humedad_suelo", " humedad del suelo ") == ""
    assert nombre_propio("humedad_suelo", "") == "" and nombre_propio("humedad_suelo", None) == ""
    assert nombre_propio("humedad_suelo", "Bancal 1 norte") == "Bancal 1 norte"
    # sin nombre propio el titular no repite el tipo («Humedad del suelo alta en Humedad del suelo»)
    snap = {"status": "HIGH", "sensor": {"type": "humedad_suelo", "description": "Humedad del suelo", "unit": "%",
                                         "threshold_high": 55}, "last": {"value": 100}}
    assert v.accion([snap], None, datetime.now(timezone.utc))["titulo"] == "Humedad del suelo alta"
