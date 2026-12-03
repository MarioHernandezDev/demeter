"""La guía de Demetreo con foco (``demeter.state.guia``), para «Editar finca» y el asistente de parcela nueva.

El bocadillo es el de /parcelas (``parc-guia``, de ``parcelas.css``) con Demetreo (``mascota.js``) y sus
teclas (← → Esc). ``GUIA_FOCO`` ilumina lo que explica cada paso (``data-foco``), oscurece el resto y lleva
el bocadillo a su lado. La página tiene que cargar ``parcelas.css`` y ``mascota.js``.
"""

from __future__ import annotations

import reflex as rx

from demeter.pages.parcelas import GUIA_TECLAS, _ic
from demeter.state.guia import GuiaState as G

# Demetreo en el hueco de la guía, como en /parcelas: lo dibuja mascota.js (window.demeterMascota) y cambia de
# cara con data-animo. Se mira solo el contenedor de la guía, que está siempre montado.
GUIA_MASCOTA = """(() => {
  const caja = document.querySelector('.ef-guia');
  if (!caja || caja.__mascota) return; caja.__mascota = true;
  let svg = null;
  const mirar = () => {
    const M = window.demeterMascota, g = caja.querySelector('.parc-guia');
    const host = g && g.querySelector('[data-mascot-guia]');
    if (!M) return;
    if (host && !host.firstChild) svg = M.dibujar(host, g.dataset.animo || 'ok', 'senal');
    else if (svg && g) M.animo(svg, g.dataset.animo || 'ok');
    else if (svg && !g) { M.soltar(svg); svg = null; }
  };
  new MutationObserver(mirar).observe(caja, { childList: true, subtree: true, attributes: true, attributeFilter: ['data-animo'] });
  setTimeout(mirar, 600); // mascota.js puede cargar después
})();"""

# El foco: un recuadro fijo sobre lo que explica el paso ([data-foco] igual al data-guia-foco de la guía) cuya
# sombra enorme oscurece el resto, y el bocadillo a su lado (izquierda o derecha, si cabe; si no, abajo a la
# izquierda). Se recoloca en cada fotograma mientras la guía está abierta (paneles que se desplazan, ventana
# que cambia). En el móvil el bocadillo se queda abajo y solo se mueve el foco.
GUIA_FOCO = """(() => {
  const caja = document.querySelector('.ef-guia');
  if (!caja || caja.__foco) return; caja.__foco = true;
  const luz = document.createElement('div');
  luz.className = 'guia-foco'; luz.hidden = true; luz.setAttribute('aria-hidden', 'true');
  caja.before(luz); // en el mismo contexto de apilado que el bocadillo (main.pn es fixed): queda debajo de él
  let vivo = false, ultimo = null;
  const visible = (el) => { const r = el.getBoundingClientRect(); return r.width > 4 && r.height > 4; };
  const raiz = document.documentElement.classList; // la barra de arriba va fuera de <main>: se oscurece aparte
  const soltar = () => { luz.hidden = true; raiz.remove('guia-con-foco'); caja.style.left = caja.style.top = ''; caja.classList.remove('is-movil'); vivo = false; ultimo = null; };
  const colocar = () => {
    if (!caja.querySelector('.parc-guia')) { soltar(); return; }
    requestAnimationFrame(colocar);
    const foco = caja.dataset.guiaFoco;
    const el = foco ? [...document.querySelectorAll('[data-foco]')].find((e) => e.dataset.foco === foco && visible(e)) : null;
    if (el !== ultimo) { ultimo = el; if (el) el.scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
    const W = innerWidth, H = innerHeight, b = caja.getBoundingClientRect(), hueco = 12;
    const d = caja.querySelector('.parc-guia__demetreo'); // Demetreo asoma por encima: que no lo tape la cabecera
    const arriba = 64 + (d ? Math.max(0, b.top - d.getBoundingClientRect().top) : 0);
    let x = 24, y = H - b.height - 24, abajoFoco = false; // sin foco: abajo a la izquierda
    if (el) {
      const r = el.getBoundingClientRect(), m = 6;
      abajoFoco = r.top + r.height / 2 > H / 2;
      luz.hidden = false; raiz.add('guia-con-foco');
      Object.assign(luz.style, { left: `${r.left - m}px`, top: `${r.top - m}px`, width: `${r.width + 2 * m}px`, height: `${r.height + 2 * m}px` });
      const izq = r.left - m - 20 - b.width, der = r.right + m + 20;
      if (W >= 720 && (izq >= hueco || der + b.width <= W - hueco)) {
        x = izq >= hueco ? izq : der;
        y = Math.min(H - b.height - hueco, Math.max(arriba, r.top + r.height / 2 - b.height / 2));
      }
    } else { luz.hidden = true; raiz.remove('guia-con-foco'); }
    if (W < 720) { // móvil: el bocadillo abajo, o arriba si lo que explica está abajo (el catálogo)
      caja.style.left = ''; caja.style.top = abajoFoco ? `${arriba}px` : ''; return;
    }
    caja.style.left = `${Math.round(x)}px`; caja.style.top = `${Math.round(Math.max(arriba, y))}px`;
  };
  const mirar = () => { if (!vivo && caja.querySelector('.parc-guia')) { vivo = true; colocar(); } };
  new MutationObserver(mirar).observe(caja, { childList: true, subtree: true });
  mirar();
})();"""


