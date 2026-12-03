// Editor del contorno de una parcela nueva (asistente «Añadir parcela», fase 1 del gemelo digital,
// docs/plan-gemelo-digital.md). MapLibre GL envuelto como componente React y registrado en Reflex
// desde demeter/components/editor_contorno.py.
//
//  · paso «contorno»: sin dibujo, el mapa se centra en «lugar» (Nominatim). Lejos (zoom < 15,5) no
//    se ponen puntos, para no marcar sin querer. Clic = vértice; clic en el primero, doble clic o Intro = cerrar. Cerrado, los
//    vértices se arrastran, el punto medio de cada lado crea uno nuevo y clic derecho / Supr lo quita.
//    Deshacer y rehacer (Ctrl+Z / Ctrl+Y), «Empezar de nuevo», superficie y perímetro en vivo.
//  · resto de pasos: el contorno se ve, pero ya no se edita.
//
// El componente avisa a Reflex con on_contorno({boundary, area_m2, perimetro_m, lado_max_m, valido,
// motivo}) cada vez que cambia el dibujo y con on_vista({zoom}) al mover el mapa.
// El borrador se guarda en este navegador: si se recarga la página, el dibujo sigue ahí.
//
// Software libre: maplibre-gl es BSD-3. Ortofoto PNOA y Catastro: citar la fuente (va en el mapa).
import { useCallback, useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { CapaMuros } from "./muros.jsx";
import { CapaElementos } from "./elementos.jsx";
import { AvisoDibujo, ZOOM_DIBUJO } from "./dibujo.jsx";

const OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
const PNOA =
  "https://www.ign.es/wmts/pnoa-ma?service=WMTS&request=GetTile&version=1.0.0&layer=OI.OrthoimageCoverage" +
  "&style=default&tilematrixset=GoogleMapsCompatible&tilematrix={z}&tilerow={y}&tilecol={x}&format=image/jpeg";
const CATASTRO =
  "https://ovc.catastro.meh.es/Cartografia/WMS/ServidorWMS.aspx?SERVICE=WMS&REQUEST=GetMap&VERSION=1.1.1" +
  "&LAYERS=Catastro&STYLES=&FORMAT=image/png&TRANSPARENT=true&SRS=EPSG:3857&WIDTH=256&HEIGHT=256&BBOX={bbox-epsg-3857}";
const NOMINATIM = "https://nominatim.openstreetmap.org";
const CENTRO_COSTA = [-3.53, 36.7585];
const BORRADOR = "demeter_parcela_borrador";
const LADO_DETECTOR_M = 450; // el detector de bancales trabaja con terrenos de hasta ~450 m de lado
const R = 6371008.8;
const VERDE = "#8fd46a";
const AMBAR = "#f2b134";
const ROJO = "#f07a45";

// ------------------------------------------------------------------------------- geometría
// Metros alrededor del primer punto (equirrectangular, como demeter/api/geo.py: de sobra para una finca).
function aMetros(pts) {
  const lat0 = (pts.reduce((s, p) => s + p[1], 0) / pts.length) * Math.PI / 180;
  const k = Math.cos(lat0);
  return pts.map(([lon, lat]) => [R * (lon * Math.PI / 180) * k, R * (lat * Math.PI / 180)]);
}

function medir(pts) {
  if (pts.length < 2) return { area: 0, perimetro: 0, lado: 0 };
  const m = aMetros(pts);
  let a = 0, per = 0;
  const n = m.length, cerrado = n >= 3;
  for (let i = 0; i < n; i++) {
    const j = (i + 1) % n;
    if (!cerrado && j === 0) break;
    a += m[i][0] * m[j][1] - m[j][0] * m[i][1];
    per += Math.hypot(m[j][0] - m[i][0], m[j][1] - m[i][1]);
  }
  const xs = m.map((p) => p[0]), ys = m.map((p) => p[1]);
  const lado = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
  return { area: cerrado ? Math.abs(a) / 2 : 0, perimetro: per, lado };
}

function cruza(a, b, c, d) {
  const o = (p, q, r) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
  return o(a, b, c) !== o(a, b, d) && o(c, d, a) !== o(c, d, b) && o(a, b, c) !== 0 && o(c, d, a) !== 0;
}

// ¿Algún lado se cruza con otro que no sea su vecino? (un «ocho» no es una parcela)
function seCruza(pts) {
  const n = pts.length;
  if (n < 4) return false;
  for (let i = 0; i < n; i++) {
    for (let j = i + 2; j < n; j++) {
      if (i === 0 && j === n - 1) continue;
      if (cruza(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n])) return true;
    }
  }
  return false;
}

