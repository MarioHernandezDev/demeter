// Prueba de la geometría de plantación (capa Árboles, fase 7). Sin dependencias.
// Uso (desde la raíz del repo): node tests/js/test_plantacion.mjs
import assert from 'node:assert/strict';

const { fila, rellenar, dentro, poligonoQueContiene, MAX_RELLENO } = await import('../../assets/gemelo/plantacion.js');

const R = 6371008.8;
const LAT = 36.75, LON = -3.53;
const k = Math.cos((LAT * Math.PI) / 180);
// [lon, lat] a dx, dy metros de (LON, LAT)
const en = (dx, dy) => [LON + (dx / (R * k)) * 180 / Math.PI, LAT + (dy / R) * 180 / Math.PI];
const metros = ([lon, lat]) => [((lon - LON) * Math.PI / 180) * R * k, ((lat - LAT) * Math.PI / 180) * R];
const rect = (w, h, ang = 0) => {
  const c = Math.cos(ang), s = Math.sin(ang);
  return [[-w / 2, -h / 2], [w / 2, -h / 2], [w / 2, h / 2], [-w / 2, h / 2]].map(([x, y]) => en(x * c - y * s, x * s + y * c));
};
let n = 0;
const prueba = (nombre, f) => { f(); n++; console.log('ok -', nombre); };

prueba('fila: un árbol cada 5 m, incluido el primero', () => {
  const a = fila([en(0, 0), en(20, 0)], 5);
  assert.equal(a.length, 5);
  a.forEach((p, i) => assert.ok(Math.abs(metros(p)[0] - i * 5) < 0.05));
});

prueba('fila: la separación sigue al doblar la esquina', () => {
  const a = fila([en(0, 0), en(7, 0), en(7, 7)], 5); // 14 m: árboles en 0, 5, 10
  assert.equal(a.length, 3);
  const [x, y] = metros(a[2]);
  assert.ok(Math.abs(x - 7) < 0.05 && Math.abs(y - 3) < 0.05);
});

prueba('fila: entradas inválidas', () => {
  assert.deepEqual(fila([en(0, 0)], 5), []);
  assert.deepEqual(fila([en(0, 0), en(10, 0)], 0), []);
});

prueba('rellenar: marco 6 × 4 en un rectángulo de 60 × 24 m', () => {
  const a = rellenar(rect(60, 24), 4, 6);
  // 4 filas a lo largo de 60 m (calles de 6 m en 24 m de ancho), ~15 árboles por fila
  assert.ok(a.length >= 52 && a.length <= 64, `salieron ${a.length}`);
  const ys = [...new Set(a.map((p) => Math.round(metros(p)[1])))];
  assert.equal(ys.length, 4, 'filas paralelas al lado largo');
  assert.ok(a.every((p) => dentro(p, rect(60, 24))));
});

prueba('rellenar: las filas siguen el lado largo aunque esté girado', () => {
  const ang = Math.PI / 6;
  const a = rellenar(rect(80, 8, ang), 5, 6); // bancal estrecho: una sola fila por el medio
  const ms = a.map(metros);
  const dir = Math.atan2(ms.at(-1)[1] - ms[0][1], ms.at(-1)[0] - ms[0][0]);
  assert.ok(Math.abs(Math.abs(dir) - ang) < 0.05, `dirección ${dir}`);
  assert.ok(ms.every(([x, y]) => Math.abs(-x * Math.sin(ang) + y * Math.cos(ang)) < 0.5), 'una fila centrada');
});

prueba('rellenar: nunca pasa del tope', () => {
  assert.equal(rellenar(rect(400, 400), 0.5, 0.5).length, MAX_RELLENO);
});

prueba('dentro y poligonoQueContiene', () => {
  const a = rect(20, 10), b = rect(20, 10).map(([lon, lat]) => [lon + 0.001, lat]);
  assert.ok(dentro(en(0, 0), a));
  assert.ok(!dentro(en(15, 0), a));
  assert.equal(poligonoQueContiene(en(0, 0), [b, a]), a);
  assert.equal(poligonoQueContiene(en(0, 50), [a, b]), null);
});

console.log(`\n${n} pruebas de plantación correctas`);
