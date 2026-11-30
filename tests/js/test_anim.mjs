// Prueba de anim.js sin dependencias: rAF y performance simulados + DOM falso mínimo.
// Uso (desde la raíz del repo): node tests/js/test_anim.mjs
import assert from 'node:assert/strict';

// ---- reloj y rAF falsos (16 ms por frame)
let reloj = 0, cola = [];
globalThis.performance = { now: () => reloj };
globalThis.requestAnimationFrame = (f) => { cola.push(f); return cola.length; };
function avanzar(seg) {
  const fin = reloj + seg * 1000;
  while (reloj < fin - 1e-9) {
    reloj = Math.min(reloj + 16, fin);
    const fs = cola; cola = [];
    fs.forEach((f) => f(reloj));
  }
}
const falso = () => ({ style: {}, offsetHeight: 100, getBoundingClientRect: () => ({ height: 100 }) });
const cerca = (a, b, m = 1e-3) => assert.ok(Math.abs(a - b) <= m, `${a} != ${b}`);

const { gsap, Observer, registrarEase, obtenerEase, bezier } = await import('../../assets/proto/cabina/anim.js');
registrarEase('cabina', [0.16, 1, 0.3, 1]);
let hechos = 0;
const prueba = (nombre, f) => { f(); hechos++; console.log('ok -', nombre); };

prueba('to() sobre objeto plano llega al final y onComplete una vez', () => {
  const o = { pos: 0 }; let c = 0, u = 0;
  gsap.to(o, { pos: 5, duration: 1, ease: 'none', onUpdate: () => u++, onComplete: () => c++ });
  avanzar(0.5); cerca(o.pos, 2.5, 0.1); assert.equal(c, 0);
  avanzar(1); assert.equal(o.pos, 5); assert.equal(c, 1); assert.ok(u > 10);
  avanzar(1); assert.equal(c, 1);
});

prueba('kill() no llama onComplete ni salta al final', () => {
  const o = { v: 0 }; let c = 0;
  const t = gsap.to(o, { v: 10, duration: 1, ease: 'none', onComplete: () => c++ });
  avanzar(0.4); t.kill(); const v = o.v; avanzar(2);
  assert.equal(c, 0); assert.equal(o.v, v); assert.ok(v < 10);
});

prueba('killTweensOf para tweens de esos elementos', () => {
  const a = falso(), b = falso(); let c = 0;
  gsap.to([a, b], { autoAlpha: 0, duration: 1, onComplete: () => c++ });
  avanzar(0.3); gsap.killTweensOf([a]); avanzar(2);
  assert.equal(c, 0);
});

prueba('fromTo con stagger y delay; autoAlpha controla visibility', () => {
  const a = falso(), b = falso();
  gsap.fromTo([a, b], { y: 20, autoAlpha: 0 }, { y: 0, autoAlpha: 1, duration: 1, delay: 0.5, stagger: 0.5, ease: 'none' });
  assert.equal(a.style.visibility, 'hidden'); assert.equal(a.style.opacity, '0'); // from inmediato
  assert.match(a.style.transform, /translateY\(20px\)/);
  avanzar(0.4); assert.equal(a.style.visibility, 'hidden');
  avanzar(0.6); // t=1.0: a va por la mitad, b aún no empieza
  cerca(parseFloat(a.style.opacity), 0.5, 0.05); assert.equal(a.style.visibility, 'visible');
  assert.equal(b.style.visibility, 'hidden');
  avanzar(1.5); // t=2.5: ambos terminados (total = 0.5+0.5+1 = 2)
  assert.equal(a.style.opacity, '1'); assert.equal(b.style.opacity, '1');
  assert.match(b.style.transform, /translateY\(0px\) translateY\(0%\) scale\(1\)/);
});

prueba('to() en DOM parte del valor actual; set autoAlpha 0 → hidden; clearProps', () => {
  const e = falso();
  gsap.set(e, { autoAlpha: 0 }); assert.equal(e.style.visibility, 'hidden');
  gsap.to(e, { yPercent: -15, scale: 1.08, duration: 1, ease: 'none' }); avanzar(2);
  assert.match(e.style.transform, /translateY\(-15%\) scale\(1\.08\)/);
  assert.equal(e.style.visibility, 'hidden'); // no se tocó autoAlpha
  gsap.set(e, { clearProps: 'transform' }); assert.equal(e.style.transform, '');
  gsap.to(e, { y: 10, duration: 0.1 }); avanzar(1);
  assert.match(e.style.transform, /translateY\(10px\) translateY\(0%\) scale\(1\)/); // estado reiniciado
});

prueba('solo autoAlpha no toca el transform inline', () => {
  const e = falso(); e.style.transform = 'translateZ(5px)';
  gsap.fromTo(e, { autoAlpha: 0 }, { autoAlpha: 1, duration: 0.3 }); avanzar(1);
  assert.equal(e.style.transform, 'translateZ(5px)'); assert.equal(e.style.visibility, 'visible');
});

