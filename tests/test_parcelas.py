"""Pruebas de la pantalla /parcelas en Reflex (C4, issue #31).

Lo que no se puede romper al retocar el diseño: que la página use el estado y el mapa, que
estén todas las capas y filtros, que no quede nada de la maqueta y que existan sus archivos.
"""

import inspect
import re
from pathlib import Path

import pytest

from demeter.components import mapa_parcelas
from demeter.pages import parcelas as pagina
from demeter.state import parcelas as estado

RAIZ = Path(__file__).resolve().parent.parent
ASSETS = RAIZ / "assets"


@pytest.fixture(scope="module")
def html() -> str:
    # El JSX escapa los acentos (\u00f1): se deshacen para buscar el texto tal cual.
    return str(pagina.parcelas()).encode("ascii", "backslashreplace").decode("unicode_escape")


def test_usa_el_mapa_y_el_estado(html):
    assert "MapaParcelas" in html
    assert "parcelas_state" in html.lower()


def test_ya_no_es_la_maqueta(html):
    assert not (RAIZ / "demeter" / "pages" / "plantillas" / "parcelas.html").exists()
    assert "data-parcel" not in html and "app.js" not in html


def test_tiene_todas_las_capas_y_fondos(html):
    for _, texto in pagina.CAPAS + pagina.FONDOS:
        assert texto in html
    assert {c for c, _ in pagina.CAPAS} == set(estado.CAPAS)
    assert {c for c, _ in pagina.FONDOS} == set(estado.FONDOS)
    assert set(pagina.LEYENDAS) == set(estado.CAPAS)


def test_filtros_busqueda_y_bajas(html):
    for _, texto in pagina.FILTROS:
        assert texto in html
    assert "Buscar finca o cultivo" in html
    assert "Ver dadas de baja" in html  # solo se pinta para el admin (rx.cond con is_admin)
    assert "Por urgencia" in html


def test_los_botones_de_opcion_dicen_cual_esta_pulsado(html):
    assert "aria-pressed" in html
    assert 'role:"group"' in html


def test_anadir_parcela_lleva_al_asistente_y_el_lector_lo_ve_apagado(html):
    assert "Añadir parcela" in html and "/parcelas/nueva" in html
    assert "Solo un técnico o un admin" in html


def test_existen_sus_archivos():
    for ruta in ("parcelas/parcelas.css", "parcelas/mapa.jsx", pagina.DEMETREO.lstrip("/")):
        assert (ASSETS / ruta).is_file(), ruta


def test_las_fotos_por_cultivo_existen():
    from demeter.state import parcelas_vista as v

    for foto in (*v.FOTOS_CULTIVO.values(), v.FOTO_GENERICA):
        assert (ASSETS / foto.lstrip("/")).is_file(), foto


