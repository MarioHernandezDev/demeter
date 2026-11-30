// anim.js: motor de animación propio y mínimo para la cabina de la portada (sustituye a GSAP).
// Implementa SOLO el subconjunto que usan main.js, carousel.js y detail.js:
//   gsap.set / to / fromTo / killTweensOf / timeline, y Observer.create (arrastre con Pointer Events).
// Software libre, licencia GPL v3 o posterior, como el resto del proyecto. Sin dependencias.
//
// Propiedades animables en elementos DOM: autoAlpha, y (px), yPercent (%), scale.
// En objetos planos se animan cualquier propiedad numérica (p. ej. `estado = {pos, resp}`).

const ahora = () => performance.now();
const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));

// ---------------------------------------------------------------- eases
// cubic-bezier(x1, y1, x2, y2) como en CSS: se resuelve x(t) = p (Newton, y bisección si no converge).
export function bezier(x1, y1, x2, y2) {
  const cx = 3 * x1, bx = 3 * (x2 - x1) - cx, ax = 1 - cx - bx;
  const cy = 3 * y1, by = 3 * (y2 - y1) - cy, ay = 1 - cy - by;
  const X = (t) => ((ax * t + bx) * t + cx) * t;
  const Y = (t) => ((ay * t + by) * t + cy) * t;
  const dX = (t) => (3 * ax * t + 2 * bx) * t + cx;
  return (p) => {
    if (p <= 0) return 0;
    if (p >= 1) return 1;
    let t = p;
    for (let i = 0; i < 8; i++) { // Newton
      const e = X(t) - p;
      if (Math.abs(e) < 1e-6) return Y(t);
      const d = dX(t);
      if (Math.abs(d) < 1e-6) break;
      t -= e / d;
    }
    let a = 0, b = 1; t = p; // bisección
    for (let i = 0; i < 40; i++) {
      const e = X(t) - p;
      if (Math.abs(e) < 1e-6) break;
      if (e > 0) b = t; else a = t;
      t = (a + b) / 2;
    }
    return Y(t);
  };
}

const eases = {
  none: (p) => p, linear: (p) => p,
  'power1.out': (p) => 1 - (1 - p) ** 2,
  'power2.out': (p) => 1 - (1 - p) ** 3,
  'power2.inOut': (p) => (p < 0.5 ? 4 * p ** 3 : 1 - (-2 * p + 2) ** 3 / 2),
  'power3.out': (p) => 1 - (1 - p) ** 4,
};
const EASE_DEFECTO = 'power1.out'; // el mismo por defecto que GSAP

// Registra un ease con nombre: una función p→p o los cuatro números de un cubic-bezier.
export function registrarEase(nombre, def) {
  eases[nombre] = typeof def === 'function' ? def : bezier(...def);
}
export function obtenerEase(nombre) {
  const f = eases[nombre ?? EASE_DEFECTO];
  if (!f) { console.warn(`[anim] ease desconocido «${nombre}»`); return eases[EASE_DEFECTO]; }
  return f;
}

// ---------------------------------------------------------------- bucle compartido
const activos = new Set(); // objetos con tick(ahora) → true cuando terminan
let rafId = 0;
function bucle() {
  rafId = 0;
  const t = ahora();
  for (const a of [...activos]) if (activos.has(a) && a.tick(t)) activos.delete(a);
  if (activos.size) rafId = requestAnimationFrame(bucle);
}
function activar(a) {
  activos.add(a);
  if (!rafId) rafId = requestAnimationFrame(bucle);
}

// ---------------------------------------------------------------- objetivos y propiedades
const esDom = (t) => !!(t && typeof t === 'object' && t.style && typeof t.style === 'object');
function lista(t) {
  if (Array.isArray(t)) return t.flat();
  if (t && !esDom(t) && typeof t.length === 'number') return Array.from(t); // NodeList
  return [t];
}
const PROPS_DOM = ['autoAlpha', 'y', 'yPercent', 'scale'];
const CONTROL = new Set(['duration', 'delay', 'ease', 'stagger', 'onUpdate', 'onComplete', 'paused', 'defaults', 'clearProps']);
const soloProps = (vars) => Object.fromEntries(Object.entries(vars || {}).filter(([k]) => !CONTROL.has(k)));

