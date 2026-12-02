// Desplazamiento del mapa al llevar el ratón al borde mientras se dibuja (lo usa dibujo.jsx).
const BORDE_PX = 56; // franja junto al borde que empuja el mapa
const VELOCIDAD_PX = 14; // por fotograma, en el mismo borde

/** Lo que hay que desplazar (px por fotograma) con el ratón en (x, y) de un mapa ancho×alto. */
export function empuje(x, y, ancho, alto, borde = BORDE_PX, vel = VELOCIDAD_PX) {
  const eje = (p, lado) => (p < borde ? -(borde - p) / borde : p > lado - borde ? (p - (lado - borde)) / borde : 0);
  const dx = eje(x, ancho);
  const dy = eje(y, alto);
  return [Math.round(Math.max(-1, Math.min(1, dx)) * vel), Math.round(Math.max(-1, Math.min(1, dy)) * vel)];
}
