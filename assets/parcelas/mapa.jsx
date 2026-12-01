// Mapa de la pantalla de parcelas (C4, issue #31): MapLibre GL con teselas de OpenStreetMap o la
// ortofoto PNOA del IGN y el relieve de AWS Open Data, envuelto como componente React y registrado en Reflex desde
// demeter/components/mapa_parcelas.py. Estilos de marcadores, ficha y controles: assets/parcelas/mapa.css.
//
//  · Cada finca se dibuja con su contorno (parcels.boundary) si lo tiene, y si no como un círculo en
//    su centro. Relleno suave + borde según el estado; «sin señal» va rayado y con el borde discontinuo.
//  · Los colores salen de los tokens CSS de .parc (getComputedStyle), los mismos que la leyenda, y se
//    repintan al cambiar de tema.
//  · Capas: «estado», «humedad», «depositos», «riego» y «sin_senal». Al cambiar de capa los colores cambian en
//    «ola» (de oeste a este) con feature-state. «Humedad» y «depósitos» enseñan el valor en el marcador y «riego»
//    los litros de hoy (o «No regar»).
//  · Viaje en el tiempo: parcelas.js (la franja de «Las últimas 24 horas») emite `parc:hora` con la hora elegida
//    (-1 = presente, 0..23 = hora de `f.tira`) y este componente repinta cada finca con el estado que tenía entonces,
//    sin ir al servidor (la reproducción corre a 60 fps con los datos `tira` que ya llegaron en `fincas`). Los
//    colores se mezclan en JS (≈ 200 ms) y se pasan a MapLibre por feature-state (`col`, `ss`, `ry`, `ap`), porque
//    los cambios de feature-state no se animan solos. Con el viaje activo el refresco de 10 s no lo toca: solo
//    actualiza los datos y las etiquetas siguen mostrando la hora fijada.
//  · Marcadores HTML por diferencia: un Map id → marcador. Solo se crean los nuevos, se quitan los que
//    desaparecen y el resto se actualiza en sitio (así el pulso y la ficha no parpadean en cada refresco).
//  · La ficha flotante es un marcador más y solo existe si el usuario ha elegido una finca (`seleccionada` > 0:
//    clic en su marcador o en el mapa, «Ver en el mapa», buscador). Se cierra con su ×, con Escape o con un clic en el
//    mapa vacío, y entonces se avisa con onSeleccionar(0). Al elegir, la cámara vuela hasta la finca dejándola en el
//    hueco libre entre los paneles (--parc-izq/der/arr/abajo del CSS) y la ficha se pone en el lado (arriba, abajo,
//    derecha o izquierda del marcador) que menos tapa a los demás marcadores y que cabe en ese hueco: ver `mejorLado`.
//    `resaltada` (ratón o foco en la lista) solo resalta: no mueve la cámara.
//  · Relieve: sombreado suave siempre y, con «3D», el terreno levantado y la cámara inclinada.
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
const DUR_COLOR_MS = 200; // mezcla de colores entre una hora y otra del viaje en el tiempo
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
// Viaje en el tiempo: mientras dura, cada finca lleva su color mezclado por JS en feature-state `col` (y `ss`: cuánto
// de «sin señal» tiene, `ry`: el rayado, `ap`: la opacidad de «apagada»). Sin viaje no hay `col` y valen las
// expresiones de siempre.
const viaja = ["==", ["typeof", ["feature-state", "col"]], "string"];
const sinEf = ["case", viaja, ["coalesce", ["feature-state", "ss"], 0], ["case", ["==", ["get", "estado"], "sin_senal"], 1, 0]];
// En la capa «sin señal» solo se ven las fincas con algún sensor callado.
const apagadaBase = ["case", ["all", ["==", capaDe, "sin_senal"], ["==", ["get", "sin_senal"], 0]], 0.25, 1];
const apagada = ["case", viaja, ["coalesce", ["feature-state", "ap"], 1], apagadaBase];
const opSolida = ["*", ["-", 1, sinEf], apagada];
const opDiscontinua = ["*", sinEf, apagada];
const opRelleno = ["*", 0.22, apagada];
const opRayado = ["case", viaja, ["*", 0.6, ["coalesce", ["feature-state", "ry"], 0]],
  ["case", ["any", ["==", capaDe, "humedad"], ["==", capaDe, "depositos"], ["==", capaDe, "riego"]], 0, ["*", 0.6, sinEf, apagadaBase]]];

