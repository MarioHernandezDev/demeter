// Modelos 3D minimalistas del gemelo digital (editor de la finca, fase 6 de docs/plan-editor-finca.md).
//
// Todo se hace en código con three.js, sin ficheros glTF ni texturas: formas geométricas sencillas,
// sombreado plano (flatShading) y una paleta corta. Las mismas piezas las usan el editor, el asistente
// y el centro de mando, así la finca se ve igual en todas partes.
//
// Coordenadas de la escena: x = este, z = sur (como la malla del visor), y = altura en metros. Cada
// función recibe ya las posiciones en la escena; quien llama pone la cota del terreno.
//
//  · arboles(lista)        → árboles con InstancedMesh (miles sin perder fluidez): tronco + copa low-poly.
//  · invernadero(anillo…)  → paredes translúcidas extruidas + cubierta (a dos aguas, en arcos o plana).
//  · sensor(tipo)          → poste fino + cabeza del color del tipo.
//  · deposito(radio…)      → cilindro con el agua hasta su nivel.
//  · tuberia(puntos…)      → tubo fino azul a ras de suelo.
//  · liberar(objeto)       → suelta geometrías y materiales.
import * as THREE from "three";

export const PALETA = {
  tronco: 0x7a5a3c,
  copa: { aguacate: 0x2f6b2a, mango: 0x3f8a2e, chirimoya: 0x5f9a3a, olivo: 0x7d9468, almendro: 0x8fae5a, cítricos: 0x3c7f34, defecto: 0x4a7d36 },
  invernadero: 0xf4f7f6,
  arista: 0x9aa5a8,
  agua: 0x3d86a8,
  deposito: 0xd9dedc,
  tuberia: { principal: 0x2f6f91, lateral: 0x5aa7c9 },
  sensor: { humedad_suelo: 0x3d86a8, temperatura: 0xd2a033, humedad_ambiente: 0x7fb6c9, luminosidad: 0xf2b134, nivel_deposito: 0x2f6f91, defecto: 0x8a9499 },
  poste: 0x56626a,
  camino: 0xc9b48e,
  muro: 0xdbd1bd, // como el dibujito del catálogo
  zona: { arboles: 0x6fcf5a, cultivo: 0xe0b84a, invernadero: 0xbcd7e6, defecto: 0xe0b84a }, // como TIPOS_ZONA
};

// Altura típica (m) de cada cultivo: el tamaño del árbol cuando no se ha dicho otro.
export const ALTURA_CULTIVO = { aguacate: 5, mango: 4.5, chirimoya: 4, olivo: 4, almendro: 4, cítricos: 3.5, defecto: 4 };

const mat = (color, extra = {}) => new THREE.MeshLambertMaterial({ color, flatShading: true, ...extra });

// pseudoaleatorio estable por posición: el mismo árbol siempre con el mismo giro y tamaño
function azar(x, z) {
  const s = Math.sin(x * 12.9898 + z * 78.233) * 43758.5453;
  return s - Math.floor(s);
}

/** Árboles: [{x, y, z, cultivo, altura}] → Group con dos InstancedMesh (troncos y copas). */
export function arboles(lista) {
  const grupo = new THREE.Group();
  grupo.name = "arboles";
  if (!lista.length) return grupo;
  const tronco = new THREE.CylinderGeometry(0.12, 0.18, 1, 6).translate(0, 0.5, 0);
  const copa = new THREE.IcosahedronGeometry(1, 0);
  const troncos = new THREE.InstancedMesh(tronco, mat(PALETA.tronco), lista.length);
  const copas = new THREE.InstancedMesh(copa, mat(0xffffff), lista.length);
  const m = new THREE.Matrix4(), q = new THREE.Quaternion(), s = new THREE.Vector3(), p = new THREE.Vector3();
  const color = new THREE.Color();
  lista.forEach((a, i) => {
    const h = a.altura || ALTURA_CULTIVO[a.cultivo] || ALTURA_CULTIVO.defecto;
    const r = azar(a.x, a.z);
    const k = 0.88 + r * 0.24; // ±12 % de tamaño: que no parezcan clonados
    const fuste = h * 0.32 * k;
    const radio = h * 0.36 * k;
    q.setFromAxisAngle(new THREE.Vector3(0, 1, 0), r * Math.PI * 2);
    troncos.setMatrixAt(i, m.compose(p.set(a.x, a.y, a.z), q, s.set(1, fuste, 1)));
    copas.setMatrixAt(i, m.compose(p.set(a.x, a.y + fuste + radio * 0.7, a.z), q, s.set(radio, radio * 0.85, radio)));
    color.setHex(PALETA.copa[a.cultivo] ?? PALETA.copa.defecto).offsetHSL(0, 0, (r - 0.5) * 0.06);
    copas.setColorAt(i, color);
  });
  troncos.instanceMatrix.needsUpdate = true;
  copas.instanceMatrix.needsUpdate = true;
  if (copas.instanceColor) copas.instanceColor.needsUpdate = true;
  grupo.add(troncos, copas);
  return grupo;
}

