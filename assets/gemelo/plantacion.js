// Geometría de la plantación (capa Árboles, fase 7 de docs/plan-editor-finca.md). Sin dependencias:
// se usa en el editor (elementos.jsx) y se prueba con node (tests/js/test_plantacion.mjs).
//
// Todo entra y sale en [lon, lat]. Por dentro se trabaja en metros con una proyección local
// equirrectangular alrededor del primer punto (de sobra para una finca de cientos de metros).
//
//  · fila(puntos, separacion)           → árboles cada `separacion` m a lo largo de una polilínea.
//  · rellenar(anillo, entreArboles, calle) → marco de plantación dentro de un polígono: filas paralelas al
//                                          lado largo (eje principal), separadas `calle` m, con un árbol cada
//                                          `entreArboles` m; a media calle del borde para no pisar el muro.
//  · dentro(punto, anillo)               → punto en polígono.
//  · poligonoQueContiene(punto, anillos) → el primero que lo contiene (o null).

const R = 6371008.8;
export const MAX_RELLENO = 3000; // tope de árboles de un solo relleno (por si alguien pone un marco de 0,5 m)

function proyector([lon0, lat0]) {
  const k = Math.cos((lat0 * Math.PI) / 180);
  return {
    aM: ([lon, lat]) => [((lon - lon0) * Math.PI / 180) * R * k, ((lat - lat0) * Math.PI / 180) * R],
    aLL: ([x, y]) => [lon0 + ((x / (R * k)) * 180) / Math.PI, lat0 + ((y / R) * 180) / Math.PI],
  };
}

const r7 = (v) => Math.round(v * 1e7) / 1e7;
const ll = (p) => [r7(p[0]), r7(p[1])];

/** Árboles cada `separacion` m a lo largo de la polilínea (incluido el primer punto). */
export function fila(puntos, separacion) {
  if (!puntos || puntos.length < 2 || !(separacion > 0)) return [];
  const { aM, aLL } = proyector(puntos[0]);
  const m = puntos.map(aM);
  const salida = [];
  let falta = 0; // metros que faltan para el siguiente árbol
  for (let i = 1; i < m.length; i++) {
    const [ax, ay] = m[i - 1], [bx, by] = m[i];
    const largo = Math.hypot(bx - ax, by - ay);
    let t = falta;
    while (t <= largo + 1e-9) {
      salida.push(ll(aLL([ax + ((bx - ax) * t) / (largo || 1), ay + ((by - ay) * t) / (largo || 1)])));
      t += separacion;
    }
    falta = t - largo;
  }
  return salida;
}

function dentroM([x, y], anillo) {
  let c = false;
  for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i++) {
    const [xi, yi] = anillo[i], [xj, yj] = anillo[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) c = !c;
  }
  return c;
}

function distanciaBorde([x, y], anillo) {
  let d = Infinity;
  for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i++) {
    const [ax, ay] = anillo[j], [bx, by] = anillo[i];
    const dx = bx - ax, dy = by - ay, l2 = dx * dx + dy * dy || 1;
    const t = Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / l2));
    d = Math.min(d, Math.hypot(x - (ax + t * dx), y - (ay + t * dy)));
  }
  return d;
}

/** ¿El punto [lon, lat] está dentro del anillo [[lon, lat], ...]? */
export function dentro(punto, anillo) {
  if (!anillo || anillo.length < 3) return false;
  const { aM } = proyector(anillo[0]);
  return dentroM(aM(punto), anillo.map(aM));
}

/** El primer anillo que contiene el punto, o null. */
export function poligonoQueContiene(punto, anillos) {
  return (anillos || []).find((a) => dentro(punto, a)) || null;
}

/** Eje principal (dirección del lado largo) de unos puntos en metros: vector unitario [ux, uy]. */
function ejePrincipal(m) {
  const n = m.length;
  const cx = m.reduce((s, p) => s + p[0], 0) / n, cy = m.reduce((s, p) => s + p[1], 0) / n;
  let sxx = 0, syy = 0, sxy = 0;
  for (const [x, y] of m) { sxx += (x - cx) ** 2; syy += (y - cy) ** 2; sxy += (x - cx) * (y - cy); }
  const ang = 0.5 * Math.atan2(2 * sxy, sxx - syy);
  return [Math.cos(ang), Math.sin(ang)];
}

/** Marco de plantación dentro del polígono: filas paralelas al lado largo. */
export function rellenar(anillo, entreArboles, calle) {
  if (!anillo || anillo.length < 3 || !(entreArboles > 0) || !(calle > 0)) return [];
  const cerrado = anillo[0][0] === anillo[anillo.length - 1][0] && anillo[0][1] === anillo[anillo.length - 1][1];
  const ring = cerrado ? anillo.slice(0, -1) : anillo;
  const { aM, aLL } = proyector(ring[0]);
  const m = ring.map(aM);
  // densificar para que el eje principal no dependa de cuántos vértices tenga cada lado
  const denso = [];
  for (let i = 0; i < m.length; i++) {
    const a = m[i], b = m[(i + 1) % m.length];
    const pasos = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1])));
    for (let k = 0; k < pasos; k++) denso.push([a[0] + ((b[0] - a[0]) * k) / pasos, a[1] + ((b[1] - a[1]) * k) / pasos]);
  }
  const [ux, uy] = ejePrincipal(denso);
  const [vx, vy] = [-uy, ux];
  const us = m.map(([x, y]) => x * ux + y * uy), vs = m.map(([x, y]) => x * vx + y * vy);
  const [u0, u1, v0, v1] = [Math.min(...us), Math.max(...us), Math.min(...vs), Math.max(...vs)];
  const margen = Math.min(calle, entreArboles) / 2;
  const salida = [];
  // filas centradas en el ancho disponible: si solo cabe una, va por el medio
  const nFilas = Math.max(1, Math.floor((v1 - v0 - 2 * margen) / calle) + 1);
  const vIni = (v0 + v1) / 2 - ((nFilas - 1) * calle) / 2;
  for (let f = 0; f < nFilas; f++) {
    const v = vIni + f * calle;
    for (let u = u0 + margen; u <= u1 - margen + 1e-9; u += entreArboles) {
      const p = [u * ux + v * vx, u * uy + v * vy];
      if (dentroM(p, m) && distanciaBorde(p, m) >= margen * 0.8) {
        salida.push(ll(aLL(p)));
        if (salida.length >= MAX_RELLENO) return salida;
      }
    }
  }
  return salida;
}
