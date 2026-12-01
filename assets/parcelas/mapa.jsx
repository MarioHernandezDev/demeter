// Mapa de la pantalla de parcelas (C4, issue #31): MapLibre GL con teselas de OpenStreetMap o la
// ortofoto PNOA del IGN y el relieve de AWS Open Data, envuelto como componente React y registrado en Reflex desde
// demeter/components/mapa_parcelas.py. Estilos de marcadores, ficha y controles: assets/parcelas/mapa.css.
//
//  · Cada finca se dibuja con su contorno (parcels.boundary) si lo tiene, y si no como un círculo en
//    su centro. Relleno suave + borde según el estado; «sin señal» va rayado y con el borde discontinuo.
//  · Los colores salen de los tokens CSS de .parc (getComputedStyle), los mismos que la leyenda, y se
//    repintan al cambiar de tema.
//  · Capas: «estado», «humedad», «depositos» y «sin_senal». Al cambiar de capa los colores cambian en «ola»
//    (de oeste a este) con feature-state.
//  · Marcadores HTML por diferencia: un Map id → marcador. Solo se crean los nuevos, se quitan los que
//    desaparecen y el resto se actualiza en sitio (así el pulso y la ficha no parpadean en cada refresco).
//  · La ficha flotante es un marcador más, sobre la finca destacada. Al cambiar `seleccionada` la cámara vuela
//    hasta ella dejándola en el hueco libre entre los paneles (--parc-izq/der/arr/abajo del CSS).
//    `resaltada` (ratón o foco en la lista) solo resalta: no mueve la cámara.
//  · Relieve: sombreado suave siempre y, con «3D», el terreno levantado y la cámara inclinada.
//  · Modo colocar («Añadir parcela», C7): con `colocando` el cursor es una mira, sale un aviso flotante, las fincas y los
//    marcadores no se eligen y un clic emite onColocar(lat, lon) con 6 decimales. `pin` ([lat, lon]) pinta la chincheta
//    (cae con rebote corto y onda al colocarla con el clic; si se editan las coordenadas a mano, solo se mueve).
//  · Ganchos para el JS de animaciones: el canvas (.maplibregl-canvas, preserveDrawingBuffer), el evento
//    window «parc:mapa-listo» (primer idle) y «parc:marcadores» (detail.nodos: los .pm-tag recién creados).
//
// Software libre: maplibre-gl es BSD-3. Las teselas piden citar la fuente (va en el mapa).
import { useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

const OSM = "https://tile.openstreetmap.org/{z}/{x}/{y}.png";
// Ortofoto PNOA del IGN por WMTS: teselas ya hechas (más rápido y nítido que pedir la imagen por WMS).
const PNOA =
  "https://www.ign.es/wmts/pnoa-ma?service=WMTS&request=GetTile&version=1.0.0&layer=OI.OrthoimageCoverage" +
  "&style=default&tilematrixset=GoogleMapsCompatible&tilematrix={z}&tilerow={y}&tilecol={x}&format=image/jpeg";
// Relieve: teselas de elevación Terrarium de AWS Open Data (Mapzen/Tilezen), gratis y sin clave.
// OJO: van en codificación «terrarium»; con la de por defecto («mapbox») las alturas salen mal.
const RELIEVE = "https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png";
const EXAGERACION = 1.4; // la Costa Tropical sube rápido del mar a la sierra: un poco más se lee mejor
const VISTA_3D = { pitch: 60, bearing: -18 };
const CENTRO_COSTA = [-3.6, 36.74]; // Costa Tropical, por si aún no hay fincas
const PASO_OLA_MS = 75; // entre una finca y la siguiente al cambiar de capa
const MOVIL_PX = 760;

const quieto = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;
const inOut = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2); // easeInOutCubic
const fmt = (n, d = 0) => new Intl.NumberFormat("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d }).format(n);

// ------------------------------------------------------------------------------------------ colores
// Los colores no se escriben aquí: se leen de los tokens de .parc (parcelas.css), los mismos que pinta la leyenda.
function paleta(caja) {
  const cs = getComputedStyle(caja?.closest(".parc") || document.documentElement);
  const t = (n, d) => cs.getPropertyValue(n).trim() || d;
  return {
    ok: t("--p-ok", "#2f8a63"), alerta: t("--p-acento", "#b33a12"), sin: t("--p-sin", "#8a9499"), aviso: t("--p-aviso", "#a8730f"),
    vacio: t("--p-vacio", "#b7c0c4"), seco: t("--p-seco", "#d9822b"), humedo: t("--p-humedo", "#2f86b8"), agua: t("--p-agua", "#2f6f91"),
    tinta: t("--p-tinta", "#12181a"), papel: t("--p-papel", "#eceeed"), papel2: t("--p-papel-2", "#e3e6e5"),
  };
}

// Patrón rayado de «sin señal» (se dibuja en un canvas pequeño; cambia con el tema).
function imagenRayado(color) {
  const n = 12;
  const c = document.createElement("canvas");
  c.width = c.height = n;
  const g = c.getContext("2d");
  g.strokeStyle = color;
  g.lineWidth = 1.6;
  g.beginPath();
  for (const d of [-n, 0, n]) { g.moveTo(d, n); g.lineTo(d + n, 0); }
  g.stroke();
  return g.getImageData(0, 0, n, n);
}

// Capa activa de cada finca: viene de feature-state para poder cambiarla finca a finca («ola»).
const capaDe = ["coalesce", ["feature-state", "capa"], "estado"];

function colores(P) {
  const estado = ["match", ["get", "estado"], "ok", P.ok, "alerta", P.alerta, "sin_senal", P.sin, P.vacio];
  const humedad = ["case", ["<", ["get", "humedad"], 0], P.vacio, ["step", ["get", "humedad"], P.seco, 25, P.aviso, 35, P.ok, 60, P.humedo]];
  const deposito = ["case", ["<", ["get", "deposito"], 0], P.vacio, ["step", ["get", "deposito"], P.alerta, 20, P.aviso, 50, P.agua]];
  return ["match", capaDe, "humedad", humedad, "depositos", deposito, estado];
}
// En la capa «sin señal» solo se ven las fincas con algún sensor callado.
const apagada = ["case", ["all", ["==", capaDe, "sin_senal"], ["==", ["get", "sin_senal"], 0]], 0.25, 1];
const ancho = ["case", ["boolean", ["feature-state", "dest"], false], 4.5, ["boolean", ["feature-state", "hl"], false], 4, 2.5];

function aplicarPaleta(map, caja, fondo) {
  const P = paleta(caja);
  const oscuro = document.documentElement.classList.contains("dark");
  const color = colores(P);
  map.setPaintProperty("fondo", "background-color", P.papel2);
  // Rasters apagados: los paneles y los datos tienen que destacar sobre el mapa.
  const sat = fondo === "satelite";
  for (const id of ["osm", "pnoa"]) {
    map.setPaintProperty(id, "raster-saturation", sat ? (oscuro ? -0.35 : -0.2) : oscuro ? -0.6 : -0.45);
    map.setPaintProperty(id, "raster-contrast", oscuro ? -0.05 : -0.15);
    map.setPaintProperty(id, "raster-brightness-min", oscuro ? 0.02 : 0.06);
    map.setPaintProperty(id, "raster-brightness-max", oscuro ? 0.5 : 0.96);
  }
  map.setPaintProperty("sombras", "hillshade-exaggeration", oscuro ? 0.3 : 0.22);
  map.setPaintProperty("sombras", "hillshade-shadow-color", oscuro ? "#000000" : "#3b4a35");
  map.setPaintProperty("sombras", "hillshade-highlight-color", oscuro ? "#56635b" : "#ffffff");
  map.setPaintProperty("fincas-relleno", "fill-color", color);
  map.setPaintProperty("fincas-relleno", "fill-opacity", ["*", 0.22, apagada]);
  map.setPaintProperty("fincas-rayado", "fill-opacity", ["case", ["any", ["==", capaDe, "humedad"], ["==", capaDe, "depositos"]], 0, ["*", 0.6, apagada]]);
  for (const id of ["fincas-borde", "fincas-borde-discontinuo"]) {
    map.setPaintProperty(id, "line-color", color);
    map.setPaintProperty(id, "line-opacity", apagada);
    map.setPaintProperty(id, "line-width", ancho);
  }
  map.setPaintProperty("fincas-punto", "circle-color", color);
  map.setPaintProperty("fincas-punto", "circle-opacity", ["*", 0.4, apagada]);
  map.setPaintProperty("fincas-punto", "circle-stroke-color", P.papel);
  if (map.hasImage("rayado")) map.removeImage("rayado");
  map.addImage("rayado", imagenRayado(P.sin));
}

function aplicarFondo(map, fondo) {
  map.setLayoutProperty("osm", "visibility", fondo === "satelite" ? "none" : "visible");
  map.setLayoutProperty("pnoa", "visibility", fondo === "satelite" ? "visible" : "none");
}

// ------------------------------------------------------------------------------------------ datos
// Polígono GeoJSON de la finca o, si no tiene contorno, null (se pinta como punto).
const contorno = (f) => (f.boundary && f.boundary.type === "Polygon" ? f.boundary : null);
const conCoords = (f) => f.lon != null && f.lat != null;

function datos(fincas) {
  const poligonos = [];
  const puntos = [];
  for (const f of fincas) {
    const props = { id: f.id, estado: f.estado, humedad: f.humedad ?? -1, deposito: f.deposito ?? -1, sin_senal: f.n_sin_senal };
    const poly = contorno(f);
    if (poly) poligonos.push({ type: "Feature", geometry: poly, properties: props });
    if (conCoords(f)) {
      puntos.push({ type: "Feature", geometry: { type: "Point", coordinates: [f.lon, f.lat] }, properties: { ...props, con_contorno: !!poly } });
    }
  }
  return {
    poligonos: { type: "FeatureCollection", features: poligonos },
    puntos: { type: "FeatureCollection", features: puntos },
  };
}

function limites(fincas) {
  const b = new maplibregl.LngLatBounds();
  let alguna = false;
  for (const f of fincas) {
    const poly = contorno(f);
    if (poly) for (const [lon, lat] of poly.coordinates[0]) { b.extend([lon, lat]); alguna = true; }
    else if (conCoords(f)) { b.extend([f.lon, f.lat]); alguna = true; }
  }
  return alguna ? b : null;
}

// ------------------------------------------------------------------------------------------ entrada
// Los contornos se «dibujan» al entrar: una capa SVG temporal con el mismo color y grosor traza cada polígono
// (stroke-dashoffset de 1 a 0 con pathLength=1) mientras los bordes de MapLibre se esconden; al acabar, estos
// vuelven. Se corta si el usuario mueve el mapa. Solo se llama la primera vez (parcelas.js no interviene).
function dibujarContornos(map, caja, fincas, P) {
  const polis = fincas.filter((f) => contorno(f));
  if (!polis.length || quieto() || !caja) return;
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("class", "pm__trazo");
  svg.setAttribute("aria-hidden", "true");
  const color = { alerta: P.alerta, sin_senal: P.sin, ok: P.ok };
  const capas = ["fincas-borde", "fincas-borde-discontinuo"];
  const animaciones = polis.map((f, k) => {
    const d = contorno(f).coordinates[0].map(([lo, la], i) => { const p = map.project([lo, la]); return `${i ? "L" : "M"}${p.x.toFixed(1)} ${p.y.toFixed(1)}`; }).join("") + "Z";
    const c = color[f.estado] || P.vacio;
    const relleno = document.createElementNS(NS, "path");
    relleno.setAttribute("d", d); relleno.setAttribute("fill", c);
    const borde = document.createElementNS(NS, "path");
    borde.setAttribute("d", d); borde.setAttribute("fill", "none"); borde.setAttribute("stroke", c); borde.setAttribute("stroke-width", "2.5");
    borde.setAttribute("stroke-linejoin", "round"); borde.setAttribute("pathLength", "1"); borde.setAttribute("stroke-dasharray", "1 1");
    svg.append(relleno, borde);
    const delay = k * 140;
    return [
      relleno.animate([{ fillOpacity: 0 }, { fillOpacity: 0, offset: 0.6 }, { fillOpacity: 0.22 }], { duration: 1000, delay, easing: "ease-out", fill: "both" }),
      borde.animate([{ strokeDashoffset: 1 }, { strokeDashoffset: 0 }], { duration: 950, delay, easing: "cubic-bezier(.65, 0, .35, 1)", fill: "both" }),
    ];
  });
  caja.appendChild(svg);
  for (const id of capas) map.setPaintProperty(id, "line-opacity", 0);
  map.setPaintProperty("fincas-relleno", "fill-opacity", 0);
  let hecho = false;
  const fin = () => {
    if (hecho) return;
    hecho = true;
    map.off("movestart", fin);
    for (const id of capas) map.setPaintProperty(id, "line-opacity", apagada);
    map.setPaintProperty("fincas-relleno", "fill-opacity", ["*", 0.22, apagada]);
    const sal = svg.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 300, fill: "forwards" });
    sal.onfinish = () => svg.remove();
  };
  map.on("movestart", fin);
  setTimeout(fin, 950 + (polis.length - 1) * 140 + 80);
}