/** Invernadero: anillo [[x, z], ...] (sin repetir el primero), cota base, altura a la cumbrera y tipo. */
export function invernadero(anillo, base, altura = 4, tipo = "multitunel") {
  const grupo = new THREE.Group();
  grupo.name = "invernadero";
  const forma = new THREE.Shape(anillo.map(([x, z]) => new THREE.Vector2(x, -z)));
  const pared = tipo === "plano" ? altura : altura * 0.72;
  const paredes = new THREE.ExtrudeGeometry(forma, { depth: pared, bevelEnabled: false }).rotateX(-Math.PI / 2);
  const vidrio = mat(PALETA.invernadero, { transparent: true, opacity: 0.55, side: THREE.DoubleSide, depthWrite: false });
  const caja = new THREE.Mesh(paredes, vidrio);
  caja.position.y = base;
  grupo.add(caja);
  grupo.add(new THREE.LineSegments(new THREE.EdgesGeometry(paredes, 20).translate(0, base, 0),
    new THREE.LineBasicMaterial({ color: PALETA.arista })));
  if (tipo !== "plano") {
    // cubierta: el polígono «inflado» hacia arriba hasta la cumbrera (aproximación ligera y barata)
    const techo = new THREE.ShapeGeometry(forma, 1).rotateX(-Math.PI / 2);
    const pos = techo.attributes.position;
    const c = new THREE.Vector3();
    new THREE.Box3().setFromBufferAttribute(pos).getCenter(c);
    const lejos = Math.max(...anillo.map(([x, z]) => Math.hypot(x - c.x, z - c.z))) || 1;
    for (let i = 0; i < pos.count; i++) {
      const d = Math.hypot(pos.getX(i) - c.x, pos.getZ(i) - c.z) / lejos;
      const subida = tipo === "multitunel" ? Math.cos(d * Math.PI / 2) : 1 - d;
      pos.setY(i, pared + (altura - pared) * Math.max(0, subida));
    }
    techo.computeVertexNormals();
    const cubierta = new THREE.Mesh(techo, vidrio.clone());
    cubierta.position.y = base;
    grupo.add(cubierta);
  }
  return grupo;
}

/** Sensor: poste de 1,2 m y cabeza del color del tipo. */
export function sensor(tipo = "defecto") {
  const grupo = new THREE.Group();
  grupo.name = "sensor";
  const poste = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 1.2, 6).translate(0, 0.6, 0), mat(PALETA.poste));
  const cabeza = new THREE.Mesh(new THREE.IcosahedronGeometry(0.14, 1), mat(PALETA.sensor[tipo] ?? PALETA.sensor.defecto));
  cabeza.position.y = 1.28;
  grupo.add(poste, cabeza);
  return grupo;
}

/** Depósito: cilindro claro con el agua hasta ``nivel`` (0–1). */
export function deposito(radio = 3, alto = 2.5, nivel = 0.6) {
  const grupo = new THREE.Group();
  grupo.name = "deposito";
  const pared = new THREE.Mesh(new THREE.CylinderGeometry(radio, radio, alto, 20, 1, true).translate(0, alto / 2, 0),
    mat(PALETA.deposito, { side: THREE.DoubleSide, transparent: true, opacity: 0.7 }));
  const agua = new THREE.Mesh(new THREE.CylinderGeometry(radio * 0.97, radio * 0.97, Math.max(0.02, alto * nivel), 20).translate(0, (alto * nivel) / 2, 0),
    mat(PALETA.agua));
  grupo.add(pared, agua);
  return grupo;
}

