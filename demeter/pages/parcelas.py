"""``/parcelas``: el «Atlas de campo», las fincas del usuario sobre un mapa a pantalla completa (C4, #31).

Requiere sesión. Todo lo que se ve sale de la API a través de :class:`ParcelasState`.

El mapa (:mod:`demeter.components.mapa_parcelas`) ocupa el viewport entero bajo la barra de la
app y encima flotan los paneles (``assets/parcelas/parcelas.css``):

- Barra de mando, arriba: «Tus *parcelas*», «En vivo», el resumen en cifras, el buscador (con un
  desplegable de resultados que lleva a la finca en el mapa) y «Añadir parcela» (enlace al asistente /parcelas/nueva).
- Izquierda: «Por *urgencia*», las fincas ordenadas con sus filtros (estado, cultivo y, para el
  admin, las dadas de baja). Cada ficha: foto del cultivo, un punto por sensor, el sensor crítico con
  su mini gráfica, qué hacer, el depósito y la próxima lluvia.
- Derecha: las capas (Estado, Humedad del suelo, Depósitos, Riego hoy, Sin señal), el relieve 3D, el fondo
  de mapa o de satélite y la leyenda de la capa activa.
- Abajo: «Las últimas *24 horas*», una casilla por hora y finca con su peor estado (se pliega). También es el mando
  del viaje en el tiempo: fijar una hora (o «Reproducir») hace que el mapa pinte cada finca como estaba entonces.
- «Hoy *toca*»: una pastilla arriba a la derecha que abre un cajón con una tarea por alerta activa;
  se tacha marcando la alerta como leída (solo admin y técnico). Si hay fincas fuera de margen,
  Demetreo lo avisa sobre la franja de 24 h.
- Móvil (≤ 760 px): la lista y la agenda van en una hoja inferior con tres alturas (asomada,
  media y completa) y las capas, tras un botón flotante. Sustituye al antiguo selector Mapa/Lista.

Tipografía: la de la app (``demeter/theme.py``): Mona Sans, Instrument Serif en cursiva para los
acentos y Geist Mono para cifras y etiquetas; ya vienen en la hoja global, no se cargan aquí.
"""

from __future__ import annotations

import reflex as rx

from demeter.components import prototipo
from demeter.components.layout import layout
from demeter.components.mapa_parcelas import mapa_parcelas
from demeter.state.auth import AuthState
from demeter.state.parcelas import ParcelasState as S
from demeter.state.parcelas_vista import PASOS_BIENVENIDA
from demeter.despliegue import ruta

# Fuentes de la prueba tipográfica anterior. /parcelas ya usa las de la app (theme.py), pero el
# asistente «Añadir parcela» (pages/parcela_nueva.py) las sigue cargando desde aquí.
FUENTES = (
    "https://fonts.googleapis.com/css2?family=Schibsted+Grotesk:wght@400..700"
    "&family=JetBrains+Mono:wght@400..600&family=Instrument+Serif:ital@1&display=swap"
)

HOJA = ruta("/parcelas/parcelas.css")
HOJA_MAPA = ruta("/parcelas/mapa.css")  # marcadores, ficha flotante y controles del mapa
HOJA_MOV = ruta("/parcelas/movimiento.css")  # entrada, cifras que cuentan, paleta y hoja del móvil
DEMETREO = ruta("/login/img/demetreo-1.webp")

CAPAS = (
    ("estado", "Estado"), ("humedad", "Humedad del suelo"), ("depositos", "Depósitos"), ("riego", "Riego hoy"), ("sin_senal", "Sin señal"),
)
FONDOS = (("mapa", "Mapa"), ("satelite", "Satélite"))
FILTROS = (("todas", "Todas"), ("avisos", "Con avisos"), ("margen", "En margen"))
MODOS = (("fichas", "Fichas"), ("lista", "Lista"))

# Leyenda de cada capa: (clase del color, texto).
LEYENDAS = {
    "estado": (("ok", "En margen"), ("alerta", "Fuera de margen"), ("sin_senal", "Sin señal"), ("sin_datos", "Esperando datos")),
    "humedad": (("seco", "Menos de 25 %"), ("medio", "25–35 %"), ("ok", "35–60 %"), ("humedo", "Más de 60 %")),
    "depositos": (("alerta", "Menos de 20 %"), ("medio", "20–50 %"), ("agua", "Más de 50 %"), ("sin_datos", "Sin depósito")),
    "riego": (("agua", "Regar hoy"), ("ok", "No hace falta"), ("sin_datos", "Sin dato")),
    "sin_senal": (("sin_senal", "Algún sensor sin señal"), ("apagado", "El resto")),
}


# Iconos de trazo (24×24, 1,5 px, ``currentColor``): cada uno es una lista de ("path", d) o ("circle", cx, cy, r).
ICONOS: dict[str, tuple[tuple, ...]] = {
    "buscar": (("circle", 11, 11, 6.5), ("path", "M16 16l4.5 4.5")),
    "mas": (("path", "M12 5v14M5 12h14"),),
    "capas": (("path", "M12 3.5l9 5-9 5-9-5z"), ("path", "M3 13l9 5 9-5")),
    "gota": (("path", "M12 3.5c3.2 3.8 5.5 6.6 5.5 9.5a5.5 5.5 0 01-11 0c0-2.9 2.3-5.7 5.5-9.5z"),),
    "deposito": (
        ("path", "M5.5 7.5c0-1.1 2.9-2 6.5-2s6.5.9 6.5 2v9c0 1.1-2.9 2-6.5 2s-6.5-.9-6.5-2z"),
        ("path", "M5.5 7.5c0 1.1 2.9 2 6.5 2s6.5-.9 6.5-2"),
        ("path", "M9 14.5c1 .8 2 .8 3 0s2-.8 3 0"),
    ),
    "sinwifi": (
        ("path", "M3.5 3.5l17 17"),
        ("path", "M5 11.5a10 10 0 013.2-2.1M10 7.5a10 10 0 0111 4M8.5 15.5a5 5 0 016.3-.4"),
        ("path", "M12 19.5h.01"),
    ),
    "cubo": (("path", "M12 3l8 4.5v9L12 21l-8-4.5v-9z"), ("path", "M12 12l8-4.5M12 12v9M12 12L4 7.5")),
    "riego": (("path", "M4 5.5h16"), ("path", "M7 9.5l-1 3M12 9.5v5M17 9.5l1 3"), ("path", "M6 18.5h.01M12 19.5h.01M18 18.5h.01")),
    "check": (("path", "M5 12.5l4.5 4.5L19 7.5"),),
    "play": (("path", "M8 5.5v13l10.5-6.5z"),),
    "pausa": (("path", "M8.5 5.5v13M15.5 5.5v13"),),
    "ahora": (("circle", 12, 12, 7.5), ("path", "M12 7.5V12l3 2")),
    "x": (("path", "M6 6l12 12M18 6L6 18"),),
    "ayuda": (("circle", 12, 12, 9), ("path", "M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01")),
    "chev": (("path", "M6 9l6 6 6-6"),),
    "lluvia": (
        ("path", "M7 14.5a3.8 3.8 0 01.2-7.6 5 5 0 019.4 1.4A3.1 3.1 0 0117 14.5"),
        ("path", "M9 17.5l-1 2.5M13 17.5l-1 2.5M17 17.5l-1 2.5"),
    ),
    "flecha": (("path", "M5 12h14M13 6l6 6-6 6"),),
    "der": (("path", "M9 6l6 6-6 6"),),
    "izq": (("path", "M15 6l-6 6 6 6"),),
    "voz": (("path", "M4 9.5h3.5L12 6v12l-4.5-3.5H4z"), ("path", "M15.5 9a4 4 0 0 1 0 6"), ("path", "M18 6.5a7.5 7.5 0 0 1 0 11")),
    "mira": (("circle", 12, 12, 6.5), ("path", "M12 2.5v5M12 16.5v5M2.5 12h5M16.5 12h5")),
    "campana": (("path", "M6 16.5V11a6 6 0 0112 0v5.5l1.5 2h-15zM10 21h4"),),
}