// ------------------------------------------------------------------------------------------ cámara
// Los paneles flotan sobre el mapa (que ocupa toda la pantalla): lo que se ve de verdad es el hueco libre,
// y lo define el CSS (--parc-izq, --parc-der, --parc-arr y --parc-abajo en .parc). Con la ficha abierta hace
// falta además sitio por encima del punto (la ficha y la etiqueta). Si el mapa es pequeño se recorta.
function relleno(caja, conFicha, extra = 0, alto = 0) {
  const h = caja?.clientHeight || 560;
  const w = caja?.clientWidth || 900;
  const css = caja ? getComputedStyle(caja) : null;
  const px = (n, d) => parseFloat(css?.getPropertyValue(n)) || d;
  const movil = w <= MOVIL_PX;
  // Alto de la ficha + la etiqueta y el tallo (≈ 66 px). Se mide la ficha abierta; si aún no hay, se estima.
  const fichaH = (alto || (h < 700 ? 230 : movil ? 260 : 300)) + 66;
  const bottom = Math.min(px("--parc-abajo", 70), h * 0.4);
  let top = px("--parc-arr", 24) + (conFicha ? fichaH : extra);
  top = Math.max(0, Math.min(top, h - bottom - 120));
  return {
    top, bottom,
    left: Math.min(px("--parc-izq", 16) + extra, w * 0.45),
    // Con ficha, la columna derecha también reserva media ficha (150 px) y el hueco de los botones de zoom y centrar
    // (≈ 80 px): la finca destacada nunca deja su tarjeta encima de esos controles. En el móvil no hay sitio.
    right: conFicha && !movil ? Math.min(px("--parc-der", 16) + extra + 240, w * 0.42) : Math.min(px("--parc-der", 16) + extra, w * 0.3),
  };
}