/** Tubería: puntos [[x, y, z], ...] ya a ras de suelo. */
export function tuberia(puntos, tipo = "lateral") {
  const grosor = tipo === "principal" ? 0.3 : 0.15; // más gruesa que la real (9 cm): si no, no se ve a escala de finca
  const camino = new THREE.CurvePath();
  for (let i = 1; i < puntos.length; i++) {
    camino.add(new THREE.LineCurve3(new THREE.Vector3(...puntos[i - 1]), new THREE.Vector3(...puntos[i])));
  }
  const tramos = Math.max(2, (puntos.length - 1) * 4);
  const tubo = new THREE.Mesh(new THREE.TubeGeometry(camino, tramos, grosor, 5, false), mat(PALETA.tuberia[tipo] ?? PALETA.tuberia.lateral));
  tubo.name = "tuberia";
  return tubo;
}

/** Camino: puntos [[x, y, z], ...] a ras de suelo; una losa de ``ancho`` m por tramo. */
export function camino(puntos, ancho = 2.5) {
  const grupo = new THREE.Group();
  grupo.name = "camino";
  const m = mat(PALETA.camino);
  for (let i = 1; i < puntos.length; i++) {
    const [x1, y1, z1] = puntos[i - 1], [x2, y2, z2] = puntos[i];
    const largo = Math.hypot(x2 - x1, z2 - z1);
    if (largo < 0.01) continue;
    const losa = new THREE.Mesh(new THREE.BoxGeometry(largo + ancho * 0.5, 0.06, ancho), m);
    losa.position.set((x1 + x2) / 2, (y1 + y2) / 2 + 0.04, (z1 + z2) / 2);
    losa.rotation.y = -Math.atan2(z2 - z1, x2 - x1);
    grupo.add(losa);
  }
  return grupo;
}

/** Muro: tapia baja de piedra a lo largo de los puntos [[x, y, z], ...] (en el editor marca dónde va el escalón). */
export function muro(puntos, alto = 0.6, grueso = 0.35) {
  const grupo = new THREE.Group();
  grupo.name = "muro";
  const m = mat(PALETA.muro);
  for (let i = 1; i < puntos.length; i++) {
    const [x1, y1, z1] = puntos[i - 1], [x2, y2, z2] = puntos[i];
    const largo = Math.hypot(x2 - x1, z2 - z1);
    if (largo < 0.01) continue;
    const tramo = new THREE.Mesh(new THREE.BoxGeometry(largo + grueso, alto, grueso), m);
    tramo.position.set((x1 + x2) / 2, Math.max(y1, y2) + alto / 2, (z1 + z2) / 2);
    tramo.rotation.y = -Math.atan2(z2 - z1, x2 - x1);
    grupo.add(tramo);
  }
  return grupo;
}

/** Zona de cultivo: lámina translúcida sobre el anillo [[x, z], ...] a la cota ``y``, con su borde. */
export function zona(anillo, y, tipo = "cultivo") {
  const color = PALETA.zona[tipo] ?? PALETA.zona.defecto;
  const forma = new THREE.Shape(anillo.map(([x, z]) => new THREE.Vector2(x, -z)));
  const lamina = new THREE.Mesh(new THREE.ShapeGeometry(forma).rotateX(-Math.PI / 2),
    new THREE.MeshBasicMaterial({ color, transparent: true, opacity: 0.35, side: THREE.DoubleSide, depthWrite: false }));
  const borde = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(anillo.map(([x, z]) => new THREE.Vector3(x, 0, z))),
    new THREE.LineBasicMaterial({ color }));
  const grupo = new THREE.Group();
  grupo.name = "zona";
  grupo.add(lamina, borde);
  grupo.position.y = y;
  return grupo;
}

/** Suelta de memoria todo lo que cuelga de ``objeto``. */
export function liberar(objeto) {
  objeto.traverse((o) => {
    o.geometry?.dispose?.();
    const ms = Array.isArray(o.material) ? o.material : o.material ? [o.material] : [];
    ms.forEach((x) => x.dispose());
  });
}