function colores(P) {
  const estado = ["match", ["get", "estado"], "ok", P.ok, "alerta", P.alerta, "sin_senal", P.sin, P.vacio];
  const humedad = ["case", ["<", ["get", "humedad"], 0], P.vacio, ["step", ["get", "humedad"], P.seco, 25, P.aviso, 35, P.ok, 60, P.humedo]];
  const deposito = ["case", ["<", ["get", "deposito"], 0], P.vacio, ["step", ["get", "deposito"], P.alerta, 20, P.aviso, 50, P.agua]];
  const riego = ["case", ["<", ["get", "riego"], 0], P.vacio, ["==", ["get", "riego"], 1], P.agua, P.ok];
  return ["case", viaja, ["to-color", ["feature-state", "col"]], ["match", capaDe, "humedad", humedad, "depositos", deposito, "riego", riego, estado]];
}
const ancho = ["case", ["boolean", ["feature-state", "dest"], false], 4.5, ["boolean", ["feature-state", "hl"], false], 4, 2.5];

// Los mismos colores que las expresiones de arriba, para mezclarlos en JS al viajar en el tiempo y al volver.
const colorEstado = (e, P) => ({ ok: P.ok, cerca: P.aviso, alerta: P.alerta, sin_senal: P.sin }[e] || P.vacio);
function colorCapa(f, capa, P) {
  const h = f.humedad ?? -1, d = f.deposito ?? -1;
  if (capa === "humedad") return h < 0 ? P.vacio : h < 25 ? P.seco : h < 35 ? P.aviso : h < 60 ? P.ok : P.humedo;
  if (capa === "depositos") return d < 0 ? P.vacio : d < 20 ? P.alerta : d < 50 ? P.aviso : P.agua;
  if (capa === "riego") return f.riego_marca === "regar" ? P.agua : f.riego_marca === "no_regar" ? P.ok : P.vacio;
  return colorEstado(f.estado, P);
}
// Color CSS → [r, g, b] (con un canvas de 1 px: vale cualquier sintaxis que entienda el navegador).
const memoRgb = new Map();
function aRgb(css) {
  if (memoRgb.has(css)) return memoRgb.get(css);
  const g = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
  g.canvas.width = g.canvas.height = 1;
  g.fillStyle = "#808080"; g.fillStyle = css; g.fillRect(0, 0, 1, 1);
  const d = g.getImageData(0, 0, 1, 1).data;
  const v = [d[0], d[1], d[2]];
  memoRgb.set(css, v);
  return v;
}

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
  map.setPaintProperty("fincas-relleno", "fill-opacity", opRelleno);
  map.setPaintProperty("fincas-rayado", "fill-opacity", opRayado);
  for (const [id, opacidad] of [["fincas-borde", opSolida], ["fincas-borde-discontinuo", opDiscontinua]]) {
    map.setPaintProperty(id, "line-color", color);
    map.setPaintProperty(id, "line-opacity", opacidad);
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
    const riego = f.riego_marca === "regar" ? 1 : f.riego_marca === "no_regar" ? 0 : -1;
    const props = { id: f.id, estado: f.estado, humedad: f.humedad ?? -1, deposito: f.deposito ?? -1, riego, sin_senal: f.n_sin_senal };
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
    map.setPaintProperty("fincas-borde", "line-opacity", opSolida);
    map.setPaintProperty("fincas-borde-discontinuo", "line-opacity", opDiscontinua);
    map.setPaintProperty("fincas-relleno", "fill-opacity", opRelleno);
    const sal = svg.animate([{ opacity: 1 }, { opacity: 0 }], { duration: 300, fill: "forwards" });
    sal.onfinish = () => svg.remove();
  };
  map.on("movestart", fin);
  setTimeout(fin, 950 + (polis.length - 1) * 140 + 80);
}

// ------------------------------------------------------------------------------------------ cámara
// Los paneles flotan sobre el mapa (que ocupa toda la pantalla): lo que se ve de verdad es el hueco libre,
// y lo define el CSS (--parc-izq, --parc-der, --parc-arr y --parc-abajo en .parc). Si el mapa es pequeño se recorta.
function relleno(caja, extra = 0) {
  const h = caja?.clientHeight || 560;
  const w = caja?.clientWidth || 900;
  const css = caja ? getComputedStyle(caja) : null;
  const px = (n, d) => parseFloat(css?.getPropertyValue(n)) || d;
  const bottom = Math.min(px("--parc-abajo", 70), h * 0.4);
  return {
    top: Math.max(0, Math.min(px("--parc-arr", 24) + extra, h - bottom - 120)),
    bottom,
    left: Math.min(px("--parc-izq", 16) + extra, w * 0.45),
    right: Math.min(px("--parc-der", 16) + extra, w * 0.3),
  };
}