# Atajos del teclado y cierre del cajón con Escape (se registran una sola vez por pestaña).
# Carga assets/parcelas/parcelas.js (entrada, revelado del mapa, FLIP, cabezal, hoja arrastrable). Las animaciones
# de movimiento.css esperan pausadas hasta que el script pone html.parc-go; si no llegara a cargar, un plazo de
# seguridad lo pone igual para que nada se quede escondido.
ARRANQUE_MOV = """(() => {
  const r = document.documentElement;
  r.classList.remove('parc-go', 'parc-listo');
  clearTimeout(window.__parcGoT);
  window.__parcGoT = setTimeout(() => r.classList.add('parc-go'), 5000);
  import(`__PARCELAS_JS__?v=${Date.now()}`).catch(() => r.classList.add('parc-go'));
})();""".replace("__PARCELAS_JS__", ruta("/parcelas/parcelas.js"))
PARADA_MOV = """(() => {
  clearTimeout(window.__parcGoT);
  if (window.__parcMov) window.__parcMov.destruir();
  document.documentElement.classList.remove('parc-go', 'parc-listo');
})();"""

TECLAS = """(() => {
  if (window.__parcTeclas) return; window.__parcTeclas = true;
  document.addEventListener('keydown', (e) => {
    if (!document.querySelector('.parc')) return;
    const t = e.target, escribiendo = /^(INPUT|SELECT|TEXTAREA)$/.test(t.tagName) || t.isContentEditable;
    if (e.key === '/' && !escribiendo) { e.preventDefault(); document.getElementById('parc-q')?.focus(); }
    else if (e.key === 'Escape') {
      if (t.id === 'parc-q') { t.blur(); return; }
      document.querySelector('.parc-cajon.is-abierto .parc-cajon__x')?.click();
    }
  });
})();"""


# ---------------------------------------------------------------------------------------- piezas
def _ic(nombre: str) -> rx.Component:
    """Icono de trazo decorativo (``aria-hidden``)."""
    trazos = [
        rx.el.svg.circle(cx=str(t[1]), cy=str(t[2]), r=str(t[3])) if t[0] == "circle" else rx.el.svg.path(d=t[1])
        for t in ICONOS[nombre]
    ]
    return rx.el.svg(*trazos, view_box="0 0 24 24", class_name="parc-ic", aria_hidden="true")


def _cb() -> rx.Component:
    """La casilla dibujada (la de verdad, ``input``, va delante y es invisible)."""
    return rx.el.span(_ic("check"), class_name="parc-cb", aria_hidden="true")


def _grupo(opciones, actual, al_pulsar, etiqueta: str, clase: str = "parc-seg", iconos: dict | None = None, contadores: dict | None = None) -> rx.Component:
    """Control segmentado de opción única (``role="group"`` + ``aria-pressed``).

    El ``span`` ``parc-seg__pulgar`` es decorativo: lo coloca el CSS con ``--i`` (índice de la opción
    activa) y ``--n`` (cuántas hay). El botón activo se marca además con ``aria-pressed``.
    """
    indice = rx.match(actual, *[(valor, i) for i, (valor, _) in enumerate(opciones)], 0)
    botones = []
    for valor, texto in opciones:
        hijos = []
        if iconos and valor in iconos:
            hijos.append(_ic(iconos[valor]))
        hijos.append(texto)
        if contadores and valor in contadores:
            hijos.append(rx.el.span(contadores[valor].to_string(), class_name="n"))
        botones.append(
            rx.el.button(
                *hijos,
                type="button",
                aria_pressed=rx.cond(actual == valor, "true", "false"),
                on_click=al_pulsar(valor),
            )
        )
    return rx.el.div(
        rx.el.span(class_name="parc-seg__pulgar", aria_hidden="true"),
        *botones,
        role="group",
        aria_label=etiqueta,
        class_name=clase,
        style={"--i": indice, "--n": len(opciones)},
    )


def _leyenda() -> rx.Component:
    def una(capa: str) -> rx.Component:
        return rx.el.ul(
            *[rx.el.li(rx.el.i(class_name=f"parc-ley parc-ley--{c}", aria_hidden="true"), t) for c, t in LEYENDAS[capa]],
            class_name="parc-leyenda",
            aria_label="Leyenda",
        )

    return rx.match(S.capa, *[(c, una(c)) for c in LEYENDAS], una("estado"))


def _resumen() -> rx.Component:
    """«3 fincas · 14 sensores · 1 fuera de margen · 1 sin señal», con las cifras en mono."""
    c = S.cifras
    sep = rx.el.span("·", class_name="sep", aria_hidden="true")
    return rx.el.p(
        rx.el.b(c["fincas"].to_string()), "fincas", sep, rx.el.b(c["sensores"].to_string()), "sensores",
        rx.cond(c["fuera"] > 0, rx.fragment(sep, rx.el.span(rx.el.b(c["fuera"].to_string()), "fuera de margen", class_name="is-alerta"))),
        rx.cond(c["sin_senal"] > 0, rx.fragment(sep, rx.el.span(rx.el.b(c["sin_senal"].to_string()), "sin señal"))),
        class_name="parc-resumen",
    )


def _vivo() -> rx.Component:
    return rx.el.span(rx.el.i(aria_hidden="true"), S.texto_en_vivo, class_name="parc-vivo", role="status")


# ---------------------------------------------------------------------------------------- barra de mando
def _resultado(f) -> rx.Component:
    return rx.el.button(
        rx.el.i(class_name=f"parc-punto parc-punto--{f['estado']}", aria_hidden="true"),
        rx.el.span(rx.el.b(f["nombre"]), rx.el.small(f["municipio"], " · ", f["cultivo_txt"]), class_name="tx"),
        _ic("flecha"),
        type="button",
        role="option",
        aria_selected="false",
        on_click=S.ver_en_mapa(f["id"]),
        class_name="parc-pal__item",
    )


def _buscador() -> rx.Component:
    """Campo de búsqueda con desplegable de resultados (las fincas visibles filtradas por lo escrito)."""
    return rx.el.div(
        rx.el.button(
            _ic("buscar"),
            type="button",
            aria_label="Buscar finca o cultivo",
            on_click=[S.abrir_busqueda_movil, rx.call_script("setTimeout(() => document.getElementById('parc-q')?.focus(), 30)")],
            class_name="parc-icono parc-buscar-btn",
        ),
        rx.el.label(
            _ic("buscar"),
            rx.el.input(
                id="parc-q",
                type="search",
                placeholder="Buscar finca o cultivo",
                aria_label="Buscar finca o cultivo",
                autocomplete="off",
                spell_check=False,
                role="combobox",
                aria_expanded=rx.cond(S.paleta, "true", "false"),
                aria_controls="parc-pal",
                # Sin ``value``: un campo controlado con debounce se come las letras al teclear deprisa.
                default_value=S.busqueda,
                on_change=S.poner_busqueda.debounce(250),
                on_focus=S.abrir_paleta,
                on_blur=S.cerrar_paleta,
            ),
            rx.el.kbd("/", aria_hidden="true"),
            class_name="parc-buscar__campo",
        ),
        rx.el.div(
            rx.el.p(rx.cond(S.busqueda == "", "Tus fincas", "Resultados"), class_name="parc-pal__cab"),
            rx.cond(
                S.visibles.length() > 0,
                rx.foreach(S.visibles[:6], _resultado),
                rx.el.p("Ninguna finca coincide con la búsqueda.", class_name="parc-pal__vacio"),
            ),
            id="parc-pal",
            role="listbox",
            aria_label="Resultados de la búsqueda",
            # Sin esto, pulsar un resultado quita el foco al campo y el desplegable se cierra antes del clic.
            on_mouse_down=rx.prevent_default,
            class_name=rx.cond(S.paleta, "parc-pal parc-surf is-abierta", "parc-pal parc-surf"),
        ),
        class_name="parc-buscar",
    )


