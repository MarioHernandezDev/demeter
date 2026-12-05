// Sección «API y código abierto» de la portada: pestañas del ejemplo, botón Copiar y la respuesta real de /api/health.
// Los nodos son HTML de la plantilla (no hijos de React), así que se pueden tocar.
const term = document.querySelector("[data-term]");
if (term) {
  const pestanas = [...term.querySelectorAll('[role="tab"]')];
  const paneles = [...term.querySelectorAll('[role="tabpanel"]')];
  const activa = () => paneles.find((p) => !p.hidden);

  const elegir = (i, foco) => {
    pestanas.forEach((t, k) => {
      t.setAttribute("aria-selected", String(k === i));
      t.tabIndex = k === i ? 0 : -1;
      paneles[k].hidden = k !== i;
    });
    if (foco) pestanas[i].focus();
  };
  pestanas.forEach((t, i) => {
    t.addEventListener("click", () => elegir(i));
    t.addEventListener("keydown", (e) => {
      const paso = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (paso) { e.preventDefault(); elegir((i + paso + pestanas.length) % pestanas.length, true); }
    });
  });

  // Copiar el código de la pestaña activa; «Copiado» durante 1,5 s
  const copiar = term.querySelector("[data-term-copy]");
  copiar.addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(activa().textContent); } catch { return; }
    copiar.textContent = "Copiado";
    setTimeout(() => { copiar.textContent = "Copiar"; }, 1500);
  });

  // Respuesta: al entrar en pantalla (una vez) se pide /api/health y se escribe letra a letra.
  // Si falla (CORS en desarrollo, sin red) se escribe el ejemplo.
  const salida = term.querySelector("[data-term-out]");
  const ejemplo = salida.textContent;
  const reducir = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const escribir = (texto) => {
    if (reducir) { salida.textContent = texto; return; }
    salida.textContent = "";
    let n = 0;
    const paso = () => { salida.textContent = texto.slice(0, ++n); if (n < texto.length) setTimeout(paso, 28); };
    paso();
  };
  const pedir = async () => {
    // misma base que el pie de mascota.js: el <meta> trae «…/docs»
    const base = (document.querySelector('meta[name="demeter-api"]')?.content || "/docs").replace(/\/docs$/, "");
    try {
      const r = await fetch(`${base}/api/health`);
      if (!r.ok) throw new Error(r.status);
      escribir(JSON.stringify(await r.json()));
    } catch { escribir(ejemplo); }
  };
  const io = new IntersectionObserver((es) => {
    if (es.some((e) => e.isIntersecting)) { io.disconnect(); pedir(); }
  }, { threshold: 0.4 });
  io.observe(term);
}
