// Capa genérica de elementos de la finca en el mapa 2D (editor por capas, fase 6 de
// docs/plan-editor-finca.md). Se monta sobre el mapa de EditorContorno, igual que CapaMuros.
//
//  · Una lista con TODOS los elementos editables (árboles, invernaderos, tuberías) en GeoJSON [lon, lat];
//    solo se edita la capa activa (`capa`), el resto se ve de fondo.
//  · Herramientas comunes: Revisar (V: elegir y, si es un punto, arrastrarlo), Poner (P: un clic para un
//    punto; para líneas y polígonos, clics y Intro o doble clic para terminar) y Borrar (B).
//    Deshacer / rehacer (Ctrl+Z / Ctrl+Y) y Supr para borrar el elegido.
//  · Cada capa se describe en CAPAS (tipo, geometría, nombre, color). Las fases 7–10 añaden capas y
//    herramientas propias (filas, marco de plantación, invernadero rectangular…).
//  · Arranca de (por orden) los elementos actuales del estado, el borrador del navegador si no está vacío
//    o lo último que mandó el estado; cada cambio vuelve a Reflex con onElementos.
import { useCallback, useEffect, useRef, useState } from "react";
import { fila, poligonoQueContiene, rellenar } from "./plantacion.js";
import { AvisoDibujo } from "./dibujo.jsx";

// herramientas: revisar, poner y borrar las tiene toda capa; «fila» y «rellenar» son de los árboles (fase 7)
export const CAPAS = {
  arboles: {
    tipo: "tree", geom: "Point", nombre: "árbol", plural: "árboles", color: "#6fcf5a",
    herramientas: ["revisar", "poner", "fila", "rellenar", "borrar"],
  },
  // fase 9c: zonas de cultivo (subtype = cultivo | arboles | invernadero); polígono: clics + Intro
  zonas: {
    tipo: "zone", geom: "Polygon", nombre: "zona", plural: "zonas", color: "#e0b84a",
    herramientas: ["revisar", "poner", "borrar"],
  },
  // fase 9: sensores de la lista (subtype = su tipo); al guardar se dan de alta, se mueven o se dan de baja
  sensores: {
    tipo: "sensor", geom: "Point", nombre: "sensor", plural: "sensores", color: "#3d86a8",
    herramientas: ["revisar", "poner", "borrar"],
  },
};
const COLOR_ZONA = ["match", ["get", "sub"], "arboles", "#6fcf5a", "invernadero", "#bcd7e6", "#e0b84a"];
const COLOR_SENSOR = ["match", ["get", "sub"], "humedad_suelo", "#3d86a8", "temperatura", "#d2a033",
  "humedad_ambiente", "#7fb6c9", "luminosidad", "#f2b134", "nivel_deposito", "#2f6f91", "#ffffff"];
const NOMBRE_HERRAMIENTA = { revisar: ["Revisar", "V"], poner: ["Poner", "P"], fila: ["Fila", "F"], rellenar: ["Rellenar", "R"], borrar: ["Borrar", "B"] };
const SEPARACION_MIN_M = 1.5; // al rellenar, no se pone un árbol a menos de esto de otro que ya hay

const fc = (features) => ({ type: "FeatureCollection", features });
const clave = (parcela) => `demeter_elementos_${parcela}`;
const COLORES = { tree: "#6fcf5a", greenhouse: "#f4f7f6", pipe: "#5aa7c9" };

function leerBorrador(parcela) {
  if (!parcela) return null;
  try {
    const b = JSON.parse(localStorage.getItem(clave(parcela)) || "null");
    return Array.isArray(b) ? b : null;
  } catch (e) { return null; }
}

function guardarBorrador(parcela, lista) {
  if (!parcela) return;
  try { localStorage.setItem(clave(parcela), JSON.stringify(lista)); } catch (e) { /* sin almacenamiento */ }
}

const Icono = ({ d, size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d.map((x, i) => <path key={i} d={x} />)}
  </svg>
);
const I = {
  revisar: ["M4 4l7 17 2.5-7.5L21 11z"],
  poner: ["M12 5v14", "M5 12h14"],
  borrar: ["M3 6h18", "M8 6V4h8v2", "M19 6l-1 14H6L5 6"],
  fila: ["M4 12h16", "M6 9v6", "M12 9v6", "M18 9v6"],
  rellenar: ["M4 4h16v16H4z", "M8 8h.01", "M12 8h.01", "M16 8h.01", "M8 12h.01", "M12 12h.01", "M16 12h.01", "M8 16h.01", "M12 16h.01", "M16 16h.01"],
  entera: ["M4 4h16v16H4z"],
  deshacer: ["M9 14 4 9l5-5", "M4 9h10.5a5.5 5.5 0 0 1 0 11H11"],
  rehacer: ["m15 14 5-5-5-5", "M20 9H9.5a5.5 5.5 0 0 0 0 11H13"],
};