def _barra_mando() -> rx.Component:
    return rx.el.header(
        rx.el.h1("Tus ", rx.el.em("parcelas"), class_name="parc-cmd__titulo"),
        _vivo(),
        _resumen(),
        rx.el.span(class_name="parc-hueco"),
        _buscador(),
        # «?»: vuelve a abrir el recorrido de bienvenida de Demetreo
        rx.el.button(
            _ic("ayuda"), type="button", on_click=S.ver_bienvenida, aria_label="Ayuda: ver otra vez el tutorial",
            title="Ver el tutorial", class_name="parc-btn parc-btn--linea parc-btn--ayuda",
        ),
        rx.el.a("Cultivos", href="/parcelas/cultivos", class_name="parc-btn parc-btn--linea"),
        # «Añadir parcela»: lleva al asistente con el mapa para dibujar el contorno (gemelo digital).
        rx.el.a(
            _ic("mas"),
            rx.el.span("Añadir parcela", class_name="parc-btn__t"),
            href="/parcelas/nueva",
            aria_label="Añadir parcela",
            class_name="parc-btn parc-btn--acento parc-btn--anadir",
        ),
        class_name=rx.cond(S.busca_movil, "parc-cmd parc-surf is-buscando", "parc-cmd parc-surf"),
    )


# ---------------------------------------------------------------------------------------- mapa y capas
def _mapa() -> rx.Component:
    return rx.el.section(
        mapa_parcelas(
            fincas=S.visibles,
            destacada=S.destacada,
            seleccionada=S.seleccionada,
            resaltada=S.resaltada,
            capa=S.capa,
            fondo=S.fondo,
            tresd=S.tresd,
            on_seleccionar=S.seleccionar,
        ),
        rx.el.div(class_name="parc-velo", aria_hidden="true"),
        class_name="parc-mapa",
        aria_label="Mapa de las fincas",
    )


ICONOS_CAPA = {"estado": "capas", "humedad": "gota", "depositos": "deposito", "riego": "riego", "sin_senal": "sinwifi"}


def _capas() -> rx.Component:
    return rx.fragment(
        rx.el.button(
            _ic("capas"),
            type="button",
            aria_label="Capas del mapa",
            aria_expanded=rx.cond(S.capas_abiertas, "true", "false"),
            aria_controls="parc-capas",
            on_click=S.alternar_capas,
            class_name="parc-capas-fab parc-surf",
        ),
        rx.el.aside(
            rx.el.p("Capas", class_name="parc-capas__cab"),
            _grupo(CAPAS, S.capa, S.poner_capa, "Capa del mapa", "parc-seg parc-seg--v", iconos=ICONOS_CAPA),
            rx.el.div(class_name="parc-capas__sep", aria_hidden="true"),
            rx.el.button(
                rx.el.span(_ic("cubo"), "3D", class_name="l"),
                rx.el.span(class_name="parc-3d__sw", aria_hidden="true"),
                type="button",
                aria_pressed=rx.cond(S.tresd, "true", "false"),
                on_click=S.cambiar_3d,
                title="Ver el relieve en 3D",
                class_name="parc-3d",
            ),
            _grupo(FONDOS, S.fondo, S.poner_fondo, "Fondo del mapa", "parc-seg parc-seg--compacto"),
            rx.el.div(_leyenda(), class_name="parc-mapa__leyenda"),
            id="parc-capas",
            aria_label="Capas del mapa",
            class_name=rx.cond(S.capas_abiertas, "parc-capas parc-surf is-abierta", "parc-capas parc-surf"),
        ),
    )


# ---------------------------------------------------------------------------------------- fichas de finca
def _spark(f) -> rx.Component:
    return rx.el.svg(
        rx.cond(
            f["spark_umbral_y"].to(float) >= 0,
            rx.el.svg.line(x1="0", x2="160", y1=f["spark_umbral_y"], y2=f["spark_umbral_y"], class_name="parc-spark__umbral"),
        ),
        rx.el.svg.polyline(points=f["spark"], class_name="parc-spark__linea"),
        # Sensor sin señal: la línea se corta y el resto va punteado y gris (no se finge que siga habiendo datos).
        rx.cond(f["spark_hueco"].to(str) != "", rx.el.svg.polyline(points=f["spark_hueco"], class_name="parc-spark__hueco")),
        view_box="0 0 160 40",
        preserve_aspect_ratio="none",
        class_name="parc-spark",
        aria_hidden="true",
    )


def _etiqueta_estado(f) -> rx.Component:
    texto = rx.match(f["estado"], ("alerta", "ALERTA"), ("sin_senal", "SIN SEÑAL"), ("ok", "EN MARGEN"), "SIN DATOS")
    return rx.cond(
        f["activa"].to(bool),
        rx.el.span(texto, class_name=f"parc-chip parc-chip--{f['estado']}"),
        rx.el.span("DE BAJA", class_name="parc-chip parc-chip--baja"),
    )


def _cifra(f) -> rx.Component:
    """El número grande de la ficha: el de verdad (``parc-sr``) para lectores de pantalla y, si es un número,
    uno decorativo que cuenta desde 0 al entrar y hace de cuentakilómetros al cambiar (CSS ``@property``).
    Los enteros y decimales van como variables ``--e`` y ``--d``; no se toca el texto del nodo."""
    dec = f["critico_dec"].to(str)
    real = rx.el.span(
        f["critico_ent"], rx.cond(dec != "", rx.fragment(",", dec)), class_name="parc-sr"
    )
    contado = rx.el.span(
        rx.el.i(class_name="parc-num__e"),
        rx.cond(dec != "", rx.fragment(rx.el.span(",", class_name="parc-dc"), rx.el.i(class_name="parc-num__d"))),
        class_name="parc-num",
        aria_hidden="true",
        style={"--e": f["critico_ent"], "--d": rx.cond(dec != "", dec, "0")},
    )
    plano = rx.fragment(f["critico_ent"], rx.cond(dec != "", rx.fragment(rx.el.span(",", class_name="parc-dc"), dec)))
    return rx.cond(f["critico_num"].to(bool), rx.fragment(real, contado), plano)


def _riego(f) -> rx.Component:
    """Bloque destacado del riego: «Hoy: riega 1.200 L · bancal 3 · 10:35» o «No riegues: lluvia el jueves».

    Solo sale con un consejo real de la API (regar o no regar); es una estimación, y lo dice. El detalle (factores
    y horario por zonas) está en el panel, en «Datos de la finca».
    """
    return rx.cond(
        f["riego_tipo"].to(str) != "",
        rx.el.div(
            rx.el.span(_ic("gota"), class_name="parc-riego__ic", aria_hidden="true"),
            rx.el.p(
                rx.el.b(f["riego_txt"]),
                rx.el.small(rx.cond(f["riego_nota"].to(str) != "", f["riego_nota"], "Estimado con la humedad y la previsión")),
            ),
            class_name=f"parc-riego parc-riego--{f['riego_tipo']}",
        ),
    )


def _etiqueta_grupo(f) -> rx.Component:
    """Etiqueta con el nombre del grupo de la finca; nada si la finca es personal."""
    return rx.cond(
        f["grupo_nombre"].to(str) != "",
        rx.el.span(
            f["grupo_nombre"],
            class_name="parc-chip parc-chip--grupo",
            title=f"Grupo: {f['grupo_nombre']}",
            aria_label=f"Grupo: {f['grupo_nombre']}",
        ),
    )