// El hueco libre del mapa como rectángulo en píxeles del contenedor.
function huecoLibre(caja) {
  const h = caja.clientHeight, w = caja.clientWidth;
  const css = getComputedStyle(caja);
  const px = (n, d) => parseFloat(css.getPropertyValue(n)) || d;
  // La ficha puede subir hasta justo debajo de la barra de mando aunque los botones flotantes del móvil (capas, centrar)
  // ocupen un lado: --parc-ficha-arr (solo la define el móvil) manda sobre --parc-arr.
  return { x0: px("--parc-izq", 16), y0: px("--parc-ficha-arr", px("--parc-arr", 24)), x1: w - px("--parc-der", 16), y1: h - px("--parc-abajo", 70) };
}

// ------------------------------------------------------------------------------------------ colocación de la ficha
// La ficha puede ir arriba, abajo, a la derecha o a la izquierda de su marcador. Se elige el lado donde menos tapa a los
// demás marcadores (área de solape en px²) y donde cabe en el hueco libre (lo que se sale se castiga el triple). Con
// empate gana el orden de LADOS: arriba primero (donde siempre ha estado), luego abajo y los costados.
const LADOS = ["arriba", "abajo", "derecha", "izquierda"];
const GAP_FICHA = 16; // aire entre la ficha y el marcador
const area = (r) => Math.max(0, r.x1 - r.x0) * Math.max(0, r.y1 - r.y0);
const cruce = (a, b) => area({ x0: Math.max(a.x0, b.x0), y0: Math.max(a.y0, b.y0), x1: Math.min(a.x1, b.x1), y1: Math.min(a.y1, b.y1) });
const mover = (r, x, y) => ({ x0: r.x0 + x, y0: r.y0 + y, x1: r.x1 + x, y1: r.y1 + y });
const unir = (a, b) => ({ x0: Math.min(a.x0, b.x0), y0: Math.min(a.y0, b.y0), x1: Math.max(a.x1, b.x1), y1: Math.max(a.y1, b.y1) });
// Marcador (etiqueta + tallo, anclado abajo en el punto de la finca) y ficha, relativos a ese punto. `tw`,`th`: tamaño de la etiqueta.
const rectEtiqueta = (tw, th) => ({ x0: -tw / 2, y0: -th, x1: tw / 2, y1: 0 });
function rectFicha(lado, W, H, tw, th) {
  const cy = -th + 16; // altura del centro de la pastilla (32 px) en el marcador
  if (lado === "arriba") return { x0: -W / 2, y0: -th - GAP_FICHA - H, x1: W / 2, y1: -th - GAP_FICHA };
  if (lado === "abajo") return { x0: -W / 2, y0: 12, x1: W / 2, y1: 12 + H };
  if (lado === "derecha") return { x0: tw / 2 + GAP_FICHA, y0: cy - H / 2, x1: tw / 2 + GAP_FICHA + W, y1: cy + H / 2 };
  return { x0: -tw / 2 - GAP_FICHA - W, y0: cy - H / 2, x1: -tw / 2 - GAP_FICHA, y1: cy + H / 2 };
}
// Elige el lado. `p`: dónde estará el punto de la finca (px del contenedor) si es un valor fijo; si es null, el punto
// se pone donde mejor deje el conjunto marcador + ficha dentro del hueco libre (la cámara irá hasta ahí).
// `otros`: marcadores de las demás fincas, { dx, dy, w, h } con (dx, dy) = su punto relativo al de la elegida.
// `actual`: el lado que ya tiene la ficha (quedarse en él vale 300 px², para que no cambie por poca cosa).
function mejorLado({ W, H, tw, th, libre, otros, p, actual }) {
  let mejor = null;
  for (const [orden, lado] of LADOS.entries()) {
    const rf = rectFicha(lado, W, H, tw, th);
    let q = p;
    if (!q) {
      // Centra el conjunto en el hueco y, si cabe, lo mete entero.
      const c = unir(rf, rectEtiqueta(tw, th));
      const clamp = (v, a, b) => (a > b ? (a + b) / 2 : Math.min(b, Math.max(a, v)));
      q = {
        x: clamp((libre.x0 + libre.x1) / 2 - (c.x0 + c.x1) / 2, libre.x0 - c.x0, libre.x1 - c.x1),
        y: clamp((libre.y0 + libre.y1) / 2 - (c.y0 + c.y1) / 2, libre.y0 - c.y0, libre.y1 - c.y1),
      };
    }
    const fr = mover(rf, q.x, q.y);
    const sale = area(fr) - cruce(fr, libre);
    const holgada = { x0: fr.x0 - 6, y0: fr.y0 - 6, x1: fr.x1 + 6, y1: fr.y1 + 6 };
    let solape = 0;
    for (const o of otros) solape += cruce(holgada, mover({ x0: -o.w / 2, y0: -o.h, x1: o.w / 2, y1: 0 }, q.x + o.dx, q.y + o.dy));
    const puntos = solape + 3 * sale + orden * 200 + (lado === actual ? -300 : 0);
    if (!mejor || puntos < mejor.puntos) mejor = { lado, p: q, puntos, solape, sale };
  }
  return mejor;
}

