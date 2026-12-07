// Visor 3D del gemelo digital (paso «Gemelo 3D» del asistente, fase 4 de docs/plan-gemelo-digital.md).
// Componente React con three.js, registrado en Reflex desde demeter/components/gemelo3d.py.
//
//  · Pide a la API la escena ya calculada (GET /api/parcels/{id}/gemelo/escena: superficie
//    escalonada, qué bancal es cada nodo, qué nodos son de la finca) y la ortofoto de la misma caja
//    (GET …/gemelo/ortofoto), con el token del usuario. Cada vez que sube `version` las vuelve a pedir.
//  · Malla: rejilla UTM con la ortofoto como textura. Plataformas planas, muros verticales (con un
//    tono de piedra) y, fuera de la finca, el relieve real algo apagado.
//  · Tocar un bancal lo elige: tarjeta con su superficie y su cota, ±10 cm (también con ↑/↓) y
//    «Volver a la automática». Los cambios se ven al momento y se avisan con onAlturas para guardarlos.
//  · «Relieve ×2» exagera la altura para leer mejor las fincas suaves. Respeta «reducir movimiento».
//  · modo="panel" (el centro de /dashboard): solo mirar. Maqueta de líneas sobre fondo transparente
//    (solo la finca, con los cantos de muros y bancales). `capa`: "color" (ortofoto, color real), "colores"
//    (suelo verde liso y muros de piedra) o "bn" (blanco y negro, maqueta de líneas). Los sensores
//    (`sensores`: [{id, nombre, valor, clase, lon, lat}]) flotan como etiquetas; pulsar una avisa con
//    onSensor(id). No se tocan cotas.
//  · Objetos de la finca (fase 6, modelos3d.js): árboles, invernaderos, tuberías y postes de sensores sobre
//    la cota del terreno. `objetos` los manda el editor; sin él se piden los guardados (GET …/elementos).
//    También zonas de cultivo (`zone`), caminos (`path`) y depósitos (`tank`, Point con capacity_l).
//  · Con onSuelo («Editar finca», fase 3 del editor de fincas): tocar el terreno avisa con onSuelo({lon, lat})
//    en vez de elegir un bancal. `colocar` pone el cursor de colocar y `marca` [lon, lat] señala el elegido.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import * as modelos from "./modelos3d.js";

const PASO_CM = 0.1;
const PIEDRA = [0.86, 0.82, 0.74];
const ELEGIDO = [1.0, 0.86, 0.42];

// icono de pila casi vacía para la etiqueta del sensor con batería baja (acompaña al texto, no lo sustituye)
const Pila = () => (
  <svg viewBox="0 0 16 14" aria-hidden="true"><rect x="1" y="3" width="11" height="8" rx="1.5" /><path d="M14 6v2" /><rect x="3" y="5" width="2" height="4" /></svg>
);

function b64(s, Tipo) {
  const bin = atob(s);
  const u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  return new Tipo(u8.buffer);
}

// WGS84 → UTM (ETRS89 ≈ WGS84 para esto), huso del EPSG 258xx de la escena.
function aUtm(lon, lat, epsg) {
  const huso = epsg > 25800 && epsg < 25861 ? epsg - 25800 : 30;
  const a = 6378137, f = 1 / 298.257223563, k0 = 0.9996;
  const e2 = f * (2 - f), ep2 = e2 / (1 - e2);
  const fi = (lat * Math.PI) / 180, l0 = (((huso - 1) * 6 - 180 + 3) * Math.PI) / 180;
  const N = a / Math.sqrt(1 - e2 * Math.sin(fi) ** 2);
  const T = Math.tan(fi) ** 2, C = ep2 * Math.cos(fi) ** 2, A = Math.cos(fi) * ((lon * Math.PI) / 180 - l0);
  const M = a * ((1 - e2 / 4 - (3 * e2 ** 2) / 64 - (5 * e2 ** 3) / 256) * fi
    - ((3 * e2) / 8 + (3 * e2 ** 2) / 32 + (45 * e2 ** 3) / 1024) * Math.sin(2 * fi)
    + ((15 * e2 ** 2) / 256 + (45 * e2 ** 3) / 1024) * Math.sin(4 * fi)
    - ((35 * e2 ** 3) / 3072) * Math.sin(6 * fi));
  const x = k0 * N * (A + ((1 - T + C) * A ** 3) / 6 + ((5 - 18 * T + T ** 2 + 72 * C - 58 * ep2) * A ** 5) / 120) + 500000;
  const y = k0 * (M + N * Math.tan(fi) * (A ** 2 / 2 + ((5 - T + 9 * C + 4 * C ** 2) * A ** 4) / 24
    + ((61 - 58 * T + T ** 2 + 600 * C - 330 * ep2) * A ** 6) / 720));
  return [x, y];
}