def _tarjeta(f) -> rx.Component:
    icono_accion = rx.match(
        f["accion_tono"], ("alerta", _ic("gota")), ("sin_senal", _ic("sinwifi")), ("sin_datos", _ic("sinwifi")), _ic("check")
    )
    return rx.el.article(
        rx.el.div(
            rx.el.img(src=f["foto"], alt="", loading="lazy", width=44, height=44),
            rx.el.div(
                rx.el.h3(f["nombre"]),
                rx.el.small(f["municipio"], " · ", f["cultivo_txt"]),
                _etiqueta_grupo(f),
                rx.el.div(
                    rx.foreach(
                        f["puntos"].to(list[dict]),
                        lambda p: rx.el.span(class_name=f"parc-punto parc-punto--{p['estado']}", title=p["titulo"]),
                    ),
                    rx.el.small(f["hace_txt"], class_name="parc-card__hace"),
                    class_name="parc-puntos",
                    role="img",
                    aria_label=f"{f['n_sensores']} sensores: {f['estado_txt']}",
                ),
                class_name="parc-card__id",
            ),
            _etiqueta_estado(f),
            class_name="parc-card__top",
        ),
        rx.cond(
            f["critico_nombre"].to(str) != "",
            rx.el.div(
                rx.el.span(
                    rx.el.small(f["critico_nombre"]),
                    rx.el.b(
                        _cifra(f),
                        rx.el.small(f["critico_uni"]),
                        class_name="parc-cifra",
                    ),
                    class_name="parc-card__cifra",
                ),
                rx.cond(
                    f["spark"].to(str) != "",
                    rx.el.span(
                        _spark(f),
                        rx.cond(
                            f["sin_datos_desde"].to(str) != "",
                            rx.el.small("sin datos desde ", f["sin_datos_desde"], class_name="parc-spark__nota"),
                        ),
                        class_name="parc-spark-w",
                    ),
                ),
                class_name="parc-card__crit",
            ),
        ),
        _riego(f),
        rx.cond(
            f["en_aviso"].to(bool) & (f["estado"] == "sin_senal"),
            # El aviso de arriba ya dice qué revisar: aquí solo una línea discreta, sin repetir el mensaje largo.
            rx.el.p(_ic("sinwifi"), rx.el.span(f["sin_senal_txt"]), class_name="parc-act parc-act--discreta"),
            rx.el.p(
                icono_accion,
                rx.el.span(rx.el.b(f["accion_titulo"]), rx.el.span(f["accion_texto"], class_name="parc-act__txt")),
                class_name=f"parc-act parc-act--{f['accion_tono']}",
            ),
        ),
        rx.el.p(
            rx.cond(
                f["deposito_txt"].to(str) != "",
                rx.el.span(
                    _ic("deposito"),
                    f["deposito_txt"],
                    rx.el.i(
                        rx.el.i(),
                        class_name=rx.cond(f["deposito"].to(float) < 40, "parc-tank is-bajo", "parc-tank"),
                        style={"--v": f["deposito"].to(float) / 100},
                        aria_hidden="true",
                    ),
                ),
            ),
            rx.cond(f["lluvia_txt"].to(str) != "", rx.el.span(_ic("lluvia"), f["lluvia_txt"])),
            class_name="parc-card__extra",
        ),
        rx.el.div(
            rx.el.button(_ic("mira"), "Ver en el mapa", type="button", on_click=S.ver_en_mapa(f["id"]), class_name="parc-btn parc-btn--linea"),
            rx.el.a("Abrir panel", rx.el.span("→", aria_hidden="true"), href=f"/dashboard?parcela={f['id']}", class_name="parc-btn parc-btn--tinta"),
            class_name="parc-card__acciones",
        ),
        key=f["id"],  # nodo estable por finca: al reordenar, React mueve la ficha (y el FLIP la sigue)
        data_id=f["id"],
        tab_index=0,
        on_mouse_enter=S.resaltar(f["id"]),
        on_mouse_leave=S.resaltar(0),
        on_focus=S.resaltar(f["id"]),
        on_blur=S.resaltar(0),
        aria_label=f["nombre"],
        role="listitem",
        class_name=f"parc-card parc-card--{f['estado']} {rx.cond(f['id'] == S.destacada, 'is-destacada', '')} {rx.cond(f['id'] == S.resaltada, 'is-hl', '')} {rx.cond(f['activa'].to(bool), '', 'is-baja')}",
    )


def _fila(f) -> rx.Component:
    """La finca como UNA fila compacta (modo «Lista»): punto de estado, nombre y cultivo, la acción, la cifra del
    sensor crítico y un chevron. Pulsarla es «Ver en el mapa»: la destaca y abre su ficha en el mapa (con «Abrir panel»).

    Lleva las mismas clases, ``key`` y ``data-id`` que la ficha (``parc-card``): la entrada en cascada, el FLIP al
    reordenar, el destello de lectura nueva y el resaltado cruzado con el mapa funcionan igual.
    """
    cifra = rx.cond(
        f["critico_nombre"].to(str) != "",
        rx.el.span(
            rx.el.b(_cifra(f), rx.el.small(f["critico_uni"]), class_name="parc-cifra"),
            class_name="parc-fila__cifra",
            title=f["critico_nombre"],
        ),
    )
    return rx.el.article(
        rx.el.button(
            rx.el.i(class_name=f"parc-punto parc-punto--{f['estado']}", aria_hidden="true"),
            rx.el.span(
                rx.el.span(rx.el.b(f["nombre"]), rx.el.small(f["cultivo_txt"]), _etiqueta_grupo(f), class_name="parc-fila__l1"),
                rx.el.span(
                    rx.cond(f["en_aviso"].to(bool) & (f["estado"] == "sin_senal"), f["sin_senal_txt"], f["accion_titulo"]),
                    class_name=f"parc-fila__act parc-fila__act--{f['accion_tono']}",
                ),
                class_name="parc-fila__tx",
            ),
            cifra,
            _ic("der"),
            type="button",
            on_click=S.ver_en_mapa(f["id"]),
            class_name="parc-fila__btn",
        ),
        key=f["id"],  # el mismo nodo estable por finca que en las fichas
        data_id=f["id"],
        role="listitem",
        on_mouse_enter=S.resaltar(f["id"]),
        on_mouse_leave=S.resaltar(0),
        on_focus=S.resaltar(f["id"]),
        on_blur=S.resaltar(0),
        class_name=f"parc-card parc-fila parc-card--{f['estado']} {rx.cond(f['id'] == S.destacada, 'is-destacada', '')} {rx.cond(f['id'] == S.resaltada, 'is-hl', '')} {rx.cond(f['activa'].to(bool), '', 'is-baja')}",
    )


def _esqueleto() -> rx.Component:
    return rx.el.div(class_name="parc-card parc-card--esqueleto", aria_hidden="true")


def _aviso_sin_senal() -> rx.Component:
    """Un solo aviso cuando hay muchos sensores sin señal: «14 sensores sin señal en 3 fincas: revisa…»."""
    return rx.cond(
        S.aviso["hay"].to(bool),
        rx.el.div(
            _ic("sinwifi"),
            rx.el.p(S.aviso["texto"].to(str)),
            rx.el.button(
                rx.cond(S.filtro == "avisos", "Ver todas", "Ver cuáles"),
                type="button",
                on_click=S.ver_sin_senal,
                class_name="parc-aviso__btn",
            ),
            class_name="parc-aviso",
            role="status",
        ),
    )