// ------------------------------------------------------------------------------------------ marcadores
const TXT_ESTADO = { alerta: "ALERTA", sin_senal: "SIN SEÑAL", ok: "EN MARGEN", sin_datos: "SIN DATOS" };

// Capas cuyo marcador enseña un valor (se pinta más fuerte que el resto de datos cortos).
const CAPAS_VALOR = ["humedad", "depositos", "riego"];
// Texto corto de cada hora de la franja cuando esa hora no trae un valor propio.
const TXT_HORA = { ok: "OK", cerca: "cerca del margen", alerta: "fuera de margen", sin_senal: "algún sensor callado", sin_datos: "sin lecturas" };
// Estado de la finca en la hora `h` de su franja (0 = la más antigua, 23 = la última hora); sin franja, «sin datos».
const estadoEn = (f, h) => (f.tira && f.tira[h] ? f.tira[h].estado : "sin_datos");

// Dato corto de la etiqueta: depende de la capa activa, o de la hora elegida en el viaje en el tiempo (h >= 0).
function dato(f, capa, h = -1) {
  if (h >= 0) {
    const t = f.tira && f.tira[h];
    if (!t || t.estado === "sin_datos") return TXT_HORA.sin_datos;
    return t.dato || TXT_HORA[t.estado];
  }
  if (capa === "humedad") return f.humedad == null ? "—" : `${fmt(f.humedad, f.humedad % 1 ? 1 : 0)} %`;
  if (capa === "depositos") return f.deposito == null ? "—" : `${fmt(f.deposito, f.deposito % 1 ? 1 : 0)} %`;
  if (capa === "riego") return f.riego_marca === "regar" ? f.riego_marca_txt : f.riego_marca === "no_regar" ? "No regar" : "sin dato";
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

// `h` >= 0: la finca como estaba esa hora (punto y dato de la franja); -1: el presente.
function actualizarEtiqueta(el, f, capa, k, h = -1) {
  const estado = h >= 0 ? estadoEn(f, h) : f.estado;
  if (el.dataset.estado !== estado) {
    el.classList.remove(`pm-tag--${el.dataset.estado}`);
    el.classList.add(`pm-tag--${estado}`);
    el.dataset.estado = estado;
  }
  if (el._r.nombre.textContent !== f.nombre) el._r.nombre.textContent = f.nombre;
  const d = dato(f, capa, h);
  if (el._r.dato.textContent !== d) el._r.dato.textContent = d;
  el.style.setProperty("--k", k);
  el.setAttribute("aria-label", h >= 0 ? `${f.nombre}: ${TXT_HORA[estado]} (${d}). Ver en el mapa` : `${f.nombre}: ${f.estado_txt}. Ver en el mapa`);
  el.classList.toggle("is-apagada", h < 0 && capa === "sin_senal" && !f.n_sin_senal);
  el.classList.toggle("is-valor", h < 0 && CAPAS_VALOR.includes(capa));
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
export function MapaParcelas({ fincas = [], destacada = 0, seleccionada = 0, resaltada = 0, capa = "estado", fondo = "mapa", tresd = false, onSeleccionar }) {
  const caja = useRef(null);
  const mapa = useRef(null);
  const marcas = useRef(new Map()); // id → { marker, el }
  const ficha = useRef(null); // { id, marker, el }
  const encuadrado = useRef(false);
  const volando = useRef(false); // la cámara va hacia la finca elegida: el lado de la ficha ya está decidido
  const selAnterior = useRef(0); // última selección del usuario ya atendida por la cámara
  const estadosPuestos = useRef(new Set()); // ids con feature-state de capa
  const estadosMarcados = useRef({ dest: 0, hl: 0 });
  const olas = useRef([]);
  const avisadoListo = useRef(false);
  const horaRef = useRef(-1); // hora fijada del viaje en el tiempo (-1 = presente, 0..23 = casilla de la franja)
  const vis = useRef(new Map()); // id → mezcla de color en curso del viaje: { act, desde, hasta, t0, dur, volver, hecho }
  const rafVis = useRef(0);
  const [viaje, setViaje] = useState({ hora: -1, texto: "", hm: "", reproduce: false });
  const [listo, setListo] = useState(false);
  const [sinWebgl, setSinWebgl] = useState(false);
  const [sinRelieve, setSinRelieve] = useState(false); // no llegaron las teselas de elevación
  // Últimos valores para los manejadores que se crean una sola vez.
  const vivo = useRef({});
  vivo.current = { fincas, destacada, seleccionada, resaltada, capa, fondo, tresd, elegir: onSeleccionar };

  const ordenOeste = (lista) => [...lista].filter(conCoords).sort((a, b) => a.lon - b.lon);

  // ---------------------------------------------------------------- viaje en el tiempo
  // Lo que debe llevar la finca `f` en la hora `h` (o en el presente con h = -1): color, cuánto de «sin señal»
  // (borde discontinuo), cuánto de rayado y la opacidad de «apagada».
  function objetivo(f, P, h) {
    const sin = (e) => (e === "sin_senal" ? 1 : 0);
    if (h >= 0) {
      const e = estadoEn(f, h);
      return { rgb: aRgb(colorEstado(e, P)), ss: sin(e), ry: sin(e), ap: 1 };
    }
    const capa = vivo.current.capa;
    return {
      rgb: aRgb(colorCapa(f, capa, P)), ss: sin(f.estado),
      ry: CAPAS_VALOR.includes(capa) ? 0 : sin(f.estado), ap: capa === "sin_senal" && !f.n_sin_senal ? 0.25 : 1,
    };
  }
  const plano = (o) => ({ r: o.rgb[0], g: o.rgb[1], b: o.rgb[2], ss: o.ss, ry: o.ry, ap: o.ap });

  // Lleva cada finca hacia su aspecto de la hora fijada (≈ 200 ms de mezcla; con «reducir movimiento», de golpe).
  function aplicarVista() {
    const map = mapa.current;
    if (!map || !listo) return;
    const P = paleta(caja.current), h = horaRef.current, ahora = performance.now(), dur = quieto() ? 0 : DUR_COLOR_MS;
    for (const f of vivo.current.fincas) {
      if (!conCoords(f) && !contorno(f)) continue;
      let v = vis.current.get(f.id);
      if (!v) { v = { act: plano(objetivo(f, P, -1)) }; vis.current.set(f.id, v); } // parte del color que ya tiene
      Object.assign(v, { desde: { ...v.act }, hasta: plano(objetivo(f, P, h)), t0: ahora, dur, volver: h < 0, hecho: false });
    }
    if (!rafVis.current) rafVis.current = requestAnimationFrame(pasoVista);
  }
  function pasoVista(ahora) {
    rafVis.current = 0;
    const map = mapa.current;
    if (!map) return;
    let sigue = false;
    for (const [id, v] of vis.current) {
      if (v.hecho) continue;
      const t = v.dur ? Math.min(1, (ahora - v.t0) / v.dur) : 1, e = 1 - Math.pow(1 - t, 3);
      const mezcla = (k) => v.desde[k] + (v.hasta[k] - v.desde[k]) * e;
      v.act = { r: mezcla("r"), g: mezcla("g"), b: mezcla("b"), ss: mezcla("ss"), ry: mezcla("ry"), ap: mezcla("ap") };
      if (t >= 1) v.hecho = true; else sigue = true;
      for (const source of ["contornos", "centros"]) {
        if (t >= 1 && v.volver) {
          // De vuelta en el presente: se quita el estado y las expresiones de siempre toman el relevo (mismo aspecto).
          for (const k of ["col", "ss", "ry", "ap"]) map.removeFeatureState({ source, id }, k);
        } else {
          map.setFeatureState({ source, id }, { col: `rgb(${Math.round(v.act.r)},${Math.round(v.act.g)},${Math.round(v.act.b)})`, ss: v.act.ss, ry: v.act.ry, ap: v.act.ap });
        }
      }
    }
    if (sigue) rafVis.current = requestAnimationFrame(pasoVista);
  }
  // Marcadores: punto y dato de la hora fijada (o del presente).
  function repintarEtiquetas(animar) {
    ordenOeste(vivo.current.fincas).forEach((f, k) => {
      const m = marcas.current.get(f.id);
      if (!m) return;
      const antes = m.el._r.dato.textContent;
      actualizarEtiqueta(m.el, f, vivo.current.capa, k, horaRef.current);
      if (animar && antes !== m.el._r.dato.textContent) {
        m.el.classList.remove("is-cambia");
        void m.el.offsetWidth; // reinicia la animación del dato
        m.el.classList.add("is-cambia");
      }
    });
  }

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
            { id: "fincas-rayado", type: "fill", source: "contornos", paint: { "fill-pattern": "rayado", "fill-opacity": 0 } },
            { id: "fincas-borde", type: "line", source: "contornos", layout: { "line-join": "round" }, paint: { "line-width": 2.5, "line-width-transition": { duration: 220 } } },
            { id: "fincas-borde-discontinuo", type: "line", source: "contornos", layout: { "line-join": "round" }, paint: { "line-width": 2.5, "line-dasharray": [2.5, 2], "line-width-transition": { duration: 220 } } },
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
      if (!e.sourceId && !e.tile) console.error("[mapa]", e.error && e.error.message); // estilo o expresión inválidos (no las teselas)
      if (e.sourceId !== "relieve") return;
      setSinRelieve(true);
      if (map.getTerrain()) map.setTerrain(null);
      if (map.getLayer("sombras")) map.setLayoutProperty("sombras", "visibility", "none");
    });
    const elegir = (id) => vivo.current.elegir?.(id);
    map.on("click", "fincas-punto", (e) => elegir(e.features[0].properties.id));
    map.on("click", "fincas-relleno", (e) => elegir(e.features[0].properties.id));
    // Un clic en el mapa vacío (ni en una finca, ni en un marcador, ni en la ficha) cierra la ficha.
    map.on("click", (e) => {
      if (!vivo.current.seleccionada) return;
      const t = e.originalEvent && e.originalEvent.target;
      if (t && t.closest && t.closest(".pm-tag, .pm-ficha")) return;
      if (map.queryRenderedFeatures(e.point, { layers: ["fincas-punto", "fincas-relleno"] }).length) return;
      elegir(0);
    });
    for (const id of ["fincas-punto", "fincas-relleno"]) {
      map.on("mouseenter", id, () => { map.getCanvas().style.cursor = "pointer"; });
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
      cancelAnimationFrame(rafVis.current);
      marcasMapa.clear(); ficha.current = null;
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
        el.addEventListener("click", () => vivo.current.elegir?.(f.id));
        m = { el, marker: new maplibregl.Marker({ element: el, anchor: "bottom" }).setLngLat([f.lon, f.lat]).addTo(map) };
        marcas.current.set(f.id, m);
        nuevos.push(el);
      } else {
        const p = m.marker.getLngLat();
        if (p.lng !== f.lon || p.lat !== f.lat) m.marker.setLngLat([f.lon, f.lat]);
      }
      actualizarEtiqueta(m.el, f, vivo.current.capa, k, horaRef.current);
    });
    marcarClases();
    if (horaRef.current >= 0) aplicarVista(); // el refresco no devuelve el mapa al presente: solo pone al día lo nuevo
    if (nuevos.length) window.dispatchEvent(new CustomEvent("parc:marcadores", { detail: { nodos: nuevos } }));
    if (!encuadrado.current) {
      const b = limites(fincas);
      if (b) {
        map.resize();
        // Sin ficha abierta no hace falta dejar sitio por encima: se ven todas las fincas en el hueco libre.
        map.fitBounds(b, { padding: relleno(caja.current, 40), maxZoom: 13, duration: 0 });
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

  // Clases que dependen de la selección (marcador elevado de la elegida y de la resaltada).
  function marcarClases() {
    const { seleccionada: d, resaltada: r } = vivo.current;
    for (const [id, m] of marcas.current) {
      m.el.classList.toggle("is-open", id === d);
      m.el.classList.toggle("is-hl", id === r);
      m.el.style.zIndex = id === d || id === r ? "3" : "1";
    }
  }

  // ---------------------------------------------------------------- ficha: colocación
  // Tamaño de la ficha y de la etiqueta de la finca `id` (medidos; si aún no hay nodo, una estimación).
  function medidasFicha(id) {
    const m = marcas.current.get(id), fi = ficha.current;
    const movil = caja.current.clientWidth <= MOVIL_PX;
    // La página puede esconder la ficha (la guía de Demetreo en tableta y móvil ya cuenta lo mismo en su bocadillo):
    // con `--parc-ficha: oculta` la cámara solo encuadra el marcador.
    if (getComputedStyle(caja.current).getPropertyValue("--parc-ficha").trim() === "oculta") {
      return { W: 0, H: 0, tw: m?.el.offsetWidth || 120, th: m?.el.offsetHeight || 44 };
    }
    return { W: fi?.el.offsetWidth || (movil ? 240 : 300), H: fi?.el.offsetHeight || (movil ? 230 : 300), tw: m?.el.offsetWidth || 120, th: m?.el.offsetHeight || 44 };
  }
  // Pone la ficha en ese lado de su marcador (el marcador de MapLibre es «center»: el desplazamiento lleva su centro).
  function ponerLado(lado) {
    const fi = ficha.current;
    if (!fi) return;
    const { W, H, tw, th } = medidasFicha(fi.id);
    const r = rectFicha(lado, W, H, tw, th);
    fi.lado = lado;
    fi.marker.setOffset([(r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2]);
    fi.el.dataset.lado = lado; // el CSS orienta la entrada y la salida desde el marcador
  }
  // Los marcadores de las demás fincas relativos a `f`, con sus posiciones escaladas (zoom al que va a llegar la cámara).
  function vecinos(f, escala) {
    const p0 = mapa.current.project([f.lon, f.lat]);
    const out = [];
    for (const [id, m] of marcas.current) {
      if (id === f.id) continue;
      const q = mapa.current.project(m.marker.getLngLat());
      out.push({ dx: (q.x - p0.x) * escala, dy: (q.y - p0.y) * escala, w: m.el.offsetWidth, h: m.el.offsetHeight });
    }
    return out;
  }
  // Con la cámara ya quieta: si hay otro lado que tape claramente menos, la ficha pasa a él (sin mover la cámara).
  function reubicar() {
    const fi = ficha.current, map = mapa.current;
    if (!fi || !map || volando.current) return;
    const f = vivo.current.fincas.find((x) => x.id === fi.id && conCoords(x));
    if (!f) return;
    const p = map.project([f.lon, f.lat]);
    const r = mejorLado({ ...medidasFicha(f.id), libre: huecoLibre(caja.current), otros: vecinos(f, 1), p: { x: p.x, y: p.y }, actual: fi.lado });
    ponerLado(r.lado); // también al quedarse: el alto de la ficha pudo cambiar al cargar las fuentes
  }
  // Quita la ficha (con una salida corta; con «reducir movimiento», de golpe).
  function quitarFicha() {
    const fi = ficha.current;
    if (!fi) return;
    ficha.current = null;
    fi.medida?.disconnect();
    if (quieto()) { fi.marker.remove(); return; }
    fi.el.classList.add("is-sale");
    setTimeout(() => fi.marker.remove(), 170);
  }

  // Ficha flotante de la finca elegida: se sustituye al cambiar de finca y se actualiza en sitio si es la misma.
  // Sin elección (`seleccionada` = 0) no hay ficha.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const f = seleccionada > 0 ? fincas.find((x) => x.id === seleccionada && conCoords(x)) : null;
    if (!f) {
      quitarFicha();
    } else if (ficha.current?.id !== f.id) {
      quitarFicha();
      const { envoltorio, el } = crearFicha(() => vivo.current.elegir?.(0));
      actualizarFicha(el, f);
      const marker = new maplibregl.Marker({ element: envoltorio, anchor: "center" }).setLngLat([f.lon, f.lat]).addTo(map);
      marker.getElement().style.zIndex = "4";
      ficha.current = { id: f.id, marker, el, lado: "arriba" };
      // Si la ficha cambia de alto (fuentes que llegan, un texto más largo), su desplazamiento se recalcula.
      const medida = new ResizeObserver(() => { if (ficha.current && ficha.current.el === el) ponerLado(ficha.current.lado); });
      medida.observe(el);
      ficha.current.medida = medida;
      ponerLado("arriba");
      if (encuadrado.current && selAnterior.current === seleccionada) reubicar(); // sin vuelo de cámara: la finca ya está donde está
    } else {
      actualizarFicha(ficha.current.el, f);
      ficha.current.marker.setLngLat([f.lon, f.lat]);
      ponerLado(ficha.current.lado); // por si ha cambiado el alto de la ficha
    }
    marcarClases();
  }, [fincas, seleccionada, listo]);

  // Escape cierra la ficha (si el foco no está escribiendo en un campo).
  useEffect(() => {
    const tecla = (e) => {
      if (e.key !== "Escape" || !vivo.current.seleccionada || e.defaultPrevented) return;
      const t = e.target;
      // En un campo con texto, Escape es de ese campo; en uno vacío (el buscador suele tener el foco) cierra la ficha.
      if (t && t.closest && t.closest("textarea, select, [contenteditable='true']")) return;
      if (t && t.tagName === "INPUT" && t.value) return;
      vivo.current.elegir?.(0);
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, []);

  // Cámara: vuela SOLO cuando el usuario elige («Ver en el mapa», clic en un marcador o en la paleta), es decir,
  // cuando cambia `seleccionada`. Un refresco que reordene las fincas por urgencia no la mueve.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo || !encuadrado.current || selAnterior.current === seleccionada) return;
    selAnterior.current = seleccionada;
    const f = fincas.find((x) => x.id === seleccionada && conCoords(x));
    if (!f) return;
    // El lado de la ficha se decide ANTES de volar, con las posiciones que tendrán los marcadores al llegar (mismo
    // desplazamiento que el punto de la finca, escalado por el cambio de zoom), y la cámara deja la finca justo donde
    // el conjunto marcador + ficha queda centrado en el hueco libre. Al terminar se comprueba con las posiciones reales.
    const zoomFinal = Math.min(15, Math.max(map.getZoom(), 13));
    const r = mejorLado({ ...medidasFicha(f.id), libre: huecoLibre(caja.current), otros: vecinos(f, Math.pow(2, zoomFinal - map.getZoom())), p: null, actual: null });
    ponerLado(r.lado);
    // Relleno de la cámara con el que el centro del mapa cae en r.p (el punto de la finca).
    const ax = 2 * r.p.x - caja.current.clientWidth, ay = 2 * r.p.y - caja.current.clientHeight;
    const opc = { center: [f.lon, f.lat], zoom: zoomFinal, padding: { left: Math.max(0, ax), right: Math.max(0, -ax), top: Math.max(0, ay), bottom: Math.max(0, -ay) } };
    volando.current = true;
    map.once("moveend", () => { volando.current = false; reubicar(); });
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
    poner(seleccionada, { dest: true });
    poner(resaltada, { hl: true });
    estadosMarcados.current = { dest: seleccionada, hl: resaltada };
    marcarClases();
  }, [seleccionada, resaltada, listo, fincas]);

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
          actualizarEtiqueta(m.el, f, capa, k, horaRef.current);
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

  // Viaje en el tiempo: parcelas.js avisa con `parc:hora` ({ hora, texto, hm, reproduce }) cada vez que cambia la hora
  // fijada de la franja (o al darle a «Ahora», hora -1). Se repinta todo aquí, sin pasar por el servidor.
  useEffect(() => {
    const alCambiar = (e) => {
      const d = e.detail || {};
      const h = Number.isInteger(d.hora) && d.hora >= 0 && d.hora < 24 ? d.hora : -1;
      const cambia = h !== horaRef.current;
      horaRef.current = h;
      // Al volver al presente se conserva el último texto para que no se vacíe mientras la etiqueta se desvanece.
      setViaje((a) => ({ hora: h, texto: h >= 0 ? d.texto || "" : a.texto, hm: h >= 0 ? d.hm || "" : a.hm, reproduce: h >= 0 && !!d.reproduce }));
      if (!cambia) return;
      repintarEtiquetas(!d.reproduce);
      aplicarVista();
    };
    window.addEventListener("parc:hora", alCambiar);
    return () => window.removeEventListener("parc:hora", alCambiar);
  }, [listo]);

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
    const opc = { padding: relleno(caja.current, 40), maxZoom: 13 };
    mapa.current.resize();
    if (quieto()) mapa.current.fitBounds(b, { ...opc, duration: 0 });
    else mapa.current.fitBounds(b, opc);
  };
  const zoom = (paso) => { const m = mapa.current; if (m) (paso > 0 ? m.zoomIn : m.zoomOut).call(m, { duration: quieto() ? 0 : 260 }); };
  const ico = (d) => (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d={d} /></svg>
  );

  const viajando = viaje.hora >= 0;
  const orden = (o) => window.dispatchEvent(new CustomEvent("parc:viaje-orden", { detail: { orden: o } }));
  return (
    <div className={viajando ? "pm pm--viaje" : "pm"}>
      <div ref={caja} className="pm__lienzo" role="region" aria-label="Mapa de las fincas" />
      {/* Viñeta y etiqueta que dicen que no se está viendo el presente; se desvanecen al volver a «Ahora». */}
      <div className="pm__vineta" aria-hidden="true" />
      <div className={viaje.reproduce ? "pm__viaje is-on is-play" : viajando ? "pm__viaje is-on" : "pm__viaje"} role="group" aria-label="Viaje en el tiempo" inert={!viajando}>
        <svg className="pm__viaje-ic" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="7.5" /><path d="M12 7.5V12l3 2" /></svg>
        <span className="pm__viaje-t"><b>{viaje.texto}</b>{viaje.hm ? <span> · {viaje.hm}</span> : null}<small>Así estaban las fincas</small></span>
        <button type="button" className="pm__viaje-btn" onClick={() => orden("alternar")} aria-label={viaje.reproduce ? "Pausar la reproducción" : "Reproducir las 24 horas"}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {viaje.reproduce ? <path d="M8.5 5.5v13M15.5 5.5v13" fill="none" /> : <path d="M8 5.5v13l10.5-6.5z" />}
          </svg>
        </button>
        <button type="button" className="pm__viaje-ahora" onClick={() => orden("ahora")} aria-label="Volver al presente">Ahora</button>
      </div>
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