// Estado de cada elemento (alfa y transform), para que un tween parta del valor actual.
const estados = new WeakMap();
function estado(el) {
  let s = estados.get(el);
  if (!s) { s = { a: undefined, y: 0, yp: 0, sc: 1, transform: false }; estados.set(el, s); }
  return s;
}
function alfaInicial(el) {
  let a = parseFloat(el.style.opacity);
  if (Number.isNaN(a) && typeof getComputedStyle === 'function') {
    try { a = parseFloat(getComputedStyle(el).opacity); } catch { /* sin estilos calculados */ }
  }
  if (Number.isNaN(a)) a = 1;
  // Oculto por CSS (visibility: hidden) cuenta como alfa 0, como hace GSAP con autoAlpha.
  if (el.style.visibility === 'hidden') return 0;
  if (typeof getComputedStyle === 'function' && !el.style.visibility) {
    try { if (getComputedStyle(el).visibility === 'hidden') return 0; } catch { /* idem */ }
  }
  return a;
}
function leer(t, k) {
  if (!esDom(t)) return t[k];
  const s = estado(t);
  if (k === 'autoAlpha') { if (s.a === undefined) s.a = alfaInicial(t); return s.a; }
  return k === 'y' ? s.y : k === 'yPercent' ? s.yp : s.sc;
}
function escribir(t, k, v) {
  if (!esDom(t)) { t[k] = v; return; }
  const s = estado(t);
  if (k === 'autoAlpha') s.a = v;
  else { s.transform = true; if (k === 'y') s.y = v; else if (k === 'yPercent') s.yp = v; else s.sc = v; }
}
const n = (v) => +v.toFixed(3);
// Vuelca el estado del elemento a su estilo en línea. Solo toca transform si se animó alguna propiedad suya
// (así `cilindro`, cuyo transform escribe carousel.js, no se pisa al animar solo su autoAlpha).
function pintarDom(el) {
  const s = estado(el);
  if (s.a !== undefined) {
    el.style.opacity = String(n(s.a));
    el.style.visibility = s.a > 0 ? 'visible' : 'hidden';
  }
  if (s.transform) el.style.transform = `translateY(${n(s.y)}px) translateY(${n(s.yp)}%) scale(${n(s.sc)})`;
}

// ---------------------------------------------------------------- Tween
// Un tween anima varios objetivos (con stagger) de unos valores `desde` a unos `hasta`.
// render(t) es una función pura del tiempo local t (s, 0 = inicio incluyendo el delay): sirve igual
// para un tween suelto y para los hijos de un timeline, hacia delante y hacia atrás.
class Tween {
  constructor(objetivos, desde, hasta, op, ease) {
    this.items = lista(objetivos).map((t, i) => ({ t, off: i * (op.stagger || 0) }));
    this.hasta = soloProps(hasta);
    this.desde = desde ? soloProps(desde) : {};
    this.duracion = op.duration ?? 0.5;
    this.delay = op.delay || 0;
    this.ease = obtenerEase(op.ease ?? ease);
    this.onUpdate = op.onUpdate; this.onComplete = op.onComplete;
    this.capturado = false;
    this.muerto = false;
    this.total = this.delay + Math.max(0, this.items.length - 1) * (op.stagger || 0) + this.duracion;
    if (desde) { this.render(-1); } // fromTo: los valores de partida se aplican ya (como GSAP)
  }
  // Los valores de partida que no se dieron explícitamente son los actuales al arrancar.
  capturar() {
    this.capturado = true;
    // `desde` común a todos los objetivos si es explícito; si no, se lee de cada uno.
    this.items.forEach((it) => {
      it.desde = {};
      it.claves = Object.keys(this.hasta).filter((k) => !esDom(it.t) || PROPS_DOM.includes(k)); // en DOM, solo las soportadas
      for (const k of it.claves) it.desde[k] = this.desde[k] ?? leer(it.t, k);
    });
  }
  render(t) {
    if (!this.capturado) {
      if (t >= this.delay || Object.keys(this.desde).length) this.capturar(); // fromTo captura ya
      else return;
    }
    for (const it of this.items) {
      const lt = t - this.delay - it.off;
      const p = this.duracion > 0 ? clamp(lt / this.duracion) : lt >= 0 ? 1 : 0;
      const e = p >= 1 ? 1 : p <= 0 ? 0 : this.ease(p);
      for (const k of it.claves) {
        const d = it.desde[k], h = this.hasta[k];
        escribir(it.t, k, e === 1 ? h : e === 0 ? d : d + (h - d) * e);
      }
      if (esDom(it.t)) pintarDom(it.t);
    }
  }
}

// Tween suelto: se alimenta del bucle compartido.
class TweenSuelto {
  constructor(tween) { this.tw = tween; this.t0 = ahora(); this.muerto = false; tweens.add(this); activar(this); }
  tick(ahoraMs) {
    if (this.muerto) return true;
    const t = (ahoraMs - this.t0) / 1000, tw = this.tw;
    const fin = t >= tw.total;
    tw.render(fin ? tw.total : t);
    if (t >= tw.delay) tw.onUpdate?.();
    if (this.muerto) return true; // onUpdate pudo matarlo
    if (fin) { this.muerto = true; tweens.delete(this); tw.onComplete?.(); return true; }
    return false;
  }
  kill() { this.muerto = true; tweens.delete(this); activos.delete(this); return this; }
}
const tweens = new Set(); // tweens sueltos vivos (para killTweensOf)

