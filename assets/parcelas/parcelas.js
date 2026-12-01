// Demeter · movimiento de /parcelas (entrada, revelado del mapa, FLIP, cabezal de la franja y hoja del móvil).
//
// Se carga desde la página (parcelas.py, `import()` al montarse) y NO toca el texto, las clases ni el estilo de
// los nodos de React: todo es WAAPI (element.animate), CSS que ya está en movimiento.css, y nodos propios
// que se cuelgan de <main>. Si la página se monta otra vez, el módulo se ejecuta de nuevo y antes desmonta
// la copia anterior (guardia de doble importación).
(() => {
  const previo = window.__parcMov;
  if (previo && previo.destruir) previo.destruir();

  const limpiar = []; // lo que hay que deshacer al desmontar
  const plazos = new Set();
  let vivo = true;
  const raiz = document.documentElement;
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
  const quieto = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
  const movil = () => matchMedia("(max-width: 760px)").matches;
  const EASE = "cubic-bezier(.23, 1, .32, 1)"; // = --ease-out
  const esperar = (ms) => new Promise((res) => { const t = setTimeout(() => { plazos.delete(t); res(); }, ms); plazos.add(t); });
  const on = (obj, ev, fn, opc) => { obj.addEventListener(ev, fn, opc); limpiar.push(() => obj.removeEventListener(ev, fn, opc)); };
  const observar = (nodo, opc, fn) => { const o = new MutationObserver(fn); o.observe(nodo, opc); limpiar.push(() => o.disconnect()); return o; };
  window.__parcMov = {
    destruir() {
      vivo = false;
      limpiar.splice(0).forEach((f) => { try { f(); } catch (e) { /* nada */ } });
      plazos.forEach(clearTimeout);
      plazos.clear();
    },
  };

  // ------------------------------------------------------------------ cuándo empieza la entrada
  // La pantalla de carga del aguacate (carga.js) tapa la página hasta que <html> lleva `dm-listo`: la entrada
  // empieza ahí, no cuando se monta la página. `parc-go` suelta las animaciones de movimiento.css (que esperan
  // pausadas, así que no hay destello de paneles antes de tiempo) y `parc-listo` acorta las de los nodos que
  // lleguen después (un filtro que trae fichas, una finca nueva).
  const hayListo = () => { const l = $(".pm__lienzo"); return !!(l && l.dataset.listo === "1"); };
  let alListo;
  const mapaListo = new Promise((res) => { alListo = res; });
  if (hayListo()) alListo(); else on(window, "parc:mapa-listo", () => alListo(), { once: true });

  const arranque = new Promise((res) => {
    if (raiz.classList.contains("dm-listo")) return res();
    const o = observar(raiz, { attributes: true, attributeFilter: ["class"] }, () => {
      if (raiz.classList.contains("dm-listo")) { o.disconnect(); res(); }
    });
    plazos.add(setTimeout(res, 6000)); // por si la pantalla de carga nunca avisa
  });
  let entrando = true;
  arranque.then(async () => {
    if (!vivo) return;
    raiz.classList.add("parc-go");
    await esperar(2600);
    entrando = false;
    raiz.classList.add("parc-listo");
  });

})();