def boton_ayuda(clave) -> rx.Component:
    """El «?» de la cabecera del panel: la guía de esta pantalla (o paso), cuantas veces se quiera."""
    return rx.el.button(
        rx.el.svg(
            rx.el.svg.circle(cx="12", cy="12", r="9"),
            rx.el.svg.path(d="M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6v.6M12 17h.01"),
            view_box="0 0 24 24", width="18", height="18", fill="none", stroke="currentColor", stroke_width="2",
            stroke_linecap="round", stroke_linejoin="round", aria_hidden="true",
        ),
        type="button", on_click=G.empezar(clave), class_name="pn-cerrar ef-guia-btn",
        aria_label="Ayuda: Demetreo explica esta pantalla", title="Ayuda",
    )


def guia() -> rx.Component:
    """El bocadillo de la guía abierta (si hay) y los scripts de teclas, mascota y foco."""
    g = G.actual
    return rx.el.div(
        rx.cond(G.paso >= 0, rx.el.section(
            rx.el.div(
                rx.el.div(
                    rx.el.span(g["etiqueta"], class_name="parc-guia__etq"),
                    rx.el.button(_ic("x"), type="button", on_click=G.terminar, data_guia_boton="fin",
                                 aria_label="Cerrar la guía", class_name="parc-icono parc-guia__x"),
                    class_name="parc-guia__cab",
                ),
                rx.el.div(
                    rx.el.h2(g["titulo"], class_name="parc-guia__nombre"),
                    rx.el.p(g["texto"], class_name="parc-guia__texto"),
                    class_name="parc-guia__cuerpo", aria_live="polite",
                ),
                rx.el.div(
                    rx.el.ol(rx.foreach(G.puntos, lambda c: rx.el.li(class_name=c)), class_name="parc-guia__puntos",
                             aria_hidden="true"),
                    rx.el.button("Omitir", type="button", on_click=G.omitir, class_name="ef-guia__omitir",
                                 title="Cerrar y no volver a sacar la guía sola (el botón «?» la abre)"),
                    rx.el.button(_ic("izq"), type="button", on_click=G.anterior, disabled=G.paso == 0,
                                 data_guia_boton="ant", aria_label="Anterior", class_name="parc-icono parc-guia__ant"),
                    rx.el.button(rx.el.span(rx.cond(g["ultimo"] != "", "Entendido", "Siguiente")), _ic("flecha"),
                                 type="button", on_click=G.siguiente, data_guia_boton="sig",
                                 class_name="parc-btn parc-btn--acento parc-btn--sm"),
                    class_name="parc-guia__pie",
                ),
                class_name="parc-guia__bocadillo",
            ),
            rx.el.div(class_name="parc-guia__demetreo", data_mascot_guia="", aria_hidden="true"),
            role="dialog", aria_label="Guía de Demetreo", tab_index=-1, data_animo=g["animo"],
            class_name="parc-guia parc-surf",
        )),
        rx.el.div(hidden=True, on_mount=[rx.call_script(GUIA_TECLAS), rx.call_script(GUIA_MASCOTA),
                                         rx.call_script(GUIA_FOCO)]),
        data_guia=rx.cond(G.paso >= 0, "1", ""),  # mascota.js no saca otro Demetreo con avisos mientras tanto
        data_guia_foco=g["foco"],
        class_name="ef-guia",
    )
