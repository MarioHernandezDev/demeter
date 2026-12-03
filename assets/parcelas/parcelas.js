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
  const soltables = new Set(); // animaciones que esperan turno: al desmontar se sueltan, nunca quedan algo escondido
  window.__parcMov = {
    destruir() {
      vivo = false;
      soltables.forEach((f) => f(true));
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
  let entrando = true, entradaSuelta = false;
  // Suelta la cascada de paneles (idempotente). Con revelado la llama él cuando el frente lleva ~40 %; sin él, al irse la carga.
  const soltarEntrada = async () => {
    if (entradaSuelta || !vivo) return;
    entradaSuelta = true;
    raiz.classList.add("parc-go");
    await esperar(2600);
    entrando = false;
    raiz.classList.add("parc-listo");
  };
  arranque.then(() => { if (vivo && !hayRevelado) soltarEntrada(); });

  // ------------------------------------------------------------------ marcadores que brotan
  // Solo la primera tanda (o los de una finca nueva): escala desde la base, uno tras otro, sobre la píldora
  // interna (MapLibre pone su transform inline en el marcador). El refresco de 10 s no crea nodos: no entra aquí.
  const brotes = new WeakSet();
  on(window, "parc:marcadores", async (e) => {
    const nodos = ((e.detail && e.detail.nodos) || []).filter((n) => n && !brotes.has(n));
    if (!nodos.length) return;
    nodos.forEach((n) => brotes.add(n));
    const primera = entrando;
    const corto = quieto() || !primera;
    const pieza = (n, k) => {
      const pil = $(".pm-tag__pill", n), tal = $(".pm-tag__tallo", n);
      const base = { transformOrigin: "50% 100%" };
      const a = [];
      if (pil) a.push(pil.animate(corto ? [{ opacity: 0 }, { opacity: 1 }] : [{ ...base, opacity: 0, transform: "scale(.25)" }, { ...base, opacity: 1, transform: "scale(1)" }],
        { duration: corto ? 160 : 560, easing: corto ? "linear" : "cubic-bezier(.34, 1.32, .64, 1)", fill: "both" }));
      if (tal && !corto) a.push(tal.animate([{ ...base, opacity: 0, transform: "scaleY(0)" }, { ...base, opacity: .5, transform: "scaleY(1)" }], { duration: 360, easing: EASE, fill: "both" }));
      a.forEach((x) => { x.pause(); x.currentTime = 0; }); // quedan en su primer fotograma (invisibles) hasta que toque
      return a;
    };
    const pasos = nodos.map(pieza);
    // Soltar el brote: con `rapido` (módulo desmontado) salta al estado final. Pase lo que pase (pantalla de carga
    // que no se va, mapa sin teselas, módulo destruido) hay un plazo y los marcadores acaban visibles.
    let soltado = false;
    const soltar = (rapido) => {
      if (soltado) return;
      soltado = true;
      soltables.delete(soltar);
      pasos.forEach((as, k) => as.forEach((x) => {
        x.onfinish = () => x.cancel(); // sin fill: el CSS (hover, elevación) recupera el transform
        if (rapido) { x.finish(); return; }
        try { x.effect.updateTiming({ delay: corto ? 0 : k * 90 }); } catch (e) { /* sin retraso */ }
        x.play();
      }));
    };
    soltables.add(soltar);
    setTimeout(() => soltar(false), 8000); // sin depender de plazos: sobrevive a destruir()
    if (primera && !quieto()) {
      await arranque;
      setTimeout(() => soltar(false), 2200); // desde que se va la pantalla de carga, como mucho 2,2 s
      await Promise.race([mapaListo, esperar(1400)]);
      await esperar(650); // el semitono ya está afinando y los contornos empiezan a dibujarse
    }
    soltar(!vivo);
  });

  // ------------------------------------------------------------------ niebla de semitono
  // Un canvas de baja resolución (celda fina de 2 px, escalado sin suavizar) cubre el mapa con un velo de papel
  // y puntos de tinta con alfa baja (tramado Bayer 8×8). Mientras no hay mapa legible el dibujo es procedural:
  // curvas de nivel finas de un campo de ruido suave más una trama muy leve; si el canvas de MapLibre ya se
  // puede leer cuando empieza, el tramado sale de su luminancia. Al irse la pantalla de carga un frente
  // circular avanza desde el centro hacia los bordes (~1,4 s, salida suave): dentro de él el mapa queda
  // nítido; fuera, la niebla se afina con la celda bajando 8 → 4 → 2 px y se disuelve. Es una animación por
  // tiempo: no espera al mapa y siempre termina quitando el canvas.
  const BAYER = (() => {
    let b = [[0]];
    for (let n = 1; n < 8; n *= 2) {
      const m = n * 2, o = Array.from({ length: m }, () => Array(m));
      for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
        const v = b[y][x] * 4;
        o[y][x] = v; o[y][x + n] = v + 2; o[y + n][x] = v + 3; o[y + n][x + n] = v + 1;
      }
      b = o;
    }
    return b;
  })();
  const semilla = (a) => () => { a |= 0; a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; };
  const ruido = (() => {
    const N = 48, r = semilla(7), g = Array.from({ length: N * N }, r);
    const at = (x, y) => g[(((y % N) + N) % N) * N + (((x % N) + N) % N)];
    const s = (t) => t * t * (3 - 2 * t);
    return (x, y) => {
      const xi = Math.floor(x), yi = Math.floor(y), xf = s(x - xi), yf = s(y - yi);
      const a = at(xi, yi) + (at(xi + 1, yi) - at(xi, yi)) * xf, b = at(xi, yi + 1) + (at(xi + 1, yi + 1) - at(xi, yi + 1)) * xf;
      return a + (b - a) * yf;
    };
  })();
  const suave = (a, b, x) => { const t = Math.min(1, Math.max(0, (x - a) / (b - a))); return t * t * (3 - 2 * t); };
  const rgb = (css) => {
    const c = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    c.fillStyle = "#808080"; c.fillStyle = (css || "").trim() || "#808080"; c.fillRect(0, 0, 1, 1);
    const d = c.getImageData(0, 0, 1, 1).data;
    return [d[0], d[1], d[2]];
  };
  // Densidad procedural: curvas de nivel finas de un campo de ruido suave (cada 5.ª, «maestra», algo más marcada)
  // más una trama de relleno muy leve. El grosor se mide en píxeles con el gradiente del campo, así que las
  // líneas son finas aunque el terreno sea llano o empinado.
  function densidadProcedural(w, h) {
    const F = new Float32Array(w * h), asp = w / h;
    let mn = 9, mx = -9;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const u = (x + .5) / w, v = (y + .5) / h;
      let f = 0, amp = .6, fr = 2.1;
      for (let o = 0; o < 3; o++) { f += amp * ruido(u * fr * asp + 3.1 * o, v * fr + 1.7 * o); amp *= .45; fr *= 2.1; }
      F[y * w + x] = f; if (f < mn) mn = f; if (f > mx) mx = f;
    }
    const NIV = 14, k = NIV / Math.max(.001, mx - mn), D = new Float32Array(w * h);
    const L = (x, y) => (F[Math.min(h - 1, Math.max(0, y)) * w + Math.min(w - 1, Math.max(0, x))] - mn) * k;
    for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
      const l = L(x, y), gx = (L(x + 1, y) - L(x - 1, y)) / 2, gy = (L(x, y + 1) - L(x, y - 1)) / 2;
      const grad = Math.max(.03, Math.hypot(gx, gy));
      const dist = (.5 - Math.abs(l - Math.floor(l) - .5)) / grad; // píxeles hasta la curva más cercana
      const maestra = Math.round(l) % 5 === 0;
      const linea = (1 - suave(maestra ? .5 : .35, maestra ? 1.3 : .9, dist)) * (maestra ? 1 : .8);
      D[y * w + x] = Math.max(linea, .035 + .05 * ((F[y * w + x] - mn) * k / NIV));
    }
    return D;
  }
  // Densidad desde el canvas de MapLibre (más oscuro = más tinta; al revés en el tema oscuro). null si no se puede leer.
  function densidadMapa(w, h, oscuro) {
    const mc = $(".parc-mapa .maplibregl-canvas");
    if (!mc || !hayListo() || !mc.width) return null;
    try {
      const m = document.createElement("canvas"); m.width = w; m.height = h;
      const mg = m.getContext("2d", { willReadFrequently: true });
      mg.imageSmoothingQuality = "high";
      mg.drawImage(mc, 0, 0, mc.width, mc.height, 0, 0, w, h);
      const px = mg.getImageData(0, 0, w, h).data, L = new Float32Array(w * h);
      for (let i = 0; i < L.length; i++) L[i] = (.2126 * px[i * 4] + .7152 * px[i * 4 + 1] + .0722 * px[i * 4 + 2]) / 255;
      const ord = Float32Array.from(L).sort();
      const lo = ord[Math.floor(ord.length * (oscuro ? .45 : .01))], hi = ord[Math.floor(ord.length * (oscuro ? .995 : .5))];
      for (let i = 0; i < L.length; i++) {
        let v = Math.min(1, Math.max(0, (L[i] - lo) / Math.max(.001, hi - lo)));
        if (oscuro) v = 1 - v;
        L[i] = Math.pow(1 - v, 1.25) * .7;
      }
      return L;
    } catch (e) { return null; } // canvas «manchado» (teselas sin CORS)
  }

  // Devuelve true si va a haber revelado (entonces él suelta la entrada de los paneles); false si no hace falta.
  function revelado() {
    const cont = $(".parc-mapa");
    if (!cont || quieto()) return false;
    const W = cont.clientWidth, H = cont.clientHeight, CEL = 2, DUR = 1400;
    if (W < 40 || H < 40) return false;
    const w = Math.ceil(W / CEL), h = Math.ceil(H / CEL);
    const cv = document.createElement("canvas");
    cv.className = "parc-reveal";
    cv.setAttribute("aria-hidden", "true");
    cv.width = w; cv.height = h;
    const g = cv.getContext("2d");
    if (!g) return false;
    cont.appendChild(cv);
    let raf = 0, fin = false;
    const quitar = () => { fin = true; cancelAnimationFrame(raf); cv.remove(); };
    limpiar.push(quitar);

    const oscuro = raiz.classList.contains("dark");
    const cs = getComputedStyle($(".parc") || raiz);
    const tinta = rgb(cs.getPropertyValue("--p-tinta")), papel = rgb(cs.getPropertyValue("--p-papel"));
    const ALFA = oscuro ? .26 : .30, VELO = .96;
    let dens, fuente;
    const preparar = () => {
      const dm = densidadMapa(w, h, oscuro);
      fuente = dm ? "mapa" : "procedural";
      dens = dm || densidadProcedural(w, h);
      window.__parcReveal = { fuente };
    };
    preparar();

    const img = g.createImageData(w, h), px = new Uint32Array(img.data.buffer);
    const cx0 = W / 2, cy0 = H / 2, rmax = Math.hypot(cx0, cy0), banda = rmax * .34;
    const paquete = (r, gg, b, a) => ((a << 24) | (b << 16) | (gg << 8) | r) >>> 0;
    // p: avance del frente (0 = todo con niebla, 1 = todo despejado)
    function dibujar(p) {
      const R = p * (rmax + banda), r0 = R - banda;
      for (let y = 0; y < h; y++) {
        const dy = (y + .5) * CEL - cy0;
        for (let x = 0; x < w; x++) {
          const i = y * w + x, dx = (x + .5) * CEL - cx0, d = Math.sqrt(dx * dx + dy * dy);
          if (d <= r0) { px[i] = 0; continue; }
          const a = suave(0, 1, (d - r0) / banda);           // 1 = niebla entera, 0 = despejado
          // El dibujo (líneas finas de 2 px, tramado fino) es siempre el mismo; lo que se va disolviendo es su
          // máscara, en celdas de 8, 4 y 2 px según lo lejos que esté el frente.
          const lv = a > .62 ? 2 : a > .3 ? 1 : 0, X = x >> lv, Y = y >> lv;
          const tinto = dens[i] > (BAYER[y & 7][x & 7] + .5) / 64 && a > (BAYER[Y & 7][X & 7] + .5) / 64;
          const A = VELO * a;
          if (!tinto) { px[i] = paquete(papel[0], papel[1], papel[2], Math.round(255 * A)); continue; }
          const ia = ALFA * (.7 + .3 * a), oa = ia + A * (1 - ia), k = A * (1 - ia);
          px[i] = paquete(
            Math.round((tinta[0] * ia + papel[0] * k) / oa), Math.round((tinta[1] * ia + papel[1] * k) / oa),
            Math.round((tinta[2] * ia + papel[2] * k) / oa), Math.round(255 * oa));
        }
      }
      g.putImageData(img, 0, 0);
    }
    dibujar(0); // ya, tapado por la pantalla de carga: al irse ella no hay hueco

    let t0 = 0, suelta = false;
    const cuadro = (ahora) => {
      if (fin || !vivo) return;
      if (!t0) t0 = ahora;
      const t = Math.min(1, (ahora - t0) / DUR), p = 1 - Math.pow(1 - t, 2); // salida suave: el frente se ve avanzar
      dibujar(p);
      // la cascada de paneles entra cuando el frente ya ha recorrido ~40 %
      if (!suelta && p >= .4) { suelta = true; soltarEntrada(); }
      if (t < 1) raf = requestAnimationFrame(cuadro); else quitar();
    };
    arranque.then(() => {
      if (fin || !vivo) return;
      if (fuente === "procedural" && hayListo()) { // el mapa pudo quedar listo mientras duraba la pantalla de carga
        const dm = densidadMapa(w, h, oscuro);
        if (dm) { dens = dm; fuente = "mapa"; window.__parcReveal = { fuente }; }
      }
      raf = requestAnimationFrame(cuadro);
      // por si la pestaña está oculta y el navegador no da fotogramas: nunca se queda la niebla ni la entrada sin soltar
      plazos.add(setTimeout(() => { soltarEntrada(); quitar(); }, DUR + 1800));
    });
    return true;
  }
  const hayRevelado = (() => { try { return revelado(); } catch (e) { return false; } })();

  // ------------------------------------------------------------------ lista de fichas: destello al cambiar la lectura
  // y reordenación FLIP. Un observador mira la lista; en cada tanda de cambios compara, por finca (data-id),
  // la posición y la lectura con la tanda anterior. Si Reflex reutiliza nodos y solo cambia su contenido, se
  // sigue viendo bien: se anima el nodo que ahora lleva esa finca desde donde estaba.
  const antes = new Map(); // id → { y, h, v }
  let primeraLectura = true;
  function instantanea(lista) {
    const m = new Map();
    for (const c of $$(".parc-card[data-id]:not(.parc-card--esqueleto)", lista)) {
      const num = $(".parc-num", c);
      m.set(c.dataset.id, { nodo: c, y: c.offsetTop, h: c.offsetHeight, v: num ? `${num.style.getPropertyValue("--e")}.${num.style.getPropertyValue("--d")}` : "" });
    }
    return m;
  }
  let modoAntes = null; // Fichas | Lista: al cambiar de modo las filas son otros nodos y no hay FLIP que seguir
  function colocar(lista) {
    const ahora = instantanea(lista);
    if (lista.dataset.modo !== modoAntes) { modoAntes = lista.dataset.modo; primeraLectura = true; }
    if (!primeraLectura && !entrando) {
      for (const [id, a] of ahora) {
        const p = antes.get(id);
        if (!p) continue;
        const dy = p.y - a.y;
        if (Math.abs(dy) > 1 && !quieto()) {
          // FLIP: el nodo ya está en su sitio nuevo; se le «devuelve» al viejo y se suelta
          a.nodo.animate([{ transform: `translateY(${dy}px)` }, { transform: "none" }], { duration: 380, easing: "cubic-bezier(.77, 0, .175, 1)" });
        }
        if (p.v && a.v && p.v !== a.v) {
          // Lectura nueva: destello suave de la ficha (el número cambia solo con el odómetro CSS)
          a.nodo.animate([{ backgroundColor: "color-mix(in srgb, var(--p-acento) 16%, var(--p-card))" }, { backgroundColor: "var(--p-card)" }], { duration: quieto() ? 160 : 900, easing: "ease-out" });
        }
      }
    }
    primeraLectura = false;
    antes.clear();
    for (const [id, a] of ahora) antes.set(id, { y: a.y, h: a.h, v: a.v });
  }
  function vigilarLista() {
    const lista = $(".parc-side__lista");
    if (!lista) return false;
    let pendiente = 0;
    const cuando = () => { if (!pendiente) pendiente = requestAnimationFrame(() => { pendiente = 0; if (vivo) colocar(lista); }); };
    observar(lista, { childList: true, subtree: true, attributes: true, attributeFilter: ["style", "data-id"], characterData: true }, cuando);
    limpiar.push(() => cancelAnimationFrame(pendiente));
    colocar(lista);
    return true;
  }
  if (!vigilarLista()) { const o = observar(document.body, { childList: true, subtree: true }, () => { if (vigilarLista()) o.disconnect(); }); }

  // ------------------------------------------------------------------ franja de 24 h: cabezal y viaje en el tiempo
  // La franja «Las últimas 24 horas» es el mando de un viaje en el tiempo: al fijar una hora (clic, arrastre, ← →,
  // o el botón «Reproducir») el mapa pinta cada finca como estaba entonces. Todo ocurre en el cliente: este
  // script lleva la cuenta de la hora fijada y avisa al mapa con el evento `parc:hora` (detail: { hora, texto, hm,
  // reproduce }; hora = -1 es el presente); mapa.jsx repinta con los datos `tira` que ya tiene, sin pasar por el
  // servidor, y así la reproducción va a 60 fps y el refresco de 10 s no la interrumpe.
  //   · Dos cabezales: el de pasar el ratón (con inercia, dice la hora) y el fijo (sigue la hora elegida y, al
  //     reproducir, avanza sin saltos). Son nodos propios colgados de <main>.
  //   · El estado va en <html> (`parc-viaje`, `parc-reproduce`, data-parc-h): el CSS enseña un botón u otro y
  //     apaga las horas futuras, así que no se escribe en ningún nodo de React salvo atributos ARIA del deslizador
  //     (aria-valuenow y aria-valuetext), que React no gestiona.
  //   · Teclado en el deslizador (.parc-tira__mando, role="slider"): ← → hora a hora, Inicio/Fin, espacio
  //     reproduce o pausa, Escape vuelve a «Ahora». Con «reducir movimiento» la reproducción salta cada 400 ms.
  const HORAS = 24, DURACION_MS = 7000, SALTO_QUIETO_MS = 400, FINAL_MS = 700;
  // El texto de cada casilla («Hace 3 h», «Hace 2 días»…) lo pone el servidor en data-cuando según el rango.
  const textoHora = (i) => { const c = casillas(panelTira())[i]; return (c && c.dataset.cuando) || "Ahora"; };
  const dichoHora = (i) => (i < 0 ? "ahora" : textoHora(i).toLowerCase());
  let hora = -1, pos = 0, repro = false, rafRepro = 0, intervalo = 0, retorno = 0;
  const panelTira = () => $$(".parc-tira-panel").find((p) => p.offsetParent && $(".parc-tira__horas", p));
  const casillas = (panel) => { const u = panel && $(".parc-tira__horas", panel); return u ? $$(".parc-hora", u) : []; };
  const hayViaje = () => casillas(panelTira()).length === HORAS;

  function avisarHora() {
    const c = hora >= 0 ? casillas(panelTira())[hora] : null;
    raiz.classList.toggle("parc-viaje", hora >= 0);
    raiz.classList.toggle("parc-reproduce", repro);
    if (hora >= 0) raiz.dataset.parcH = String(hora); else delete raiz.dataset.parcH;
    window.dispatchEvent(new CustomEvent("parc:hora", { detail: { hora, texto: hora >= 0 ? textoHora(hora) : "", hm: (c && c.dataset.hm) || "", reproduce: repro } }));
    ariaDeslizador();
    pintarCabeza();
  }
  // Atributos ARIA del deslizador (valor 0..23 = una hora; 24 = «ahora»). React no gestiona estos dos.
  function ariaDeslizador() {
    for (const m of $$(".parc-tira__mando")) {
      m.setAttribute("aria-valuenow", String(hora < 0 ? HORAS : hora));
      m.setAttribute("aria-valuetext", dichoHora(hora));
    }
  }
  const quitarPlazos = () => { cancelAnimationFrame(rafRepro); rafRepro = 0; clearInterval(intervalo); intervalo = 0; clearTimeout(retorno); retorno = 0; };
  function fijar(i) {
    const nueva = Math.max(-1, Math.min(HORAS - 1, i));
    if (nueva === hora && !repro) return;
    hora = nueva;
    avisarHora();
  }
  function pausar() {
    if (!repro) return;
    quitarPlazos();
    repro = false;
    avisarHora();
  }
  function ahora() {
    quitarPlazos();
    repro = false;
    hora = -1;
    avisarHora();
  }
  function reproducir() {
    if (repro || !hayViaje()) return;
    quitarPlazos();
    pos = hora >= 0 && hora < HORAS - 1 ? hora : 0; // al final o en el presente empieza desde la hora más antigua
    repro = true;
    hora = Math.floor(pos);
    avisarHora();
    bajarHoja();
    const fin = () => { pos = HORAS - 0.001; repro = false; hora = HORAS - 1; quitarPlazos(); avisarHora(); retorno = setTimeout(() => { if (vivo && !repro && hora === HORAS - 1) ahora(); }, FINAL_MS); };
    if (quieto()) { // sin movimiento continuo: hora a hora, cada ~400 ms
      intervalo = setInterval(() => { if (hora >= HORAS - 1) fin(); else { pos = hora + 1; fijar(hora + 1); } }, SALTO_QUIETO_MS);
      return;
    }
    // La posición sale del reloj (no de sumar fotogramas): la reproducción dura lo mismo aunque el equipo vaya justo.
    const t0 = performance.now(), base = pos;
    const paso = (t) => {
      if (!repro || !vivo) return;
      pos = base + (t - t0) * HORAS / DURACION_MS;
      if (pos >= HORAS) { fin(); return; }
      const h = Math.floor(pos);
      if (h !== hora) { hora = h; avisarHora(); } else pintarCabeza();
      rafRepro = requestAnimationFrame(paso);
    };
    rafRepro = requestAnimationFrame(paso);
  }
  // En el móvil la hoja tapa el mapa: al reproducir o fijar una hora baja a su altura «asomada» para verlo.
  function bajarHoja() {
    if (!movil()) return;
    const lado = $(".parc-side");
    if (lado && !/parc-side--asomada/.test(lado.className)) plazos.add(setTimeout(() => { const b = $("#parc-hoja-asomada"); if (b) b.click(); }, 300));
  }
  const alternar = () => (repro ? pausar() : reproducir());
  function orden(o) { if (o === "ahora") ahora(); else if (o === "alternar") alternar(); }
  on(document, "click", (e) => { const b = e.target.closest && e.target.closest("[data-viaje]"); if (b) orden(b.dataset.viaje); });
  // Con otro rango la hora fijada ya no vale: se sale del viaje.
  on(document, "click", (e) => { if (e.target.closest && e.target.closest(".parc-rango [role=radio]")) ahora(); });
  // Flechas en el selector de rango (radiogroup): mueve el foco y pulsa la opción, lo que dispara el evento de Reflex.
  on(document, "keydown", (e) => {
    const o = e.target.closest && e.target.closest(".parc-rango [role=radio]");
    if (!o || e.ctrlKey || e.metaKey || e.altKey) return;
    const ops = $$("[role=radio]", o.parentElement), i = ops.indexOf(o), n = ops.length;
    const k = { ArrowLeft: i - 1, ArrowUp: i - 1, ArrowRight: i + 1, ArrowDown: i + 1, Home: 0, End: n - 1 }[e.key];
    if (k === undefined) return;
    e.preventDefault();
    const sig = ops[(k + n) % n];
    sig.focus();
    sig.click();
  });
  on(window, "parc:viaje-orden", (e) => orden(e.detail && e.detail.orden)); // los botones de la etiqueta del mapa
  limpiar.push(() => { quitarPlazos(); repro = false; hora = -1; raiz.classList.remove("parc-viaje", "parc-reproduce"); delete raiz.dataset.parcH; window.dispatchEvent(new CustomEvent("parc:hora", { detail: { hora: -1 } })); });

  // Columna (0..23) bajo un punto de la pantalla, medida con las casillas de la primera fila.
  function columnaDe(x, panel) {
    const cel = casillas(panel);
    if (cel.length !== HORAS) return -1;
    const a = cel[0].getBoundingClientRect(), z = cel[HORAS - 1].getBoundingClientRect();
    return Math.max(0, Math.min(HORAS - 1, Math.floor(((x - a.left) / (z.right - a.left)) * HORAS)));
  }
  // Clic o arrastre sobre las casillas (o sobre la escala de debajo) fija la hora.
  let arrastre = null;
  on(document, "pointerdown", (e) => {
    if (e.button > 0 || !e.target.closest) return;
    const diana = e.target.closest(".parc-tira__horas, .parc-tira__mando");
    const panel = diana && diana.closest(".parc-tira-panel");
    if (!panel || columnaDe(e.clientX, panel) < 0) return;
    arrastre = { id: e.pointerId, panel };
    quitarPlazos();
    repro = false;
    fijar(columnaDe(e.clientX, panel));
    const m = $(".parc-tira__mando", panel);
    if (m) m.focus({ preventScroll: true });
  });
  on(document, "pointermove", (e) => { if (arrastre && e.pointerId === arrastre.id) fijar(columnaDe(e.clientX, arrastre.panel)); });
  const soltarArrastre = (e) => {
    if (!arrastre || e.pointerId !== arrastre.id) return;
    arrastre = null;
    if (e.type === "pointerup" && hora >= 0) bajarHoja(); // móvil: ya elegida la hora, la hoja deja ver el mapa
  };
  on(document, "pointerup", soltarArrastre);
  on(document, "pointercancel", soltarArrastre);
  on(document, "keydown", (e) => {
    const m = e.target.closest && e.target.closest(".parc-tira__mando");
    if (!m || e.ctrlKey || e.metaKey || e.altKey) return;
    const actual = repro ? Math.floor(pos) : hora < 0 ? HORAS : hora;
    const ir = (n) => { quitarPlazos(); repro = false; if (n >= HORAS) ahora(); else fijar(Math.max(0, n)); };
    const teclas = {
      ArrowLeft: () => ir(actual - 1), ArrowDown: () => ir(actual - 1), ArrowRight: () => ir(actual + 1), ArrowUp: () => ir(actual + 1),
      PageDown: () => ir(actual - 6), PageUp: () => ir(actual + 6), Home: () => ir(0), End: () => ir(HORAS), Escape: ahora,
      " ": alternar, Enter: alternar,
    };
    if (!teclas[e.key]) return;
    e.preventDefault();
    teclas[e.key]();
  });

  // Cabezal fijo (sigue la hora elegida; al reproducir avanza sin saltos) y cabezal de pasar el ratón.
  function cabezal() {
    const main = $(".parc");
    if (!main) return;
    const crear = (clase) => {
      const l = document.createElement("div");
      l.className = `parc-cabezal ${clase}`;
      l.setAttribute("aria-hidden", "true");
      l.innerHTML = "<span></span>";
      main.appendChild(l);
      limpiar.push(() => l.remove());
      return l;
    };
    const linea = crear(""), fijo = crear("parc-cabezal--fijo");
    const rot = linea.firstChild, rotFijo = fijo.firstChild;
    let objetivo = 0, x = 0, activo = false, raf = 0;
    // El cabezal fijo: solo con la franja de escritorio a la vista y desplegada (en el móvil se marca la columna con CSS).
    pintarCabeza = () => {
      const panel = panelTira(), cel = casillas(panel);
      const caja = panel && $(".parc-tira", panel);
      if ((hora < 0 && !repro) || !panel || panel.classList.contains("parc-tira-panel--hoja") || panel.classList.contains("is-plegada") || cel.length !== HORAS || !caja) {
        fijo.classList.remove("is-on");
        return;
      }
      const a = cel[0].getBoundingClientRect(), z = cel[HORAS - 1].getBoundingClientRect(), t = caja.getBoundingClientRect(), mando = $(".parc-tira__mando", panel);
      const m = main.getBoundingClientRect(), fin = (mando ? mando.getBoundingClientRect().top : t.bottom) - 4;
      if (t.height < 4) { fijo.classList.remove("is-on"); return; }
      const p = repro && !quieto() ? pos : hora + 0.5;
      fijo.style.top = `${t.top - m.top - 6}px`;
      fijo.style.height = `${Math.max(8, fin - t.top + 6)}px`;
      fijo.style.transform = `translateX(${(a.left + (p / HORAS) * (z.right - a.left) - m.left).toFixed(1)}px)`;
      fijo.classList.toggle("is-reproduce", repro && !quieto()); // sin transición: ya lo mueve cada fotograma
      const h = Math.min(HORAS - 1, Math.floor(p));
      const c = cel[h];
      rotFijo.textContent = `${textoHora(h)}${c && c.dataset.hm ? ` · ${c.dataset.hm}` : ""}`;
      fijo.classList.add("is-on");
    };
    const fotograma = () => {
      raf = 0;
      x += (objetivo - x) * (quieto() ? 1 : .28);
      linea.style.transform = `translateX(${x.toFixed(1)}px)`;
      if (Math.abs(objetivo - x) > .3) raf = requestAnimationFrame(fotograma);
    };
    const apagar = () => { if (activo) { activo = false; linea.classList.remove("is-on"); } };
    if (matchMedia("(hover: hover) and (pointer: fine)").matches) {
      on(document, "pointermove", (e) => {
        const panel = e.target.closest && e.target.closest(".parc-tira-panel:not(.parc-tira-panel--hoja)");
        const hs = panel ? $$(".parc-tira__horas", panel) : [];
        const cel = casillas(panel);
        if (!panel || !hs.length || cel.length < 2 || arrastre || repro) { apagar(); return; }
        const a = hs[0].getBoundingClientRect(), b = hs[hs.length - 1].getBoundingClientRect();
        if (e.clientX < a.left || e.clientX > a.right || e.clientY < a.top - 8 || e.clientY > b.bottom + 8) { apagar(); return; }
        const i = Math.max(0, Math.min(cel.length - 1, Math.floor(((e.clientX - a.left) / a.width) * cel.length)));
        if (i === hora) { apagar(); return; } // la hora ya fijada la dice el cabezal fijo
        const c = cel[i].getBoundingClientRect(), m = main.getBoundingClientRect();
        objetivo = c.left + c.width / 2 - m.left;
        linea.style.top = `${a.top - m.top - 6}px`;
        linea.style.height = `${b.bottom - a.top + 12}px`;
        rot.textContent = `${textoHora(i)}${cel[i].dataset.hm ? ` · ${cel[i].dataset.hm}` : ""}`;
        if (!activo) { activo = true; x = objetivo; linea.classList.add("is-on"); }
        if (!raf) raf = requestAnimationFrame(fotograma);
      });
      on(document, "pointerleave", apagar);
    }
    on(document, "pointerdown", apagar); // al fijar una hora, el cabezal fijo ocupa su sitio
    limpiar.push(() => cancelAnimationFrame(raf));
    // Si cambian la ventana, el plegado de la franja o las filas, el cabezal fijo se recoloca.
    on(window, "resize", () => pintarCabeza());
    on(document, "transitionend", (e) => { if (e.target.closest && e.target.closest(".parc-tira-panel")) pintarCabeza(); });
    const pie = $(".parc-pie");
    if (pie) {
      let pendiente = 0;
      observar(pie, { childList: true, subtree: true }, () => { if (!pendiente) pendiente = requestAnimationFrame(() => { pendiente = 0; ariaDeslizador(); pintarCabeza(); }); });
      limpiar.push(() => cancelAnimationFrame(pendiente));
    }
  }
  let pintarCabeza = () => {};
  cabezal();
  ariaDeslizador();

  // Lo que se hace con el teclado (abrir la paleta con «/») se repite cientos de veces al día: sin animación.
  // El ratón o el dedo la devuelven (movimiento.css, html.parc-tecla).
  on(document, "keydown", () => raiz.classList.add("parc-tecla"), true);
  on(document, "pointerdown", () => raiz.classList.remove("parc-tecla"), true);
  limpiar.push(() => raiz.classList.remove("parc-tecla"));

  // Aguacate: se balancea al completar todas las tareas de «Hoy toca». El `checked` llega del servidor,
  // así que se mira un momento después del cambio.
  let todasAntes = false;
  const tareasHechas = () => { const t = $$(".parc-cajon input[name=tarea]"); return t.length > 0 && t.every((i) => i.checked); };
  todasAntes = tareasHechas();
  on(document, "change", (e) => {
    if (!(e.target.closest && e.target.closest(".parc-tareas"))) return;
    esperar(750).then(() => {
      const ya = tareasHechas();
      if (ya && !todasAntes && !quieto()) {
        for (const av of $$(".parc-cajon__av, .parc-hoy img")) {
          av.animate([{ transform: "rotate(0) scale(1)" }, { transform: "rotate(-16deg) scale(1.12)" }, { transform: "rotate(13deg) scale(1.12)" }, { transform: "rotate(-8deg)" }, { transform: "rotate(4deg)" }, { transform: "rotate(0)" }], { duration: 900, easing: EASE });
        }
      }
      todasAntes = ya;
    });
  });

  // ------------------------------------------------------------------ hoja inferior del móvil, arrastrable
  // Pointer events sobre el asa y la cabecera: la hoja sigue al dedo con `transform` (la posición de reposo la
  // pone el CSS con `translate` según la clase parc-side--{asomada|media|completa}). Al soltar, un muelle
  // la lleva a la altura más cercana teniendo en cuenta la velocidad, y se avisa a Reflex pulsando el botón
  // oculto de esa altura (#parc-hoja-*), que lanza `poner_hoja`.
  function hoja() {
    const lado = $(".parc-side");
    if (!lado) return;
    const estado = () => (/parc-side--(asomada|media|completa)/.exec(lado.className) || [])[1] || "asomada";
    // Los mismos topes que el CSS (parc-side--*): se cuentan desde el borde de arriba de las pestañas de la app.
    const topes = () => {
      const h = lado.offsetHeight, pest = $(".tabs"), tabs = pest && getComputedStyle(pest).display !== "none" ? innerHeight - pest.getBoundingClientRect().top : 82;
      const asoma = parseFloat(getComputedStyle(lado).getPropertyValue("--parc-asoma")) || 124;
      return { asomada: h - tabs - asoma, media: h - tabs - innerHeight * .46, completa: 0 };
    };
    let arrastre = null, spring = 0;
    const poner = (dy) => { lado.style.transform = dy ? `translateY(${dy.toFixed(1)}px)` : ""; };
    const cancelar = () => { cancelAnimationFrame(spring); spring = 0; };
    limpiar.push(() => { cancelar(); lado.style.transform = ""; lado.style.transition = ""; });

    on(lado, "pointerdown", (e) => {
      if (!movil() || arrastre || (e.pointerType === "mouse" && e.button !== 0)) return;
      const asa = e.target.closest(".parc-asa, .parc-side__cab");
      if (!asa || e.target.closest(".parc-side__cab button")) return; // los botones de la cabecera (Fichas | Lista) son botones, no asa
      cancelar();
      const t = topes(), e0 = estado();
      const actual = (/translateY\(([-\d.]+)px\)/.exec(lado.style.transform) || [0, 0])[1];
      arrastre = { id: e.pointerId, asa, y0: e.clientY, base: t[e0], dy0: +actual, t, e0, ly: e.clientY, lt: performance.now(), v: 0, movido: false };
      asa.setPointerCapture(e.pointerId);
    });
    on(lado, "pointermove", (e) => {
      const a = arrastre;
      if (!a || e.pointerId !== a.id) return;
      const dyDedo = e.clientY - a.y0;
      if (!a.movido && Math.abs(dyDedo) < 6) return;
      a.movido = true;
      let y = a.base + a.dy0 + dyDedo; // posición absoluta de la hoja
      if (y < 0) y = y / 3; // goma en el tope de arriba
      if (y > a.t.asomada) y = a.t.asomada + (y - a.t.asomada) / 3; // y en el de abajo
      poner(y - a.base);
      const ahora = performance.now();
      a.v = .8 * a.v + .2 * ((e.clientY - a.ly) / Math.max(1, ahora - a.lt)); // px/ms suavizado
      a.ly = e.clientY; a.lt = ahora; a.y = y;
    });
    const soltar = (e) => {
      const a = arrastre;
      if (!a || e.pointerId !== a.id) return;
      arrastre = null;
      if (!a.movido) return; // un toque: el clic del asa (alternar_hoja) hace su trabajo
      // el arrastre no debe contar además como clic en el asa
      const tragar = (ev) => { ev.stopPropagation(); ev.preventDefault(); };
      a.asa.addEventListener("click", tragar, { capture: true, once: true });
      setTimeout(() => a.asa.removeEventListener("click", tragar, { capture: true }), 60);
      const proy = a.y + a.v * 220; // hacia dónde iría con la inercia
      let mejor = "asomada", d = 1e9;
      for (const k of ["completa", "media", "asomada"]) { const dd = Math.abs(a.t[k] - proy); if (dd < d) { d = dd; mejor = k; } }
      muelle(a, mejor);
    };
    on(lado, "pointerup", soltar);
    on(lado, "pointercancel", soltar);

    // Muelle amortiguado (sin librerías) desde la posición actual hasta la altura elegida.
    function muelle(a, destino) {
      const objetivo = a.t[destino] - a.base;
      let x = +(/translateY\(([-\d.]+)px\)/.exec(lado.style.transform) || [0, 0])[1], vel = a.v * 1000; // px/s
      const fin = () => {
        const cambia = destino !== a.e0;
        if (!cambia) { poner(0); return; }
        // Reflex cambia la clase (y con ella el `translate` base): se apaga su transición y se suelta el
        // transform en el mismo instante, para que no haya salto ni doble desplazamiento.
        lado.style.transition = "none";
        const o = new MutationObserver(() => { if (estado() === destino) listo(); });
        const listo = () => { o.disconnect(); clearTimeout(t); poner(0); requestAnimationFrame(() => { lado.style.transition = ""; }); };
        const t = setTimeout(listo, 900);
        o.observe(lado, { attributes: true, attributeFilter: ["class"] });
        limpiar.push(() => o.disconnect());
        const boton = $(`#parc-hoja-${destino}`);
        if (boton) boton.click(); else listo();
      };
      if (quieto()) { poner(objetivo); fin(); return; }
      let t0 = performance.now();
      const K = 320, C = 30; // rigidez y amortiguación (algo por debajo del amortiguamiento crítico: un asentamiento suave)
      const paso = (ahora) => {
        const dt = Math.min(.032, (ahora - t0) / 1000); t0 = ahora;
        vel += (-K * (x - objetivo) - C * vel) * dt;
        x += vel * dt;
        poner(x);
        if (Math.abs(x - objetivo) < .4 && Math.abs(vel) < 6) { poner(objetivo); spring = 0; fin(); return; }
        spring = requestAnimationFrame(paso);
      };
      spring = requestAnimationFrame(paso);
    }
  }
  hoja();

  // ------------------------------------------------------------------ guía de Demetreo
  // React monta el bocadillo (.parc-guia) al empezar la guía y lo quita al terminar. Aquí, sin tocar sus nodos:
  // Demetreo se dibuja en su hueco vacío ([data-mascot-guia], con mascota.js) y sube con un rebote; en cada paso
  // cambia de cara (data-animo) y da un respingo, y el texto entra del lado hacia el que se avanza. Al cerrar, una
  // copia del bocadillo (nodo propio, colgado de <main>) se va encogiendo. El foco entra en el bocadillo al abrirse
  // y vuelve al botón de la burbuja al cerrarse.
  function guia() {
    const pie = $(".parc-pie"), main = $(".parc");
    if (!pie || !main) return;
    let actual = null, svg = null, pasoAnt = -1, ultimaCaja = null, obs = null;
    const M = () => window.demeterMascota;
    // Voz: con el altavoz encendido (data-voz="1"), Demetreo lee cada paso con la voz del navegador (Web Speech,
    // sin internet ni servicios externos). Sin voz en el navegador, el botón no sale (html.sin-voz).
    const voz = "speechSynthesis" in window && typeof SpeechSynthesisUtterance !== "undefined" ? window.speechSynthesis : null;
    if (!voz) raiz.classList.add("sin-voz");
    let dicho = "";
    const texto = (g) => {
      const de = (sel) => [...g.querySelectorAll(sel)].map((n) => {
        const c = n.cloneNode(true);
        c.querySelectorAll(".parc-guia__rot, svg").forEach((x) => x.remove());
        return (c.innerText || "").replace(/\s+/g, " ").trim(); // se lee de una copia: no se toca el nodo de React
      }).filter(Boolean);
      const pasos = de(".parc-guia__pasos li");
      return [...de(".parc-guia__nombre"), ...de(".parc-guia__texto"), ...de(".parc-guia__riego"), ...de(".parc-guia__ademas"),
        ...de(".parc-guia__porque"), ...(pasos.length ? ["Qué hacer", ...pasos] : [])]
        .map((t) => t.replace(/[.:]$/, "")).join(". ").replace(/🌱/g, "") + ".";
    };
    const hablar = (g) => {
      if (!voz) return;
      if (!g || g.dataset.voz !== "1") { if (dicho) voz.cancel(); dicho = ""; return; }
      const t = texto(g);
      if (t === dicho) return;
      dicho = t;
      voz.cancel();
      const u = new SpeechSynthesisUtterance(t);
      u.lang = "es-ES";
      const voces = voz.getVoices();
      u.voice = voces.find((v) => v.lang === "es-ES") || voces.find((v) => v.lang && v.lang.startsWith("es")) || null;
      voz.speak(u);
    };
    const abrir = (g) => {
      actual = g;
      pasoAnt = +g.dataset.paso;
      const host = $("[data-mascot-guia]", g);
      if (host && M()) svg = M().dibujar(host, g.dataset.animo || "ok", "senal");
      g.focus({ preventScroll: true });
      obs = new MutationObserver(cambio);
      obs.observe(g, { attributes: true, attributeFilter: ["data-paso", "data-animo", "data-voz"] });
      hablar(g);
      if (quieto()) return;
      g.animate([{ opacity: 0, transform: "translateY(12px) scale(.97)" }, { opacity: 1, transform: "none" }],
        { duration: 340, easing: EASE });
      if (svg) svg.animate([
        { opacity: 0, transform: "translateY(46%) rotate(-8deg)" },
        { opacity: 1, transform: "translateY(-5%) rotate(2deg)", offset: .65 },
        { opacity: 1, transform: "none" },
      ], { duration: 680, delay: 90, easing: "cubic-bezier(.34, 1.32, .64, 1)", fill: "backwards" });
    };
    const cambio = () => {
      const g = actual;
      if (!g) return;
      ultimaCaja = g.getBoundingClientRect();
      if (svg && M()) M().animo(svg, g.dataset.animo || "ok");
      hablar(g);
      const p = +g.dataset.paso;
      if (p === pasoAnt) return;
      const dir = p > pasoAnt ? 1 : -1;
      pasoAnt = p;
      if (quieto()) return;
      const cuerpo = $(".parc-guia__cuerpo", g);
      if (cuerpo) cuerpo.animate([{ opacity: 0, transform: `translateX(${16 * dir}px)` }, { opacity: 1, transform: "none" }],
        { duration: 280, easing: EASE });
      if (svg) svg.animate([{ transform: "none" }, { transform: "translateY(-7%) rotate(-3deg)" }, { transform: "none" }],
        { duration: 460, easing: "cubic-bezier(.34, 1.56, .64, 1)" });
    };
    const cerrar = (g) => {
      if (obs) { obs.disconnect(); obs = null; }
      hablar(null);
      if (svg && M()) M().soltar(svg);
      const caja = ultimaCaja;
      actual = svg = null;
      if (!quieto() && caja && caja.width) {
        // la copia sale desde donde estaba (fija en la pantalla) y se encoge hacia la burbuja
        const copia = g.cloneNode(true);
        copia.removeAttribute("id");
        copia.setAttribute("aria-hidden", "true");
        copia.classList.add("parc-guia--copia");
        Object.assign(copia.style, { position: "fixed", left: `${caja.left}px`, top: `${caja.top}px`, width: `${caja.width}px`, margin: "0", zIndex: "30", pointerEvents: "none" });
        main.appendChild(copia);
        copia.animate([{ opacity: 1, transform: "none" }, { opacity: 0, transform: "translateY(10px) scale(.96)" }],
          { duration: 200, easing: EASE, fill: "forwards" }).finished.then(() => copia.remove(), () => copia.remove());
        limpiar.push(() => copia.remove());
      }
      const dentro = !document.activeElement || document.activeElement === document.body || !document.activeElement.isConnected;
      if (dentro) { const b = $(".parc-demetreo__ir"); if (b) b.focus({ preventScroll: true }); }
    };
    const mirar = () => {
      const g = $(".parc-guia", pie);
      if (g && g !== actual) { if (actual) cerrar(actual); abrir(g); ultimaCaja = g.getBoundingClientRect(); }
      else if (!g && actual) cerrar(actual);
    };
    observar(pie, { childList: true }, mirar);
    mirar();
    limpiar.push(() => { if (svg && M()) M().soltar(svg); hablar(null); });
  }
  guia();

  // En el móvil, los pasos franja y «hoy» de la bienvenida resaltan algo de la hoja que puede quedar fuera de vista:
  // se desplaza la hoja hasta ello (solo scroll, sin tocar nodos de React).
  (() => {
    const main = $(".parc");
    if (!main) return;
    const objetivo = { franja: ".parc-tira-panel--hoja", hoy: ".parc-tareas, .parc-agenda__vacio" };
    let ant = main.dataset.bienvenida;
    observar(main, { attributes: true, attributeFilter: ["data-bienvenida"] }, async () => {
      const paso = main.dataset.bienvenida;
      if (paso === ant) return;
      ant = paso;
      if (!movil() || !objetivo[paso]) return;
      await esperar(400); // la hoja se abre entera con el paso
      const el = vivo && main.dataset.bienvenida === paso && $(objetivo[paso]);
      const lista = el && el.closest(".parc-side__lista");
      // solo la lista: scrollIntoView también movería los contenedores de fuera y subiría toda la página
      if (lista) lista.scrollTo({ top: lista.scrollTop + el.getBoundingClientRect().top - lista.getBoundingClientRect().top - 8, behavior: quieto() ? "auto" : "smooth" });
    });
  })();
})();