def _icono_cultivo(valor) -> rx.Component:
    """Icono de cada cultivo en el selector (aguacate, mango, tomate, «Todos»); un cultivo sin icono lleva una hoja."""
    def svg(*hijos, color: str) -> rx.Component:
        return rx.el.svg(*hijos, view_box="0 0 24 24", class_name="parc-cultivo__i", aria_hidden="true", style={"color": color})

    P, C = rx.el.svg.path, rx.el.svg.circle
    return rx.match(
        valor,
        ("todos", svg(C(cx="12", cy="12", r="8"), C(cx="12", cy="12", r="3", fill="currentColor", fill_opacity=".35", stroke="none"), color="var(--p-tinta)")),
        ("aguacate", svg(
            P(d="M13.2 3.6c1.3 0 2.2 1 2.6 2.3.5 1.8 1.1 3 2.3 4.4 1.2 1.4 1.9 2.8 1.9 4.6A7.2 7.2 0 0 1 12.8 22 7.2 7.2 0 0 1 5.6 14.9c0-1.8.6-3 1.8-4.3 1.3-1.4 1.8-2.6 2.2-4.4.3-1.4 1.2-2.6 3.6-2.6z", fill="currentColor", fill_opacity=".18"),
            C(cx="12.6", cy="15", r="3", fill="var(--p-campo)", fill_opacity=".55", stroke="none"), color="var(--p-verde-2)")),
        ("mango", svg(
            rx.el.svg.ellipse(cx="12", cy="13.6", rx="6", ry="8", transform="rotate(38 12 13.6)", fill="currentColor", fill_opacity=".2"),
            P(d="M13.4 6.2c.2-1.6 1.4-2.8 3.4-3-.1 1.9-1.2 3.1-3.1 3.4", stroke="var(--p-ok)", fill="var(--p-ok)", fill_opacity=".3"), color="var(--p-seco)")),
        ("tomate", svg(
            P(d="M12 6.4c5 0 8.2 3 8.2 7 0 4.2-3.6 7.2-8.2 7.2S3.8 17.6 3.8 13.4c0-4 3.2-7 8.2-7z", fill="currentColor", fill_opacity=".18"),
            P(d="M12 6.4V3.6M8.2 7.2 12 9.2l3.8-2M9.4 5.6 12 6.4l2.6-.8", stroke="var(--p-ok)"), color="var(--p-acento)")),
        svg(P(d="M5 19c0-8 5-13 14-14 0 9-5 14-13 14z", fill="currentColor", fill_opacity=".18"), P(d="M5 19l7-7"), color="var(--p-verde-2)"),
    )


# Con el popover abierto, al abrirlo con el ratón o el teclado el foco pasa a la opción elegida (se reintenta un momento:
# el desplegable aparece cuando llega el cambio de estado). Las flechas, Escape y el clic fuera los gestiona CULTIVO_TECLAS.
ENFOCAR_CULTIVO = """(() => {
  const b = document.querySelector('.parc-cultivo__btn');
  if (!b || b.getAttribute('aria-expanded') !== 'false') return;
  let n = 0;
  const t = setInterval(() => {
    const o = document.querySelector('.parc-cultivo__op[aria-selected="true"]') || document.querySelector('.parc-cultivo__op');
    if (o && b.getAttribute('aria-expanded') === 'true') { o.focus(); clearInterval(t); }
    else if (++n > 15) clearInterval(t);
  }, 40);
})();"""
VOLVER_AL_BOTON = "document.querySelector('.parc-cultivo__btn')?.focus();"
CULTIVO_TECLAS = """(() => {
  if (window.__parcCultivo) return; window.__parcCultivo = true;
  const boton = () => document.querySelector('.parc-cultivo__btn[aria-expanded="true"]');
  const ops = () => Array.from(document.querySelectorAll('.parc-cultivo__op'));
  const cerrar = (foco) => { const b = boton(); if (!b) return; b.click(); if (foco) b.focus(); };
  document.addEventListener('keydown', (e) => {
    if (!boton()) return;
    const o = ops(), i = o.indexOf(document.activeElement);
    const ir = (k) => { e.preventDefault(); o[(k + o.length) % o.length]?.focus(); };
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); cerrar(true); }
    else if (e.key === 'ArrowDown') ir(i + 1);
    else if (e.key === 'ArrowUp') ir(i < 0 ? -1 : i - 1);
    else if (e.key === 'Home') ir(0);
    else if (e.key === 'End') ir(-1);
    else if (e.key === 'Tab') cerrar(false);
  }, true);
  document.addEventListener('pointerdown', (e) => { if (boton() && !e.target.closest('.parc-cultivo')) cerrar(false); }, true);
})();"""


def _selector_cultivo() -> rx.Component:
    """Selector de cultivo propio (botón + popover con el estilo del atlas) en lugar del ``<select>`` nativo.

    Cada fila: icono, nombre, nº de fincas y ✓ en la elegida (``S.cultivo_opciones``). Elige con ``poner_cultivo``.
    Teclado y clic fuera: ``CULTIVO_TECLAS``; la animación de apertura está en movimiento.css.
    """
    def fila(o) -> rx.Component:
        return rx.el.button(
            _icono_cultivo(o["valor"].to(str)),
            rx.el.span(o["nombre"]),
            rx.el.span(o["n"].to_string(), class_name="n"),
            _ic("check"),
            type="button",
            role="option",
            id=rx.Var.create("parc-cultivo-") + o["valor"].to(str),
            aria_selected=rx.cond(o["marcada"].to(bool), "true", "false"),
            tab_index=-1,
            on_click=[S.poner_cultivo(o["valor"]), S.cerrar_cultivo, rx.call_script(VOLVER_AL_BOTON)],
            class_name="parc-cultivo__op",
        )

    return rx.el.div(
        rx.el.button(
            "Cultivo:",
            rx.el.b(S.cultivo_nombre),
            _ic("chev"),
            type="button",
            aria_haspopup="listbox",
            aria_expanded=rx.cond(S.cultivo_abierto, "true", "false"),
            aria_controls="parc-cultivo-lista",
            on_click=[rx.call_script(ENFOCAR_CULTIVO), S.alternar_cultivo],
            class_name="parc-campo parc-cultivo__btn",
        ),
        rx.el.div(
            rx.el.p("Cultivo", class_name="parc-cultivo__cab", aria_hidden="true"),
            rx.foreach(S.cultivo_opciones, fila),
            id="parc-cultivo-lista",
            role="listbox",
            aria_label="Cultivo",
            class_name=rx.cond(S.cultivo_abierto, "parc-cultivo__pop is-abierta", "parc-cultivo__pop"),
        ),
        rx.el.div(hidden=True, on_mount=rx.call_script(CULTIVO_TECLAS)),
        class_name="parc-cultivo",
    )


def _filtros() -> rx.Component:
    c = S.cifras
    return rx.el.div(
        _grupo(
            FILTROS, S.filtro, S.poner_filtro, "Filtrar por estado",
            contadores={"todas": c["fincas"], "avisos": c["con_avisos"], "margen": c["en_margen"]},
        ),
        rx.el.div(
            _selector_cultivo(),
            rx.cond(
                AuthState.is_admin,
                rx.el.label(
                    rx.el.input(type="checkbox", checked=S.ver_bajas, on_change=S.cambiar_bajas),
                    _cb(),
                    "Ver dadas de baja",
                    class_name="parc-chk",
                ),
            ),
            class_name="parc-filtros__fila",
        ),
        class_name="parc-filtros",
    )


# ---------------------------------------------------------------------------------------- 24 horas y «Hoy toca»
def _celda(t, i) -> rx.Component:
    # ``--c`` (la columna) escalona el barrido de la entrada, de izquierda a derecha. ``data-hm`` es la hora local
    # en que empieza esa casilla: parcelas.js la usa para el cabezal y la etiqueta del viaje en el tiempo.
    return rx.el.li(class_name=f"parc-hora parc-hora--{t['estado']}", title=t["titulo"], style={"--c": i}, data_hm=t["hm"], data_cuando=t["cuando"])


def _fila_tira(f) -> rx.Component:
    return rx.el.li(
        rx.el.button(
            rx.el.i(class_name=f"parc-punto parc-punto--{f['estado']}", aria_hidden="true"),
            rx.el.b(f["nombre"]),
            type="button",
            title=f["accion_titulo"],
            on_click=S.ver_en_mapa(f["id"]),
            class_name="parc-tira__finca",
        ),
        # Una finca sin ninguna lectura en 24 h conserva la rejilla (para que el cabezal mida igual en todas las
        # filas) pero sus casillas se esconden y en su lugar va una frase corta.
        rx.el.ul(
            rx.foreach(f["tira"].to(list[dict]), _celda),
            rx.cond(f["tira_vacia"].to(bool), rx.el.li(f"Sin lecturas en {S.titulo_rango}", class_name="parc-tira__nada")),
            class_name=rx.cond(f["tira_vacia"].to(bool), "parc-tira__horas is-vacia", "parc-tira__horas"),
            aria_label=rx.cond(
                f["tira_vacia"].to(bool),
                f"{f['nombre']}: sin lecturas en {S.rango_completo}",
                f"{f['nombre']}: estado de la franja en {S.rango_completo}",
            ),
        ),
        class_name="parc-tira__fila",
    )


