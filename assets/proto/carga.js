// Demeter · cuándo se quita (y se vuelve a poner) la pantalla de carga del aguacate.
//
// La pantalla en sí es CSS (carga.css, pseudo-elementos de <html>) y se ve desde el primer pintado.
// Aquí solo se decide cuándo poner `dm-listo` en <html>:
//  · Al abrir la web: cuando React ha pintado la página (.dm-shell), los scripts del prototipo han
//    terminado (prototipo.py marca <html data-dm-scripts> mientras cargan), las fuentes están y el
//    documento ha cargado. Como mínimo se ve MINIMO ms (que dé una vuelta y no sea un destello).
//  · Al navegar dentro de la app ya NO sale la pantalla del aguacate (tapaba la página nueva, que ya estaba
//    pintada, y luego la destapaba: un parpadeo en cada cambio de pestaña). En su lugar, una barra fina arriba
//    (`dm-navegando`, solo se ve si tarda más de un cuarto de segundo) y la página nueva entra con un fundido
//    corto (`dm-entra`).
// Por seguridad, nunca se queda más de MAXIMO ms.
(() => {
  if (window.__dmCarga) return;
  window.__dmCarga = true;

  const MINIMO = 700, RETRASO_NAV = 180, MAXIMO = 8000, ESTABLE = 2;
  const raiz = document.documentElement;
  let visibleDesde = performance.now(), desde = performance.now(), shellAnterior = null;
  let sondeo = 0, retraso = 0, tope = 0, estable = 0, navegando = false;

  const lista = () => {
    if (raiz.hasAttribute("data-dm-scripts") || document.readyState !== "complete") return false;
    if (document.fonts && document.fonts.status !== "loaded") return false;
    const shell = document.querySelector(".dm-shell"), pasado = performance.now() - desde;
    // Al abrir la web hace falta la página pintada (sin ella solo hay fondo en blanco). Al navegar,
    // la página nueva es otro .dm-shell; si React reutiliza el mismo nodo, o la página no usa
    // layout(), se da por buena al cabo de un rato.
    if (!shell) return navegando && pasado > 2500;
    return shell !== shellAnterior || pasado > 1200;
  };
  const visible = () => !raiz.classList.contains("dm-listo");

  function ocultar() {
    clearInterval(sondeo); clearTimeout(retraso); clearTimeout(tope);
    sondeo = 0;
    if (!visible()) return;
    const espera = Math.max(0, MINIMO - (performance.now() - visibleDesde));
    setTimeout(() => raiz.classList.add("dm-listo"), espera);
  }
  function mostrar() {
    if (visible()) return;
    visibleDesde = performance.now();
    raiz.classList.remove("dm-listo");
  }
  function vigilar() {
    clearInterval(sondeo);
    desde = performance.now();
    estable = 0;
    // varias comprobaciones seguidas: entre que aparece la página y empiezan sus scripts hay un hueco
    sondeo = setInterval(() => { estable = lista() ? estable + 1 : 0; if (estable >= ESTABLE) ocultar(); }, 90);
    clearTimeout(tope);
    tope = setTimeout(ocultar, MAXIMO);
  }

  // ---- al abrir la web
  vigilar();

  // ---- al navegar (react-router usa history.pushState; atrás/adelante, popstate)
  let ruta = location.pathname;
  let entra = 0, espera = 0;
  function alNavegar() {
    if (location.pathname === ruta) return;
    ruta = location.pathname;
    navegando = true;
    const vieja = document.querySelector(".dm-shell"); // la página vieja: hay que esperar a otra
    if (!visible()) {
      // ya se había abierto la web: nada de pantalla completa, solo la barra fina hasta que llegue la nueva
      raiz.classList.add("dm-navegando");
      clearInterval(espera);
      const t0 = performance.now();
      espera = setInterval(() => {
        const nueva = document.querySelector(".dm-shell");
        if ((nueva && nueva !== vieja) || performance.now() - t0 > MAXIMO) {
          clearInterval(espera);
          raiz.classList.remove("dm-navegando");
          if (performance.now() < vtHasta) return; // ya lo anima la View Transition
          raiz.classList.remove("dm-entra"); void raiz.offsetWidth; raiz.classList.add("dm-entra");
          clearTimeout(entra);
          entra = setTimeout(() => raiz.classList.remove("dm-entra"), 400);
        }
      }, 30);
      return;
    }
    // la web aún estaba cargando (se navegó antes de que terminara): se sigue esperando como al abrir
    shellAnterior = vieja;
    clearTimeout(retraso);
    retraso = setTimeout(mostrar, RETRASO_NAV);
    vigilar();
  }
  // app.css va en el <head> apagada (media="not all", ver components/tema.py): se enciende en las pantallas con
  // sesión (<body class="app …">), que son las que la usan. Así está ya descargada al cambiar de pestaña.
  const appCss = () => document.getElementById("dm-app-css");
  const encender = () => { const l = appCss(); if (l) l.media = document.body.classList.contains("app") ? "all" : "not all"; };
  new MutationObserver(encender).observe(document.body, { attributes: true, attributeFilter: ["class"] });
  encender();

  // Cambio de sección desde la barra o las pestañas (enlaces con data-dm-vt, que React Router lleva dentro de una
  // View Transition): `dm-vt` en <html> activa la coreografía de carga.css solo para esa transición (así no se
  // mezcla con la del cambio de tema). Sin View Transitions, o con «reducir movimiento», queda el fundido dm-entra.
  const quieto = matchMedia("(prefers-reduced-motion: reduce)");
  let vtHasta = 0, vtQuita = 0;
  addEventListener("click", (e) => {
    const a = e.target.closest?.("a[data-dm-vt]");
    if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    if (!document.startViewTransition || quieto.matches || a.getAttribute("aria-current") === "page") return;
    raiz.classList.add("dm-vt");
    vtHasta = performance.now() + 700;
    clearTimeout(vtQuita);
    vtQuita = setTimeout(() => raiz.classList.remove("dm-vt"), 700);
  }, true);

  const pushState = history.pushState;
  history.pushState = function (...args) { const r = pushState.apply(this, args); alNavegar(); return r; };
  addEventListener("popstate", alNavegar);
})();