function centro(pts) {
  const n = pts.length;
  return [pts.reduce((s, p) => s + p[0], 0) / n, pts.reduce((s, p) => s + p[1], 0) / n];
}

const r7 = (x) => Math.round(x * 1e7) / 1e7;
const anillo = (pts) => [...pts.map(([a, b]) => [r7(a), r7(b)]), [r7(pts[0][0]), r7(pts[0][1])]];

export const formatoArea = (m2) => (m2 >= 10000 ? `${(m2 / 10000).toLocaleString("es-ES", { maximumFractionDigits: 2 })} ha` : `${Math.round(m2).toLocaleString("es-ES")} m²`);
const formatoM = (m) => (m >= 1000 ? `${(m / 1000).toLocaleString("es-ES", { maximumFractionDigits: 2 })} km` : `${Math.round(m)} m`);

function resumen(pts, cerrado) {
  const { area, perimetro, lado } = medir(pts);
  let motivo = "";
  if (!cerrado) motivo = pts.length < 3 ? "Pon al menos 3 puntos" : "Cierra el contorno";
  else if (seCruza(pts)) motivo = "Hay lados que se cruzan";
  else if (area < 50) motivo = "La parcela es demasiado pequeña";
  const valido = !motivo;
  return {
    boundary: valido ? { type: "Polygon", coordinates: [anillo(pts)] } : null,
    area_m2: cerrado ? Math.round(area * 10) / 10 : 0,
    perimetro_m: Math.round(perimetro),
    lado_max_m: Math.round(lado),
    valido,
    motivo,
  };
}

// ------------------------------------------------------------------------------- GeoJSON
const fc = (features) => ({ type: "FeatureCollection", features });

function capas(pts, cerrado, cursor, estado) {
  const forma = [];
  if (cerrado && pts.length >= 3) {
    forma.push({ type: "Feature", properties: { estado }, geometry: { type: "Polygon", coordinates: [[...pts, pts[0]]] } });
  } else if (pts.length >= 1) {
    const linea = cursor ? [...pts, cursor] : pts;
    if (linea.length >= 2) forma.push({ type: "Feature", properties: { estado }, geometry: { type: "LineString", coordinates: linea } });
    if (cursor && pts.length >= 2) {
      forma.push({ type: "Feature", properties: { guia: true }, geometry: { type: "LineString", coordinates: [cursor, pts[0]] } });
    }
  }
  const vertices = pts.map((p, i) => ({ type: "Feature", properties: { i, primero: i === 0 && !cerrado && pts.length >= 3 }, geometry: { type: "Point", coordinates: p } }));
  const medios = cerrado
    ? pts.map((p, i) => {
        const q = pts[(i + 1) % pts.length];
        return { type: "Feature", properties: { i }, geometry: { type: "Point", coordinates: [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2] } };
      })
    : [];
  return { forma: fc(forma), vertices: fc(vertices), medios: fc(medios) };
}

function leerBorrador() {
  try {
    const b = JSON.parse(localStorage.getItem(BORRADOR) || "null");
    if (b && Array.isArray(b.pts) && b.pts.every((p) => Array.isArray(p) && p.length === 2)) return b;
  } catch (e) { /* sin almacenamiento: se empieza de cero */ }
  return null;
}

const creada = (paso) => paso === "bancales" || paso === "listo";

function guardarBorrador(pts, cerrado) {
  try {
    if (pts.length) localStorage.setItem(BORRADOR, JSON.stringify({ pts, cerrado }));
    else localStorage.removeItem(BORRADOR);
  } catch (e) { /* modo privado o almacenamiento bloqueado */ }
}

const Icono = ({ d, size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d.map((x, i) => <path key={i} d={x} />)}
  </svg>
);
const I = {
  deshacer: ["M9 14 4 9l5-5", "M4 9h10.5a5.5 5.5 0 0 1 0 11H11"],
  rehacer: ["m15 14 5-5-5-5", "M20 9H9.5a5.5 5.5 0 0 0 0 11H13"],
  papelera: ["M3 6h18", "M8 6V4h8v2", "M19 6l-1 14H6L5 6"],
  capas: ["m12 2 10 5-10 5L2 7z", "m2 17 10 5 10-5", "m2 12 10 5 10-5"],
  ubicar: ["M12 2v4", "M12 18v4", "M2 12h4", "M18 12h4", "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z"],
  buscar: ["M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z", "m20 20-3.5-3.5"],
  encuadrar: ["M4 9V4h5", "M15 4h5v5", "M20 15v5h-5", "M9 20H4v-5"],
};