// ------------------------------------------------------------------------------------------ marcadores
const TXT_ESTADO = { alerta: "ALERTA", sin_senal: "SIN SEÑAL", ok: "EN MARGEN", sin_datos: "SIN DATOS" };

// Dato corto de la etiqueta: depende de la capa activa.
function dato(f, capa) {
  if (capa === "humedad") return f.humedad == null ? "—" : `${fmt(f.humedad, f.humedad % 1 ? 1 : 0)} %`;
  if (capa === "depositos") return f.deposito == null ? "—" : `${fmt(f.deposito, f.deposito % 1 ? 1 : 0)} %`;
  if (capa === "sin_senal") return f.n_sin_senal ? `${f.n_sin_senal} sin señal` : "con señal";
  if (f.estado === "alerta") return f.n_fuera > 1 ? `${f.n_fuera} fuera` : "fuera de margen";
  if (f.estado === "sin_senal") return f.n_sin_senal === 1 ? "1 sin señal" : `${f.n_sin_senal} sin señal`;
  return f.estado === "ok" ? "OK" : "sin datos";
}

function crearEtiqueta(f) {
  const el = document.createElement("button");
  el.type = "button";
  el.className = "pm-tag";
  el.dataset.id = f.id;
  el.innerHTML = '<span class="pm-tag__pill"><i class="pm-tag__punto" aria-hidden="true"></i><span class="pm-tag__nombre"></span><span class="pm-tag__dato"></span></span><i class="pm-tag__tallo" aria-hidden="true"></i>';
  el._r = { nombre: el.querySelector(".pm-tag__nombre"), dato: el.querySelector(".pm-tag__dato") };
  return el;
}