prueba('timeline secuencial, posiciones absolutas, reverse, timeScale', () => {
  const a = falso(), b = falso(), o = { x: 0 };
  let upd = 0, comp = 0, rev = 0;
  const tl = gsap.timeline({ paused: true, onUpdate: () => upd++, defaults: { ease: 'none' } })
    .to(o, { x: 10, duration: 1 })          // 0 → 1
    .to(o, { x: 0, duration: 1 })           // secuencial: 1 → 2
    .fromTo(a, { autoAlpha: 0, y: 16 }, { autoAlpha: 1, y: 0, duration: 1 }, 0.5) // absoluto 0.5 → 1.5
    .to(b, { yPercent: 130, duration: 0.5 }, 1.5); // absoluto 1.5 → 2
  assert.equal(a.style.visibility, 'hidden'); // from aplicado al crear
  avanzar(1); assert.equal(o.x, 0); // en pausa no avanza
  assert.equal(tl.timeScale(1), tl);
  tl.eventCallback('onComplete', () => comp++);
  tl.play();
  avanzar(1); cerca(o.x, 10, 0.3);
  cerca(parseFloat(a.style.opacity), 0.5, 0.05); // a empezó en 0.5, t=1 → 0.5
  avanzar(1.5); assert.equal(comp, 1); cerca(o.x, 0, 1e-6);
  assert.equal(a.style.opacity, '1'); assert.match(b.style.transform, /translateY\(130%\)/);
  assert.ok(upd > 5);
  // reverse completo, con timeScale 2 (dura 1 s)
  tl.eventCallback('onReverseComplete', () => rev++);
  tl.timeScale(2).reverse();
  avanzar(0.5); assert.equal(rev, 0);
  avanzar(0.7);
  assert.equal(rev, 1); assert.equal(comp, 1);
  assert.equal(a.style.opacity, '0'); assert.equal(a.style.visibility, 'hidden');
  assert.match(a.style.transform, /translateY\(16px\)/);
  assert.match(b.style.transform, /translateY\(0px\) translateY\(0%\)/); // vuelve al from capturado
  cerca(o.x, 0, 1e-6);
  // de nuevo hacia delante, y reverse a mitad
  tl.eventCallback('onComplete', null).timeScale(1).play(); avanzar(0.75);
  tl.reverse(); avanzar(2); assert.equal(rev, 2); assert.equal(a.style.opacity, '0');
});

prueba('timeline no pausado arranca solo; kill() no dispara callbacks', () => {
  const o = { r: 0 }; let c = 0, c2 = 0;
  gsap.timeline({ onUpdate: () => {} }).to(o, { r: 1, duration: 0.5, ease: 'none' }).eventCallback('onComplete', () => c++);
  avanzar(1); assert.equal(o.r, 1); assert.equal(c, 1);
  const t2 = gsap.timeline().to(o, { r: 5, duration: 1 }).eventCallback('onComplete', () => c2++);
  avanzar(0.3); t2.kill(); avanzar(2); assert.equal(c2, 0);
});

prueba('eases: potencias y cubic-bezier «cabina»', () => {
  const f = obtenerEase('cabina');
  cerca(f(0), 0, 1e-9); cerca(f(1), 1, 1e-9); assert.ok(f(0.5) > 0.9, `f(0.5)=${f(0.5)}`);
  for (let i = 1; i <= 20; i++) assert.ok(f(i / 20) >= f((i - 1) / 20) - 1e-9); // monótona
  cerca(bezier(0.25, 0.1, 0.25, 1)(0.5), 0.8024, 2e-3); // «ease» de CSS
  cerca(obtenerEase('power1.out')(0.5), 0.75); cerca(obtenerEase('power2.out')(0.5), 0.875);
  cerca(obtenerEase('power3.out')(0.5), 0.9375); cerca(obtenerEase('power2.inOut')(0.25), 0.0625);
  cerca(obtenerEase(undefined)(0.5), 0.75); // por defecto power1.out
  // y se usa de verdad en un tween
  const o = { v: 0 }; gsap.to(o, { v: 1, duration: 1, ease: 'cabina' }); avanzar(0.5); assert.ok(o.v > 0.9);
});

prueba('Observer.create existe y devuelve kill() (sin DOM, solo registro/limpieza)', () => {
  const llamadas = [];
  const obj = { addEventListener: (t) => llamadas.push('+' + t), removeEventListener: (t) => llamadas.push('-' + t) };
  globalThis.addEventListener = () => {}; globalThis.removeEventListener = () => {};
  const ob = Observer.create({ target: obj, dragMinimum: 6, lockAxis: true });
  ob.kill(); assert.deepEqual(llamadas, ['+pointerdown', '-pointerdown']);
});

console.log(`\n${hechos} pruebas correctas`);