def _controles_viaje() -> rx.Component:
    """Reproducir / pausar y «Ahora» del viaje en el tiempo. Los maneja parcelas.js por delegación (``data-viaje``):
    el estado vive en <html> (``parc-reproduce``, ``parc-viaje``) y el CSS enseña un botón u otro, así que el
    script no toca el texto ni las clases de estos nodos."""
    def boton(orden: str, icono: str, texto: str, etiqueta: str, clase: str) -> rx.Component:
        return rx.el.button(
            _ic(icono), rx.el.span(texto), type="button", data_viaje=orden, aria_label=etiqueta, class_name=f"parc-viaje__btn {clase}"
        )

    return rx.el.div(
        boton("alternar", "play", "Reproducir", "Reproducir en el mapa cómo estaban las fincas en la franja", "parc-viaje__play"),
        boton("alternar", "pausa", "Pausar", "Pausar la reproducción", "parc-viaje__pausa"),
        boton("ahora", "ahora", "Ahora", "Volver al presente", "parc-viaje__ahora"),
        class_name="parc-viaje",
        role="group",
        aria_label="Viaje en el tiempo",
    )


def _tira_panel(hoja: bool = False) -> rx.Component:
    """«Las últimas 24 horas». ``hoja=True`` es la copia de la hoja del móvil (no se pliega).

    La franja es también el mando del viaje en el tiempo del mapa: arrastrar o pulsar sobre las casillas fija una
    hora (el mapa pinta cada finca como estaba entonces) y el control deslizante de debajo lo hace accesible
    (``role="slider"``: ← → hora a hora, espacio reproduce y pausa). Todo eso lo hace parcelas.js.
    """
    cabecera = [
        rx.el.h2(rx.cond(S.rango_valido == "24h", "Las últimas ", "Los últimos "), rx.el.em(S.titulo_rango)),
        rx.el.div(
            rx.foreach(
                S.rangos_tira,
                lambda r: rx.el.button(
                    r["texto"],
                    type="button",
                    role="radio",
                    aria_checked=rx.cond(r["elegido"].to(bool), "true", "false"),
                    tab_index=rx.cond(r["elegido"].to(bool), 0, -1),
                    on_click=S.elegir_rango(r["id"]),
                    class_name=rx.cond(r["elegido"].to(bool), "parc-rango__op is-elegido", "parc-rango__op"),
                ),
            ),
            role="radiogroup",
            aria_label="Rango de la franja",
            class_name="parc-rango",
        ),
        rx.cond(S.hay_tiras, _controles_viaje()),
        rx.el.ul(
            *[rx.el.li(rx.el.i(class_name=f"parc-hora parc-hora--{c}", aria_hidden="true"), t) for c, t in (
                ("ok", "En margen"), ("cerca", "Cerca del margen"), ("alerta", "Fuera de margen"),
                ("sin_senal", "Sensor callado"), ("sin_datos", "Sin lecturas"),
            )],
            class_name="parc-tira__leyenda",
            aria_label="Leyenda de la tira",
        ),
    ]
    if not hoja:
        cabecera.append(
            rx.el.button(
                _ic("chev"),
                type="button",
                aria_label=f"Plegar o desplegar {S.rango_completo}",
                aria_expanded=rx.cond(S.tira_plegada, "false", "true"),
                aria_controls="parc-tira",
                on_click=S.alternar_tira,
                class_name="parc-plegar",
            )
        )
    cuerpo = rx.el.div(
        rx.el.div(
            rx.cond(
                S.hay_tiras,
                rx.fragment(
                    rx.el.ul(rx.foreach(S.visibles, _fila_tira), class_name="parc-tira"),
                    rx.el.div(
                        rx.foreach(S.marcas_tira, rx.el.span),
                        class_name="parc-tira__escala parc-tira__mando",
                        role="slider",
                        tab_index=0,
                        aria_label=f"Viajar en el tiempo por {S.rango_completo}",
                        aria_valuemin="0",
                        aria_valuemax="24",
                        aria_valuenow="24",
                        aria_valuetext="ahora",
                        title="Arrastra o pulsa una casilla para ver el mapa como estaba · ← → casilla a casilla · espacio reproduce",
                    ),
                ),
                rx.el.p(
                    f"Aún no hay lecturas de {S.rango_completo}: cuando los sensores envíen datos, aquí verás cada finca casilla a casilla.",
                    class_name="parc-agenda__vacio",
                ),
            ),
        ),
        id=None if hoja else "parc-tira",
        class_name="parc-tira-panel__cuerpo",
    )
    clase = "parc-tira-panel parc-tira-panel--hoja"
    return rx.el.section(
        rx.el.div(*cabecera, class_name="parc-tira-panel__cab"),
        cuerpo,
        class_name=clase if hoja else rx.cond(S.tira_plegada, "parc-tira-panel parc-surf is-plegada", "parc-tira-panel parc-surf"),
        aria_label=f"Franja de {S.rango_completo}",
    )


def _tarea(t) -> rx.Component:
    return rx.el.li(
        rx.el.label(
            rx.el.input(
                type="checkbox",
                name="tarea",
                checked=t["hecha"].to(bool),
                disabled=~t["puede"].to(bool) | (S.marcando == t["alerta_id"].to(int)),
                on_change=lambda v: S.marcar_grupo(t["clave"].to(str), v),
            ),
            _cb(),
            rx.el.span(
                rx.el.span(t["texto"], class_name=rx.cond(t["hecha"].to(bool), "parc-tarea__txt is-hecha", "parc-tarea__txt")),
                rx.el.small(t["cuando"]),
                class_name="parc-tarea__tt",
            ),
        ),
        class_name=f"parc-tarea parc-tarea--{t['tono']}",
    )


def _tareas() -> rx.Component:
    """Las tareas de «Hoy toca», su enlace a Alertas y la nota de permisos (cajón y hoja del móvil)."""
    return rx.fragment(
        rx.cond(
            S.tareas.length() > 0,
            rx.el.ul(rx.foreach(S.tareas_vista, _tarea), class_name="parc-tareas"),
            rx.el.p("Nada pendiente: todas las fincas están en margen.", class_name="parc-agenda__vacio"),
        ),
        rx.el.p(
            _ic("campana"),
            rx.el.span(
                rx.cond(
                    S.tareas_sin_permiso,
                    "No puedes editar alguna de estas fincas: sus tareas no se pueden tachar.",
                    "Al tachar una tarea, todas sus alertas quedan marcadas como leídas para todo el equipo.",
                ),
            ),
            class_name="parc-agenda__nota",
        ),
        rx.cond(
            S.texto_mas_tareas != "",
            rx.el.div(rx.el.a(S.texto_mas_tareas, href="/alertas", class_name="parc-agenda__mas"), class_name="parc-cajon__pie"),
        ),
    )


def _boton_hoy() -> rx.Component:
    return rx.el.button(
        rx.el.img(src=DEMETREO, alt="", width=22, height=22),
        rx.el.span("Hoy ", rx.el.em("toca")),
        rx.el.span(S.texto_tareas, class_name=rx.cond(S.tareas.length() > 0, "parc-hoy__cnt", "parc-hoy__cnt is-cero")),
        type="button",
        aria_haspopup="dialog",
        aria_expanded=rx.cond(S.cajon_hoy, "true", "false"),
        aria_controls="parc-cajon",
        on_click=S.abrir_cajon,
        class_name="parc-hoy parc-surf",
    )


def _cajon_hoy() -> rx.Component:
    return rx.el.aside(
        rx.el.div(
            rx.el.span(rx.el.img(src=DEMETREO, alt="", width=26, height=26), class_name="parc-cajon__av"),
            rx.el.div(rx.el.h2("Hoy ", rx.el.em("toca")), rx.el.small(S.texto_tareas)),
            rx.el.button(_ic("x"), type="button", aria_label="Cerrar", on_click=S.cerrar_cajon, class_name="parc-icono parc-cajon__x"),
            class_name="parc-cajon__cab",
        ),
        rx.el.div(_tareas(), class_name="parc-cajon__cuerpo"),
        id="parc-cajon",
        role="dialog",
        aria_label="Hoy toca",
        aria_hidden=rx.cond(S.cajon_hoy, "false", "true"),
        class_name=rx.cond(S.cajon_hoy, "parc-cajon parc-surf is-abierto", "parc-cajon parc-surf"),
    )