// UTM → [lon, lat]: se itera aUtm (Newton con la escala local), centímetros en 4 pasadas.
function deUtm(x, y, epsg) {
  const huso = epsg > 25800 && epsg < 25861 ? epsg - 25800 : 30;
  let lon = (huso - 1) * 6 - 180 + 3, lat = y / 110574;
  for (let i = 0; i < 6; i++) {
    const [ex, ey] = aUtm(lon, lat, epsg);
    lat += (y - ey) / 110574;
    lon += (x - ex) / (111320 * Math.cos((lat * Math.PI) / 180));
  }
  return [lon, lat];
}

const fmt = (x, d = 2) => Number(x).toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtArea = (m2) => (m2 >= 10000 ? `${fmt(m2 / 10000, 2)} ha` : `${Math.round(m2).toLocaleString("es-ES")} m²`);

export function Gemelo3D({
  api = "", token = "", parcela = 0, version = 0, modo = "editor", capa = "color", sensores = [], sel: sensorSel = "",
  objetos = null, // elementos [lon, lat] (árboles, invernaderos, tuberías); null = los guardados en la API
  onAlturas, onResumen, onCaducada, onSensor,
  onSuelo = null, colocar = false, marca = null, // «Editar finca»: tocar el terreno, cursor de colocar y marca del elegido
}) {
  const panel = modo === "panel";
  const caja = useRef(null);
  const t3 = useRef(null); // { renderer, scene, camera, controls, mesh, ... }
  const datos = useRef(null); // escena decodificada + cotas actuales
  const [estado, setEstado] = useState("cargando"); // cargando | listo | error
  const [error, setError] = useState("");
  const [sel, setSel] = useState(-1);
  const [, repintar] = useState(0);
  const [exag, setExag] = useState(1);
  const foto = panel && capa === "color"; // color real (ortofoto) en el panel
  const liso = panel && capa === "colores"; // suelo verde liso, sin ortofoto
  const pines = useRef({}); // id del sensor → <button> de su etiqueta
  const sens = useRef([]);
  sens.current = sensores || [];
  const cb = useRef({});
  cb.current = { onAlturas, onResumen, onCaducada, onSensor, onSuelo };

  // ---- escena three.js (una vez)
  useEffect(() => {
    const el = caja.current;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: panel });
    } catch (e) {
      setEstado("error"); setError("Este navegador no puede dibujar en 3D (le falta WebGL).");
      return undefined;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const oscuro = document.documentElement.classList.contains("dark");
    if (panel) renderer.setClearColor(0x000000, 0); // se ve el degradado del panel detrás
    else {
      scene.background = new THREE.Color(oscuro ? 0x1b2420 : 0xc9dcea);
      scene.fog = new THREE.Fog(scene.background, 900, 2600);
    }
    const camera = new THREE.PerspectiveCamera(42, 1, 0.5, 6000);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    controls.maxPolarAngle = Math.PI * 0.49;
    controls.zoomToCursor = true; // la rueda acerca hacia donde está el ratón, no al centro
    // la rueda encima de la etiqueta de un sensor también hace zoom (si no, hace scroll de la página)
    const marco = el.parentElement;
    const rueda = (e) => {
      if (!e.target.closest?.(".tw__pin")) return;
      e.preventDefault();
      renderer.domElement.dispatchEvent(new WheelEvent("wheel", e));
    };
    marco.addEventListener("wheel", rueda, { passive: false });
    // panel: luz neutra (maqueta gris clara); editor: cielo y suelo verdoso, para la ortofoto
    const cielo = panel ? new THREE.HemisphereLight(0xffffff, 0xd8dcdd, 2.2) : new THREE.HemisphereLight(0xffffff, 0x5a6b3a, 1.15);
    scene.add(cielo);
    const sol = new THREE.DirectionalLight(0xfff1d6, panel ? 0.9 : 1.5);
    sol.position.set(-300, 500, 250);
    scene.add(sol);
    const medir = () => {
      const w = el.clientWidth || 1, h = el.clientHeight || 1;
      renderer.setSize(w, h, false);
      renderer.domElement.style.width = "100%"; renderer.domElement.style.height = "100%";
      camera.aspect = w / h; camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(medir); ro.observe(el); medir();
    let vivo = true;
    const v3 = new THREE.Vector3();
    // etiquetas de los sensores: se colocan cada fotograma sin pasar por React
    const colocar = () => {
      const d = datos.current, w = el.clientWidth, h = el.clientHeight;
      for (const s of sens.current) {
        const nodo = pines.current[s.id];
        if (!nodo) continue;
        const p = d && d.sensoresXYZ ? d.sensoresXYZ[s.id] : null;
        if (!p) { nodo.style.visibility = "hidden"; continue; }
        v3.set(p[0], p[1] * (t3.current?.exag || 1) + 0.6, p[2]).project(camera);
        const fuera = v3.z > 1 || Math.abs(v3.x) > 1.1 || Math.abs(v3.y) > 1.1;
        nodo.style.visibility = fuera ? "hidden" : "visible";
        nodo.style.transform = `translate(${((v3.x + 1) / 2) * w}px, ${((1 - v3.y) / 2) * h}px) translate(-50%, calc(-100% - 16px))`;
      }
    };
    const bucle = () => {
      if (!vivo) return;
      controls.update(); renderer.render(scene, camera);
      colocar(); // etiquetas de los sensores (panel y «Editar finca»)
      requestAnimationFrame(bucle);
    };
    bucle();
    t3.current = { renderer, scene, camera, controls, mesh: null, bordes: null, exag: 1, cielo, sol };
    return () => {
      vivo = false; ro.disconnect(); controls.dispose(); marco.removeEventListener("wheel", rueda);
      const m = t3.current?.mesh;
      if (m) { m.geometry.dispose(); m.material.map?.dispose(); m.material.dispose(); }
      const b = t3.current?.bordes;
      if (b) { b.geometry.dispose(); b.material.dispose(); }
      renderer.dispose(); renderer.domElement.remove(); t3.current = null;
    };
  }, []);

  // ---- colores y alturas de la malla a partir de las cotas actuales
  const pintar = useCallback(() => {
    const d = datos.current, t = t3.current;
    if (!d || !t?.mesh) return;
    const { nx, ny, z0, et, dentro, cotas } = d;
    const pos = t.mesh.geometry.attributes.position, col = t.mesh.geometry.attributes.color;
    const z = d.z;
    // plataformas: su cota actual; muros (dentro, sin bancal): la del bancal más alto que tocan
    for (let i = 0; i < nx * ny; i++) z[i] = et[i] >= 0 ? cotas[et[i]] : z0[i];
    for (let r = 0; r < ny; r++) for (let c = 0; c < nx; c++) {
      const i = r * nx + c;
      if (et[i] >= 0 || !dentro[i]) continue;
      let alto = -Infinity;
      for (let dr = -1; dr <= 1; dr++) for (let dc = -1; dc <= 1; dc++) {
        const rr = r + dr, cc = c + dc;
        if (rr < 0 || cc < 0 || rr >= ny || cc >= nx) continue;
        const e = et[rr * nx + cc];
        if (e >= 0 && cotas[e] > alto) alto = cotas[e];
      }
      if (alto > -Infinity) z[i] = alto;
    }
    t.exag = exag;
    for (let i = 0; i < nx * ny; i++) {
      pos.array[i * 3 + 1] = z[i] * exag;
      let k = [1, 1, 1];
      if (panel && (foto || liso)) k = foto && d.textura ? [1, 1, 1] : et[i] < 0 ? PIEDRA : [0.62, 0.74, 0.46]; // verde liso
      else if (panel) k = et[i] < 0 ? [0.8, 0.82, 0.83] : [0.9, 0.92, 0.925];
      else if (!dentro[i]) k = [0.55, 0.57, 0.6];
      else if (et[i] < 0) k = PIEDRA;
      else if (et[i] === sel) k = ELEGIDO;
      col.array[i * 3] = k[0]; col.array[i * 3 + 1] = k[1]; col.array[i * 3 + 2] = k[2];
    }
    pos.needsUpdate = true; col.needsUpdate = true;
    t.mesh.geometry.computeVertexNormals();
    t.mesh.geometry.computeBoundingSphere();
    if (panel) {
      // cantos de muros y bancales: la «maqueta de líneas» del panel
      if (t.bordes) { t.scene.remove(t.bordes); t.bordes.geometry.dispose(); t.bordes.material.dispose(); }
      const oscuro = document.documentElement.classList.contains("dark");
      t.bordes = new THREE.LineSegments(
        new THREE.EdgesGeometry(t.mesh.geometry, 28),
        new THREE.LineBasicMaterial({ color: oscuro ? 0xdfe6e8 : 0x12181a, transparent: true, opacity: foto || liso ? 0.28 : 0.6 }),
      );
      t.scene.add(t.bordes);
    }
  }, [sel, exag, foto, liso]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { pintar(); }, [pintar]);

  // ---- cargar la escena y la ortofoto
  useEffect(() => {
    // sin token todavía (Reflex aún está recuperando la sesión): se espera, no se pide sin él
    if (!parcela || !token || !t3.current) return undefined;
    const ctl = new AbortController();
    const cab = token ? { Authorization: `Bearer ${token}` } : {};
    setEstado("cargando"); setError("");
    (async () => {
      try {
        const r = await fetch(`${api}/api/parcels/${parcela}/gemelo/escena`, { headers: cab, signal: ctl.signal });
        if (r.status === 401) {
          cb.current.onCaducada?.(); // sesión caducada: que Reflex lleve al login
          throw new Error("Tu sesión ha caducado. Vuelve a entrar.");
        }
        if (!r.ok) {
          const j = await r.json().catch(() => ({}));
          throw new Error(j.detail || `Error ${r.status}`);
        }
        const e = await r.json();
        const z0 = b64(e.z, Float32Array), et = b64(e.etiquetas, Int16Array), dentro = b64(e.dentro, Uint8Array);
        const auto = e.bancales.map((b) => b.cota_m);
        datos.current = {
          ...e, z0, z: new Float32Array(z0), et, dentro,
          cotas: auto.slice(), auto, manual: e.bancales.map((b) => b.manual), tocado: new Set(),
          // la cota automática solo se conoce si el bancal no venía ya fijado a mano
          autoConocida: e.bancales.map((b) => !b.manual),
          area: e.bancales.map((b) => b.area_m2), punto: e.bancales.map((b) => b.punto),
        };
        // textura (si la ortofoto falla, se ve el gemelo en color liso)
        let textura = null;
        try {
          const ro = await fetch(`${api}/api/parcels/${parcela}/gemelo/ortofoto?ancho=2048`, { headers: cab, signal: ctl.signal });
          if (ro.ok) {
            const url = URL.createObjectURL(await ro.blob());
            textura = await new THREE.TextureLoader().loadAsync(url);
            URL.revokeObjectURL(url);
            textura.colorSpace = THREE.SRGBColorSpace;
            textura.anisotropy = t3.current.renderer.capabilities.getMaxAnisotropy();
          }
        } catch (err) { if (ctl.signal.aborted) return; }
        if (ctl.signal.aborted || !t3.current) return;
        datos.current.textura = textura;
        montar(textura);
        setSel(-1);
        setEstado("listo");
        cb.current.onResumen?.({ bancales: e.bancales.length, desnivel_m: e.desnivel_m });
        if (!panel) avisar(); // las cotas a mano ya guardadas: «Editar finca» las reenvía si rehace los bancales
      } catch (err) {
        if (ctl.signal.aborted) return;
        setEstado("error"); setError(String(err.message || err));
      }
    })();
    return () => ctl.abort();
  }, [api, token, parcela, version]); // eslint-disable-line react-hooks/exhaustive-deps

  const montar = (textura) => {
    const t = t3.current, d = datos.current;
    if (t.mesh) { t.scene.remove(t.mesh); t.mesh.geometry.dispose(); t.mesh.material.map?.dispose(); t.mesh.material.dispose(); }
    const ancho = (d.nx - 1) * d.res, alto = (d.ny - 1) * d.res;
    const geo = new THREE.PlaneGeometry(ancho, alto, d.nx - 1, d.ny - 1).rotateX(-Math.PI / 2);
    geo.setAttribute("color", new THREE.BufferAttribute(new Float32Array(d.nx * d.ny * 3), 3));
    if (panel) {
      // solo los triángulos de la finca (sin el relieve de alrededor)
      const idx = geo.index.array, dentroIdx = [];
      for (let k = 0; k < idx.length; k += 3) {
        if (d.dentro[idx[k]] && d.dentro[idx[k + 1]] && d.dentro[idx[k + 2]]) dentroIdx.push(idx[k], idx[k + 1], idx[k + 2]);
      }
      geo.setIndex(dentroIdx);
    }
    const mat = panel
      ? new THREE.MeshLambertMaterial({ vertexColors: true, map: foto ? textura : null, color: 0xffffff, side: THREE.DoubleSide })
      : new THREE.MeshLambertMaterial({ vertexColors: true, map: textura, color: textura ? 0xffffff : 0x8fae6a });
    t.mesh = new THREE.Mesh(geo, mat);
    t.scene.add(t.mesh);
    pintar();
    situarSensores();
    // cámara: desde el sur, algo elevada, mirando al centro de la finca
    const zc = (d.zmax + d.zmin) / 2;
    const lado = Math.max(ancho, alto);
    t.controls.target.set(0, zc * exag, 0);
    if (panel) t.camera.position.set(-lado * 0.4, zc * exag + lado * 0.62, lado * 1.02);
    else t.camera.position.set(-lado * 0.45, zc * exag + lado * 0.75, lado * 1.15);
    t.controls.minDistance = 8; t.controls.maxDistance = lado * 3;
    t.controls.update();
  };

  // ---- sensores (modo panel): de lon/lat a la escena, con la cota del nodo más cercano
  function situarSensores() {
    const d = datos.current;
    if (!d) return;
    const ancho = (d.nx - 1) * d.res, alto = (d.ny - 1) * d.res;
    d.sensoresXYZ = {};
    for (const s of sens.current) {
      if (s.lon == null || s.lat == null || s.lon === "" || s.lat === "") continue;
      const [e, n] = aUtm(Number(s.lon), Number(s.lat), d.epsg);
      const c = Math.round((e - d.x0) / d.res), f = Math.round((d.y1 - n) / d.res);
      if (c < 0 || f < 0 || c >= d.nx || f >= d.ny) continue;
      d.sensoresXYZ[s.id] = [c * d.res - ancho / 2, d.z[f * d.nx + c], f * d.res - alto / 2];
    }
  }
  const claveSensores = (sensores || []).map((s) => `${s.id}:${s.lon}:${s.lat}`).join("|");
  useEffect(() => { situarSensores(); }, [claveSensores, estado]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- objetos de la finca (fase 6): árboles, invernaderos, tuberías y postes de los sensores.
  // `objetos` (elementos GeoJSON [lon, lat]) los manda el editor mientras se edita; si no llega
  // (centro de mando), se piden los guardados a la API.
  const [guardados, setGuardados] = useState([]);
  useEffect(() => {
    if (objetos || !parcela || !token || estado !== "listo") return undefined;
    const ctl = new AbortController();
    fetch(`${api}/api/parcels/${parcela}/elementos`, { headers: { Authorization: `Bearer ${token}` }, signal: ctl.signal })
      .then((r) => (r.ok ? r.json() : []))
      .then((lista) => setGuardados(Array.isArray(lista) ? lista : []))
      .catch(() => {});
    return () => ctl.abort();
  }, [objetos, api, token, parcela, version, estado]);

  const lista = objetos || guardados;
  // con miles de árboles, serializar en cada repintado de React cuesta: solo cuando cambia la lista
  const claveObjetos = useMemo(() => JSON.stringify(lista), [lista]) + claveSensores;
  // [lon, lat] → [x, y, z] de la escena (y = suelo en el nodo más cercano, con la exageración)
  const escena = () => {
    const t = t3.current, d = datos.current;
    const ancho = (d.nx - 1) * d.res, alto = (d.ny - 1) * d.res;
    const ex = t.exag || 1;
    return (lon, lat) => {
      const [e, n] = aUtm(Number(lon), Number(lat), d.epsg);
      const cf = (e - d.x0) / d.res, ff = (d.y1 - n) / d.res;
      const c = Math.min(d.nx - 1, Math.max(0, Math.round(cf))), f = Math.min(d.ny - 1, Math.max(0, Math.round(ff)));
      return [cf * d.res - ancho / 2, d.z[f * d.nx + c] * ex, ff * d.res - alto / 2];
    };
  };
  useEffect(() => {
    const t = t3.current, d = datos.current;
    if (!t || !d || estado !== "listo") return undefined;
    const aEscena = escena();
    const grupo = new THREE.Group();
    grupo.name = "objetos";
    const listaArboles = [];
    // caminos y muros a ras del relieve: un punto cada nodo de la rejilla, no una losa recta que se hunde en el monte
    const aRas = (coords) => coords.flatMap(([lon, lat], i) => {
      if (!i) return [aEscena(lon, lat)];
      const [lo0, la0] = coords[i - 1], a = aEscena(lo0, la0), b = aEscena(lon, lat);
      const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[2] - a[2]) / d.res));
      return Array.from({ length: n }, (_, k) => (k + 1 === n ? b : aEscena(lo0 + ((lon - lo0) * (k + 1)) / n, la0 + ((lat - la0) * (k + 1)) / n)));
    });
    for (const el of lista || []) {
      const g = el.geometry || {};
      try {
        if (el.type === "tree" && g.type === "Point") {
          const [x, y, z] = aEscena(g.coordinates[0], g.coordinates[1]);
          listaArboles.push({ x, y, z, cultivo: el.subtype, altura: el.height_m });
        } else if (el.type === "greenhouse" && g.type === "Polygon") {
          const pts = g.coordinates[0].slice(0, -1).map(([lon, lat]) => aEscena(lon, lat));
          const base = Math.min(...pts.map((p) => p[1]));
          grupo.add(modelos.invernadero(pts.map((p) => [p[0], p[2]]), base, el.height_m || 4, el.subtype || "multitunel"));
        } else if (el.type === "sensor" && g.type === "Point") {
          const p = modelos.sensor(el.subtype || "defecto");
          p.position.set(...aEscena(g.coordinates[0], g.coordinates[1]));
          grupo.add(p);
        } else if (el.type === "pipe" && g.type === "LineString") {
          const pts = g.coordinates.map(([lon, lat]) => aEscena(lon, lat)).map(([x, y, z]) => [x, y + 0.35, z]); // sobre el relieve entre nodos de la rejilla
          if (pts.length >= 2) grupo.add(modelos.tuberia(pts, el.subtype || "lateral"));
        } else if (el.type === "zone" && g.type === "Polygon") {
          const pts = g.coordinates[0].slice(0, -1).map(([lon, lat]) => aEscena(lon, lat));
          grupo.add(modelos.zona(pts.map((p) => [p[0], p[2]]), Math.max(...pts.map((p) => p[1])) + 0.4, el.subtype));
        } else if (el.type === "path" && g.type === "LineString") {
          const pts = aRas(g.coordinates);
          if (pts.length >= 2) grupo.add(modelos.camino(pts));
        } else if (el.type === "wall" && g.type === "LineString") {
          const pts = aRas(g.coordinates);
          if (pts.length >= 2) grupo.add(modelos.muro(pts));
        } else if (el.type === "tank" && g.type === "Point") {
          // radio a escala de los litros (2,5 m de alto), entre 1,5 y 12 m
          const r = Math.min(12, Math.max(1.5, Math.sqrt((Number(el.capacity_l) || 20000) / 1000 / (Math.PI * 2.5))));
          const t = modelos.deposito(r, 2.5, 0.6);
          t.position.set(...aEscena(g.coordinates[0], g.coordinates[1]));
          grupo.add(t);
        }
      } catch (err) { /* un elemento raro no rompe la escena */ }
    }
    grupo.add(modelos.arboles(listaArboles));
    for (const s of sens.current) {
      if (s.lon == null || s.lat == null || s.lon === "" || s.lat === "") continue;
      const p = modelos.sensor(s.tipo || s.clase);
      p.position.set(...aEscena(s.lon, s.lat));
      grupo.add(p);
    }
    t.scene.add(grupo);
    return () => { t.scene.remove(grupo); modelos.liberar(grupo); };
  }, [claveObjetos, estado, exag]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- marca del elegido (anillo amarillo): aparte, así elegir algo no rehace todos los objetos
  useEffect(() => {
    const t = t3.current, d = datos.current;
    if (!t || !d || estado !== "listo" || !marca || marca.length !== 2) return undefined;
    const anillo = new THREE.Mesh(
      new THREE.RingGeometry(1.6, 2.2, 40),
      new THREE.MeshBasicMaterial({ color: 0xffd84a, side: THREE.DoubleSide, depthTest: false, transparent: true }),
    );
    anillo.rotation.x = -Math.PI / 2;
    anillo.renderOrder = 10;
    const [x, y, z] = escena()(marca[0], marca[1]);
    anillo.position.set(x, y + 0.15, z);
    t.scene.add(anillo);
    return () => { t.scene.remove(anillo); modelos.liberar(anillo); };
  }, [JSON.stringify(marca), estado, exag]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- capa del panel: color real (ortofoto) o blanco y negro
  useEffect(() => {
    const t = t3.current, d = datos.current;
    if (!panel || !t?.mesh || !d) return;
    t.mesh.material.map = foto ? d.textura || null : null;
    t.mesh.material.needsUpdate = true;
    // la ortofoto ya trae su luz: menos cielo para que no se queme; la maqueta gris, más
    t.cielo.intensity = foto || liso ? 1.25 : 2.2;
    t.sol.intensity = foto || liso ? 1.1 : 0.9;
    pintar();
  }, [foto, liso, estado]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- elegir un bancal
  useEffect(() => {
    const t = t3.current;
    if (!t || panel) return undefined;
    const el = t.renderer.domElement;
    let abajo = null;
    const ray = new THREE.Raycaster();
    const pd = (e) => { abajo = [e.clientX, e.clientY]; };
    const pu = (e) => {
      if (!abajo || Math.hypot(e.clientX - abajo[0], e.clientY - abajo[1]) > 5) return;
      const d = datos.current;
      if (!d || !t.mesh) return;
      const r = el.getBoundingClientRect();
      ray.setFromCamera(new THREE.Vector2(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1), t.camera);
      const hit = ray.intersectObject(t.mesh)[0];
      const ancho = (d.nx - 1) * d.res, alto = (d.ny - 1) * d.res;
      if (cb.current.onSuelo) {
        if (!hit) return;
        const e = d.x0 + hit.point.x + ancho / 2, n = d.y1 - (hit.point.z + alto / 2);
        const [lon, lat] = deUtm(e, n, d.epsg);
        cb.current.onSuelo({ lon: Math.round(lon * 1e7) / 1e7, lat: Math.round(lat * 1e7) / 1e7 });
        return;
      }
      if (!hit) { setSel(-1); return; }
      const c = Math.round((hit.point.x + ancho / 2) / d.res), f = Math.round((hit.point.z + alto / 2) / d.res);
      const e2 = c >= 0 && f >= 0 && c < d.nx && f < d.ny ? d.et[f * d.nx + c] : -1;
      setSel(e2 >= 0 ? e2 : -1);
    };
    el.addEventListener("pointerdown", pd);
    el.addEventListener("pointerup", pu);
    return () => { el.removeEventListener("pointerdown", pd); el.removeEventListener("pointerup", pu); };
  }, [estado]);

  // ---- cambiar cotas
  const avisar = () => {
    const d = datos.current;
    // todas las cotas a mano (también las que ya venían guardadas): guardar sustituye el gemelo entero
    const lista = [];
    d.cotas.forEach((cota, i) => {
      if (d.manual[i]) lista.push({ punto: d.punto[i], cota_m: Math.round(cota * 100) / 100 });
    });
    cb.current.onAlturas?.({ alturas: lista, cambios: d.tocado.size });
  };
  const mover = useCallback((delta) => {
    const d = datos.current;
    if (!d || sel < 0) return;
    d.cotas[sel] = Math.max(0, Math.round((d.cotas[sel] + delta) * 100) / 100);
    d.manual[sel] = true; d.tocado.add(sel);
    pintar(); avisar(); repintar((x) => x + 1);
  }, [sel, pintar]); // eslint-disable-line react-hooks/exhaustive-deps
  const automatica = () => {
    const d = datos.current;
    if (!d || sel < 0) return;
    d.cotas[sel] = d.auto[sel]; d.manual[sel] = false; d.tocado.add(sel);
    pintar(); avisar(); repintar((x) => x + 1);
  };

  useEffect(() => {
    const tecla = (e) => {
      if (panel) return;
      const t = e.target;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA")) return;
      if (sel < 0) return;
      if (e.key === "ArrowUp") { e.preventDefault(); mover(PASO_CM); }
      else if (e.key === "ArrowDown") { e.preventDefault(); mover(-PASO_CM); }
      else if (e.key === "Escape") setSel(-1);
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [sel, mover]);

  const vista = (cual) => {
    const t = t3.current, d = datos.current;
    if (!t || !d) return;
    const lado = Math.max((d.nx - 1) * d.res, (d.ny - 1) * d.res), zc = ((d.zmax + d.zmin) / 2) * exag;
    t.controls.target.set(0, zc, 0);
    if (cual === "planta") t.camera.position.set(0, zc + lado * 1.7, 0.01);
    else if (panel) t.camera.position.set(-lado * 0.4, zc + lado * 0.62, lado * 1.02);
    else t.camera.position.set(-lado * 0.45, zc + lado * 0.75, lado * 1.15);
    t.controls.update();
  };

  const d = datos.current;
  const elegido = d && sel >= 0
    ? { cota: d.cotas[sel], area: d.area[sel], manual: d.manual[sel], auto: d.autoConocida[sel] ? d.auto[sel] : null }
    : null;

  // etiquetas de los sensores con su valor y su estado (las coloca `colocar` en cada fotograma)
  const etiquetas = (
    <div className="tw__labels">
      {estado === "listo" ? (sensores || []).map((s) => (
        <button
          key={s.id}
          type="button"
          ref={(n) => { pines.current[s.id] = n; }}
          className={`tw__pin${s.clase ? ` is-${s.clase}` : ""}${s.bateria_baja ? " is-bat" : ""}${s.id === sensorSel ? " is-sel" : ""}`}
          style={{ visibility: "hidden" }}
          onClick={() => cb.current.onSensor?.(s.id)}
          title={`${s.nombre} · ${s.id}${s.bateria ? ` · batería ${s.bateria}` : ""}`}
        >
          <b>{s.valor}</b><span>{s.nombre}</span>
          {s.bateria_baja ? <em className="tw__bat"><Pila />Batería baja {s.bateria}</em> : null}
          <i />
        </button>
      )) : null}
    </div>
  );

  if (panel) {
    return (
      <div className="g3 g3--panel">
        <div ref={caja} className="g3__lienzo" role="img" aria-label="Gemelo digital de la parcela en 3D: arrastra para girarlo" />
        {etiquetas}
        {estado === "cargando" ? (
          <div className="g3__aviso" role="status"><b>Levantando el gemelo…</b><small>Relieve e imagen del IGN</small></div>
        ) : null}
        {estado === "error" ? <div className="g3__aviso g3__aviso--mal" role="alert"><b>No se ha podido montar el 3D</b><small>{error}</small></div> : null}
        {estado === "listo" ? (
          <div className="g3__vistas" role="toolbar" aria-label="Vista 3D">
            <button type="button" onClick={() => vista("perspectiva")}>Inicio</button>
            <button type="button" onClick={() => vista("planta")}>Planta</button>
            <button type="button" aria-pressed={exag > 1} onClick={() => setExag(exag > 1 ? 1 : 2)}>Relieve ×2</button>
          </div>
        ) : null}
      </div>
    );
  }

  return (
    <div className={colocar ? "g3 g3--colocar" : "g3"}>
      <div ref={caja} className="g3__lienzo" role="img" aria-label="Gemelo digital de la parcela en 3D" />
      {etiquetas}
      {estado === "cargando" ? (
        <div className="g3__aviso" role="status"><span className="em-girando" aria-hidden="true" /><b>Levantando el gemelo…</b><small>Relieve e imagen del IGN</small></div>
      ) : null}
      {estado === "error" ? <div className="g3__aviso g3__aviso--mal" role="alert"><b>No se ha podido montar el 3D</b><small>{error}</small></div> : null}

      {estado === "listo" ? (
        <>
          <div className="g3__herramientas" role="toolbar" aria-label="Vista 3D">
            <button type="button" className="ec__icono" onClick={() => vista("perspectiva")} title="Vista inicial"><span>Inicio</span></button>
            <button type="button" className="ec__icono" onClick={() => vista("planta")} title="Vista desde arriba"><span>Planta</span></button>
            <button type="button" className="ec__icono" aria-pressed={exag > 1} onClick={() => setExag(exag > 1 ? 1 : 2)} title="Exagerar el relieve"><span>Relieve ×2</span></button>
          </div>
          {elegido ? (
            <div className="em-pop g3__pop" role="dialog" aria-label="Bancal elegido">
              <span className="em-pop__txt">
                <b>Cota {fmt(elegido.cota)} m{elegido.manual ? " · a mano" : ""}</b>
                <small>
                  {fmtArea(elegido.area)}
                  {!elegido.manual ? " · del relieve del IGN" : elegido.auto !== null ? ` · automática ${fmt(elegido.auto)} m` : " · la automática se recalcula al guardar"}
                </small>
              </span>
              <button type="button" className="em-pop__btn" onClick={() => mover(-PASO_CM)} title="Bajar 10 cm (↓)">−10 cm</button>
              <button type="button" className="em-pop__btn" onClick={() => mover(PASO_CM)} title="Subir 10 cm (↑)">+10 cm</button>
              {elegido.manual ? <button type="button" className="em-pop__btn" onClick={automatica}>Automática</button> : null}
            </div>
          ) : null}
          {onSuelo ? null : <p className="em-ayuda g3__ayuda">Arrastra para girar · rueda o pellizco para acercar · toca un bancal para cambiar su cota</p>}
        </>
      ) : null}
    </div>
  );
}