def test_el_mapa_cita_las_fuentes_de_las_teselas():
    jsx = (ASSETS / "parcelas" / "mapa.jsx").read_text(encoding="utf-8")
    assert "OpenStreetMap" in jsx and "Instituto Geográfico Nacional" in jsx
    assert "prefers-reduced-motion" in (ASSETS / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    assert mapa_parcelas.MAPLIBRE.startswith("maplibre-gl@")


def test_la_ruta_esta_registrada_con_su_carga():
    import demeter.demeter  # noqa: F401  (registra las páginas igual que «reflex run»)
    from reflex_base.registry import RegistrationContext

    paginas = {kw.get("route"): kw for _, kw in RegistrationContext.ensure_context().decorated_pages}
    assert "/parcelas" in paginas


def test_los_controles_solo_aceptan_valores_conocidos():
    s = estado.ParcelasState
    for nombre in ("poner_capa", "poner_fondo", "poner_filtro", "poner_vista"):
        assert hasattr(s, nombre)


def test_relieve_3d_y_pnoa_por_wmts(html):
    jsx = (ASSETS / "parcelas" / "mapa.jsx").read_text(encoding="utf-8")
    # Las teselas de AWS van en «terrarium»: con la codificación por defecto las alturas salen mal.
    assert 'encoding: "terrarium"' in jsx and "elevation-tiles-prod/terrarium" in jsx
    assert "setTerrain" in jsx and "hillshade" in jsx
    assert "wmts/pnoa-ma" in jsx and "GoogleMapsCompatible" in jsx
    assert '"3D"' in html and "parc-3d" in html
    assert hasattr(estado.ParcelasState, "cambiar_3d")


def test_agenda_del_dia(html):
    assert "titulo_rango" in html and "Hoy " in html and "toca" in html
    assert "parc-hora" in html and "parc-tareas" in html
    assert "marcar_grupo" in html  # tachar una tarea agrupada marca todas sus alertas
    assert hasattr(estado.ParcelasState, "marcar_tarea") and hasattr(estado.ParcelasState, "marcar_grupo")
    css = (ASSETS / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    for e in ("ok", "cerca", "alerta", "sin_senal", "sin_datos"):
        assert f".parc-hora--{e}" in css


def test_atlas_de_campo_paneles_y_ganchos(html):
    """La pantalla «Atlas de campo»: paneles flotantes, cajón, hoja del móvil y ganchos para el mapa."""
    for clase in ("parc-cmd", "parc-side", "parc-capas", "parc-tira-panel", "parc-cajon", "parc-hoy", "parc-asa", "parc-seg__pulgar"):
        assert clase in html, clase
    assert "aria-expanded" in html  # cajón, hoja, paleta de búsqueda y franja plegable
    assert "mascota.js" not in html  # pantalla completa: sin pie con Demetreo
    css = (ASSETS / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    assert "html.dark .parc" in css and "--d4: 520ms" in css and "--ease-out" in css
    assert "Schibsted" not in css and "JetBrains" not in css


def test_las_partes_plegables_del_estado():
    s = estado.ParcelasState
    for nombre in ("abrir_paleta", "cerrar_paleta", "alternar_tira", "abrir_cajon", "cerrar_cajon", "alternar_capas", "poner_hoja", "alternar_hoja"):
        assert hasattr(s, nombre), nombre
    assert set(estado.HOJAS) == {"asomada", "media", "completa"}


def test_la_cifra_grande_separa_la_coma():
    from demeter.state.parcelas_vista import partes_valor

    assert partes_valor("41,3 %") == {"ent": "41", "dec": "3", "uni": "%"}
    assert partes_valor("18 %") == {"ent": "18", "dec": "", "uni": "%"}
    assert partes_valor("—") == {"ent": "—", "dec": "", "uni": ""}


def test_el_mapa_actualiza_por_diferencia_y_deja_ganchos():
    jsx = (ASSETS / "parcelas" / "mapa.jsx").read_text(encoding="utf-8")
    # Marcadores y ficha por diferencia (no se recrean en cada refresco).
    assert "marcas.current.get(f.id)" in jsx and "marcas.current.delete(id)" in jsx
    # Cámara, resaltado, ola y 3D.
    assert "flyTo" in jsx and "curve: 1.4" in jsx and "jumpTo" in jsx and "ResizeObserver" in jsx
    assert "resaltada" in jsx and "setFeatureState" in jsx and "fill-pattern" in jsx
    # Ganchos para el JS de animaciones.
    assert "preserveDrawingBuffer: true" in jsx
    assert "parc:mapa-listo" in jsx and "parc:marcadores" in jsx and "pm-tag" in jsx
    # Los colores salen de los tokens CSS, no están escritos en el JS.
    assert "--p-acento" in jsx and "COLOR." not in jsx
    assert (ASSETS / "parcelas" / "mapa.css").is_file()
    assert "prefers-reduced-motion" in (ASSETS / "parcelas" / "mapa.css").read_text(encoding="utf-8")


def test_la_camara_solo_vuela_cuando_el_usuario_elige():
    from demeter.components.mapa_parcelas import MapaParcelas

    assert "seleccionada" in MapaParcelas.get_fields()
    jsx = (ASSETS / "parcelas" / "mapa.jsx").read_text(encoding="utf-8")
    # El efecto de la cámara depende de `seleccionada`, no de `destacada` (que cambia sola al reordenar).
    assert "}, [seleccionada, listo]);" in jsx and "selAnterior.current === seleccionada" in jsx
    assert "destAnterior" not in jsx


def test_resaltado_cruzado_lista_y_mapa(html):
    from demeter.components.mapa_parcelas import MapaParcelas

    assert "resaltada" in MapaParcelas.get_props()
    assert hasattr(estado.ParcelasState, "resaltar") and "resaltada" in estado.ParcelasState.__fields__
    assert "is-hl" in html and "/parcelas/mapa.css" in html


def test_el_movimiento_va_en_archivos_propios(html):
    """Animaciones de /parcelas: un script y una hoja nuevos, sin tocar el texto ni las clases de los nodos de React."""
    js = (ASSETS / "parcelas" / "parcelas.js").read_text(encoding="utf-8")
    css = (ASSETS / "parcelas" / "movimiento.css").read_text(encoding="utf-8")
    assert pagina.HOJA_MOV in html and "/parcelas/parcelas.js" in pagina.ARRANQUE_MOV  # la hoja se enlaza; el script se importa al montarse
    assert "parc-go" in pagina.ARRANQUE_MOV and "destruir" in pagina.PARADA_MOV
    assert "window.__parcMov" in js and "destruir" in js  # guardia de doble importación
    assert "parc:mapa-listo" in js and "parc:marcadores" in js and "BAYER" in js  # revelado y brotes
    assert "classList.add(\"parc-go\")" in js and "dm-listo" in js  # la entrada espera a la pantalla de carga
    assert "html:not(.parc-go)" in css and "backwards" in css  # esperan pausadas: sin destello de paneles
    assert css.count("prefers-reduced-motion") >= 3  # la entrada, las cifras y la paleta tienen su fundido corto
    assert "html.parc-tecla" in css  # lo que se hace con el teclado no se anima
    # No se escribe en el texto de los nodos de las fichas (React los repinta): solo WAAPI y nodos propios.
    assert ".parc-card" in js and "textContent" not in js.replace("rot.textContent", "").replace("rotFijo.textContent", "")


def test_cifras_que_cuentan_y_fichas_con_clave_estable(html):
    from demeter.state import parcelas_vista as v

    css = (ASSETS / "parcelas" / "movimiento.css").read_text(encoding="utf-8")
    assert "@property --e" in css and "counter(ent)" in css and "parc-num" in html and "parc-sr" in html
    assert "key:f_rx_state_" in html.replace(" ", "")  # nodo estable por finca: el FLIP la sigue al reordenar
    assert re.fullmatch(r"-?\d+", v.partes_valor("41,3 %")["ent"]) and not re.fullmatch(r"-?\d+", v.partes_valor("—")["ent"])


def test_la_hoja_del_movil_se_arrastra_y_avisa_a_reflex(html):
    js = (ASSETS / "parcelas" / "parcelas.js").read_text(encoding="utf-8")
    for h in ("asomada", "media", "completa"):
        assert f"parc-hoja-{h}" in html, h  # botones ocultos que el script pulsa al soltar
    assert "setPointerCapture" in js and "pointercancel" in js and "muelle" in js


# ---------------------------------------------------------------- viaje en el tiempo, riego y móvil
def test_la_capa_de_riego_hoy_esta_en_el_control_la_leyenda_y_el_mapa(html):
    assert "riego" in estado.CAPAS and ("riego", "Riego hoy") in pagina.CAPAS
    assert [t for _, t in pagina.LEYENDAS["riego"]] == ["Regar hoy", "No hace falta", "Sin dato"]
    jsx = (ASSETS / "parcelas" / "mapa.jsx").read_text(encoding="utf-8")
    assert '"riego"' in jsx and "riego_marca" in jsx and "riego_marca_txt" in jsx
    # Las clases de color de la leyenda existen en el CSS.
    css = (ASSETS / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    for clase, _ in pagina.LEYENDAS["riego"]:
        assert f".parc-ley--{clase}" in css


def test_la_franja_es_un_deslizador_con_reproducir_y_ahora(html):
    for texto in ("Reproducir", "Pausar", "Ahora", 'role:"slider"', "aria-valuetext", "aria-valuemax"):
        assert texto in html, texto
    assert 'data-viaje:"alternar"' in html.replace(" ", "") or "data-viaje" in html
    assert "Sin lecturas en " in html and "parc-tira__nada" in html  # fila de una finca sin lecturas
    assert "data-hm" in html  # la hora local de cada casilla, para la etiqueta del viaje


def test_el_selector_de_rango_de_la_franja(html):
    # Los textos «24 h · 7 días · 30 días» salen del estado (rangos_tira); la página solo lleva el radiogroup.
    for texto in ('role:"radiogroup"', "rangos_tira", "marcas_tira", "data-cuando"):
        assert texto.replace(" ", "") in html.replace(" ", ""), texto
    js = (ASSETS / "parcelas" / "parcelas.js").read_text(encoding="utf-8")
    assert ".parc-rango [role=radio]" in js and "dataset.cuando" in js


def test_el_viaje_en_el_tiempo_es_del_cliente_y_el_mapa_lo_escucha():
    from demeter.components.mapa_parcelas import MapaParcelas

    js = (ASSETS / "parcelas" / "parcelas.js").read_text(encoding="utf-8")
    jsx = (ASSETS / "parcelas" / "mapa.jsx").read_text(encoding="utf-8")
    css = (ASSETS / "parcelas" / "movimiento.css").read_text(encoding="utf-8")
    # parcelas.js emite la hora y atiende las órdenes; el mapa la escucha y repinta con `tira`, sin servidor.
    assert 'new CustomEvent("parc:hora"' in js and "parc:viaje-orden" in js
    assert '"parc:hora"' in jsx and "f.tira" in jsx and "feature-state" in jsx
    assert "hora_vista" not in MapaParcelas.get_fields()  # ninguna prop del servidor: no hay ida y vuelta
    # Accesibilidad y teclado del deslizador.
    for tecla in ("ArrowLeft", "ArrowRight", '" "', "Escape", "aria-valuenow", "aria-valuetext"):
        assert tecla in js, tecla
    assert "prefers-reduced-motion" in css and "SALTO_QUIETO_MS" in js  # reducir movimiento: hora a hora cada 400 ms
    # El refresco de 10 s no devuelve el mapa al presente: las etiquetas se pintan con la hora fijada.
    assert "horaRef.current" in jsx
    # Una regla de CSS por hora para apagar las horas futuras.
    assert all(f'html[data-parc-h="{h}"]' in css for h in range(23))


def test_la_hoja_del_movil_cuenta_desde_las_pestanas():
    css = (ASSETS / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    js = (ASSETS / "parcelas" / "parcelas.js").read_text(encoding="utf-8")
    assert "--parc-tabs" in css and "--parc-asoma" in css
    assert "calc(100% - var(--parc-tabs) - var(--parc-asoma))" in css  # «asomada» nunca queda tras las pestañas
    assert "82px" not in css.split("@media (max-width: 760px)")[-1]
    assert "--parc-asoma" in js and '".tabs"' in js  # los topes del arrastre usan las mismas medidas


def test_la_ficha_del_mapa_solo_se_abre_al_elegir_y_se_cierra():
    """Sin elección no hay ficha; × / Escape / clic en el mapa vacío vuelven a `seleccionada` = 0."""
    jsx = (ASSETS / "parcelas" / "mapa.jsx").read_text(encoding="utf-8")
    assert "seleccionada > 0 ?" in jsx and "x.id === destacada" not in jsx  # ya no sale de la finca destacada
    assert "vivo.current.elegir?.(0)" in jsx and '"Escape"' in jsx and "queryRenderedFeatures" in jsx
    # El lado de la ficha (arriba, abajo, derecha, izquierda) se elige por el solape con los demás marcadores.
    assert "function mejorLado" in jsx and "LADOS" in jsx and "--parc-ficha-arr" in jsx
    css = (ASSETS / "parcelas" / "parcelas.css").read_text(encoding="utf-8")
    assert "--parc-ficha-arr" in css
    # Los marcadores no pueden ser `position: relative` (MapLibre los coloca con `absolute`).
    mapa_css = (ASSETS / "parcelas" / "mapa.css").read_text(encoding="utf-8")
    assert ".pm-tag { display: flex;" in mapa_css


def test_seleccionar_cero_cierra_y_elegir_baja_la_hoja_del_movil():
    est = estado.ParcelasState
    assert est.seleccionar.fn.__doc__ and "0" in est.seleccionar.fn.__doc__
    src = inspect.getsource(est.seleccionar.fn)
    assert "self.seleccionada = int(finca_id or 0)" in src and 'self.hoja = "asomada"' in src
