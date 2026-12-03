// Demeter · /ajustes · arrastre de los extremos de la banda del margen (C5, issue #32).
//
// Los campos «Mínimo» y «Máximo» son la fuente de verdad: este script solo los rellena. Al arrastrar, la banda se mueve
// en el momento (variables CSS) y, al soltar, el valor se escribe en el <input> y se avisa a Reflex con un evento
// «input» (el truco del setter nativo, porque React ignora un `input.value = …` a secas). Con el teclado, las flechas
// del extremo (con foco) suben o bajan el valor: un paso, o diez con Mayús.
//
// Cada carril (.aj-carril) trae en data-*: el sensor, el rango que dibuja (d0 … d1) y el paso. Se registra una sola vez
// por pestaña (delegación de eventos en document), así que sobrevive a que Reflex vuelva a pintar la página.

if (!window.__ajMargenes) {
  window.__ajMargenes = true;

  const campo = (sensor, lado) => document.getElementById(`aj-${lado}-${sensor}`);

  // «12,5» o «12.5» → 12.5; vacío → null (sin límite)
  const leer = (el) => {
    const t = (el?.value ?? '').trim().replace(',', '.');
    const n = t === '' ? null : Number(t);
    return Number.isFinite(n) ? n : null;
  };

  // un número con los decimales que pide el paso y coma decimal, como en el resto de la app
  const texto = (v, paso) => {
    const dec = Math.max(0, Math.round(-Math.log10(paso)));
    const t = v.toFixed(dec);
    return (t.includes('.') ? t.replace(/0+$/, '').replace(/\.$/, '') : t).replace('.', ',');
  };

  const poner = (el, valor) => {
    if (!el) return;
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, valor);
    el.dispatchEvent(new Event('input', { bubbles: true }));
  };

  // Los datos del carril de una asa: rango, paso y los dos campos
  const contexto = (asa) => {
    const carril = asa.closest('.aj-carril');
    if (!carril) return null;
    const sensor = carril.dataset.sensor;
    return {
      carril, sensor, lado: asa.dataset.lado,
      d0: Number(carril.dataset.d0), d1: Number(carril.dataset.d1), paso: Number(carril.dataset.paso) || 1,
      min: campo(sensor, 'min'), max: campo(sensor, 'max'),
    };
  };

  // Ajusta un valor al paso y lo mantiene dentro de la barra y a un paso del otro extremo
  const limitar = (c, v) => {
    v = Math.round(v / c.paso) * c.paso;
    if (c.lado === 'min') {
      const otro = leer(c.max);
      v = Math.min(v, otro !== null ? otro - c.paso : c.d1);
      v = Math.max(v, c.d0);
    } else {
      const otro = leer(c.min);
      v = Math.max(v, otro !== null ? otro + c.paso : c.d0);
      v = Math.min(v, c.d1);
    }
    return Number(v.toFixed(6));
  };

  const pct = (c, v) => Math.max(0, Math.min(100, (100 * (v - c.d0)) / (c.d1 - c.d0)));

  // Mueve la banda sin esperar al servidor (al soltar, Reflex pone los mismos valores)
  const pintar = (c, asa, v) => {
    const p = pct(c, v).toFixed(2);
    c.carril.style.setProperty(c.lado === 'min' ? '--b0' : '--b1', p);
    asa.style.setProperty('--x', p);
    asa.dataset.val = texto(v, c.paso);
  };

  let arrastre = null;

  document.addEventListener('pointerdown', (e) => {
    const asa = e.target.closest?.('.aj-asa');
    if (!asa || e.button > 0) return;
    const c = contexto(asa);
    if (!c) return;
    e.preventDefault();
    asa.setPointerCapture(e.pointerId);
    asa.focus({ preventScroll: true });
    c.carril.classList.add('is-arrastrando');
    asa.classList.add('is-activa');
    arrastre = { asa, c, valor: null };
  });

  document.addEventListener('pointermove', (e) => {
    if (!arrastre) return;
    const { asa, c } = arrastre;
    const r = c.carril.getBoundingClientRect();
    const v = limitar(c, c.d0 + ((e.clientX - r.left) / r.width) * (c.d1 - c.d0));
    arrastre.valor = v;
    pintar(c, asa, v);
  });

  const soltar = () => {
    if (!arrastre) return;
    const { asa, c, valor } = arrastre;
    arrastre = null;
    c.carril.classList.remove('is-arrastrando');
    asa.classList.remove('is-activa');
    if (valor !== null) poner(c.lado === 'min' ? c.min : c.max, texto(valor, c.paso));
  };
  document.addEventListener('pointerup', soltar);
  document.addEventListener('pointercancel', soltar);

  // Teclado: ← ↓ bajan, → ↑ suben; Inicio y Fin llevan el extremo al borde de la barra
  document.addEventListener('keydown', (e) => {
    const asa = e.target.closest?.('.aj-asa');
    if (!asa) return;
    const c = contexto(asa);
    if (!c) return;
    const campoLado = c.lado === 'min' ? c.min : c.max;
    const actual = leer(campoLado);
    const base = actual !== null ? actual : c.lado === 'min' ? c.d0 : c.d1;
    const salto = c.paso * (e.shiftKey ? 10 : 1);
    let v = null;
    if (e.key === 'ArrowRight' || e.key === 'ArrowUp') v = base + salto;
    else if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') v = base - salto;
    else if (e.key === 'Home') v = c.d0;
    else if (e.key === 'End') v = c.d1;
    if (v === null) return;
    e.preventDefault();
    poner(campoLado, texto(limitar(c, v), c.paso));
  });
}

// Aviso al salir con cambios sin guardar (#172): la barra de abajo lleva data-aj-pendientes mientras los hay.
if (!window.__ajAvisoSalida) {
  window.__ajAvisoSalida = true;
  window.addEventListener('beforeunload', (e) => {
    if (!document.querySelector('[data-aj-pendientes]')) return;
    e.preventDefault();
    e.returnValue = '';
  });
}