// ---------------------------------------------------------------- Timeline
class Timeline {
  constructor(vars = {}) {
    this.hijos = []; // { tw, inicio }
    this.ease = vars.defaults?.ease;
    this.cb = { onUpdate: vars.onUpdate, onComplete: undefined, onReverseComplete: undefined };
    this.tiempo = 0; this.dir = 1; this.escala = 1;
    this.corriendo = false; this.muerto = false; this.ultimo = 0;
    if (vars.onComplete) this.cb.onComplete = vars.onComplete;
    if (!vars.paused) this._arrancar();
  }
  get duracion() { return this.hijos.reduce((m, h) => Math.max(m, h.inicio + h.tw.total), 0); }
  _añadir(tw, pos) {
    const inicio = pos === undefined ? this.duracion : pos; // sin posición: al final de lo anterior
    this.hijos.push({ tw, inicio });
    if (tw.capturado) tw.render(-1); // fromTo: valores de partida ya aplicados
    return this;
  }
  to(t, vars, pos) { return this._añadir(new Tween(t, null, vars, vars, this.ease), pos); }
  fromTo(t, desde, hasta, pos) { return this._añadir(new Tween(t, desde, hasta, hasta, this.ease), pos); }
  // Pinta el instante `t` del timeline. Hacia atrás se recorren los hijos en orden inverso.
  render(t) {
    const hs = this.dir < 0 ? [...this.hijos].reverse() : this.hijos;
    for (const h of hs) h.tw.render(t - h.inicio);
  }
  _arrancar() { this.corriendo = true; this.ultimo = ahora(); activar(this); }
  play() {
    this.dir = 1;
    if (this.tiempo >= this.duracion) this.tiempo = 0; // al final, play() vuelve a empezar
    this._arrancar(); return this;
  }
  reverse() { this.dir = -1; this._arrancar(); return this; }
  timeScale(v) { if (v === undefined) return this.escala; this.escala = v; return this; }
  eventCallback(nombre, fn) { this.cb[nombre] = fn ?? undefined; return this; }
  kill() { this.muerto = true; this.corriendo = false; activos.delete(this); return this; }
  tick(ahoraMs) {
    if (this.muerto || !this.corriendo) return true;
    const dt = ((ahoraMs - this.ultimo) / 1000) * this.escala;
    this.ultimo = ahoraMs;
    const dur = this.duracion;
    this.tiempo += this.dir * dt;
    const fin = this.dir > 0 && this.tiempo >= dur, ini = this.dir < 0 && this.tiempo <= 0;
    if (fin) this.tiempo = dur; else if (ini) this.tiempo = 0;
    this.render(this.tiempo);
    this.cb.onUpdate?.();
    if (this.muerto) return true;
    if (fin || ini) {
      this.corriendo = false;
      (fin ? this.cb.onComplete : this.cb.onReverseComplete)?.();
      return !this.corriendo; // el callback pudo relanzarlo (play/reverse)
    }
    return false;
  }
}

// ---------------------------------------------------------------- API tipo gsap
export const gsap = {
  set(objetivos, vars) {
    const props = soloProps(vars);
    for (const t of lista(objetivos)) {
      for (const [k, v] of Object.entries(props)) escribir(t, k, v);
      if (esDom(t)) {
        if (vars.clearProps === 'transform') {
          const s = estado(t); s.y = 0; s.yp = 0; s.sc = 1; s.transform = false;
          t.style.transform = '';
        }
        pintarDom(t);
      }
    }
  },
  to(objetivos, vars) { return new TweenSuelto(new Tween(objetivos, null, vars, vars)); },
  fromTo(objetivos, desde, hasta) { return new TweenSuelto(new Tween(objetivos, desde, hasta, hasta)); },
  // Para los tweens sueltos de esos objetivos, sin saltar al final y sin onComplete.
  killTweensOf(objetivos) {
    const ts = new Set(lista(objetivos));
    for (const w of [...tweens]) if (w.tw.items.some((it) => ts.has(it.t))) w.kill();
  },
  timeline(vars) { return new Timeline(vars); },
};