const CAPAS_MAPA = ["elem-zona", "elem-zona-borde", "elem-relleno", "elem-borde", "elem-linea", "elem-punto", "elem-nuevo-linea", "elem-nuevo-punto"];

function prepararCapas(map) {
  if (map.getSource("elementos")) return;
  map.addSource("elementos", { type: "geojson", data: fc([]) });
  map.addSource("elem-nuevo", { type: "geojson", data: fc([]) });
  map.addSource("elem-zona", { type: "geojson", data: fc([]) });
  // zona que se va a rellenar (bajo el ratón, herramienta Rellenar)
  map.addLayer({ id: "elem-zona", type: "fill", source: "elem-zona", paint: { "fill-color": "#6fcf5a", "fill-opacity": 0.18 } });
  map.addLayer({ id: "elem-zona-borde", type: "line", source: "elem-zona", paint: { "line-color": "#6fcf5a", "line-width": 2, "line-dasharray": [2, 1] } });
  const color = ["match", ["get", "tipo"], "tree", COLORES.tree, "greenhouse", COLORES.greenhouse, "pipe", COLORES.pipe,
    "sensor", COLOR_SENSOR, "zone", COLOR_ZONA, "#ffffff"];
  const atenuado = ["case", ["==", ["get", "activa"], true], 1, 0.45];
  map.addLayer({ id: "elem-relleno", type: "fill", source: "elementos", filter: ["==", ["geometry-type"], "Polygon"],
    paint: { "fill-color": color, "fill-opacity": ["*", 0.35, atenuado] } });
  map.addLayer({ id: "elem-borde", type: "line", source: "elementos", filter: ["==", ["geometry-type"], "Polygon"],
    paint: { "line-color": ["case", ["==", ["get", "sel"], true], "#f2b134", color], "line-width": 2, "line-opacity": atenuado } });
  map.addLayer({ id: "elem-linea", type: "line", source: "elementos", filter: ["==", ["geometry-type"], "LineString"],
    layout: { "line-cap": "round", "line-join": "round" },
    paint: { "line-color": ["case", ["==", ["get", "sel"], true], "#f2b134", color], "line-width": 3, "line-opacity": atenuado } });
  map.addLayer({ id: "elem-punto", type: "circle", source: "elementos", filter: ["==", ["geometry-type"], "Point"],
    paint: {
      "circle-radius": ["interpolate", ["linear"], ["zoom"], 15, ["case", ["==", ["get", "tipo"], "sensor"], 5, 2.5],
        18, ["case", ["==", ["get", "tipo"], "sensor"], 8, 5], 20, ["case", ["==", ["get", "tipo"], "sensor"], 11, 8]],
      "circle-color": ["case", ["==", ["get", "sel"], true], "#f2b134", color],
      "circle-stroke-color": ["case", ["==", ["get", "tipo"], "sensor"], "#ffffff", "#0b120c"],
      "circle-stroke-width": ["case", ["==", ["get", "tipo"], "sensor"], 2.5, 1.2], "circle-opacity": atenuado, "circle-stroke-opacity": atenuado,
    } });
  map.addLayer({ id: "elem-nuevo-linea", type: "line", source: "elem-nuevo", filter: ["==", ["geometry-type"], "LineString"],
    paint: { "line-color": "#ffffff", "line-width": 2, "line-dasharray": [1.5, 1] } });
  map.addLayer({ id: "elem-nuevo-punto", type: "circle", source: "elem-nuevo", filter: ["==", ["geometry-type"], "Point"],
    paint: { "circle-radius": 4, "circle-color": "#ffffff", "circle-stroke-color": "#0b120c", "circle-stroke-width": 1.5 } });
}