function actualizarEtiqueta(el, f, capa, k) {
  if (el.dataset.estado !== f.estado) {
    el.classList.remove(`pm-tag--${el.dataset.estado}`);
    el.classList.add(`pm-tag--${f.estado}`);
    el.dataset.estado = f.estado;
  }
  if (el._r.nombre.textContent !== f.nombre) el._r.nombre.textContent = f.nombre;
  const d = dato(f, capa);
  if (el._r.dato.textContent !== d) el._r.dato.textContent = d;
  el.style.setProperty("--k", k);
  el.setAttribute("aria-label", `${f.nombre}: ${f.estado_txt}. Ver en el mapa`);
  el.classList.toggle("is-apagada", capa === "sin_senal" && !f.n_sin_senal);
}

// La ficha va dentro de un contenedor (.pm-ficha): el contenedor es el elemento del marcador y MapLibre
// le pone su propio transform; la ficha se anima (y se anima desde fuera) sin pisarlo.
function crearFicha(onCerrar) {
  const el = document.createElement("div");
  el.className = "pm-card";
  el.setAttribute("role", "group");
  el.innerHTML = `
    <div class="pm-card__foto"><img alt="" width="300" height="104">
      <span class="parc-chip pm-card__chip"></span>
      <button type="button" class="pm-card__x" aria-label="Cerrar la ficha"><svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
      <h3 class="pm-card__nombre"></h3></div>
    <div class="pm-card__cuerpo">
      <p class="pm-card__sub"></p>
      <div class="pm-card__fila"><div><span class="pm-card__lbl"></span><b class="pm-cifra"><span class="pm-ent"></span><span class="pm-dc" hidden>,</span><span class="pm-dec"></span><small class="pm-uni"></small></b></div>
        <p class="pm-card__meta"></p></div>
      <p class="pm-act"><b class="pm-act__t"></b><span class="pm-act__x"></span></p>
      <a class="pm-card__go">Abrir panel <span aria-hidden="true">→</span></a>
    </div>`;
  const q = (s) => el.querySelector(s);
  el._r = {
    img: q("img"), chip: q(".pm-card__chip"), nombre: q(".pm-card__nombre"), sub: q(".pm-card__sub"), lbl: q(".pm-card__lbl"),
    ent: q(".pm-ent"), dc: q(".pm-dc"), dec: q(".pm-dec"), uni: q(".pm-uni"), meta: q(".pm-card__meta"), act: q(".pm-act"),
    at: q(".pm-act__t"), ax: q(".pm-act__x"), go: q(".pm-card__go"),
  };
  q(".pm-card__x").addEventListener("click", (e) => { e.stopPropagation(); onCerrar(); });
  const envoltorio = document.createElement("div");
  envoltorio.className = "pm-ficha";
  envoltorio.appendChild(el);
  return { envoltorio, el };
}