// ------------------------------------------------------------------------------- componente
export function EditorContorno({
  paso = "datos", onContorno, onVista,
  forma = [], versionForma = 0, // modo manual (fase 2 del editor de fincas): al subir la versión, ese es el contorno
  lugar = "", // municipio o paraje de los datos: al entrar en «contorno» sin dibujo se centra ahí
  contorno = null, // contorno de la parcela ya creada (Polygon GeoJSON): el borrador se borró al crearla
  // paso «bancales» (fase 3): ver muros.jsx
  parcela = 0, muros = [], actuales = [], version = 0, iman = false, ocupado = false, detectando = false, dibujar = 0, onMuros, onIman,
  // editor por capas (fase 6, elementos.jsx): «bancales» o una capa de elementos (árboles…)
  capa = "bancales", elementos = [], elementosActuales = [], versionElementos = 0, defectoElemento = {}, onElementos,
  marcoPlantacion = { entre: 4, calle: 6 }, zonas = [], // fase 7: marco (m) y bancales guardados [[lon, lat]...]
  rellenarTodo = 0, // fase 7b: al subir, rellena todos los bancales
}) {
  const caja = useRef(null);
  const mapa = useRef(null);
  const [listo, setListo] = useState(false);
  const [sinWebgl, setSinWebgl] = useState(false);
  const inicial = useRef(leerBorrador());
  const [pts, setPts] = useState(inicial.current?.pts || []);
  const [cerrado, setCerrado] = useState(!!inicial.current?.cerrado);
  const [cursor, setCursor] = useState(null);
  const [sel, setSel] = useState(-1); // vértice seleccionado (para Supr)
  const [fondo, setFondo] = useState("satelite");
  const [catastro, setCatastro] = useState(false);
  const [busca, setBusca] = useState("");
  const [resultados, setResultados] = useState([]);
  const [buscando, setBuscando] = useState(false);
  const [aviso, setAviso] = useState("");
  const pasado = useRef([]);
  const futuro = useRef([]);
  const arrastre = useRef(null);
  const cb = useRef({});
  cb.current = { onContorno, onVista };
  const estado = useRef({});
  estado.current = { pts, cerrado, paso, sel };
  const editable = paso === "contorno";

  // ---- historial
  const fijar = useCallback((nuevos, nuevoCerrado, conHistorial = true) => {
    const { pts: p, cerrado: c } = estado.current;
    if (conHistorial) { pasado.current.push({ pts: p, cerrado: c }); futuro.current = []; }
    setPts(nuevos);
    setCerrado(nuevoCerrado);
  }, []);
  const deshacer = useCallback(() => {
    const prev = pasado.current.pop();
    if (!prev) return;
    futuro.current.push({ pts: estado.current.pts, cerrado: estado.current.cerrado });
    setPts(prev.pts); setCerrado(prev.cerrado); setSel(-1);
  }, []);
  const rehacer = useCallback(() => {
    const sig = futuro.current.pop();
    if (!sig) return;
    pasado.current.push({ pts: estado.current.pts, cerrado: estado.current.cerrado });
    setPts(sig.pts); setCerrado(sig.cerrado); setSel(-1);
  }, []);
  const borrarTodo = useCallback(() => { fijar([], false); setSel(-1); }, [fijar]);
  const cerrar = useCallback(() => {
    const { pts: p, cerrado: c } = estado.current;
    if (!c && p.length >= 3) { fijar(p, true); setCursor(null); }
  }, [fijar]);
  const quitarVertice = useCallback((i) => {
    const { pts: p, cerrado: c } = estado.current;
    if (i < 0 || i >= p.length) return;
    if (c && p.length <= 3) { setAviso("Una parcela necesita al menos 3 puntos"); return; }
    fijar(p.filter((_, k) => k !== i), c);
    setSel(-1);
  }, [fijar]);

  // ---- crear el mapa una vez
  useEffect(() => {
    let map;
    const b = inicial.current?.pts;
    try {
      map = new maplibregl.Map({
        container: caja.current,
        center: b && b.length ? centro(b) : CENTRO_COSTA,
        zoom: b && b.length ? 17 : 13,
        maxZoom: 20.5,
        attributionControl: false,
        doubleClickZoom: false,
        style: {
          version: 8,
          sources: {
            osm: { type: "raster", tiles: [OSM], tileSize: 256, maxzoom: 19, attribution: "© colaboradores de OpenStreetMap" },
            pnoa: { type: "raster", tiles: [PNOA], tileSize: 256, maxzoom: 20, attribution: "Ortofoto PNOA: CC BY 4.0 scne.es (IGN)" },
            catastro: { type: "raster", tiles: [CATASTRO], tileSize: 256, attribution: "Catastro: Dirección General del Catastro" },
            forma: { type: "geojson", data: fc([]) },
            vertices: { type: "geojson", data: fc([]) },
            medios: { type: "geojson", data: fc([]) },
          },
          layers: [
            { id: "fondo", type: "background", paint: { "background-color": "#1c231d" } },
            { id: "osm", type: "raster", source: "osm", layout: { visibility: "none" } },
            { id: "pnoa", type: "raster", source: "pnoa" },
            { id: "catastro", type: "raster", source: "catastro", layout: { visibility: "none" }, paint: { "raster-opacity": 0.85 } },
            {
              id: "forma-relleno", type: "fill", source: "forma", filter: ["==", ["geometry-type"], "Polygon"],
              paint: { "fill-color": ["match", ["get", "estado"], "mal", ROJO, VERDE], "fill-opacity": 0.18 },
            },
            // halo oscuro debajo de la línea: se lee igual sobre ortofoto clara u oscura
            { id: "forma-halo", type: "line", source: "forma", filter: ["!", ["has", "guia"]], layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#0b120c", "line-width": 6, "line-opacity": 0.45 } },
            {
              id: "forma-linea", type: "line", source: "forma", filter: ["!", ["has", "guia"]], layout: { "line-join": "round", "line-cap": "round" },
              paint: { "line-color": ["match", ["get", "estado"], "mal", ROJO, "abierto", AMBAR, VERDE], "line-width": 3 },
            },
            { id: "forma-guia", type: "line", source: "forma", filter: ["has", "guia"], paint: { "line-color": "#ffffff", "line-width": 1.5, "line-dasharray": [2, 3], "line-opacity": 0.7 } },
            {
              id: "medios", type: "circle", source: "medios",
              paint: { "circle-radius": 5, "circle-color": "#ffffff", "circle-opacity": 0.55, "circle-stroke-color": "#0b120c", "circle-stroke-width": 1, "circle-stroke-opacity": 0.5 },
            },
            {
              id: "vertices", type: "circle", source: "vertices",
              paint: {
                "circle-radius": ["case", ["get", "primero"], 9, 6.5],
                "circle-color": ["case", ["get", "primero"], VERDE, "#ffffff"],
                "circle-stroke-color": "#0b120c", "circle-stroke-width": 2,
              },
            },
          ],
        },
      });
    } catch (e) {
      setSinWebgl(true);
      return undefined;
    }
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    map.on("load", () => setListo(true));
    const vista = () => {
      const c = map.getCenter();
      cb.current.onVista?.({ zoom: Math.round(map.getZoom() * 10) / 10, centro: [c.lng, c.lat] });
    };
    map.on("moveend", vista);
    map.once("load", vista);
    mapa.current = map;
    const medida = new ResizeObserver(() => map.resize());
    medida.observe(caja.current);
    return () => { medida.disconnect(); map.remove(); mapa.current = null; };
  }, []);

  // ---- pintar
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const r = resumen(pts, cerrado);
    const est = cerrado ? (r.valido ? "ok" : "mal") : "abierto";
    const d = capas(pts, cerrado, editable && !cerrado ? cursor : null, est);
    map.getSource("forma").setData(d.forma);
    map.getSource("vertices").setData(editable ? d.vertices : fc([]));
    map.getSource("medios").setData(editable ? d.medios : fc([]));
  }, [pts, cerrado, cursor, listo, editable]);

  // Vértice seleccionado: más grande y en ámbar.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    map.setPaintProperty("vertices", "circle-color", ["case", ["==", ["get", "i"], sel], AMBAR, ["get", "primero"], VERDE, "#ffffff"]);
    map.setPaintProperty("vertices", "circle-radius", ["case", ["==", ["get", "i"], sel], 9, ["get", "primero"], 9, 6.5]);
  }, [sel, listo]);

  // ---- avisar a Reflex y guardar el borrador
  useEffect(() => {
    if (creada(paso)) return; // la parcela ya existe: su contorno ya no se guarda ni se cambia
    guardarBorrador(pts, cerrado);
    cb.current.onContorno?.(resumen(pts, cerrado));
  }, [pts, cerrado]); // eslint-disable-line react-hooks/exhaustive-deps

  // En cuanto la parcela existe («bancales» o «listo») se olvida el borrador del contorno: si no,
  // el siguiente «Añadir parcela» recuperaría el de una finca ya creada. Si se empieza otra
  // desde «listo», también se borra el dibujo.
  const pasoAntes = useRef(paso);
  const encuadrada = useRef(false); // ya se encuadró la parcela creada
  useEffect(() => {
    if (creada(paso)) guardarBorrador([], false);
    else if (pasoAntes.current === "listo") {
      pasado.current = []; futuro.current = [];
      setPts([]); setCerrado(false); setSel(-1);
      encuadrada.current = false;
    }
    pasoAntes.current = paso;
  }, [paso]);

  // Parcela ya creada y sin dibujo (se recargó la página en «bancales»): el contorno sale del estado.
  useEffect(() => {
    if (!creada(paso) || estado.current.pts.length) return;
    const ring = contorno?.coordinates?.[0];
    if (!Array.isArray(ring) || ring.length < 4) return;
    setPts(ring.slice(0, -1).map(([a, b]) => [a, b]));
    setCerrado(true);
  }, [contorno, paso]); // eslint-disable-line react-hooks/exhaustive-deps

  // Con la parcela creada, encuadrarla una vez en cuanto haya mapa y contorno (también tras recargar).
  useEffect(() => {
    if (!listo || !creada(paso) || pts.length < 3 || encuadrada.current) return;
    encuadrada.current = true;
    encuadrar(false);
  }, [listo, paso, pts]); // eslint-disable-line react-hooks/exhaustive-deps


  // ---- fondo y catastro
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    map.setLayoutProperty("osm", "visibility", fondo === "mapa" ? "visible" : "none");
    map.setLayoutProperty("pnoa", "visibility", fondo === "satelite" ? "visible" : "none");
    map.setLayoutProperty("catastro", "visibility", catastro ? "visible" : "none");
  }, [fondo, catastro, listo]);

  // ---- al cambiar de paso: encuadrar el contorno cuando ya no se edita
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    map.getCanvas().style.cursor = editable && !cerrado ? "crosshair" : "";
    if ((paso === "datos" || paso === "bancales" || paso === "listo") && pts.length >= 3) encuadrar(true);
    // con los muros encima, el relleno del contorno casi desaparece para no tapar la ortofoto
    map.setPaintProperty("forma-relleno", "fill-opacity", paso === "bancales" || paso === "listo" ? 0.04 : 0.18);
    if (!editable) { setSel(-1); setCursor(null); }
  }, [paso, listo]); // eslint-disable-line react-hooks/exhaustive-deps

  const encuadrar = (suave) => {
    const map = mapa.current;
    const p = estado.current.pts;
    if (!map || p.length < 2) return;
    const b = new maplibregl.LngLatBounds();
    p.forEach((x) => b.extend(x));
    const ancho = caja.current?.clientWidth || 800;
    const m = Math.min(90, ancho * 0.12);
    const tapa = caja.current ? parseFloat(getComputedStyle(caja.current).getPropertyValue("--pn-tapa")) || 0 : 0;
    map.fitBounds(b, { padding: { top: m, bottom: m, left: m, right: m + tapa }, maxZoom: 19, duration: suave ? 700 : 0 });
  };

  // ---- interacción con el ratón / dedo
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return undefined;
    const tolerancia = (e) => [[e.point.x - 10, e.point.y - 10], [e.point.x + 10, e.point.y + 10]];
    const tocado = (e, capa) => map.queryRenderedFeatures(tolerancia(e), { layers: [capa] })[0];

    const alClic = (e) => {
      const { pts: p, cerrado: c, paso: ps } = estado.current;
      if (ps !== "contorno" || arrastre.current?.movido) return;
      if (!p.length && map.getZoom() < ZOOM_DIBUJO) { setAviso("Acerca más el mapa para poner la primera esquina."); return; }
      if (c) {
        const v = tocado(e, "vertices");
        setSel(v ? v.properties.i : -1);
        return;
      }
      const v = tocado(e, "vertices");
      if (v && v.properties.i === 0 && p.length >= 3) { cerrar(); return; }
      const ll = [e.lngLat.lng, e.lngLat.lat];
      fijar([...p, ll], false);
    };
    const alDobleClic = (e) => {
      const { pts: p, cerrado: c, paso: ps } = estado.current;
      if (ps !== "contorno" || c) return;
      e.preventDefault();
      // los dos clics del doble clic ya pusieron dos puntos en el mismo sitio: sobra uno
      const n = p.length;
      const repetido = n >= 2 && Math.abs(p[n - 1][0] - p[n - 2][0]) < 3e-6 && Math.abs(p[n - 1][1] - p[n - 2][1]) < 3e-6;
      const q = repetido ? p.slice(0, -1) : p;
      if (q.length >= 3) { setPts(q); setCerrado(true); setCursor(null); }
    };
    const alMover = (e) => {
      const { cerrado: c, paso: ps } = estado.current;
      if (ps !== "contorno") return;
      const a = arrastre.current;
      if (a) {
        a.movido = true;
        const ll = [e.lngLat.lng, e.lngLat.lat];
        setPts((p) => p.map((x, k) => (k === a.i ? ll : x)));
        return;
      }
      if (!c) setCursor([e.lngLat.lng, e.lngLat.lat]);
      const encima = tocado(e, "vertices") || (c && tocado(e, "medios"));
      map.getCanvas().style.cursor = encima ? (c ? "grab" : "pointer") : c ? "" : "crosshair";
    };
    const empezarArrastre = (e) => {
      const { pts: p, cerrado: c, paso: ps } = estado.current;
      if (ps !== "contorno" || !c) return;
      if (e.originalEvent && "button" in e.originalEvent && e.originalEvent.button !== 0) return;
      const v = tocado(e, "vertices");
      const m = !v && tocado(e, "medios");
      if (!v && !m) return;
      e.preventDefault();
      pasado.current.push({ pts: p, cerrado: c });
      futuro.current = [];
      let i;
      if (v) i = v.properties.i;
      else {
        i = m.properties.i + 1;
        const nuevo = [...p];
        nuevo.splice(i, 0, m.geometry.coordinates);
        setPts(nuevo);
      }
      setSel(i);
      arrastre.current = { i, movido: !!m };
      map.dragPan.disable();
      map.getCanvas().style.cursor = "grabbing";
    };
    const soltar = () => {
      const a = arrastre.current;
      if (!a) return;
      map.dragPan.enable();
      map.getCanvas().style.cursor = "";
      // si no se movió (un clic sobre un vértice), no se guarda un paso de historial vacío
      if (!a.movido) pasado.current.pop();
      setTimeout(() => { arrastre.current = null; }, 0);
    };
    const menu = (e) => {
      const { cerrado: c, paso: ps } = estado.current;
      if (ps !== "contorno" || !c) return;
      const v = tocado(e, "vertices");
      if (v) { e.preventDefault(); quitarVertice(v.properties.i); }
    };
    const fuera = () => setCursor(null);

    map.on("click", alClic);
    map.on("dblclick", alDobleClic);
    map.on("mousemove", alMover);
    map.on("touchmove", alMover);
    map.on("mousedown", empezarArrastre);
    map.on("touchstart", empezarArrastre);
    map.on("mouseup", soltar);
    map.on("touchend", soltar);
    map.on("contextmenu", menu);
    map.getCanvas().addEventListener("mouseleave", fuera);
    return () => {
      map.off("click", alClic); map.off("dblclick", alDobleClic); map.off("mousemove", alMover); map.off("touchmove", alMover);
      map.off("mousedown", empezarArrastre); map.off("touchstart", empezarArrastre); map.off("mouseup", soltar); map.off("touchend", soltar);
      map.off("contextmenu", menu);
      map.getCanvas().removeEventListener("mouseleave", fuera);
    };
  }, [listo, fijar, cerrar, quitarVertice]);

  // ---- teclado
  useEffect(() => {
    if (!editable) return undefined;
    const tecla = (e) => {
      const t = e.target;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      const mod = e.ctrlKey || e.metaKey;
      const { cerrado: c, pts: p, sel: s } = estado.current;
      if (mod && e.key.toLowerCase() === "z" && !e.shiftKey) { e.preventDefault(); deshacer(); }
      else if (mod && (e.key.toLowerCase() === "y" || (e.key.toLowerCase() === "z" && e.shiftKey))) { e.preventDefault(); rehacer(); }
      else if (e.key === "Enter" && !c) { e.preventDefault(); cerrar(); }
      else if (e.key === "Escape") { setSel(-1); setCursor(null); }
      else if ((e.key === "Delete" || e.key === "Backspace") && c && s >= 0) { e.preventDefault(); quitarVertice(s); }
      else if (e.key === "Backspace" && !c && p.length) { e.preventDefault(); fijar(p.slice(0, -1), false); }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [editable, deshacer, rehacer, cerrar, quitarVertice, fijar]);

  useEffect(() => {
    if (!aviso) return undefined;
    const t = setTimeout(() => setAviso(""), 2600);
    return () => clearTimeout(t);
  }, [aviso]);

  // ---- buscador
  const buscar = (ev) => { ev.preventDefault(); buscarTexto(busca.trim()); };
  // auto: el municipio de los datos; con varios resultados va al primero y deja la lista para cambiar
  const buscarTexto = async (q, auto = false) => {
    if (!q) return;
    const coords = q.match(/^\s*(-?\d+(?:[.,]\d+)?)\s*[,;\s]\s*(-?\d+(?:[.,]\d+)?)\s*$/);
    if (coords) {
      const lat = parseFloat(coords[1].replace(",", ".")), lon = parseFloat(coords[2].replace(",", "."));
      if (Math.abs(lat) <= 90 && Math.abs(lon) <= 180) { mapa.current?.flyTo({ center: [lon, lat], zoom: 17 }); setResultados([]); return; }
    }
    setBuscando(true);
    try {
      const r = await fetch(`${NOMINATIM}/search?format=jsonv2&limit=5&countrycodes=es&accept-language=es&q=${encodeURIComponent(q)}`);
      const j = r.ok ? await r.json() : [];
      const res = j.map((x) => ({ nombre: x.display_name, lon: +x.lon, lat: +x.lat, bbox: x.boundingbox }));
      if (auto && res.length) { ir(res[0]); if (res.length > 1) setResultados(res.slice(1)); }
      else setResultados(res);
      if (!j.length) setAviso(auto ? `No he encontrado «${q}». Búscalo arriba o mueve el mapa.` : "No he encontrado ese sitio. Prueba con el municipio o con coordenadas.");
    } catch (e) {
      setAviso("El buscador no responde. Mueve el mapa a mano o pega coordenadas.");
    } finally {
      setBuscando(false);
    }
  };
  const ir = (x) => {
    const map = mapa.current;
    setResultados([]);
    setBusca(x.nombre.split(",")[0]);
    if (!map) return;
    if (x.bbox) {
      const [s, n, w, e] = x.bbox.map(Number);
      map.fitBounds([[w, s], [e, n]], { padding: 40, maxZoom: 17 });
    } else map.flyTo({ center: [x.lon, x.lat], zoom: 16 });
  };
  // la forma se pone en cuanto llega; se encuadra cuando el mapa está listo (al cambiar el borde llega antes)
  const porEncuadrar = useRef(false);
  useEffect(() => {
    if (!versionForma || forma.length < 3) return;
    fijar(forma, true);
    porEncuadrar.current = true;
  }, [versionForma]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!listo || !porEncuadrar.current || pts.length < 3) return;
    porEncuadrar.current = false;
    setTimeout(() => encuadrar(true), 50); // tras pintar: encuadrar lee las esquinas nuevas
  }, [listo, pts]); // eslint-disable-line react-hooks/exhaustive-deps

  const lugarBuscado = useRef("");
  useEffect(() => {
    if (!listo || paso !== "contorno" || pts.length || !lugar.trim() || lugarBuscado.current === lugar) return;
    lugarBuscado.current = lugar;
    setBusca(lugar);
    buscarTexto(lugar.trim(), true);
  }, [listo, paso, lugar]); // eslint-disable-line react-hooks/exhaustive-deps
  const miUbicacion = () => {
    if (!navigator.geolocation) { setAviso("Este navegador no sabe dónde estás."); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => mapa.current?.flyTo({ center: [p.coords.longitude, p.coords.latitude], zoom: 17 }),
      () => setAviso("No he podido saber dónde estás (permiso denegado o sin señal)."),
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };

  const r = resumen(pts, cerrado);
  const grande = r.lado_max_m > LADO_DETECTOR_M;
  const ayuda = !editable ? "" : !pts.length ? "Toca el mapa para poner la primera esquina de tu parcela"
    : !cerrado ? (pts.length < 3 ? "Sigue el borde poniendo esquinas" : "Toca el primer punto o pulsa Intro para cerrar")
    : r.valido ? "Arrastra los puntos para ajustar. Los puntos pequeños añaden una esquina." : r.motivo;

  return (
    <div className={`ec ec--${paso}`}>
      <div ref={caja} className="ec__lienzo" role="application" aria-label="Mapa para dibujar el contorno de la parcela" />
      {sinWebgl ? <p className="ec__aviso ec__aviso--fijo">Este navegador no puede dibujar el mapa (le falta WebGL).</p> : null}

      {paso === "contorno" && !sinWebgl ? (
        <div className="ec__arriba">
          <form className="ec__buscar" onSubmit={buscar} role="search">
            <Icono d={I.buscar} />
            <input
              type="search"
              value={busca}
              onChange={(e) => setBusca(e.target.value)}
              placeholder="Municipio, paraje o «36.75, -3.53»"
              aria-label="Buscar un sitio en el mapa"
            />
            {buscando ? <span className="ec__girando" aria-hidden="true" /> : null}
            <button type="button" className="ec__icono" onClick={miUbicacion} title="Mi ubicación" aria-label="Ir a mi ubicación"><Icono d={I.ubicar} /></button>
          </form>
          {resultados.length ? (
            <ul className="ec__resultados" role="listbox" aria-label="Resultados de la búsqueda">
              {resultados.map((x, i) => (
                <li key={i}><button type="button" onClick={() => ir(x)}>{x.nombre}</button></li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {!sinWebgl ? (
        <div className="ec__herramientas" role="toolbar" aria-label="Herramientas del mapa">
          <button type="button" className="ec__icono" aria-pressed={fondo === "satelite"} onClick={() => setFondo(fondo === "satelite" ? "mapa" : "satelite")} title={fondo === "satelite" ? "Ver mapa" : "Ver ortofoto"}>
            <Icono d={I.capas} /><span>{fondo === "satelite" ? "Ortofoto" : "Mapa"}</span>
          </button>
          <button type="button" className="ec__icono" aria-pressed={catastro} onClick={() => setCatastro(!catastro)} title="Lindes del Catastro">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true"><path d="M3 3h8v8H3zM13 3h8v5h-8zM13 10h8v11h-8zM3 13h8v8H3z" /></svg>
            <span>Catastro</span>
          </button>
          {pts.length >= 2 ? (
            <button type="button" className="ec__icono" onClick={() => encuadrar(true)} title="Encuadrar la parcela"><Icono d={I.encuadrar} /><span>Encuadrar</span></button>
          ) : null}
          {editable ? (
            <>
              <span className="ec__sep" aria-hidden="true" />
              <button type="button" className="ec__icono" onClick={deshacer} disabled={!pasado.current.length} title="Deshacer (Ctrl+Z)"><Icono d={I.deshacer} /><span>Deshacer</span></button>
              <button type="button" className="ec__icono" onClick={rehacer} disabled={!futuro.current.length} title="Rehacer (Ctrl+Y)"><Icono d={I.rehacer} /><span>Rehacer</span></button>
              <button type="button" className="ec__icono" onClick={borrarTodo} disabled={!pts.length} title="Empezar de nuevo"><Icono d={I.papelera} /><span>Borrar</span></button>
            </>
          ) : null}
        </div>
      ) : null}

      {editable && !sinWebgl ? (
        <div className="ec__abajo">
          <AvisoDibujo mapa={listo ? mapa.current : null} modo={editable && !cerrado} trazando={pts.length > 0} que="el contorno"
            fin="Toca el primer punto o haz doble clic para cerrarlo" />
          <p className={`ec__ayuda${cerrado && !r.valido ? " ec__ayuda--mal" : ""}`} role="status">{ayuda}</p>
          {pts.length >= 2 ? (
            <div className="ec__cifras" aria-label="Medidas del contorno">
              <span><small>Superficie</small><b>{cerrado ? formatoArea(r.area_m2) : "—"}</b></span>
              <span><small>Perímetro</small><b>{formatoM(r.perimetro_m)}</b></span>
              <span><small>Esquinas</small><b>{pts.length}</b></span>
            </div>
          ) : null}
          {grande && cerrado ? (
            <p className="ec__nota">Mide {formatoM(r.lado_max_m)} de lado: la detección automática de bancales trabaja con terrenos de hasta ~{LADO_DETECTOR_M} m. Puedes guardarla igual.</p>
          ) : null}
        </div>
      ) : null}

      {listo && parcela ? (
        <CapaMuros
          mapa={mapa.current}
          activo={paso === "bancales" && capa === "bancales"}
          visible={paso === "bancales" || paso === "listo"}
          parcela={parcela}
          actuales={actuales}
          dibujar={dibujar}
          entrada={muros}
          version={version}
          iman={iman}
          ocupado={ocupado}
          detectando={detectando}
          onMuros={onMuros}
          onIman={onIman}
        />
      ) : null}
      {listo && parcela ? (
        <CapaElementos
          mapa={mapa.current}
          capa={capa}
          activo={paso === "bancales" && capa !== "bancales"}
          visible={paso === "bancales" || paso === "listo"}
          parcela={parcela}
          actuales={elementosActuales}
          entrada={elementos}
          version={versionElementos}
          defecto={defectoElemento}
          marco={marcoPlantacion}
          rellenarTodo={rellenarTodo}
          zonas={zonas}
          contorno={contorno?.coordinates?.[0] || []}
          ocupado={ocupado}
          onElementos={onElementos}
        />
      ) : null}

      {aviso ? <p className="ec__aviso" role="alert">{aviso}</p> : null}
    </div>
  );
}