def _demetreo() -> rx.Component:
    """Si hay fincas con avisos, Demetreo lo dice en una burbuja sobre la franja de 24 h y se ofrece a enseñarlas."""
    b = S.burbuja
    return rx.cond(
        b["hay"],
        rx.el.div(
            rx.el.img(src=DEMETREO, alt="", width=36, height=36),
            rx.el.p(rx.el.b(b["nombre"]), " necesita que la mires: ", b["titulo"]),
            rx.el.button(
                b["boton"],
                _ic("flecha"),
                type="button",
                on_click=S.empezar_guia,
                aria_label="Demetreo, enséñame los avisos",
                class_name="parc-demetreo__ir",
            ),
            class_name="parc-demetreo",
            role="note",
        ),
    )


# Teclado de la guía: ← → para pasar, Escape para salir. Se escucha en captura y con preventDefault para que
# el Escape no cierre además la ficha del mapa (mapa.jsx no actúa si el evento ya está marcado).
GUIA_TECLAS = """(() => {
  if (window.__parcGuia) return; window.__parcGuia = true;
  document.addEventListener('keydown', (e) => {
    const g = document.querySelector('.parc-guia');
    if (!g || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey) return;
    const t = e.target;
    if (t && (/^(INPUT|SELECT|TEXTAREA)$/.test(t.tagName) || t.isContentEditable)) return;
    const pulsar = (sel) => { const b = g.querySelector(sel); if (b && !b.disabled) { e.preventDefault(); b.click(); } };
    if (e.key === 'ArrowRight') pulsar('[data-guia-boton="sig"]');
    else if (e.key === 'ArrowLeft') pulsar('[data-guia-boton="ant"]');
    else if (e.key === 'Escape') pulsar('[data-guia-boton="fin"]');
  }, true);
})();"""


def _guia() -> rx.Component:
    """El bocadillo de la guía de Demetreo: en cada paso, una finca con avisos (qué pasa y qué hacer) y al final el
    cierre. El mapa vuela solo a la finca (``seleccionada``); Demetreo lo dibuja ``mascota.js`` en
    ``[data-mascot-guia]`` con la cara de ``data-animo``, y ``parcelas.js`` anima el cambio de paso (``data-paso``)."""
    g = S.guia
    sig = rx.el.button(
        rx.el.span("Siguiente"),
        _ic("flecha"),
        type="button",
        on_click=S.guia_siguiente,
        data_guia_boton="sig",
        class_name="parc-btn parc-btn--acento parc-btn--sm",
    )
    return rx.el.section(
        rx.el.div(
            rx.el.div(
                rx.el.span(g["etiqueta"], class_name="parc-guia__etq"),
                rx.el.button(
                    _ic("voz"), type="button", on_click=S.alternar_voz, data_guia_voz="",
                    aria_pressed=rx.cond(S.guia_voz == "1", "true", "false"),
                    aria_label="Demetreo lee los avisos en voz alta", title="Leer en voz alta",
                    class_name="parc-icono parc-guia__voz",
                ),
                rx.el.button(
                    _ic("x"), type="button", on_click=S.terminar_guia, data_guia_boton="fin",
                    aria_label="Terminar la guía", class_name="parc-icono parc-guia__x",
                ),
                class_name="parc-guia__cab",
            ),
            rx.el.div(
                rx.el.h2(g["nombre"], class_name="parc-guia__nombre"),
                rx.el.p(rx.cond(g["titulo"] != "", rx.el.b(g["titulo"], ". ")), g["texto"], class_name="parc-guia__texto"),
                rx.cond(
                    g["riego"] != "",
                    rx.el.p(rx.el.span(_ic("gota"), class_name="parc-guia__gota"), g["riego"], class_name="parc-guia__riego"),
                ),
                rx.cond(g["ademas"] != "", rx.el.p(g["ademas"], class_name="parc-guia__ademas")),
                # lo que la ficha no dice: por qué importa y qué hacer, paso a paso
                rx.cond(
                    g["porque"] != "",
                    rx.el.p(rx.el.span("Por qué importa", class_name="parc-guia__rot"), g["porque"], class_name="parc-guia__porque"),
                ),
                rx.cond(
                    S.guia_pasos.length() > 0,
                    rx.el.div(
                        rx.el.span("Qué hacer", class_name="parc-guia__rot"),
                        rx.el.ol(rx.foreach(S.guia_pasos, lambda t: rx.el.li(t)), class_name="parc-guia__pasos"),
                        class_name="parc-guia__hacer",
                    ),
                ),
                rx.cond(g["hecha"].to(bool), rx.el.p(_ic("check"), "Hecho: tachado en «Hoy toca»", class_name="parc-guia__hecha")),
                class_name="parc-guia__cuerpo",
                aria_live="polite",
            ),
            rx.el.div(
                rx.el.ol(
                    rx.foreach(S.guia_puntos, lambda p: rx.el.li(
                        class_name=rx.cond(p["activo"], "is-activo", rx.cond(p["hecha"], "is-hecha", "")))),
                    class_name="parc-guia__puntos",
                    aria_hidden="true",
                ),
                rx.el.button(
                    _ic("izq"), type="button", on_click=S.guia_anterior, disabled=g["primero"].to(bool), data_guia_boton="ant",
                    aria_label="Aviso anterior", class_name="parc-icono parc-guia__ant",
                ),
                rx.cond(
                    g["cierre"],
                    rx.fragment(
                        rx.cond(
                            g["total"].to(int) > 0,
                            rx.el.button(
                                "Abrir «Hoy toca»", type="button", on_click=S.guia_hoy_toca,
                                class_name="parc-btn parc-btn--linea parc-btn--sm",
                            ),
                        ),
                        rx.el.button(
                            "Terminar", type="button", on_click=S.terminar_guia, data_guia_boton="sig",
                            class_name="parc-btn parc-btn--acento parc-btn--sm",
                        ),
                    ),
                    rx.cond(
                        g["puede_hecho"].to(bool),
                        # con tareas que tachar: «Saltar» (sin tachar) y «Hecho, siguiente» (tacha y pasa)
                        rx.fragment(
                            rx.el.button(
                                "Saltar", type="button", on_click=S.guia_siguiente, data_guia_boton="sig",
                                class_name="parc-btn parc-btn--linea parc-btn--sm",
                            ),
                            rx.el.button(
                                rx.el.span(rx.cond(S.marcando > 0, "Marcando…", "Hecho, siguiente")),
                                _ic("check"),
                                type="button",
                                on_click=S.guia_hecho,
                                disabled=S.marcando > 0,
                                class_name="parc-btn parc-btn--acento parc-btn--sm",
                            ),
                        ),
                        rx.fragment(
                            rx.cond(
                                g["id"].to(int) > 0,
                                rx.el.a(
                                    "Abrir su panel", href=f"/dashboard?parcela={g['id']}",
                                    class_name="parc-btn parc-btn--linea parc-btn--sm parc-guia__panel",
                                ),
                            ),
                            sig,
                        ),
                    ),
                ),
                class_name="parc-guia__pie",
            ),
            class_name="parc-guia__bocadillo",
        ),
        rx.el.div(class_name="parc-guia__demetreo", data_mascot_guia="", aria_hidden="true"),
        rx.el.div(hidden=True, on_mount=rx.call_script(GUIA_TECLAS)),
        id="parc-guia",
        role="dialog",
        aria_label="Guía de Demetreo",
        tab_index=-1,
        data_paso=S.guia_paso.to_string(),
        data_voz=S.guia_voz,
        data_animo=g["animo"],
        class_name="parc-guia parc-surf",
    )