export function CapaElementos({
  mapa, capa = "", activo = false, visible = false, parcela = 0, actuales = [], entrada = [], version = 0,
  defecto = {}, ocupado = false, onElementos,
  // fase 7: marco de plantación {entre, calle} (m), bancales [[lon, lat]...] y contorno de la finca
  marco = { entre: 4, calle: 6 }, zonas = [], contorno = [],
  rellenarTodo = 0, // fase 7b: al subir, rellena todos los bancales (o la finca) de una vez
}) {
  const conf = CAPAS[capa] || null;
  const inicial = useRef(null);
  if (inicial.current === null) {
    const llenos = (x) => (Array.isArray(x) && x.length ? x : null);
    inicial.current = llenos(actuales) || llenos(leerBorrador(parcela)) || entrada || [];
  }
  const [lista, setLista] = useState(inicial.current);
  const [herramienta, setHerramienta] = useState("poner");
  const [sel, setSel] = useState(-1);
  const [nuevo, setNuevo] = useState([]);
  const [cursor, setCursor] = useState(null);
  const pasado = useRef([]);
  const futuro = useRef([]);
  const versionVista = useRef(version);
  const arrastre = useRef(null);
  const cb = useRef({});
  cb.current = { onElementos };
  const est = useRef({});
  est.current = { lista, herramienta, sel, nuevo, conf, defecto, ocupado, marco, zonas, contorno };
  const [zona, setZona] = useState(null); // anillo bajo el ratón con «Rellenar»
  const [, forzar] = useState(0);

  const fijar = useCallback((siguiente, conHistorial = true) => {
    if (conHistorial) {
      pasado.current.push(est.current.lista);
      if (pasado.current.length > 100) pasado.current.shift();
      futuro.current = [];
    }
    setLista(siguiente);
  }, []);
  const deshacer = useCallback(() => {
    const p = pasado.current.pop();
    if (!p) return;
    futuro.current.push(est.current.lista);
    setLista(p); setSel(-1); forzar((x) => x + 1);
  }, []);
  const rehacer = useCallback(() => {
    const f = futuro.current.pop();
    if (!f) return;
    pasado.current.push(est.current.lista);
    setLista(f); setSel(-1); forzar((x) => x + 1);
  }, []);

  // elementos nuevos desde Reflex (p. ej. al abrir «Editar finca»)
  useEffect(() => {
    if (!version || version === versionVista.current) return;
    versionVista.current = version;
    fijar(entrada || []);
    setSel(-1);
  }, [version]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    guardarBorrador(parcela, lista);
    cb.current.onElementos?.({ elementos: lista });
  }, [lista, parcela]);

  // al cambiar de capa, se suelta lo que se estaba haciendo
  useEffect(() => { setSel(-1); setNuevo([]); setCursor(null); setHerramienta("poner"); }, [capa]);

  // ---- pintar
  useEffect(() => { if (mapa) prepararCapas(mapa); }, [mapa]);
  useEffect(() => {
    if (!mapa || !mapa.getSource("elementos")) return;
    for (const id of CAPAS_MAPA) if (mapa.getLayer(id)) mapa.setLayoutProperty(id, "visibility", visible ? "visible" : "none");
  }, [mapa, visible]);
  useEffect(() => {
    if (!mapa || !mapa.getSource("elementos")) return;
    const tipoActivo = conf?.tipo;
    mapa.getSource("elementos").setData(fc(lista.map((e, i) => ({
      type: "Feature", properties: { i, tipo: e.type, sub: e.subtype || "", sel: activo && i === sel, activa: !activo || e.type === tipoActivo }, geometry: e.geometry,
    }))));
  }, [mapa, lista, sel, activo, conf]);
  useEffect(() => {
    if (!mapa || !mapa.getSource("elem-zona")) return;
    mapa.getSource("elem-zona").setData(fc(zona && activo ? [{ type: "Feature", properties: {}, geometry: { type: "Polygon", coordinates: [zona] } }] : []));
  }, [mapa, zona, activo]);
  useEffect(() => {
    if (!mapa || !mapa.getSource("elem-nuevo")) return;
    const linea = cursor && nuevo.length ? [...nuevo, cursor] : nuevo;
    if (conf?.geom === "Polygon" && linea.length >= 3) linea.push(linea[0]);
    mapa.getSource("elem-nuevo").setData(fc([
      ...(linea.length >= 2 ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: linea } }] : []),
      ...nuevo.map((p) => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: p } })),
    ]));
  }, [mapa, nuevo, cursor, conf]);

  // ---- acciones
  const crear = useCallback((geometry) => {
    const { conf: c, defecto: d } = est.current;
    if (!c) return;
    const e = { type: c.tipo, subtype: d.subtype || null, height_m: d.height_m ?? null, geometry, ...(d.crop ? { crop: d.crop } : {}) };
    fijar([...est.current.lista, e]);
  }, [fijar]);
  // varios elementos de golpe (una fila, un relleno): un solo paso de deshacer
  const crearVarios = useCallback((puntos) => {
    const { conf: c, defecto: d, lista: l } = est.current;
    if (!c || !puntos.length) return 0;
    const nuevos = puntos.map((pt) => ({ type: c.tipo, subtype: d.subtype || null, height_m: d.height_m ?? null, geometry: { type: "Point", coordinates: pt } }));
    fijar([...l, ...nuevos]);
    return nuevos.length;
  }, [fijar]);
  // ¿hay sitio? fuera los puntos a menos de SEPARACION_MIN_M de un árbol que ya hay (o de otro nuevo)
  const filtroLibre = useCallback((latRef) => {
    const { lista: l, conf: c } = est.current;
    const k = Math.cos((latRef * Math.PI) / 180), aM = ([lon, lat]) => [lon * 111320 * k, lat * 110540];
    const celda = (x, y) => `${Math.floor(x / SEPARACION_MIN_M)},${Math.floor(y / SEPARACION_MIN_M)}`;
    const ocupadas = new Map();
    const marcar = ([x, y]) => ocupadas.set(celda(x, y), [x, y]);
    for (const e of l) if (e.type === c?.tipo && e.geometry?.type === "Point") marcar(aM(e.geometry.coordinates));
    return (pt) => {
      const [x, y] = aM(pt);
      const cx = Math.floor(x / SEPARACION_MIN_M), cy = Math.floor(y / SEPARACION_MIN_M);
      for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) {
        const o = ocupadas.get(`${cx + dx},${cy + dy}`);
        if (o && Math.hypot(o[0] - x, o[1] - y) < SEPARACION_MIN_M) return false;
      }
      marcar([x, y]);
      return true;
    };
  }, []);
  const rellenarEn = useCallback((punto) => {
    const { zonas: zs, contorno: cont, marco: mc } = est.current;
    const anillo = poligonoQueContiene(punto, zs) || (cont && cont.length >= 3 ? cont : null);
    if (!anillo) return;
    crearVarios(rellenar(anillo, mc.entre, mc.calle).filter(filtroLibre(punto[1])));
  }, [crearVarios, filtroLibre]);

  // «Rellenar todos los bancales» (fase 7b): todos de una vez, un solo paso de deshacer
  const rellenarVisto = useRef(rellenarTodo);
  useEffect(() => {
    if (rellenarTodo === rellenarVisto.current) return;
    rellenarVisto.current = rellenarTodo;
    const { zonas: zs, contorno: cont, marco: mc } = est.current;
    const anillos = zs && zs.length ? zs : cont && cont.length >= 3 ? [cont] : [];
    if (!anillos.length) return;
    const libre = filtroLibre(anillos[0][0][1]);
    const puntos = [];
    for (const a of anillos) for (const p of rellenar(a, mc.entre, mc.calle)) if (libre(p)) puntos.push(p);
    crearVarios(puntos);
  }, [rellenarTodo, crearVarios, filtroLibre]);

  const terminar = useCallback(() => {
    const { conf: c, herramienta: h, marco: mc } = est.current;
    let p = est.current.nuevo;
    const n = p.length;
    if (n >= 2 && Math.abs(p[n - 1][0] - p[n - 2][0]) < 3e-6 && Math.abs(p[n - 1][1] - p[n - 2][1]) < 3e-6) p = p.slice(0, -1);
    if (h === "fila") {
      if (p.length >= 2) crearVarios(fila(p, mc.entre));
      setNuevo([]); setCursor(null);
      return;
    }
    if (c?.geom === "LineString" && p.length >= 2) crear({ type: "LineString", coordinates: p });
    if (c?.geom === "Polygon" && p.length >= 3) crear({ type: "Polygon", coordinates: [[...p, p[0]]] });
    setNuevo([]); setCursor(null);
  }, [crear, crearVarios]);
  // «Toda la parcela»: la zona con el contorno de la finca, sin redibujarlo (no se duplica)
  const zonaEntera = useCallback(() => {
    const { contorno: cont, lista: l } = est.current;
    if (!cont || cont.length < 3) return;
    const anillo = JSON.stringify(cont[0]) === JSON.stringify(cont[cont.length - 1]) ? cont : [...cont, cont[0]];
    if (l.some((e) => e.type === "zone" && JSON.stringify(e.geometry?.coordinates?.[0]) === JSON.stringify(anillo))) return;
    crear({ type: "Polygon", coordinates: [anillo] });
  }, [crear]);
  const borrar = useCallback((i) => {
    if (i < 0) return;
    fijar(est.current.lista.filter((_, k) => k !== i));
    setSel(-1);
  }, [fijar]);
  const elegir = useCallback((h) => {
    if (!est.current.conf?.herramientas?.includes(h)) return;
    setHerramienta(h); setNuevo([]); setCursor(null); setZona(null); if (h !== "revisar") setSel(-1);
  }, []);

  // ---- ratón
  useEffect(() => {
    if (!mapa || !activo) return undefined;
    const caja = (e) => [[e.point.x - 7, e.point.y - 7], [e.point.x + 7, e.point.y + 7]];
    const tocado = (e) => {
      const tipo = est.current.conf?.tipo;
      const f = mapa.queryRenderedFeatures(caja(e), { layers: ["elem-punto", "elem-linea", "elem-relleno"] })
        .find((x) => x.properties.tipo === tipo);
      return f ? Number(f.properties.i) : -1;
    };
    const clic = (e) => {
      const { herramienta: h, conf: c, ocupado: o } = est.current;
      if (o || !c || arrastre.current?.movido) return;
      const ll = [e.lngLat.lng, e.lngLat.lat];
      if (h === "poner") {
        if (c.geom === "Point") crear({ type: "Point", coordinates: ll });
        else setNuevo((p) => [...p, ll]);
        return;
      }
      if (h === "fila") { setNuevo((p) => [...p, ll]); return; }
      if (h === "rellenar") { rellenarEn(ll); return; }
      const i = tocado(e);
      if (h === "borrar") borrar(i);
      else setSel(i);
    };
    const doble = (e) => {
      const { herramienta: h, conf: c } = est.current;
      if (h === "fila" || (h === "poner" && c?.geom !== "Point")) { e.preventDefault(); terminar(); }
    };
    const mover = (e) => {
      const a = arrastre.current;
      if (a) {
        a.movido = true;
        const ll = [e.lngLat.lng, e.lngLat.lat];
        setLista((l) => l.map((x, k) => (k === a.i ? { ...x, geometry: { type: "Point", coordinates: ll } } : x)));
        return;
      }
      const { herramienta: h, conf: c, zonas: zs, contorno: cont } = est.current;
      if (h === "poner" || h === "fila") {
        mapa.getCanvas().style.cursor = "crosshair";
        if (h === "fila" || c?.geom !== "Point") setCursor([e.lngLat.lng, e.lngLat.lat]);
        return;
      }
      if (h === "rellenar") {
        const pt = [e.lngLat.lng, e.lngLat.lat];
        const z = poligonoQueContiene(pt, zs) || (cont && cont.length >= 3 && poligonoQueContiene(pt, [cont]) ? cont : null);
        setZona((antes) => (antes === z ? antes : z));
        mapa.getCanvas().style.cursor = z ? "copy" : "not-allowed";
        return;
      }
      mapa.getCanvas().style.cursor = tocado(e) >= 0 ? (h === "borrar" ? "not-allowed" : "grab") : "";
    };
    const abajo = (e) => {
      const { herramienta: h, lista: l } = est.current;
      if (h !== "revisar") return;
      const i = tocado(e);
      if (i < 0 || l[i]?.geometry?.type !== "Point") return;
      e.preventDefault();
      pasado.current.push(l); futuro.current = [];
      arrastre.current = { i, movido: false };
      setSel(i);
      mapa.dragPan.disable();
    };
    const arriba = () => {
      const a = arrastre.current;
      if (!a) return;
      mapa.dragPan.enable();
      if (!a.movido) pasado.current.pop();
      setTimeout(() => { arrastre.current = null; }, 0);
    };
    mapa.on("click", clic); mapa.on("dblclick", doble); mapa.on("mousemove", mover);
    mapa.on("mousedown", abajo); mapa.on("mouseup", arriba);
    return () => {
      mapa.off("click", clic); mapa.off("dblclick", doble); mapa.off("mousemove", mover);
      mapa.off("mousedown", abajo); mapa.off("mouseup", arriba);
      mapa.getCanvas().style.cursor = "";
    };
  }, [mapa, activo, crear, borrar, terminar, rellenarEn]);

  // ---- teclado
  useEffect(() => {
    if (!activo) return undefined;
    const tecla = (e) => {
      const t = e.target;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable)) return;
      if (est.current.ocupado) return;
      const k = e.key.toLowerCase(), mod = e.ctrlKey || e.metaKey;
      const { sel: s, nuevo: n, herramienta: h } = est.current;
      if (mod && k === "z" && !e.shiftKey) { e.preventDefault(); deshacer(); }
      else if (mod && (k === "y" || (k === "z" && e.shiftKey))) { e.preventDefault(); rehacer(); }
      else if (mod) return;
      else if (k === "v") elegir("revisar");
      else if (k === "p") elegir("poner");
      else if (k === "f") elegir("fila");
      else if (k === "r") elegir("rellenar");
      else if (k === "b") elegir("borrar");
      else if (k === "enter" && (h === "poner" || h === "fila")) { e.preventDefault(); terminar(); }
      else if (k === "escape") { setNuevo([]); setCursor(null); setSel(-1); }
      else if ((k === "delete" || k === "backspace") && n.length) { e.preventDefault(); setNuevo(n.slice(0, -1)); }
      else if ((k === "delete" || k === "backspace") && s >= 0) { e.preventDefault(); borrar(s); }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [activo, deshacer, rehacer, elegir, terminar, borrar]);

  if (!activo || !conf) return null;
  const n = lista.filter((e) => e.type === conf.tipo).length;
  const ayuda = herramienta === "fila"
    ? (nuevo.length ? `Sigue la fila. Doble clic o Intro para terminar: un ${conf.nombre} cada ${marco.entre} m` : `Toca donde empieza la fila de ${conf.plural}`)
    : herramienta === "rellenar"
      ? `Toca un bancal (o la finca) para llenarlo con un marco de ${marco.calle} × ${marco.entre} m`
      : herramienta === "poner"
    ? (conf.geom === "Point" ? `Toca el mapa para poner un ${conf.nombre}` : nuevo.length ? "Sigue con más puntos. Doble clic o Intro para terminar · Esc cancela" : `Toca el mapa para empezar el ${conf.nombre}`)
    : herramienta === "borrar" ? `Toca un ${conf.nombre} para quitarlo` : conf.geom === "Point" ? `Toca un ${conf.nombre} para elegirlo o arrástralo para moverlo` : `Toca un ${conf.nombre} para elegirlo`;

  const dibuja = !ocupado && (herramienta === "fila" || (herramienta === "poner" && conf.geom !== "Point"));
  const que = herramienta === "fila" ? "la fila" : `${conf.nombre.endsWith("a") ? "la" : "el"} ${conf.nombre}`;
  return (
    <div className="em-dock-zona">
      <AvisoDibujo mapa={mapa} modo={dibuja} trazando={nuevo.length > 0} que={que} />
      {!ocupado && !dibuja ? <p className="em-ayuda" role="status">{ayuda}</p> : null}
      <div className="em-dock" role="toolbar" aria-label={`Herramientas de ${conf.plural}`}>
        {(conf.herramientas || ["revisar", "poner", "borrar"]).map((h) => [h, ...NOMBRE_HERRAMIENTA[h]]).map(([h, txt, k]) => (
          <button key={h} type="button" className="em-dock__btn" aria-pressed={herramienta === h} onClick={() => elegir(h)} title={`${txt} (${k})`} disabled={ocupado}>
            <Icono d={I[h]} /><span>{txt}</span>
          </button>
        ))}
        {conf.tipo === "zone" ? (
          <button type="button" className="em-dock__btn" onClick={zonaEntera} disabled={ocupado || contorno.length < 3} title="Toda la parcela es esta zona">
            <Icono d={I.entera} /><span>Toda la parcela</span>
          </button>
        ) : null}
        <span className="em-dock__sep" aria-hidden="true" />
        <button type="button" className="em-dock__btn" onClick={deshacer} disabled={ocupado || !pasado.current.length} title="Deshacer (Ctrl+Z)"><Icono d={I.deshacer} /><span>Deshacer</span></button>
        <button type="button" className="em-dock__btn" onClick={rehacer} disabled={ocupado || !futuro.current.length} title="Rehacer (Ctrl+Y)"><Icono d={I.rehacer} /><span>Rehacer</span></button>
        <span className="em-dock__sep" aria-hidden="true" />
        <span className="em-dock__cuenta" aria-live="polite"><b>{n}</b><span>{n === 1 ? conf.nombre : conf.plural}</span></span>
      </div>
    </div>
  );
}