function actualizarFicha(el, f) {
  const r = el._r;
  el.className = `pm-card pm-card--${f.estado}`;
  el.setAttribute("aria-label", `Ficha de ${f.nombre}`);
  if (r.img.getAttribute("src") !== f.foto) r.img.setAttribute("src", f.foto);
  r.chip.className = `parc-chip parc-chip--${f.estado} pm-card__chip`;
  r.chip.textContent = TXT_ESTADO[f.estado] || "SIN DATOS";
  r.nombre.textContent = f.nombre;
  r.sub.textContent = [f.municipio, f.cultivo, `${f.n_sensores} sensor${f.n_sensores === 1 ? "" : "es"}`].filter(Boolean).join(" · ");
  r.lbl.textContent = f.critico_nombre || "";
  r.ent.textContent = f.critico_ent ?? "—";
  r.dc.hidden = !f.critico_dec;
  r.dec.textContent = f.critico_dec || "";
  r.uni.textContent = f.critico_uni || "";
  r.meta.textContent = [f.hace_txt, f.deposito != null ? `depósito ${fmt(f.deposito, f.deposito % 1 ? 1 : 0)} %` : ""].filter(Boolean).join("\n");
  r.act.className = `pm-act pm-act--${f.accion_tono}`;
  r.at.textContent = f.accion_titulo;
  r.ax.textContent = f.accion_texto;
  r.go.setAttribute("href", `/dashboard?parcela=${f.id}`);
}

// ------------------------------------------------------------------------------------------ componente
// Chincheta del alta: un contenedor (el elemento del marcador, con el transform de MapLibre) y dentro la chincheta y la onda,
// que son las que se animan (CSS en alta.css).
const SVG_PIN = '<svg viewBox="0 0 30 40" aria-hidden="true"><path d="M15 39C15 39 2 25 2 14.5a13 13 0 0126 0C28 25 15 39 15 39z"/><circle cx="15" cy="14.5" r="5"/></svg>';
function crearChincheta() {
  const el = document.createElement("div");
  el.className = "pm-pin";
  el.innerHTML = `<span class="pm-pin__cuerpo">${SVG_PIN}</span><i class="pm-pin__onda" aria-hidden="true"></i>`;
  return el;
}
const redondear6 = (n) => Math.round(n * 1e6) / 1e6;

