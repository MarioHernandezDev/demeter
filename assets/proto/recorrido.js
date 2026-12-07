// Recorrido de la portada: #dentro y #dentro-panel (sticky) y #api (el recorrido del dato).
// Cada sección calcula su progreso 0→1 con rAF solo mientras está en pantalla y lo escribe en --p; el resto lo hace recorrido.css.
// Con «reducir movimiento» no se hace nada: sin .rec-js todo queda apilado y visible.
window.__recCleanup?.();
const limpiar = [];
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const clamp = (v) => Math.min(1, Math.max(0, v));
  // la sección siguiente se monta encima del último 100svh de esta (tarjetas apiladas): ese tramo no cuenta para su animación
  // posición en la página sin transformaciones (las variantes mueven y escalan las secciones; el rect mentiría)
  const arriba = (el) => { let y = 0; for (let e = el; e; e = e.offsetParent) y += e.offsetTop; return y; };
  const solape = (sec) => (parseFloat(getComputedStyle(sec.nextElementSibling || sec).marginTop) < 0 ? innerHeight : 0);

  // Engancha una sección: `progreso(rect)` da 0→1 y `pintar(p)` lo aplica. Devuelve `repintar`.
  const enlazar = (sec, progreso, pintar) => {
    sec.classList.add("rec-js");
    let visible = false, pend = 0;
    const tick = () => { pend = 0; if (visible) pintar(progreso(sec.getBoundingClientRect())); };
    const repintar = () => { if (visible && !pend) pend = requestAnimationFrame(tick); };
    const io = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting;
      sec.classList.toggle("rec--vivo", visible); // will-change solo mientras está activa
      repintar();
    });
    io.observe(sec);
    addEventListener("scroll", repintar, { passive: true });
    addEventListener("resize", repintar);
    limpiar.push(() => {
      io.disconnect();
      cancelAnimationFrame(pend);
      removeEventListener("scroll", repintar);
      removeEventListener("resize", repintar);
    });
    return repintar;
  };

  // A y B: escenario sticky de 100vh dentro de una sección más alta
  document.querySelectorAll("[data-rec='ent'], [data-rec='pan']").forEach((sec) => {
    enlazar(
      sec,
      (r) => { const run = r.height - innerHeight - solape(sec); return run > 0 ? clamp(-r.top / run) : 1; },
      (p) => sec.style.setProperty("--p", p.toFixed(3)),
    );
  });

  // #api: una línea une texto → terminal → tarjetas y un punto viaja por ella
  const api = document.querySelector("[data-rec='api']");
  const svg = api?.querySelector(".rec__ruta");
  const term = api?.querySelector(".term");
  const cards = api ? [...api.querySelectorAll(".api__cards li")] : [];
  if (svg && term && cards.length) {
    const path = svg.querySelector("path"), dot = svg.querySelector("circle");
    const apilado = matchMedia("(max-width: 900px)"); // misma regla que proto.css: una sola columna
    let total = 0, lTerm = 1, lCards = [];

    // Calcula el trazado y la longitud a la que pasa por la terminal y por cada tarjeta.
    const medir = () => {
      const s = api.querySelector(".rec__stage").getBoundingClientRect(); // la ruta se dibuja en el escenario sticky
      const rel = (el) => {
        const r = el.getBoundingClientRect();
        return { l: r.left - s.left, r: r.right - s.left, t: r.top - s.top, b: r.bottom - s.top, cx: (r.left + r.right) / 2 - s.left, cy: (r.top + r.bottom) / 2 - s.top };
      };
      const txt = rel(api.querySelector(".api__txt")), t = rel(term), cs = cards.map(rel);
      const yCod = rel(term.querySelector(".term__bar")).b + 24; // altura de la línea del comando
      const y0 = txt.t + 14;
      // trozos del trazado; la longitud acumulada hasta cada hito sale de medir los prefijos
      let trozos, hitos; // hitos: índice del último trozo antes de cada hito (terminal, tarjetas…)
      if (apilado.matches) {
        const x = Math.max(8, rel(api.querySelector(".fin__in")).l - 12); // línea vertical por el margen izquierdo
        trozos = [`M${x} ${y0}`, `L${x} ${yCod}`, ...cs.map((c) => `L${x} ${c.cy}`)];
        hitos = [1, 2, 3, 4];
      } else {
        const ax = txt.r, mx = (ax + t.l) / 2, bus = cs[0].t - 14, mid = (t.b + bus) / 2;
        // de la terminal a la 1.ª tarjeta en S; después recta por encima de las demás (la parte tras la terminal queda oculta)
        trozos = [`M${ax} ${y0}`, `C${mx} ${y0} ${mx} ${yCod} ${t.l} ${yCod}`, `L${t.cx} ${t.b}`,
          `C${t.cx} ${mid} ${cs[0].cx} ${mid} ${cs[0].cx} ${bus}`, `L${cs[1].cx} ${bus}`, `L${cs[2].cx} ${bus}`];
        hitos = [1, 3, 4, 5];
      }
      const largo = (n) => { path.setAttribute("d", trozos.slice(0, n + 1).join(" ")); return path.getTotalLength(); };
      [lTerm, ...lCards] = hitos.map(largo);
      total = largo(trozos.length - 1);
      svg.style.setProperty("--tot", total.toFixed(1));
    };

    const repintar = enlazar(
      api,
      // escenario fijo: 0→1 durante el recorrido sticky; termina al 85 % para que el final se quede un rato en pantalla
      (r) => { const run = r.height - innerHeight - solape(api); return run > 0 ? clamp(-r.top / run / 0.85) : 1; },
      (p) => {
        if (!total) return;
        const L = p * total, pt = path.getPointAtLength(L);
        svg.style.setProperty("--p", p.toFixed(3));
        dot.style.transform = `translate(${pt.x}px, ${pt.y}px)`;
        term.style.setProperty("--tipo", clamp(L / lTerm).toFixed(3)); // cuánto del comando se ve
        term.classList.toggle("is-resp", L >= lTerm);
        cards.forEach((c, i) => c.classList.toggle("is-on", L >= lCards[i]));
      },
    );
    const remedir = () => { medir(); repintar(); };
    medir();
    const ro = new ResizeObserver(remedir);
    ro.observe(api.querySelector(".rec__stage"));
    apilado.addEventListener("change", remedir);
    limpiar.push(() => { ro.disconnect(); apilado.removeEventListener("change", remedir); });
  }

  // «Páginas», como del gemelo a #dentro: cada gesto de scroll lleva entero a la siguiente parada (o a la anterior)
  // y el desplazamiento suave reproduce por el camino la animación de la sección. Paradas: el inicio y el último
  // fotograma de cada escenario fijo y, al final, el inicio de lo que sigue; fuera de ese tramo, scroll libre.
  const secs = ["dentro", "dentro-panel", "api"].map((id) => document.getElementById(id)).filter(Boolean);
  const paradas = () => {
    const ys = [];
    let fin = 0;
    for (const sec of secs) {
      const top = arriba(sec);
      fin = top + sec.offsetHeight;
      if (getComputedStyle(sec.querySelector(".rec__stage")).position !== "sticky") { ys.push(top); break; } // en móvil la API no va fija
      ys.push(top, fin - innerHeight - solape(sec));
      if (sec === secs.at(-1)) ys.push(fin - solape(sec));
    }
    return ys;
  };
  // Tarjetas apiladas: la que llega sube sobre la escena fija de la anterior y se abre a pantalla completa (--sube 0→1);
  // la anterior se hunde a la vez (--s). recorrido.css hace el resto.
  const pila = [...secs, document.getElementById("preguntas")].filter(Boolean);
  let pendPila = 0;
  const apilar = () => {
    pendPila = 0;
    for (let k = 1; k < pila.length; k++) {
      const sube = solape(pila[k - 1]) > 0, e = sube ? clamp(1 - (arriba(pila[k]) - scrollY) / innerHeight) : 1;
      pila[k].style.setProperty("--sube", e.toFixed(3));
      pila[k - 1].style.setProperty("--s", sube ? e.toFixed(3) : "0"); // sin solape (móvil, tras la API) no se hunde
    }
  };
  const pedirPila = () => { if (!pendPila) pendPila = requestAnimationFrame(apilar); };
  apilar();
  addEventListener("scroll", pedirPila, { passive: true });
  addEventListener("resize", pedirPila);
  limpiar.push(() => { cancelAnimationFrame(pendPila); removeEventListener("scroll", pedirPila); removeEventListener("resize", pedirPila); });

  let yPrev = scrollY, tween = 0, bloqueado = false;
  const ir = (to) => {
    cancelAnimationFrame(tween);
    bloqueado = true;
    const from = scrollY, dist = to - from, dur = Math.min(1000, 450 + Math.abs(dist) * 0.3), t0 = performance.now();
    const paso = (now) => {
      const k = Math.min(1, (now - t0) / dur);
      scrollTo(0, from + dist * (1 - Math.pow(1 - k, 4)));
      if (k < 1) tween = requestAnimationFrame(paso);
      else setTimeout(() => { bloqueado = false; yPrev = scrollY; }, 60);
    };
    tween = requestAnimationFrame(paso);
  };
  const alMover = () => {
    const y = scrollY, baja = y > yPrev;
    yPrev = y;
    if (bloqueado) return;
    const ys = paradas();
    for (let k = 1; k < ys.length; k++) {
      if (y > ys[k - 1] + 4 && y < ys[k] - 4) { ir(baja ? ys[k] : ys[k - 1]); return; }
    }
  };
  const frenar = (e) => { if (bloqueado) e.preventDefault(); }; // la rueda no pelea con el desplazamiento en curso
  addEventListener("scroll", alMover, { passive: true });
  addEventListener("wheel", frenar, { passive: false });
  limpiar.push(() => {
    cancelAnimationFrame(tween);
    removeEventListener("scroll", alMover);
    removeEventListener("wheel", frenar);
  });
}
window.__recCleanup = () => limpiar.forEach((f) => f());