// ---------------------------------------------------------------- Observer (arrastre)
// Observer.create({ target, dragMinimum, lockAxis, allowClicks, ignore, onDragStart, onDrag, onDragEnd }).
// Solo Pointer Events (ratón, táctil y lápiz); `type` y `tolerance` se aceptan pero no se usan.
// Con lockAxis, si el primer movimiento es más vertical que horizontal no hay arrastre y el navegador
// sigue con el scroll de la página. En táctil eso requiere `touch-action: pan-y` en el elemento
// (cabina.css ya lo tiene en .cab3); sin él el navegador cancelaría el gesto horizontal.
export const Observer = {
  create(op) {
    const { target, dragMinimum = 10, lockAxis = false, allowClicks = false, ignore } = op;
    const s = { x: 0, y: 0, startX: 0, startY: 0, velocityX: 0, velocityY: 0, deltaX: 0, deltaY: 0, event: null, isDragging: false };
    let id = null, arrastrando = false, muestras = [], timerClic = 0, quitarClic = null;

    const velocidad = () => { // px/s con las muestras de los últimos ~100 ms
      const corte = ahora() - 100;
      const m = muestras.filter((p) => p.t >= corte);
      if (m.length < 2) { s.velocityX = 0; s.velocityY = 0; return; }
      const a = m[0], b = m[m.length - 1], dt = (b.t - a.t) / 1000;
      s.velocityX = dt > 0 ? (b.x - a.x) / dt : 0;
      s.velocityY = dt > 0 ? (b.y - a.y) / dt : 0;
    };
    const soltarListeners = () => {
      removeEventListener('pointermove', alMover);
      removeEventListener('pointerup', alSoltar);
      removeEventListener('pointercancel', alSoltar);
    };
    // Tras un arrastre, el clic que sigue al pointerup se cancela (una sola vez).
    const tragarClic = () => {
      const h = (e) => { e.preventDefault(); e.stopPropagation(); quitar(); };
      const quitar = () => { removeEventListener('click', h, true); clearTimeout(timerClic); quitarClic = null; };
      quitarClic?.();
      addEventListener('click', h, true);
      quitarClic = quitar;
      timerClic = setTimeout(quitar, 60); // si no llega ningún clic, no se queda el listener
    };

    function alPulsar(e) {
      if (id !== null) return; // un solo puntero a la vez
      if (e.pointerType === 'mouse' && e.button !== 0) return;
      if (ignore && e.target?.closest?.(ignore)) return;
      id = e.pointerId; arrastrando = false;
      s.startX = s.x = e.clientX; s.startY = s.y = e.clientY; s.deltaX = s.deltaY = 0;
      s.velocityX = s.velocityY = 0; s.event = e;
      muestras = [{ t: ahora(), x: s.x, y: s.y }];
      addEventListener('pointermove', alMover);
      addEventListener('pointerup', alSoltar);
      addEventListener('pointercancel', alSoltar);
    }
    function alMover(e) {
      if (e.pointerId !== id) return;
      const dx = e.clientX - s.startX, dy = e.clientY - s.startY;
      s.deltaX = e.clientX - s.x; s.deltaY = e.clientY - s.y;
      s.x = e.clientX; s.y = e.clientY; s.event = e;
      muestras.push({ t: ahora(), x: s.x, y: s.y });
      if (muestras.length > 30) muestras.shift();
      if (!arrastrando) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) < dragMinimum) return;
        if (lockAxis && Math.abs(dy) > Math.abs(dx)) { id = null; soltarListeners(); return; } // vertical: scroll de la página
        arrastrando = true; s.isDragging = true;
        try { target.setPointerCapture?.(e.pointerId); } catch { /* el puntero ya no existe */ }
        op.onDragStart?.(s);
      }
      velocidad();
      op.onDrag?.(s);
    }
    function alSoltar(e) {
      if (e.pointerId !== id) return;
      s.event = e;
      const fueArrastre = arrastrando;
      if (fueArrastre) { // la velocidad se mide hasta el instante de soltar
        if (e.type === 'pointerup') { s.x = e.clientX; s.y = e.clientY; }
        muestras.push({ t: ahora(), x: s.x, y: s.y });
        velocidad();
      }
      try { target.releasePointerCapture?.(id); } catch { /* idem */ }
      id = null; arrastrando = false; s.isDragging = false;
      soltarListeners();
      if (fueArrastre) {
        if (allowClicks && e.type === 'pointerup') tragarClic();
        op.onDragEnd?.(s);
      }
    }
    target.addEventListener('pointerdown', alPulsar);

    return {
      kill() {
        target.removeEventListener('pointerdown', alPulsar);
        soltarListeners();
        quitarClic?.();
        if (id !== null) { try { target.releasePointerCapture?.(id); } catch { /* idem */ } }
        id = null; arrastrando = false;
      },
    };
  },
};