export function MapaParcelas({ fincas = [], destacada = 0, seleccionada = 0, resaltada = 0, capa = "estado", fondo = "mapa", tresd = false, colocando = false, pin = [], onSeleccionar, onColocar }) {
  const caja = useRef(null);
  const mapa = useRef(null);
  const marcas = useRef(new Map()); // id → { marker, el }
  const ficha = useRef(null); // { id, marker, el }
  const encuadrado = useRef(false);
  const selAnterior = useRef(0); // última selección del usuario ya atendida por la cámara
  const estadosPuestos = useRef(new Set()); // ids con feature-state de capa
  const estadosMarcados = useRef({ dest: 0, hl: 0 });
  const olas = useRef([]);
  const chincheta = useRef(null); // marcador de la chincheta del alta
  const clicColocar = useRef(""); // «lat,lon» del último clic en modo colocar (para animar la caída solo entonces)
  const avisadoListo = useRef(false);
  const [listo, setListo] = useState(false);
  const [sinWebgl, setSinWebgl] = useState(false);
  const [sinRelieve, setSinRelieve] = useState(false); // no llegaron las teselas de elevación
  const [cerrada, setCerrada] = useState(false); // ficha cerrada con su botón (hasta elegir otra finca)
  // Últimos valores para los manejadores que se crean una sola vez.
  const vivo = useRef({});
  vivo.current = { fincas, destacada, seleccionada, resaltada, capa, fondo, tresd, elegir: onSeleccionar, cerrada, colocando, colocar: onColocar };

  const ordenOeste = (lista) => [...lista].filter(conCoords).sort((a, b) => a.lon - b.lon);

  // Crear el mapa una vez.
  useEffect(() => {
    let map;
    try {
      map = new maplibregl.Map({
        container: caja.current,
        center: CENTRO_COSTA,
        zoom: 11,
        attributionControl: false,
        cooperativeGestures: false,
        maxPitch: 75,
        // El revelado de la entrada lee el canvas con drawImage: hace falta conservar el búfer.
        canvasContextAttributes: { antialias: true, preserveDrawingBuffer: true },
        style: {
          version: 8,
          sources: {
            osm: { type: "raster", tiles: [OSM], tileSize: 256, maxzoom: 19, attribution: "© colaboradores de OpenStreetMap" },
            pnoa: { type: "raster", tiles: [PNOA], tileSize: 256, maxzoom: 19, attribution: "Ortofoto PNOA: CC BY 4.0 scne.es (Instituto Geográfico Nacional)" },
            relieve: {
              type: "raster-dem", tiles: [RELIEVE], tileSize: 256, maxzoom: 15, encoding: "terrarium",
              attribution: "Relieve: Terrain Tiles (Mapzen y AWS Open Data)",
            },
            contornos: { type: "geojson", promoteId: "id", data: { type: "FeatureCollection", features: [] } },
            centros: { type: "geojson", promoteId: "id", data: { type: "FeatureCollection", features: [] } },
          },
          layers: [
            { id: "fondo", type: "background", paint: { "background-color": "#e9ece4" } },
            { id: "osm", type: "raster", source: "osm" },
            { id: "pnoa", type: "raster", source: "pnoa", layout: { visibility: "none" } },
            // Sombreado del relieve: da volumen a las sierras también con el mapa plano.
            { id: "sombras", type: "hillshade", source: "relieve", paint: {} },
            { id: "fincas-relleno", type: "fill", source: "contornos", paint: { "fill-opacity": 0.22, "fill-opacity-transition": { duration: 300 } } },
            { id: "fincas-rayado", type: "fill", source: "contornos", filter: ["==", ["get", "estado"], "sin_senal"], paint: { "fill-pattern": "rayado" } },
            { id: "fincas-borde", type: "line", source: "contornos", filter: ["!=", ["get", "estado"], "sin_senal"], layout: { "line-join": "round" }, paint: { "line-width": 2.5, "line-width-transition": { duration: 220 } } },
            { id: "fincas-borde-discontinuo", type: "line", source: "contornos", filter: ["==", ["get", "estado"], "sin_senal"], layout: { "line-join": "round" }, paint: { "line-width": 2.5, "line-dasharray": [2.5, 2], "line-width-transition": { duration: 220 } } },
            {
              id: "fincas-punto", type: "circle", source: "centros", filter: ["!", ["get", "con_contorno"]],
              paint: { "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 8, 14, 26], "circle-stroke-width": 2.5 },
            },
          ],
        },
      });
    } catch (e) {
      setSinWebgl(true);
      return undefined;
    }
    map.addControl(new maplibregl.AttributionControl({ compact: true }), "bottom-right");
    map.on("load", () => { aplicarPaleta(map, caja.current, vivo.current.fondo); setListo(true); });
    // Si las teselas de elevación no llegan (sin internet, red que las bloquea…), se quita el
    // relieve: con un terreno sin datos MapLibre puede esconder los marcadores. La inclinación
    // de la cámara se mantiene, así que «3D» sigue haciendo algo.
    map.on("error", (e) => {
      if (e.sourceId !== "relieve") return;
      setSinRelieve(true);
      if (map.getTerrain()) map.setTerrain(null);
      if (map.getLayer("sombras")) map.setLayoutProperty("sombras", "visibility", "none");
    });
    const elegir = (id) => { if (vivo.current.colocando) return; setCerrada(false); vivo.current.elegir?.(id); };
    // Modo colocar: un clic en cualquier sitio del mapa fija la chincheta.
    map.on("click", (e) => {
      if (!vivo.current.colocando) return;
      const lat = redondear6(e.lngLat.lat), lon = redondear6(e.lngLat.lng);
      clicColocar.current = `${lat},${lon}`;
      vivo.current.colocar?.(lat, lon);
    });
    map.on("click", "fincas-punto", (e) => elegir(e.features[0].properties.id));
    map.on("click", "fincas-relleno", (e) => elegir(e.features[0].properties.id));
    for (const id of ["fincas-punto", "fincas-relleno"]) {
      map.on("mouseenter", id, () => { if (!vivo.current.colocando) map.getCanvas().style.cursor = "pointer"; });
      map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; });
    }
    // Tema claro/oscuro: se vuelven a leer los tokens y se repinta todo.
    const tema = new MutationObserver(() => map.isStyleLoaded() && aplicarPaleta(map, caja.current, vivo.current.fondo));
    tema.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    // MapLibre no se redimensiona solo: si el contenedor cambia (tableta, móvil, giro), se avisa.
    const medida = new ResizeObserver(() => map.resize());
    medida.observe(caja.current);
    mapa.current = map;
    const marcasMapa = marcas.current;
    return () => {
      tema.disconnect(); medida.disconnect();
      olas.current.forEach(clearTimeout);
      marcasMapa.clear(); ficha.current = null; chincheta.current = null;
      map.remove(); mapa.current = null;
    };
  }, []);

  // Datos y marcadores, por diferencia: cada vez que cambian las fincas.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const d = datos(fincas);
    map.getSource("contornos").setData(d.poligonos);
    map.getSource("centros").setData(d.puntos);
    // La capa activa de cada finca (feature-state): las nuevas nacen ya con la capa actual, sin «ola».
    for (const f of fincas) {
      if (estadosPuestos.current.has(f.id)) continue;
      estadosPuestos.current.add(f.id);
      map.setFeatureState({ source: "contornos", id: f.id }, { capa: vivo.current.capa });
      map.setFeatureState({ source: "centros", id: f.id }, { capa: vivo.current.capa });
    }
    const orden = ordenOeste(fincas);
    const hay = new Set(orden.map((f) => f.id));
    for (const [id, m] of marcas.current) {
      if (hay.has(id)) continue;
      m.marker.remove();
      marcas.current.delete(id);
    }
    const nuevos = [];
    orden.forEach((f, k) => {
      let m = marcas.current.get(f.id);
      if (!m) {
        const el = crearEtiqueta(f);
        el.addEventListener("click", () => { if (vivo.current.colocando) return; setCerrada(false); vivo.current.elegir?.(f.id); });
        m = { el, marker: new maplibregl.Marker({ element: el, anchor: "bottom" }).setLngLat([f.lon, f.lat]).addTo(map) };
        marcas.current.set(f.id, m);
        nuevos.push(el);
      } else {
        const p = m.marker.getLngLat();
        if (p.lng !== f.lon || p.lat !== f.lat) m.marker.setLngLat([f.lon, f.lat]);
      }
      actualizarEtiqueta(m.el, f, vivo.current.capa, k);
    });
    marcarClases();
    if (nuevos.length) window.dispatchEvent(new CustomEvent("parc:marcadores", { detail: { nodos: nuevos } }));
    if (!encuadrado.current) {
      const b = limites(fincas);
      const dest = fincas.find((x) => x.id === vivo.current.destacada && conCoords(x));
      if (b) {
        map.resize();
        if (dest && caja.current.clientWidth <= MOVIL_PX) {
          // En el móvil no hay hueco para ver todas las fincas con la ficha abierta: se empieza en la más urgente.
          map.jumpTo({ center: [dest.lon, dest.lat], zoom: 12, padding: relleno(caja.current, true) });
        } else {
          map.fitBounds(b, { padding: relleno(caja.current, !!dest, dest ? 170 : 40, ficha.current?.el.offsetHeight || 0), maxZoom: 13, duration: 0 });
        }
        encuadrado.current = true;
        selAnterior.current = vivo.current.seleccionada;
      }
    }
    if (!avisadoListo.current && encuadrado.current) {
      avisadoListo.current = true;
      let hecho = false;
      const avisar = () => {
        if (hecho) return;
        hecho = true;
        if (caja.current) caja.current.dataset.listo = "1"; // parcelas.js lo mira si llega después del evento
        window.dispatchEvent(new CustomEvent("parc:mapa-listo"));
        // El semitono del revelado se afina en estos ~0,5 s; los contornos empiezan a dibujarse justo después.
        setTimeout(() => { if (mapa.current === map) dibujarContornos(map, caja.current, vivo.current.fincas, paleta(caja.current)); }, 450);
      };
      map.once("idle", avisar);
      setTimeout(avisar, 4000); // respaldo: con teselas lentas o bloqueadas el idle puede tardar
    }
  }, [fincas, listo]);

  // Clases que dependen de la selección (marcador elevado de la destacada y de la resaltada).
  function marcarClases() {
    const { destacada: d, resaltada: r } = vivo.current;
    for (const [id, m] of marcas.current) {
      m.el.classList.toggle("is-open", id === d && !vivo.current.cerrada);
      m.el.classList.toggle("is-hl", id === r);
      m.el.style.zIndex = id === d || id === r ? "3" : "1";
    }
  }

  // Ficha flotante de la destacada: se sustituye al cambiar de finca y se actualiza en sitio si es la misma.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const f = fincas.find((x) => x.id === destacada && conCoords(x));
    if (!f || cerrada) {
      if (ficha.current) { ficha.current.marker.remove(); ficha.current = null; }
    } else if (ficha.current?.id !== f.id) {
      if (ficha.current) ficha.current.marker.remove();
      const { envoltorio, el } = crearFicha(() => setCerrada(true));
      actualizarFicha(el, f);
      const marker = new maplibregl.Marker({ element: envoltorio, anchor: "bottom", offset: [0, -62] }).setLngLat([f.lon, f.lat]).addTo(map);
      marker.getElement().style.zIndex = "4";
      ficha.current = { id: f.id, marker, el };
    } else {
      actualizarFicha(ficha.current.el, f);
      ficha.current.marker.setLngLat([f.lon, f.lat]);
    }
    marcarClases();
  }, [fincas, destacada, cerrada, listo]);

  useEffect(() => { setCerrada(false); }, [destacada]);

  // Cámara: vuela SOLO cuando el usuario elige («Ver en el mapa», clic en un marcador o en la paleta), es decir,
  // cuando cambia `seleccionada`. Si `destacada` cambia sola (p. ej. un refresco reordena por urgencia), la ficha
  // se actualiza pero la cámara no se mueve.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo || !encuadrado.current || selAnterior.current === seleccionada) return;
    selAnterior.current = seleccionada;
    const f = fincas.find((x) => x.id === seleccionada && conCoords(x));
    if (!f) return;
    const opc = { center: [f.lon, f.lat], zoom: Math.min(15, Math.max(map.getZoom(), 13)), padding: relleno(caja.current, true, 0, ficha.current?.el.offsetHeight || 0) };
    if (quieto()) map.jumpTo(opc);
    else map.flyTo({ ...opc, curve: 1.4, duration: 1200, essential: true });
  }, [seleccionada, listo]);

  // Resaltado cruzado lista ↔ mapa (feature-state «hl» y «dest»); no mueve la cámara.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const antes = estadosMarcados.current;
    const poner = (id, estado) => {
      if (!id) return;
      for (const source of ["contornos", "centros"]) map.setFeatureState({ source, id }, estado);
    };
    poner(antes.dest, { dest: false });
    poner(antes.hl, { hl: false });
    poner(destacada, { dest: true });
    poner(resaltada, { hl: true });
    estadosMarcados.current = { dest: destacada, hl: resaltada };
    marcarClases();
  }, [destacada, resaltada, listo, fincas]);

  // Cambio de capa «en ola»: de oeste a este, una finca tras otra (con reducir movimiento, de golpe).
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    olas.current.forEach(clearTimeout);
    olas.current = [];
    const orden = ordenOeste(vivo.current.fincas);
    orden.forEach((f, k) => {
      const aplicar = () => {
        for (const source of ["contornos", "centros"]) map.setFeatureState({ source, id: f.id }, { capa });
        const m = marcas.current.get(f.id);
        if (m) {
          actualizarEtiqueta(m.el, f, capa, k);
          m.el.classList.remove("is-cambia");
          void m.el.offsetWidth; // reinicia la animación del dato
          m.el.classList.add("is-cambia");
        }
      };
      if (quieto()) aplicar();
      else olas.current.push(setTimeout(aplicar, k * PASO_OLA_MS));
    });
  }, [capa, listo]);

  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    aplicarFondo(map, fondo);
    aplicarPaleta(map, caja.current, fondo); // el tono de los rasters depende del fondo
  }, [fondo, listo]);

  // Chincheta del alta: aparece con las coordenadas del formulario, se mueve si se editan y se quita al salir del modo.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    if (pin.length !== 2) {
      if (chincheta.current) { chincheta.current.remove(); chincheta.current = null; }
      return;
    }
    const [lat, lon] = pin;
    const dePulsacion = clicColocar.current === `${redondear6(lat)},${redondear6(lon)}`;
    if (!chincheta.current) {
      chincheta.current = new maplibregl.Marker({ element: crearChincheta(), anchor: "bottom" }).setLngLat([lon, lat]).addTo(map);
      chincheta.current.getElement().style.zIndex = "5";
    } else {
      chincheta.current.setLngLat([lon, lat]);
    }
    if (dePulsacion) {
      clicColocar.current = "";
      const el = chincheta.current.getElement();
      el.classList.remove("is-cae");
      void el.offsetWidth; // reinicia la animación de caída y de onda
      el.classList.add("is-cae");
    }
  }, [pin[0], pin[1], listo]);

  // Vista 3D: el relieve se levanta y la cámara se inclina (y al revés, suave). Con «reducir movimiento», sin animación.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const q = quieto();
    if (tresd) {
      if (!sinRelieve) map.setTerrain({ source: "relieve", exaggeration: EXAGERACION });
      map.easeTo({ ...VISTA_3D, duration: q ? 0 : 1400, easing: inOut });
    } else {
      map.easeTo({ pitch: 0, bearing: 0, duration: q ? 0 : 1000, easing: inOut });
      // El terreno se quita al terminar de bajar, para que no «salte» a mitad del movimiento.
      map.once("moveend", () => { if (!vivo.current.tresd && map.getTerrain()) map.setTerrain(null); });
    }
  }, [tresd, listo, sinRelieve]);

  const centrar = () => {
    const b = mapa.current && limites(vivo.current.fincas);
    if (!b) return;
    const opc = { padding: relleno(caja.current, false, 40), maxZoom: 13 };
    mapa.current.resize();
    if (quieto()) mapa.current.fitBounds(b, { ...opc, duration: 0 });
    else mapa.current.fitBounds(b, opc);
  };
  const zoom = (paso) => { const m = mapa.current; if (m) (paso > 0 ? m.zoomIn : m.zoomOut).call(m, { duration: quieto() ? 0 : 260 }); };
  const ico = (d) => (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d={d} /></svg>
  );

  return (
    <div className={colocando ? "pm pm--colocando" : "pm"}>
      <div ref={caja} className="pm__lienzo" role="region" aria-label="Mapa de las fincas" />
      <p className={colocando ? "pm__colocar is-abierto" : "pm__colocar"} role="status" aria-hidden={!colocando}>
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true">
          <circle cx="12" cy="12" r="6.5" /><path d="M12 2.5v5M12 16.5v5M2.5 12h5M16.5 12h5" />
        </svg>
        Haz clic en el mapa para situar la finca
      </p>
      {tresd && sinRelieve && !sinWebgl ? (
        <p className="pm__aviso pm__aviso--arriba">No se ha podido cargar el relieve: el mapa solo se inclina.</p>
      ) : null}
      {sinWebgl ? (
        <p className="pm__aviso">Este navegador no puede dibujar el mapa (le falta WebGL). La lista tiene todas las fincas.</p>
      ) : (
        <div className="pm__mandos">
          <button type="button" className="pm__boton" onClick={centrar} aria-label="Centrar en mis fincas" title="Centrar en mis fincas">
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true">
              <circle cx="12" cy="12" r="3" /><path d="M12 2.5v4M12 17.5v4M2.5 12h4M17.5 12h4" />
            </svg>
          </button>
          <div className="pm__zoom" role="group" aria-label="Zoom del mapa">
            <button type="button" onClick={() => zoom(-1)} aria-label="Alejar" title="Alejar">{ico("M5 12h14")}</button>
            <button type="button" onClick={() => zoom(1)} aria-label="Acercar" title="Acercar">{ico("M12 5v14M5 12h14")}</button>
          </div>
        </div>
      )}
    </div>
  );
}
