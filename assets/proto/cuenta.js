// Demeter · cifras que cuentan (#122, «Datos de la finca» del panel).
// Todo elemento con data-cuenta="1.850,50 €" anima la primera cifra de su texto desde 0 hasta el valor, con
// salida suave, cuando entra en pantalla y cada vez que cambia data-cuenta (otra sección, otro periodo…).
// Respeta el formato español de demeter.state.parcela_vista.num: punto de miles y coma decimal.
// Escribe en el MISMO nodo de texto que pinta React (nodeValue): React actualiza ese nodo igual en vez de
// reemplazarlo, así que la siguiente actualización sigue funcionando. Con movimiento reducido no hace nada.
(() => {
window.__dmCuenta?.forEach((o) => o.disconnect());  // Reflex vuelve a importar el script al cambiar de página
if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;

const NUM = /\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?/;
const DURA = 900;

function animar(el) {
  const nodo = el.firstChild;
  if (!nodo || nodo.nodeType !== 3) return;
  const final = el.dataset.cuenta ?? nodo.nodeValue;
  const m = final.match(NUM);
  if (!m) return;  // «—» y textos sin cifra se quedan como están
  const cifra = m[0];
  const dec = (cifra.split(",")[1] || "").length;
  const objetivo = parseFloat(cifra.replace(/\./g, "").replace(",", "."));
  const fmt = new Intl.NumberFormat("es-ES", {
    minimumFractionDigits: dec, maximumFractionDigits: dec, useGrouping: cifra.includes(".") ? "always" : false,
  });
  const antes = final.slice(0, m.index), despues = final.slice(m.index + cifra.length);
  cancelAnimationFrame(el._dmCuenta || 0);
  const t0 = performance.now();
  const paso = (t) => {
    const p = Math.min(1, (t - t0) / DURA);
    nodo.nodeValue = p < 1 ? antes + fmt.format(objetivo * (1 - (1 - p) ** 4)) + despues : final;
    if (p < 1) el._dmCuenta = requestAnimationFrame(paso);
  };
  el._dmCuenta = requestAnimationFrame(paso);
}

// las de fuera de pantalla esperan a verse (el bloque está debajo del gemelo)
const vista = new IntersectionObserver((entradas) => {
  for (const e of entradas) if (e.isIntersecting) { vista.unobserve(e.target); animar(e.target); }
}, { threshold: 0.4 });

const buscar = (raiz) => {
  if (raiz.nodeType !== 1) return;
  if (raiz.matches("[data-cuenta]")) vista.observe(raiz);
  raiz.querySelectorAll("[data-cuenta]").forEach((el) => vista.observe(el));
};

const cambios = new MutationObserver((lista) => {
  for (const m of lista) {
    if (m.type === "attributes") animar(m.target);
    else m.addedNodes.forEach(buscar);
  }
});
cambios.observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ["data-cuenta"] });
window.__dmCuenta = [vista, cambios];
buscar(document.body);
})();