def _bienvenida() -> rx.Component:
    """El recorrido de bienvenida de Demetreo: el mismo bocadillo que la guía (así reutiliza su CSS, su foco y sus
    animaciones de ``parcelas.js``, que no habla porque no lleva ``data-voz``). La zona que explica se resalta con
    ``data-bienvenida`` en ``<main>``."""
    b = S.bienvenida
    return rx.el.section(
        rx.el.div(
            rx.el.div(
                rx.el.span(b["etiqueta"], class_name="parc-guia__etq"),
                rx.el.button(
                    _ic("x"), type="button", on_click=S.cerrar_bienvenida, data_guia_boton="fin",
                    aria_label="Cerrar la bienvenida", class_name="parc-icono parc-guia__x",
                ),
                class_name="parc-guia__cab",
            ),
            rx.el.div(
                rx.el.h2(b["titulo"], class_name="parc-guia__nombre"),
                rx.el.p(b["texto"], rx.el.span(b["extra"], class_name="parc-guia__tecla"), class_name="parc-guia__texto"),
                class_name="parc-guia__cuerpo",
                aria_live="polite",
            ),
            rx.el.div(
                rx.el.ol(
                    *[rx.el.li(class_name=rx.cond(S.bienvenida_paso == i, "is-activo", "")) for i in range(len(PASOS_BIENVENIDA))],
                    class_name="parc-guia__puntos",
                    aria_hidden="true",
                ),
                rx.cond(
                    ~b["ultimo"].to(bool),
                    rx.el.button("Omitir", type="button", on_click=S.cerrar_bienvenida, class_name="parc-guia__omitir"),
                ),
                rx.el.button(
                    _ic("izq"), type="button", on_click=S.bienvenida_anterior, disabled=b["primero"].to(bool),
                    data_guia_boton="ant", aria_label="Paso anterior", class_name="parc-icono parc-guia__ant",
                ),
                rx.el.button(
                    rx.el.span(rx.cond(b["ultimo"].to(bool), "Entendido", "Siguiente")),
                    _ic("flecha"),
                    type="button", on_click=S.bienvenida_siguiente, data_guia_boton="sig",
                    class_name="parc-btn parc-btn--acento parc-btn--sm",
                ),
                class_name="parc-guia__pie",
            ),
            class_name="parc-guia__bocadillo",
        ),
        rx.el.div(class_name="parc-guia__demetreo", data_mascot_guia="", aria_hidden="true"),
        rx.el.div(hidden=True, on_mount=rx.call_script(GUIA_TECLAS)),
        id="parc-guia",
        role="dialog",
        aria_label="Bienvenida de Demetreo",
        tab_index=-1,
        data_paso=S.bienvenida_paso.to_string(),
        data_animo="ok",
        class_name="parc-guia parc-surf",
    )


# ---------------------------------------------------------------------------------------- panel izquierdo / hoja
def _botones_hoja() -> rx.Component:
    """Un botón oculto por altura de la hoja: el script de arrastre (parcelas.js) pulsa el que toca al soltar
    y así se llama a ``poner_hoja`` sin inventar otro canal con el servidor."""
    return rx.fragment(
        *[
            rx.el.button(
                type="button", id=f"parc-hoja-{h}", tab_index=-1, aria_hidden="true", on_click=S.poner_hoja(h), class_name="parc-oculto"
            )
            for h in ("asomada", "media", "completa")
        ]
    )


def _panel_urgencia() -> rx.Component:
    return rx.el.aside(
        rx.el.button(
            type="button",
            aria_label="Cambiar la altura de la lista de fincas",
            aria_expanded=rx.cond(S.hoja == "asomada", "false", "true"),
            on_click=S.alternar_hoja,
            class_name="parc-asa",
        ),
        rx.el.div(
            rx.el.h2("Por ", rx.el.em("urgencia")),
            rx.el.span(S.visibles.length().to_string(), rx.cond(S.visibles.length() == 1, " finca", " fincas"), class_name="parc-cuenta"),
            _grupo(MODOS, S.modo_panel, S.poner_modo, "Ver las fincas como", "parc-seg parc-seg--mini"),
            class_name="parc-side__cab",
        ),
        rx.el.div(_vivo(), _resumen(), class_name="parc-side__resumen"),
        _aviso_sin_senal(),
        _filtros(),
        rx.el.div(
            rx.cond(
                S.cargando,
                rx.fragment(*[_esqueleto() for _ in range(3)]),
                rx.cond(
                    S.visibles.length() > 0,
                    rx.cond(S.modo_lista, rx.foreach(S.visibles, _fila), rx.foreach(S.visibles, _tarjeta)),
                    rx.cond(
                        S.hay_fincas,
                        rx.el.p("No hay fincas con estos filtros.", class_name="parc-vacio"),
                        rx.el.div(
                            rx.el.img(src=ruta("/proto/img/carga/aguacate-frente.svg"), alt="", width=72, height=72),
                            rx.el.h3("Aún no tienes fincas"),
                            rx.el.p("Crea la primera o pide a tu equipo que te invite a su grupo."),
                            rx.el.a("Añadir parcela", href="/parcelas/nueva", class_name="parc-btn parc-btn--acento"),
                            class_name="parc-vacio parc-vacio--demetreo",
                        ),
                    ),
                ),
            ),
            # Solo en el móvil: la agenda del día va al final de la hoja.
            rx.el.div(
                _tira_panel(hoja=True),
                rx.el.div(rx.el.h2("Hoy ", rx.el.em("toca"), class_name="parc-agenda__h"), _tareas()),
                class_name="parc-side__agenda",
            ),
            class_name=rx.cond(S.modo_lista, "parc-side__lista is-lista", "parc-side__lista"),
            data_modo=rx.cond(S.modo_lista, "lista", "fichas"),  # parcelas.js no anima el FLIP al cambiar de modo
            role=rx.cond(S.cargando | (S.visibles.length() == 0), "group", "list"),
            aria_label="Fincas ordenadas por urgencia",
        ),
        aria_label="Por urgencia",
        class_name=f"parc-side parc-surf parc-side--{S.hoja} {rx.cond(S.modo_lista, 'is-lista', '')}",
    )


@rx.page(
    route="/parcelas",
    title="Parcelas · Demeter",
    on_load=[AuthState.require_login, S.al_entrar],
)
def parcelas() -> rx.Component:
    return layout(
        *prototipo.hojas(),
        rx.el.link(rel="stylesheet", href=HOJA),
        rx.el.link(rel="stylesheet", href=HOJA_MAPA),
        rx.el.link(rel="stylesheet", href=HOJA_MOV),
        rx.el.main(
            _mapa(),
            _barra_mando(),
            rx.cond(S.error != "", rx.el.p(S.error, class_name="parc-error", role="alert")),
            _panel_urgencia(),
            _capas(),
            _boton_hoy(),
            _cajon_hoy(),
            rx.el.div(rx.cond(S.guia_activa, _guia(), rx.cond(S.bienvenida_activa, _bienvenida(), rx.cond(S.seleccionada != 0, rx.fragment(), _demetreo()))), _tira_panel(), class_name="parc-pie"),
            rx.el.div(hidden=True, on_mount=rx.call_script(TECLAS)),
            rx.el.div(hidden=True, on_mount=rx.call_script(ARRANQUE_MOV), on_unmount=rx.call_script(PARADA_MOV)),
            _botones_hoja(),
            id="top",
            data_bienvenida=S.bienvenida_zona,  # parcelas.css resalta la zona que Demetreo explica
            data_guia=rx.cond(S.guia_activa, "1", "0"),  # mascota.js no saca su aviso de alerta en medio de la guía
            class_name=rx.cond(S.cajon_hoy, "parc parc-cajon-abierto", "parc"),
        ),
        # mascota.js pinta el aviso emergente de Demetreo cuando entra una alerta (.mpeek, fijo y por encima
        # de los paneles). Su pie de página se oculta con CSS (body.p-parcelas footer.mf): aquí no cabe.
        prototipo.preparar("app has-tabs p-parcelas", niebla=True, scripts=("mascota.js",)),
        activa="/parcelas",
    )
