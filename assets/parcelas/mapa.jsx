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
//  · Vista desde el sensor (la «vista estadio»): con una finca elegida salen sus sensores como puntos. Al tocar uno
//    (o «Ver desde dentro» en la ficha) los paneles de la página se apartan, el fondo pasa a ortofoto con relieve y la
//    cámara baja inclinada hasta el sensor mirando hacia el centro de la finca; los sensores se levantan como postes con
//    su lectura encima y la cámara gira despacio alrededor hasta que el usuario arrastra. Abajo, la ficha del sensor
//    (lectura, margen, desde cuándo, gráfica de 24 h y minimapa con el cono de visión). Esc, «← finca» o volver: el mismo
//    camino al revés. Los sensores sin coordenadas se reparten en corro dentro de la finca (`posicionesSensores`).
//  · Ganchos para el JS de animaciones: el canvas (.maplibregl-canvas, preserveDrawingBuffer), el evento
//    window «parc:mapa-listo» (primer idle) y «parc:marcadores» (detail.nodos: los .pm-tag recién creados).
//
// Software libre: maplibre-gl es BSD-3. Las teselas piden citar la fuente (va en el mapa).
import { useEffect, useMemo, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";

// En el servidor la app cuelga de /sites/demeter: las rutas de la app llevan ese prefijo delante.
// Se mira al usarlo (no al cargar el módulo): con la SPA puede cargarse antes de entrar en /parcelas.
const baseApp = () => (location.pathname.match(/^(.*?)\/parcelas(\/|$)/) || [, ""])[1];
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
  // Cielo y niebla del horizonte: solo se ven con la cámara muy inclinada (la vista desde el sensor), así que se ponen siempre.
  if (map.setSky) {
    map.setSky({
      "sky-color": oscuro ? "#0d171d" : "#bcd3df", "horizon-color": oscuro ? "#1a252a" : "#e7edeb", "fog-color": P.papel2,
      "sky-horizon-blend": 0.6, "horizon-fog-blend": 0.6, "fog-ground-blend": 0.4,
    });
  }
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
// `ab`: radio en px del corro de sensores de la finca elegida (0 si no tiene): se extiende debajo del punto y, con él, el
// marcador se sube para que la pastilla quede encima del corro (`th` ya incluye ese desplazamiento).
const rectEtiqueta = (tw, th, ab = 0) => { const hw = Math.max(tw / 2, ab); return { x0: -hw, y0: -th, x1: hw, y1: ab }; };
function rectFicha(lado, W, H, tw, th, ab = 0) {
  const cy = -th + 16; // altura del centro de la pastilla (32 px) en el marcador
  const hw = Math.max(tw / 2, ab);
  if (lado === "arriba") return { x0: -W / 2, y0: -th - GAP_FICHA - H, x1: W / 2, y1: -th - GAP_FICHA };
  if (lado === "abajo") return { x0: -W / 2, y0: ab + 12, x1: W / 2, y1: ab + 12 + H };
  if (lado === "derecha") return { x0: hw + GAP_FICHA, y0: cy - H / 2, x1: hw + GAP_FICHA + W, y1: cy + H / 2 };
  return { x0: -hw - GAP_FICHA - W, y0: cy - H / 2, x1: -hw - GAP_FICHA, y1: cy + H / 2 };
}
// Elige el lado. `p`: dónde estará el punto de la finca (px del contenedor) si es un valor fijo; si es null, el punto
// se pone donde mejor deje el conjunto marcador + ficha dentro del hueco libre (la cámara irá hasta ahí).
// `otros`: marcadores de las demás fincas, { dx, dy, w, h } con (dx, dy) = su punto relativo al de la elegida.
// `actual`: el lado que ya tiene la ficha (quedarse en él vale 300 px², para que no cambie por poca cosa).
function mejorLado({ W, H, tw, th, ab = 0, libre, otros, p, actual }) {
  let mejor = null;
  for (const [orden, lado] of LADOS.entries()) {
    const rf = rectFicha(lado, W, H, tw, th, ab);
    let q = p;
    if (!q) {
      // Centra el conjunto en el hueco y, si cabe, lo mete entero.
      const c = unir(rf, rectEtiqueta(tw, th, ab));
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
    for (const o of otros) solape += (o.peso || 1) * cruce(holgada, mover({ x0: -o.w / 2, y0: -o.h, x1: o.w / 2, y1: 0 }, q.x + o.dx, q.y + o.dy));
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
function crearFicha(onCerrar, onDentro) {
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
      <div class="pm-card__pie">
        <button type="button" class="pm-card__dentro"><svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21V9"/><circle cx="12" cy="6" r="3"/><path d="M5 21h14"/></svg>Ver desde dentro</button>
        <a class="pm-card__go">Abrir panel <span aria-hidden="true">→</span></a>
        <a class="pm-card__go pm-card__cultivos">Cultivos</a>
      </div>
    </div>`;
  const q = (s) => el.querySelector(s);
  el._r = {
    img: q("img"), chip: q(".pm-card__chip"), nombre: q(".pm-card__nombre"), sub: q(".pm-card__sub"), lbl: q(".pm-card__lbl"),
    ent: q(".pm-ent"), dc: q(".pm-dc"), dec: q(".pm-dec"), uni: q(".pm-uni"), meta: q(".pm-card__meta"), act: q(".pm-act"),
    at: q(".pm-act__t"), ax: q(".pm-act__x"), go: q(".pm-card__go"), cultivos: q(".pm-card__cultivos"), dentro: q(".pm-card__dentro"),
  };
  el._r.dentro.addEventListener("click", (e) => { e.stopPropagation(); onDentro?.(); });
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
  r.go.setAttribute("href", `${baseApp()}/dashboard?parcela=${f.id}`);
  r.cultivos.setAttribute("href", `${baseApp()}/parcelas/cultivos?finca=${f.id}`);
  r.dentro.hidden = !(f.sensores && f.sensores.length);
}


// ------------------------------------------------------------------------------------------ vista desde el sensor
const VISTA_SENSOR_PITCH = 72;
const DUR_BAJAR = 2300; // de la finca al sensor
const DUR_CAMBIO = 1500; // de un sensor a otro
const DUR_SUBIR = 1700; // de vuelta a la finca

// Vuelo de la guía (Siguiente / Aviso anterior): la cámara sube a golpes, cruza por arriba y cae sobre la otra finca.
const GUIA_GOLPES = 3; // escalones de la subida
const GUIA_GOLPE_MS = 220; // cada golpe: un salto corto que frena en seco
const GUIA_PAUSA_MS = 160; // quieta entre golpe y golpe (el «tum… tum… tum»)
const GUIA_CRUCE_MS = 800; // por arriba, hasta encima de la otra finca
const GUIA_CAIDA_MS = 1400; // bajada hasta la finca
// cubic-bezier(.23, 1, .32, 1) (el ENTRA de abajo) como función, para las cámaras de MapLibre.
function bezier(x1, y1, x2, y2) {
  const c = (a, b, t) => 3 * a * t * (1 - t) * (1 - t) + 3 * b * t * t * (1 - t) + t * t * t;
  return (x) => {
    let lo = 0, hi = 1, t = x;
    for (let i = 0; i < 24; i++) { t = (lo + hi) / 2; if (c(x1, x2, t) < x) lo = t; else hi = t; }
    return c(y1, y2, t);
  };
}
const salidaFuerte = bezier(0.23, 1, 0.32, 1);
const GIRO_GRADOS_S = 2.2; // giro lento alrededor del sensor («la cámara del estadio»)
const ARRASTRE_GRADOS_PX = 0.28;
// Cine: arranca y frena con suavidad (easeInOutQuart); la del cromo, una salida que acelera y una entrada que se posa.
const cine = (t) => (t < 0.5 ? 8 * t * t * t * t : 1 - Math.pow(-2 * t + 2, 4) / 2);
const SALE = "cubic-bezier(.55, 0, .75, .25)";
const ENTRA = "cubic-bezier(.23, 1, .32, 1)";

// Metros por grado en esta latitud (aproximación plana: vale de sobra dentro de una finca).
const mPorGrado = (lat) => ({ x: 111320 * Math.cos((lat * Math.PI) / 180), y: 110540 });
function dentroDe([x, y], anillo) {
  let dentro = false;
  for (let i = 0, j = anillo.length - 1; i < anillo.length; j = i++) {
    const [xi, yi] = anillo[i], [xj, yj] = anillo[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) dentro = !dentro;
  }
  return dentro;
}
const hashTxt = (t) => [...String(t)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7);

// Dónde va cada sensor de la finca: sus coordenadas si las tiene; si no, en corro alrededor del centro (lejos de la
// etiqueta de la finca), a una distancia que depende del tamaño de la finca y siempre dentro de su contorno.
function posicionesSensores(f) {
  const lista = f.sensores || [];
  const pos = new Map();
  if (!conCoords(f)) return { pos, radio: 200 };
  const m = mPorGrado(f.lat);
  const anillo = contorno(f)?.coordinates[0];
  let radio = 220;
  if (anillo) {
    const xs = anillo.map((p) => p[0]), ys = anillo.map((p) => p[1]);
    radio = 0.42 * Math.min(((Math.max(...xs) - Math.min(...xs)) / 2) * m.x, ((Math.max(...ys) - Math.min(...ys)) / 2) * m.y);
  }
  const sin = lista.filter((s) => s.lat == null || s.lon == null);
  sin.forEach((s, i) => {
    const h = hashTxt(s.id);
    const ang = ((-90 + (i * 360) / Math.max(1, sin.length) + ((h % 17) - 8)) * Math.PI) / 180;
    let k = 0.72 + ((h >> 5) % 29) / 100;
    let p = [f.lon, f.lat];
    for (let t = 0; t < 6; t++) {
      p = [f.lon + (Math.cos(ang) * radio * k) / m.x, f.lat + (Math.sin(ang) * radio * k) / m.y];
      if (!anillo || dentroDe(p, anillo)) break;
      k *= 0.75;
    }
    pos.set(s.id, p);
  });
  for (const s of lista) if (s.lat != null && s.lon != null) pos.set(s.id, [s.lon, s.lat]);
  return { pos, radio };
}

// El sensor con el que se entra desde la ficha: el que está fuera de margen; si no, uno callado; si no, el primero.
const sensorDeEntrada = (f) => {
  const l = f.sensores || [];
  return l.find((s) => s.estado === "alerta") || l.find((s) => s.estado === "sin_senal") || l[0];
};

// Radio (m) del corro de sensores de la finca: lo más lejos que está un sensor de su punto (o `radio` si no hay posiciones).
function radioCorro(f) {
  const { pos, radio } = posicionesSensores(f);
  if (!pos.size) return 0;
  const m = mPorGrado(f.lat);
  let r = 0;
  for (const p of pos.values()) r = Math.max(r, Math.hypot((p[0] - f.lon) * m.x, (p[1] - f.lat) * m.y));
  return r || radio;
}
// Metros por píxel de pantalla: MapLibre usa teselas de 512 px, de ahí 78271.517 (y no 156543.03, que es para teselas de 256).
const mPorPx = (lat, zoom) => (78271.517 * Math.cos((lat * Math.PI) / 180)) / Math.pow(2, zoom);

function crearSensor(s) {
  const el = document.createElement("button");
  el.type = "button";
  el.className = "pm-sen";
  el.innerHTML = '<span class="pm-sen__in"><span class="pm-sen__eti"><b class="pm-sen__v"></b><small class="pm-sen__n"></small></span>' +
    '<i class="pm-sen__cabeza" aria-hidden="true"></i><i class="pm-sen__poste" aria-hidden="true"></i><i class="pm-sen__base" aria-hidden="true"></i></span>';
  el._r = { v: el.querySelector(".pm-sen__v"), n: el.querySelector(".pm-sen__n") };
  el.dataset.id = s.id;
  return el;
}
function actualizarSensor(el, s, k) {
  if (el.dataset.estado !== s.estado) {
    el.classList.remove(`pm-sen--${el.dataset.estado}`);
    el.classList.add(`pm-sen--${s.estado}`);
    el.dataset.estado = s.estado;
  }
  if (el._r.v.textContent !== s.valor_txt) el._r.v.textContent = s.valor_txt;
  const n = s.zona || s.nombre;
  if (el._r.n.textContent !== n) el._r.n.textContent = n;
  el.style.setProperty("--i", k);
  el.setAttribute("aria-label", `${s.nombre}${s.zona ? ` (${s.zona})` : ""}: ${s.valor_txt}, ${s.estado_txt.toLowerCase()}. Ver desde el sensor`);
}

// Gráfica de la ficha: línea de las lecturas, franja del margen y el último punto. `serie` puede traer huecos (null).
function graficaSensor(s) {
  const vals = (s.serie || []).filter((v) => v != null);
  if (vals.length < 2) return null;
  const lim = [s.bajo, s.alto].filter((v) => v != null);
  let lo = Math.min(...vals, ...lim), hi = Math.max(...vals, ...lim);
  const pad = (hi - lo || 1) * 0.12;
  lo -= pad; hi += pad;
  // Todo en 0–100 (%): el svg se estira con preserveAspectRatio="none" y el punto y los umbrales son HTML posicionado en %.
  const y = (v) => 100 - ((v - lo) / (hi - lo)) * 100;
  const n = s.serie.length;
  let d = "", fuera = false, ult = null;
  s.serie.forEach((v, i) => {
    if (v == null) { fuera = true; return; }
    const x = (i / (n - 1)) * 100;
    d += `${!d || fuera ? "M" : "L"}${x.toFixed(2)} ${y(v).toFixed(2)}`;
    fuera = false; ult = [x, y(v)];
  });
  const txt = (v) => `${fmt(v, v % 1 ? 1 : 0)}${s.unidad ? ` ${s.unidad}` : ""}`;
  const banda = s.bajo != null || s.alto != null
    ? { y0: s.alto != null ? y(s.alto) : 0, y1: s.bajo != null ? y(s.bajo) : 100 }
    : null;
  return {
    d, banda, ult,
    alto: s.alto != null ? { y: y(s.alto), t: txt(s.alto) } : null,
    bajo: s.bajo != null ? { y: y(s.bajo), t: txt(s.bajo) } : null,
    resumen: `mínimo ${txt(Math.min(...vals))}, máximo ${txt(Math.max(...vals))}`,
  };
}

// Minimapa de la ficha: contorno de la finca y sus sensores en un viewBox de 100 × 100.
function minimapa(f, posiciones) {
  const m = mPorGrado(f.lat || 36.7);
  const anillo = contorno(f)?.coordinates[0] || null;
  const pts = [...(anillo || []), ...posiciones.values()];
  if (!pts.length) return null;
  const xs = pts.map((p) => p[0] * m.x), ys = pts.map((p) => p[1] * m.y);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(...ys), y1 = Math.max(...ys);
  const lado = Math.max(x1 - x0, y1 - y0, 1) * 1.12;
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const a = ([lo, la]) => [50 + ((lo * m.x - cx) / lado) * 100, 50 - ((la * m.y - cy) / lado) * 100];
  return {
    d: anillo ? anillo.map((p, i) => `${i ? "L" : "M"}${a(p).map((v) => v.toFixed(1)).join(" ")}`).join("") + "Z" : "",
    puntos: new Map([...posiciones].map(([id, p]) => [id, a(p)])),
  };
}

// ------------------------------------------------------------------------------------------ componente
export function MapaParcelas({ fincas = [], destacada = 0, seleccionada = 0, resaltada = 0, capa = "estado", fondo = "mapa", tresd = false, onSeleccionar }) {
  const caja = useRef(null);
  const mapa = useRef(null);
  const marcas = useRef(new Map()); // id → { marker, el }
  const ficha = useRef(null); // { id, marker, el }
  const encuadrado = useRef(false);
  const guiaTok = useRef(0); // vuelo de la guía en curso: otro vuelo o el usuario moviendo el mapa lo cancelan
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
  // Vista desde el sensor. `vista` ({ fid, sid } | null) es la fuente de verdad para pintar; `vistaRef` es su espejo para los
  // manejadores que se crean una sola vez. `mostrada` es el último sensor enseñado: la hoja no se vacía mientras baja.
  const [vista, setVista] = useState(null);
  const vistaRef = useRef(null);
  const [mostrada, setMostrada] = useState(null);
  const [sale, setSale] = useState(false); // la cámara está volviendo a la finca
  const saleRef = useRef(false);
  const [giroAct, setGiroAct] = useState(false); // la cámara está girando sola (aria-pressed del botón «Girar»)
  const [arrastra, setArrastra] = useState(false);
  const [rumbo, setRumbo] = useState(0); // rumbo de la cámara para el cono del minimapa
  const acc = useRef({}); // últimas versiones de entrar/cambiar/salir… para los manejadores que viven más que un render
  const sensMarcas = useRef(new Map()); // id de sensor → { marker, el }
  const sensFid = useRef(0); // finca a la que pertenecen los marcadores de sensor que hay ahora
  const hoja = useRef(null);
  const guardada = useRef(null); // cámara de antes de entrar: center, zoom, pitch, bearing, padding (+ si había que meter la PNOA)
  const viajeTok = useRef(0); // cada entrar/cambiar/salir lo sube: un moveend de un viaje viejo no hace nada
  const bajando = useRef(false); // hay un viaje de cámara en curso (el giro espera a que acabe)
  const giroRaf = useRef(0);
  const giroPref = useRef(false); // el usuario quiere giro (se apaga al tocar, arrastrar, rueda o «Girar»)
  const rumboRaf = useRef(0);
  const origenRef = useRef("marcador"); // desde dónde se entró, para devolver el foco al salir
  const refoco = useRef(null); // qué enfocar en la hoja tras el siguiente render ("titulo", "ant", "sig")
  const cromo = useRef([]); // paneles de la página apartados: { el, T, base, dur, durIn, anim }
  const inter = useRef(null); // interacciones de MapLibre que estaban activas antes de entrar
  const quitarArr = useRef(null);
  const timers = useRef(new Set());
  const ultimo = useRef(null); // último { f, s } enseñado en la hoja (por si desaparece de los datos mientras baja)
  const zoomCorro = useRef(null); // zoom final del vuelo hacia la finca elegida (null = el actual)
  const pendCamara = useRef(null); // pitch/rumbo con los que debe volar la cámara de «otra finca» tras salir
  // Últimos valores para los manejadores que se crean una sola vez.
  const vivo = useRef({});
  vivo.current = { fincas, destacada, seleccionada, resaltada, capa, fondo, tresd, sinRelieve, elegir: onSeleccionar };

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

  // ---------------------------------------------------------------- vista desde el sensor
  // Todo lo de aquí usa refs (y `vivo`) y los setState, que no cambian: así puede llamarse desde manejadores viejos.
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const retraso = (fn, ms) => {
    const id = setTimeout(() => { timers.current.delete(id); fn(); }, ms);
    timers.current.add(id);
  };
  const limpiarTimers = () => { timers.current.forEach(clearTimeout); timers.current.clear(); };

  // Cromo: los paneles de la página se apartan con WAAPI (nunca className/style en nodos de React) y vuelven al salir.
  const SEL_CROMO = [[".parc-cmd", "arriba"], [".parc-hoy", "arriba"], [".parc-side", "izq"], [".parc-capas", "der"], [".parc-capas-fab", "der"], [".parc-pie", "abajo"], [".parc-cajon", "der"]];
  function cromoLimpia() {
    for (const c of cromo.current) c.anim?.cancel();
    cromo.current = [];
  }
  function cromoSale() {
    cromoLimpia();
    const raiz = caja.current?.closest(".parc");
    if (!raiz) return;
    const q = quieto();
    const movil = window.matchMedia(`(max-width: ${MOVIL_PX}px)`).matches;
    const T = { arriba: "translateY(-24px)", izq: movil ? "translateY(40px)" : "translateX(-40px)", der: "translateX(40px)", abajo: "translateY(40px)" };
    const items = [];
    for (const [sel, lado] of SEL_CROMO) {
      for (const el of raiz.querySelectorAll(sel)) {
        const cs = getComputedStyle(el);
        if (el.offsetParent === null && cs.position !== "fixed") continue; // solo los que se ven
        // Si el panel ya lleva un transform propio (centrado, etc.) se compone con él en vez de pisarlo con «none».
        const base = cs.transform && cs.transform !== "none" ? cs.transform : "";
        items.push({ el, base, T: `${T[lado]} ${base}`.trim(), dur: 380, durIn: 520 });
      }
    }
    const fi = ficha.current?.el; // la ficha flotante (nodo propio) solo se desvanece
    if (fi) items.push({ el: fi, base: "", T: "none", dur: 220, durIn: 220 });
    items.forEach((c, i) => {
      c.anim = c.el.animate(
        [{ transform: c.base || "none", opacity: 1, pointerEvents: "none" }, { transform: c.T, opacity: 0, visibility: "hidden", pointerEvents: "none" }],
        { duration: q ? 0 : c.dur, delay: q ? 0 : i * 45, easing: SALE, fill: "forwards" },
      );
    });
    cromo.current = items;
  }
  // Vuelta en orden inverso, empezando dentro de `base` ms (fill backwards: hasta entonces siguen escondidos).
  function cromoVuelve(base) {
    const items = cromo.current;
    if (!items.length) return;
    const q = quieto();
    [...items].reverse().forEach((c, i) => {
      c.anim?.cancel();
      c.anim = null;
      if (q) return;
      c.anim = c.el.animate(
        [{ transform: c.T, opacity: 0, pointerEvents: "none" }, { transform: c.base || "none", opacity: 1 }],
        { duration: c.durIn, delay: base + i * 55, easing: ENTRA, fill: "backwards" },
      );
    });
    const lista = items;
    retraso(() => { if (cromo.current === lista) cromo.current = []; }, base + items.length * 55 + 600);
  }

  // Interacciones de MapLibre: se apagan las que mueven el mapa y el zoom se hace alrededor del centro (el sensor).
  function restringir(map) {
    if (!inter.current) {
      inter.current = { dp: map.dragPan.isEnabled(), kb: map.keyboard.isEnabled(), sz: map.scrollZoom.isEnabled(), tz: map.touchZoomRotate.isEnabled(), dc: map.doubleClickZoom.isEnabled() };
    }
    map.dragPan.disable();
    map.keyboard.disable();
    map.doubleClickZoom.disable();
    map.scrollZoom.disable(); map.scrollZoom.enable({ around: "center" });
    map.touchZoomRotate.disable(); map.touchZoomRotate.enable({ around: "center" });
    map.getCanvasContainer().style.touchAction = "none"; // los gestos de un dedo son nuestros
    armarArrastre(map);
  }
  function restaurar(map) {
    quitarArr.current?.();
    const i = inter.current;
    if (!i) return;
    inter.current = null;
    map.getCanvasContainer().style.touchAction = "";
    map.scrollZoom.disable(); map.touchZoomRotate.disable(); // se reabre sin `around`
    if (i.dp) map.dragPan.enable();
    if (i.kb) map.keyboard.enable();
    if (i.sz) map.scrollZoom.enable();
    if (i.tz) map.touchZoomRotate.enable();
    if (i.dc) map.doubleClickZoom.enable();
  }

  // Giro lento alrededor del sensor, con un arranque suave de 1,8 s.
  function detenerGiro() {
    if (giroRaf.current) { cancelAnimationFrame(giroRaf.current); giroRaf.current = 0; }
    setGiroAct(false);
  }
  function arrancarGiro() {
    const map = mapa.current;
    if (!map || quieto() || giroRaf.current || !vistaRef.current) return;
    setGiroAct(true);
    const t0 = performance.now();
    let ult = t0;
    const paso = (t) => {
      const dt = Math.min(0.1, (t - ult) / 1000);
      ult = t;
      const k = Math.min(1, (t - t0) / 1800);
      map.setBearing(map.getBearing() + GIRO_GRADOS_S * k * k * (3 - 2 * k) * dt);
      giroRaf.current = requestAnimationFrame(paso);
    };
    giroRaf.current = requestAnimationFrame(paso);
  }
  // El usuario toca, arrastra o mueve la rueda: el giro se para y no vuelve solo.
  function interactuar() {
    giroPref.current = false;
    detenerGiro();
  }
  function alternarGiro() {
    if (giroRaf.current) { interactuar(); return; }
    giroPref.current = true;
    if (!bajando.current) arrancarGiro(); // si aún baja, arrancará al llegar
  }

  // Arrastre propio = mirar alrededor (rumbo con el movimiento horizontal, inclinación con el vertical). No mueve el mapa.
  function armarArrastre(map) {
    quitarArr.current?.();
    const cont = map.getCanvasContainer();
    let d = null;
    const mueve = (e) => {
      if (!d || e.pointerId !== d.id) return;
      if (!d.mov) {
        if (Math.hypot(e.clientX - d.x0, e.clientY - d.y0) < 4) return; // un toque no es un arrastre
        d.mov = true;
        interactuar();
        setArrastra(true);
      }
      const dx = e.clientX - d.x, dy = e.clientY - d.y;
      d.x = e.clientX; d.y = e.clientY;
      map.jumpTo({ bearing: map.getBearing() - dx * ARRASTRE_GRADOS_PX, pitch: clamp(map.getPitch() - dy * 0.15, 50, 78) });
    };
    const suelta = (e) => {
      if (!d || e.pointerId !== d.id) return;
      window.removeEventListener("pointermove", mueve);
      window.removeEventListener("pointerup", suelta);
      window.removeEventListener("pointercancel", suelta);
      if (d.mov) {
        setArrastra(false);
        // Tras arrastrar, el clic que sigue (si cae sobre un marcador) no debe cambiar de sensor.
        const frena = (ev) => ev.stopPropagation();
        window.addEventListener("click", frena, true);
        setTimeout(() => window.removeEventListener("click", frena, true), 0);
      }
      d = null;
    };
    const abajo = (e) => {
      if (!vistaRef.current || !e.isPrimary || (e.pointerType === "mouse" && e.button !== 0)) return;
      // Sobre un marcador, el toque solo cuenta como interacción si se arrastra (así se puede pulsar para cambiar de sensor).
      if (!(e.target.closest && e.target.closest(".pm-sen"))) interactuar();
      d = { id: e.pointerId, x0: e.clientX, y0: e.clientY, x: e.clientX, y: e.clientY, mov: false };
      window.addEventListener("pointermove", mueve);
      window.addEventListener("pointerup", suelta);
      window.addEventListener("pointercancel", suelta);
    };
    const rueda = () => interactuar();
    cont.addEventListener("pointerdown", abajo);
    cont.addEventListener("wheel", rueda, { passive: true });
    quitarArr.current = () => {
      cont.removeEventListener("pointerdown", abajo);
      cont.removeEventListener("wheel", rueda);
      window.removeEventListener("pointermove", mueve);
      window.removeEventListener("pointerup", suelta);
      window.removeEventListener("pointercancel", suelta);
      setArrastra(false);
      quitarArr.current = null;
    };
  }

  // Cámara de un sensor: mirando desde él hacia el centro de la finca, con el sensor en el tercio bajo de la pantalla.
  function camaraSensor(f, sid) {
    const map = mapa.current;
    const { pos, radio } = posicionesSensores(f);
    const p = pos.get(sid);
    if (!map || !p) return null;
    const m = mPorGrado(f.lat);
    const dx = (f.lon - p[0]) * m.x, dy = (f.lat - p[1]) * m.y;
    const rumboA = Math.hypot(dx, dy) < 3 ? map.getBearing() : (Math.atan2(dx, dy) * 180) / Math.PI; // sensor en el centro: se queda como está
    const z = clamp(Math.log2((156543.03 * Math.cos((f.lat * Math.PI) / 180)) / (radio / 250)), 15.2, 18);
    const alto = caja.current.clientHeight;
    const bottom = (hoja.current?.offsetHeight || 230) + 24;
    const top = Math.max(0, Math.min(alto * 0.38, alto - bottom - 120));
    return { center: p, zoom: z, pitch: VISTA_SENSOR_PITCH, bearing: rumboA, padding: { top, bottom, left: 0, right: 0 } };
  }
  // Lleva la cámara a un sensor. Al terminar (y solo si nadie ha empezado otro viaje) arranca el giro si el usuario lo quiere.
  function viajeA(fid, sid, dur) {
    const map = mapa.current;
    const f = vivo.current.fincas.find((x) => x.id === fid);
    const cam = map && f && camaraSensor(f, sid);
    if (!cam) return;
    const tok = viajeTok.current;
    bajando.current = true;
    const fin = () => {
      if (tok !== viajeTok.current || !vistaRef.current) return;
      bajando.current = false;
      if (giroPref.current) arrancarGiro();
    };
    if (quieto() || !dur) { map.jumpTo(cam); fin(); return; }
    map.easeTo({ ...cam, duration: dur, easing: cine, essential: true });
    map.once("moveend", fin); // después del easeTo: el moveend de lo que interrumpe no cuenta
  }

  function entrar(fid, sid, origen = "marcador") {
    const map = mapa.current;
    const f = vivo.current.fincas.find((x) => x.id === fid && conCoords(x));
    const s = f?.sensores?.find((x) => x.id === sid);
    if (!map || !f || !s) return;
    if (vistaRef.current) { if (vistaRef.current.fid === fid) cambiar(sid); return; }
    const tok = ++viajeTok.current;
    limpiarTimers();
    // Si se entra mientras aún se está saliendo, la cámara a la que volver sigue siendo la original.
    if (!(saleRef.current && guardada.current)) {
      guardada.current = { center: map.getCenter(), zoom: map.getZoom(), pitch: map.getPitch(), bearing: map.getBearing(), padding: map.getPadding(), pnoa: vivo.current.fondo !== "satelite" };
    }
    saleRef.current = false; setSale(false);
    origenRef.current = origen;
    refoco.current = "titulo";
    giroPref.current = true;
    bajando.current = true;
    const nv = { fid, sid };
    vistaRef.current = nv; setVista(nv); setMostrada(nv);
    setRumbo(map.getBearing());
    restringir(map);
    cromoSale();
    const q = quieto();
    if (!vivo.current.sinRelieve) map.setTerrain({ source: "relieve", exaggeration: EXAGERACION });
    if (guardada.current.pnoa) {
      // La ortofoto entra con un fundido (opacidad 0 → 1, 1200 ms con 400 ms de retraso). Primero se deja a 0 sin transición
      // y, un instante después (para que MapLibre ya haya pintado ese 0), se lanza el fundido.
      map.setLayoutProperty("pnoa", "visibility", "visible");
      map.setPaintProperty("pnoa", "raster-opacity-transition", { duration: 0, delay: 0 });
      map.setPaintProperty("pnoa", "raster-opacity", q ? 1 : 0);
      if (!q) {
        retraso(() => {
          map.setPaintProperty("pnoa", "raster-opacity-transition", { duration: 1200, delay: 400 });
          map.setPaintProperty("pnoa", "raster-opacity", 1);
        }, 50);
      }
    }
    if (q) viajeA(fid, sid, 0);
    else retraso(() => { if (tok === viajeTok.current) viajeA(fid, sid, DUR_BAJAR); }, 120);
  }

  function cambiar(sid) {
    const v = vistaRef.current;
    if (!v || v.sid === sid) return;
    const f = vivo.current.fincas.find((x) => x.id === v.fid);
    if (!f?.sensores?.some((x) => x.id === sid)) return;
    viajeTok.current++;
    detenerGiro(); // la preferencia del usuario se conserva: al llegar, vuelve a girar
    const a = document.activeElement;
    if (hoja.current && a && hoja.current.contains(a)) refoco.current = a.dataset?.dir || "titulo"; // que el foco no se pierda con el cambio de contenido
    const nv = { fid: v.fid, sid };
    vistaRef.current = nv; setVista(nv); setMostrada(nv);
    viajeA(v.fid, sid, DUR_CAMBIO);
  }
  // ± 1 sensor dentro de la misma finca, en el orden de f.sensores (da la vuelta al llegar al final).
  function vecino(paso) {
    const v = vistaRef.current;
    const lista = vivo.current.fincas.find((x) => x.id === v?.fid)?.sensores || [];
    if (lista.length < 2) return;
    const i = lista.findIndex((x) => x.id === v.sid);
    cambiar(lista[(i + paso + lista.length) % lista.length].id);
  }

  // `o.corto`: vuelta rápida (para navegar a otra página); `o.camara === false`: otra finca va a volar justo después, no mover la cámara;
  // `o.foco === false`: no devolver el foco.
  function salir(o = {}) {
    const v = vistaRef.current;
    const map = mapa.current;
    const g = guardada.current;
    if (!v || !map || !g) return;
    const tok = ++viajeTok.current;
    giroPref.current = false; detenerGiro();
    bajando.current = false;
    limpiarTimers();
    vistaRef.current = null; setVista(null);
    saleRef.current = true; setSale(true);
    restaurar(map);
    const q = quieto();
    const dur = o.corto ? 700 : DUR_SUBIR;
    // `fin` se llama al acabar la cámara (o por el temporizador de respaldo); solo la primera vez hace algo.
    const fin = () => {
      if (tok !== viajeTok.current || !saleRef.current) return;
      saleRef.current = false; setSale(false);
      ponerTag(); // la etiqueta de la finca recupera su sitio sobre el corro
      if (g.pnoa) {
        map.setPaintProperty("pnoa", "raster-opacity-transition", { duration: 0, delay: 0 });
        map.setPaintProperty("pnoa", "raster-opacity", 1);
        aplicarFondo(map, vivo.current.fondo); // vuelve a lo que el usuario tenga elegido
      }
      if (!vivo.current.tresd && map.getTerrain()) map.setTerrain(null);
      for (const [, m] of sensMarcas.current) { m.el.style.removeProperty("--z"); m.el.style.zIndex = ""; }
      if (o.foco !== false && (!document.activeElement || document.activeElement === document.body)) {
        const fi = ficha.current?.el._r.dentro;
        const marca = sensMarcas.current.get(v.sid)?.el;
        (origenRef.current === "ficha" && fi && !fi.hidden ? fi : marca || fi)?.focus({ preventScroll: true });
      }
    };
    // Cámara
    if (o.camara === false) {
      pendCamara.current = { pitch: g.pitch, bearing: g.bearing }; // el vuelo hacia la otra finca los lleva consigo
      retraso(fin, dur);
    } else if (q) {
      map.jumpTo(g);
      fin();
    } else {
      map.easeTo({ center: g.center, zoom: g.zoom, pitch: g.pitch, bearing: g.bearing, padding: g.padding, duration: dur, easing: cine, essential: true });
      map.once("moveend", fin);
      retraso(fin, dur + 250); // respaldo si el moveend no llega
    }
    // PNOA: fundido de salida de 600 ms hacia el final del viaje
    if (g.pnoa && !q) {
      retraso(() => {
        map.setPaintProperty("pnoa", "raster-opacity-transition", { duration: Math.min(600, dur * 0.6), delay: 0 });
        map.setPaintProperty("pnoa", "raster-opacity", 0);
      }, dur * 0.4);
    }
    cromoVuelve(q ? 0 : dur * 0.42);
  }

  acc.current = { entrar, cambiar, salir, vecino, limpiar: () => {
    cancelAnimationFrame(giroRaf.current); giroRaf.current = 0;
    cancelAnimationFrame(rumboRaf.current); rumboRaf.current = 0;
    limpiarTimers(); cromoLimpia();
    quitarArr.current?.();
  } };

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
      if (!vivo.current.seleccionada || vistaRef.current) return; // en la vista sensor, el mapa vacío no cierra nada
      const t = e.originalEvent && e.originalEvent.target;
      if (t && t.closest && t.closest(".pm-tag, .pm-ficha, .pm-sen")) return;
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
    ponerTag();
  }
  // Radio del corro de sensores en px a ese zoom (0 si la finca no tiene sensores con posición).
  function radioPx(f, zoom) {
    const r = radioCorro(f);
    return r ? r / mPorPx(f.lat, zoom) : 0;
  }
  // La etiqueta de la finca elegida se sube por encima de su corro de sensores (setOffset) y lleva `is-con-sensores` (pastilla más
  // pequeña); al deseleccionar vuelve a su sitio. En la vista sensor no se toca (la etiqueta está oculta y el zoom es otro).
  function ponerTag() {
    const map = mapa.current;
    if (!map || vistaRef.current || saleRef.current) return;
    const sel = vivo.current.seleccionada;
    for (const [id, m] of marcas.current) {
      const f = id === sel ? vivo.current.fincas.find((x) => x.id === id) : null;
      const px = f ? radioPx(f, map.getZoom()) : 0; // el desplazamiento se aplica al llegar (zoom real)
      const sube = px ? Math.min(Math.round(px + 14), caja.current.clientHeight * 0.45) : 0;
      m.el.classList.toggle("is-con-sensores", sube > 0);
      if ((m.sube || 0) !== sube) { m.sube = sube; m.marker.setOffset([0, -sube]); }
    }
  }

  // ---------------------------------------------------------------- ficha: colocación
  // Tamaño de la ficha y de la etiqueta de la finca `id` (medidos; si aún no hay nodo, una estimación).
  // Con sensores, el marcador de la finca va subido por encima del corro (ver `ponerTag`): `th` suma ese desplazamiento y `ab` es
  // el radio del corro en px. `zoomCorro` es el zoom al que llegará la cámara si está volando.
  function medidasFicha(id) {
    const m = marcas.current.get(id), fi = ficha.current;
    const f = vivo.current.fincas.find((x) => x.id === id);
    const ab = f && conCoords(f) ? radioPx(f, zoomCorro.current ?? mapa.current.getZoom()) : 0;
    const sube = ab ? ab + 14 : 0;
    const movil = caja.current.clientWidth <= MOVIL_PX;
    // La página puede esconder la ficha (la guía de Demetreo en tableta y móvil ya cuenta lo mismo en su bocadillo):
    // con `--parc-ficha: oculta` la cámara solo encuadra el marcador.
    if (getComputedStyle(caja.current).getPropertyValue("--parc-ficha").trim() === "oculta") {
      return { W: 0, H: 0, tw: m?.el.offsetWidth || 120, th: (m?.el.offsetHeight || 44) + sube, ab };
    }
    return { W: fi?.el.offsetWidth || (movil ? 240 : 300), H: fi?.el.offsetHeight || (movil ? 230 : 300), tw: m?.el.offsetWidth || 120, th: (m?.el.offsetHeight || 44) + sube, ab };
  }
  // Pone la ficha en ese lado de su marcador (el marcador de MapLibre es «center»: el desplazamiento lleva su centro).
  function ponerLado(lado) {
    const fi = ficha.current;
    if (!fi) return;
    const { W, H, tw, th, ab } = medidasFicha(fi.id);
    const r = rectFicha(lado, W, H, tw, th, ab);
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
    // Los sensores de esta finca también son obstáculos para la ficha. Se toman de sus posiciones (aún pueden no tener nodo, si la
    // cámara está volando). Cada sensor es un punto de ~22 px centrado en su posición; el obstáculo se ancla abajo, de ahí el +h/2.
    for (const [id, p] of posicionesSensores(f).pos) {
      const q = mapa.current.project(p);
      const cab = sensMarcas.current.get(id)?.el.querySelector(".pm-sen__cabeza");
      const w = cab?.offsetWidth || 22, h = cab?.offsetHeight || 22;
      out.push({ dx: (q.x - p0.x) * escala, dy: (q.y - p0.y) * escala + h / 2, w, h, peso: 4 }); // taparlos es peor que salirse un poco del hueco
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
      const { envoltorio, el } = crearFicha(() => vivo.current.elegir?.(0), () => {
        const fd = vivo.current.fincas.find((x) => x.id === vivo.current.seleccionada);
        const sd = fd && sensorDeEntrada(fd);
        if (sd) acc.current.entrar(fd.id, sd.id, "ficha");
      });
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
      if (e.key !== "Escape" || !vivo.current.seleccionada || e.defaultPrevented || vistaRef.current) return;
      const t = e.target;
      // En un campo con texto, Escape es de ese campo; en uno vacío (el buscador suele tener el foco) cierra la ficha.
      if (t && t.closest && t.closest("textarea, select, [contenteditable='true']")) return;
      if (t && t.tagName === "INPUT" && t.value) return;
      vivo.current.elegir?.(0);
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, []);

  // Salir de la vista sensor si cambia la finca elegida o desaparece la finca o el sensor de los datos.
  // (Va antes del efecto de la cámara: si otra finca va a volar, ese vuelo manda y esta vista no mueve la cámara.)
  useEffect(() => {
    const v = vistaRef.current;
    if (!v) return;
    const f = fincas.find((x) => x.id === v.fid && conCoords(x));
    const hay = f?.sensores?.some((x) => x.id === v.sid);
    if (seleccionada === v.fid && hay) return;
    const otra = seleccionada > 0 && seleccionada !== v.fid && fincas.some((x) => x.id === seleccionada && conCoords(x));
    acc.current.salir({ camara: !otra, foco: false });
  }, [fincas, seleccionada]);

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
    // Con sensores, el zoom hace que el corro mida ~100 px (70 en móvil) para que los puntos se vean y no los tape nada.
    const rc = radioCorro(f);
    const pxCorro = caja.current.clientWidth <= MOVIL_PX ? 70 : 100;
    const zoomFinal = rc ? clamp(Math.log2(78271.517 * Math.cos((f.lat * Math.PI) / 180) / (rc / pxCorro)), 13, 16.5) : Math.min(15, Math.max(map.getZoom(), 13));
    zoomCorro.current = zoomFinal;
    const r = mejorLado({ ...medidasFicha(f.id), libre: huecoLibre(caja.current), otros: vecinos(f, Math.pow(2, zoomFinal - map.getZoom())), p: null, actual: null });
    ponerLado(r.lado);
    // Relleno de la cámara con el que el centro del mapa cae en r.p (el punto de la finca).
    const ax = 2 * r.p.x - caja.current.clientWidth, ay = 2 * r.p.y - caja.current.clientHeight;
    const opc = { center: [f.lon, f.lat], zoom: zoomFinal, padding: { left: Math.max(0, ax), right: Math.max(0, -ax), top: Math.max(0, ay), bottom: Math.max(0, -ay) } };
    // Si se viene de la vista sensor, el vuelo también recupera la inclinación y el rumbo de antes.
    if (pendCamara.current) { Object.assign(opc, pendCamara.current); pendCamara.current = null; }
    volando.current = true;
    const llegar = () => { volando.current = false; zoomCorro.current = null; reubicar(); ponerTag(); };
    const tok = ++guiaTok.current;
    if (quieto()) { map.jumpTo(opc); llegar(); }
    else if (document.querySelector('[data-guia-boton="fin"]')) volarGuia(map, opc, tok, llegar); // la guía está abierta
    else { map.once("moveend", llegar); map.flyTo({ ...opc, curve: 1.4, duration: 1200, essential: true }); }
  }, [seleccionada, listo]);

  // Vuelo de la guía: sube en GUIA_GOLPES escalones secos (y se va poniendo cenital) hasta ver las dos fincas, cruza por
  // arriba hasta encima de la nueva y cae sobre ella frenando al final. Cada tramo espera a que acabe el anterior; si
  // empieza otro vuelo (cambia `guiaTok`) o el usuario mueve el mapa, se queda donde esté y no sigue.
  function volarGuia(map, opc, tok, llegar) {
    const desde = map.getCenter(), z0 = map.getZoom(), pitch0 = map.getPitch(), rumbo0 = map.getBearing();
    const ambas = new maplibregl.LngLatBounds(desde, desde).extend(opc.center);
    const zVer = map.cameraForBounds(ambas, { padding: 80 })?.zoom ?? z0;
    // si la cámara ya está alta (p. ej. el primer paso, con el mapa entero a la vista) no sube más: solo cruza y cae
    const yaAlta = z0 <= opc.zoom - 2.5;
    const zAlto = yaAlta ? z0 : Math.max(map.getMinZoom(), Math.min(zVer, z0 - 2.5, opc.zoom - 2.5));
    const vivoTok = () => tok === guiaTok.current;
    let porUsuario = false;
    // un movimiento que no es de un vuelo de la guía lo corta (el usuario arrastra, pulsa el zoom…): se anota
    const corta = (e) => { if (e.vueloGuia || !vivoTok()) return; guiaTok.current++; porUsuario = true; };
    map.on("movestart", corta);
    const tramo = (cam, ms, easing) => new Promise((ok) => {
      map.easeTo({ ...cam, duration: ms, easing, essential: true }, { vueloGuia: true });
      setTimeout(ok, ms + 20); // un pelín más que la cámara: el tramo siguiente parte con ella ya quieta
    });
    const espera = (ms) => new Promise((ok) => setTimeout(ok, ms));
    (async () => {
      for (let i = 1; i <= GUIA_GOLPES && vivoTok() && !yaAlta; i++) {
        const k = i / GUIA_GOLPES;
        await tramo({ zoom: z0 + (zAlto - z0) * k, pitch: pitch0 * (1 - k) }, GUIA_GOLPE_MS, salidaFuerte);
        if (i < GUIA_GOLPES && vivoTok()) await espera(GUIA_PAUSA_MS);
      }
      if (vivoTok()) await tramo({ center: opc.center, padding: opc.padding }, GUIA_CRUCE_MS, inOut);
      if (vivoTok()) await tramo({ zoom: opc.zoom, pitch: opc.pitch ?? pitch0, bearing: opc.bearing ?? rumbo0 }, GUIA_CAIDA_MS, salidaFuerte);
      map.off("movestart", corta);
      if (vivoTok()) llegar();
      else if (porUsuario) { volando.current = false; reubicar(); ponerTag(); } // si lo cortó otro vuelo, ese ya manda
    })();
  }

  // Marcadores de los sensores de la finca elegida (o de la de la vista sensor), por diferencia como los de finca. Van después del
  // efecto de la cámara: así `volando` ya vale true si la cámara va hacia la finca y los puntos esperan a que llegue.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const fid = vista ? vista.fid : seleccionada > 0 ? seleccionada : 0;
    const f = fid ? fincas.find((x) => x.id === fid && conCoords(x)) : null;
    const idF = f ? f.id : 0;
    if (sensFid.current !== idF) { // otra finca (o ninguna): fuera todos los de la anterior
      for (const [, m] of sensMarcas.current) m.marker.remove();
      sensMarcas.current.clear();
      sensFid.current = idF;
    }
    const lista = f ? f.sensores || [] : [];
    const { pos } = f ? posicionesSensores(f) : { pos: new Map() };
    const hay = new Set(lista.filter((s) => pos.has(s.id)).map((s) => s.id));
    for (const [id, m] of sensMarcas.current) {
      if (hay.has(id)) continue;
      m.marker.remove();
      sensMarcas.current.delete(id);
    }
    let n = 0;
    lista.forEach((s, k) => {
      const p = pos.get(s.id);
      if (!p) return;
      let m = sensMarcas.current.get(s.id);
      if (!m) {
        const el = crearSensor(s);
        el.style.setProperty("--d0", volando.current ? "900ms" : "0ms"); // esperan a que la cámara llegue a la finca
        el.classList.add("is-nace");
        const dura = n++ * 70 + (volando.current ? 900 : 0) + 1200;
        setTimeout(() => el.classList.remove("is-nace"), dura); // la animación de entrada solo se ve una vez
        el.addEventListener("click", (e) => {
          e.stopPropagation();
          if (vistaRef.current) acc.current.cambiar(s.id);
          else acc.current.entrar(idF, s.id, "marcador");
        });
        m = { el, marker: new maplibregl.Marker({ element: el, anchor: "bottom" }).setLngLat(p).addTo(map) };
        sensMarcas.current.set(s.id, m);
      } else {
        const q = m.marker.getLngLat();
        if (q.lng !== p[0] || q.lat !== p[1]) m.marker.setLngLat(p);
      }
      actualizarSensor(m.el, s, k);
      const elegido = !!vista && vista.sid === s.id;
      m.el.classList.toggle("is-sel", elegido);
      if (!vista) m.el.style.zIndex = "2";
    });
    // Con la ficha ya puesta y la cámara quieta, comprueba que no tapa a los sensores recién nacidos (si vuela, lo hace el moveend).
    if (n && ficha.current && !volando.current && !vistaRef.current) reubicar();
  }, [fincas, seleccionada, listo, vista]);

  // En la vista sensor, cada sensor se escala según lo lejos que está (más abajo en pantalla = más cerca = más grande) y se ordena
  // por profundidad; y el rumbo de la cámara se pasa al estado (con rAF) para el cono del minimapa.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const alRender = () => {
      if (!vistaRef.current && !saleRef.current) return;
      const alto = caja.current?.clientHeight || 1;
      for (const [id, m] of sensMarcas.current) {
        const y = map.project(m.marker.getLngLat()).y;
        const z = clamp(0.55 + 0.7 * (y / alto), 0.55, 1.15);
        if (m.z === undefined || Math.abs(m.z - z) > 0.004) { m.z = z; m.el.style.setProperty("--z", z.toFixed(3)); }
        if (vistaRef.current) m.el.style.zIndex = vistaRef.current.sid === id ? "10000" : String(Math.max(1, Math.round(y)));
      }
      if (!rumboRaf.current) {
        rumboRaf.current = requestAnimationFrame(() => {
          rumboRaf.current = 0;
          const b = map.getBearing();
          setRumbo((r) => (Math.abs(r - b) > 0.3 ? b : r));
        });
      }
    };
    map.on("render", alRender);
    // Si el usuario cambia el zoom con una finca elegida, la etiqueta y la ficha siguen al corro de sensores.
    const alZoom = () => { if (volando.current || vistaRef.current || saleRef.current) return; ponerTag(); reubicar(); };
    map.on("zoomend", alZoom);
    return () => { map.off("render", alRender); map.off("zoomend", alZoom); };
  }, [listo]);

  // Teclas de la vista sensor, en fase de captura: ← → cambian de sensor y Esc sale (así el Esc de la ficha no se dispara).
  useEffect(() => {
    const tecla = (e) => {
      if (!vistaRef.current || (e.key !== "Escape" && e.key !== "ArrowLeft" && e.key !== "ArrowRight")) return;
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const t = e.target;
      if (t && t.closest && t.closest("textarea, select, [contenteditable='true']")) return;
      if (t && t.tagName === "INPUT" && t.value) return;
      e.preventDefault();
      if (e.key === "Escape") acc.current.salir();
      else if (!e.repeat) acc.current.vecino(e.key === "ArrowLeft" ? -1 : 1);
    };
    window.addEventListener("keydown", tecla, true);
    return () => window.removeEventListener("keydown", tecla, true);
  }, []);

  // Foco: al entrar va al título de la hoja y, al cambiar de sensor, vuelve al mismo botón de la hoja (el contenido se renueva).
  useEffect(() => {
    const r = refoco.current;
    refoco.current = null;
    if (!r || !vista || !hoja.current) return;
    const el = (r !== "titulo" && hoja.current.querySelector(`[data-dir="${r}"]:not(:disabled)`)) || hoja.current.querySelector(".pm-hoja__t");
    el?.focus({ preventScroll: true });
  }, [vista]);

  // Al desmontar: rAF, animaciones, temporizadores y listeners.
  useEffect(() => () => acc.current.limpiar?.(), []);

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

  // Datos de la hoja: el sensor de la vista o, mientras la hoja baja, el último que se enseñó (aunque ya no esté en los datos).
  const ref = vista || mostrada;
  const hf = ref ? fincas.find((x) => x.id === ref.fid) : null;
  const hs = hf?.sensores?.find((x) => x.id === ref.sid);
  if (hf && hs) ultimo.current = { f: hf, s: hs };
  const F = hs ? hf : ultimo.current?.f;
  const S = hs || ultimo.current?.s;
  const mini = useMemo(() => (F ? minimapa(F, posicionesSensores(F).pos) : null), [F]);
  const lista = F?.sensores || [];
  const idx = S ? lista.findIndex((x) => x.id === S.id) : -1;
  const graf = S ? graficaSensor(S) : null;
  const varEstado = { ok: "var(--p-ok)", alerta: "var(--p-acento)", sin_senal: "var(--p-sin)" };
  const verHistorico = S ? `${baseApp()}/dashboard?parcela=${F.id}&sensor=${encodeURIComponent(S.id)}` : "#";
  // «¿Qué hago?»: sale sin el viaje largo de cámara y navega dentro de la SPA (sin recargar).
  const queHago = (e) => {
    e.preventDefault();
    const href = `${baseApp()}/parcelas?guia=${F.id}`;
    salir({ corto: true });
    history.pushState({}, "", href);
    window.dispatchEvent(new PopStateEvent("popstate"));
  };
  const viajando = viaje.hora >= 0;
  const orden = (o) => window.dispatchEvent(new CustomEvent("parc:viaje-orden", { detail: { orden: o } }));
  return (
    <div className={["pm", viajando && "pm--viaje", vista && "pm--sensor", sale && "pm--sensor-sale", arrastra && "is-arrastra"].filter(Boolean).join(" ")}>
      <div ref={caja} className="pm__lienzo" role="region" aria-label="Mapa de las fincas" />
      <div className="pm__cine" aria-hidden="true" />
      {/* Viñeta y etiqueta que dicen que no se está viendo el presente; se desvanecen al volver a «Ahora». */}
      <div className="pm__vineta" aria-hidden="true" />
      <div className={viaje.reproduce ? "pm__viaje is-on is-play" : viajando ? "pm__viaje is-on" : "pm__viaje"} role="group" aria-label="Viaje en el tiempo" inert={!viajando}>
        <svg className="pm__viaje-ic" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="7.5" /><path d="M12 7.5V12l3 2" /></svg>
        <span className="pm__viaje-t"><b>{viaje.texto}</b>{viaje.hm ? <span> · {viaje.hm}</span> : null}<small>Así estaban las fincas</small></span>
        <button type="button" className="pm__viaje-btn" onClick={() => orden("alternar")} aria-label={viaje.reproduce ? "Pausar la reproducción" : "Reproducir la franja"}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            {viaje.reproduce ? <path d="M8.5 5.5v13M15.5 5.5v13" fill="none" /> : <path d="M8 5.5v13l10.5-6.5z" />}
          </svg>
        </button>
        <button type="button" className="pm__viaje-ahora" onClick={() => orden("ahora")} aria-label="Volver al presente">Ahora</button>
      </div>
      {/* Vista desde el sensor: miga arriba, pista efímera y la hoja del sensor abajo. */}
      <nav className={vista ? "pm-miga is-on" : "pm-miga"} aria-label="Dónde estás" inert={!vista}>
        <button type="button" className="pm-miga__volver" onClick={() => salir()} aria-label={`Volver a la finca ${F?.nombre || ""}`}>
          <span aria-hidden="true">←</span> {F?.nombre}
        </button>
        <span className="pm-miga__ruta">Tus parcelas / {F?.nombre} / <b>{S?.nombre}</b></span>
        <button type="button" className="pm-miga__giro" aria-pressed={giroAct} onClick={alternarGiro}>
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M20 12a8 8 0 1 1-2.6-5.9" /><path d="M20 4v4h-4" /></svg>
          Girar
        </button>
      </nav>
      {vista ? <p className="pm-pista" aria-hidden="true">Arrastra para mirar alrededor</p> : null}
      <section ref={hoja} className={vista ? "pm-hoja is-on" : "pm-hoja"} role="region" aria-label="Sensor elegido" inert={!vista}>
        {F && S ? (
          <div className="pm-hoja__in" key={S.id}>
            <header className="pm-hoja__cab">
              <span className={`pm-hoja__estado pm-hoja__estado--${S.estado}`}><i aria-hidden="true" />{S.estado_txt}</span>
              <span className="pm-hoja__vivo"><i aria-hidden="true" />en directo</span>
              <h3 className="pm-hoja__t" tabIndex={-1}>{S.nombre}{S.zona ? <span> · {S.zona}</span> : null}</h3>
              <div className="pm-hoja__nav">
                <button type="button" data-dir="ant" onClick={() => vecino(-1)} disabled={lista.length < 2} aria-label="Sensor anterior" title="Sensor anterior (←)">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M15 5l-7 7 7 7" /></svg>
                </button>
                <span>{idx + 1} de {lista.length}</span>
                <button type="button" data-dir="sig" onClick={() => vecino(1)} disabled={lista.length < 2} aria-label="Sensor siguiente" title="Sensor siguiente (→)">
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M9 5l7 7-7 7" /></svg>
                </button>
              </div>
              <button type="button" className="pm-hoja__x" onClick={() => salir()} aria-label="Cerrar la vista del sensor" title="Cerrar (Esc)">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
              </button>
            </header>
            <div className="pm-hoja__cifras">
              <div className="pm-hoja__cifra"><b style={{ color: varEstado[S.estado] || "var(--p-vacio)" }}>{S.valor_txt}</b><small>ahora</small></div>
              <div className="pm-hoja__cifra"><b>{S.margen ?? "—"}</b><small>{S.margen_lbl}</small></div>
              <div className="pm-hoja__cifra"><b>{S.dura ?? "—"}</b><small>{S.dura_lbl}</small></div>
            </div>
            {graf ? (
              <figure className="pm-hoja__graf" role="img" aria-label={`${S.serie_24h ? "Últimas 24 horas" : "Últimas lecturas"} de ${S.nombre}: ahora ${S.valor_txt}, ${graf.resumen}`}>
                <figcaption>{S.serie_24h ? "Últimas 24 h" : "Últimas lecturas"}</figcaption>
                <div className="pm-hoja__lienzo">
                  <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
                    {graf.banda ? <rect className="pm-hoja__banda" x="0" y={Math.max(0, graf.banda.y0)} width="100" height={Math.max(0, Math.min(100, graf.banda.y1) - Math.max(0, graf.banda.y0))} /> : null}
                    <path className="pm-hoja__linea" d={graf.d} vectorEffect="non-scaling-stroke" />
                  </svg>
                  {graf.ult ? <span className="pm-hoja__ult" style={{ "--x": `${graf.ult[0].toFixed(2)}%`, "--y": `${graf.ult[1].toFixed(2)}%` }} /> : null}
                  {graf.alto && graf.alto.y >= 0 && graf.alto.y <= 100 ? <span className="pm-hoja__lim pm-hoja__lim--alto" style={{ "--y": `${graf.alto.y.toFixed(2)}%` }}>{graf.alto.t}</span> : null}
                  {graf.bajo && graf.bajo.y >= 0 && graf.bajo.y <= 100 ? <span className="pm-hoja__lim pm-hoja__lim--bajo" style={{ "--y": `${graf.bajo.y.toFixed(2)}%` }}>{graf.bajo.t}</span> : null}
                </div>
              </figure>
            ) : null}
            <div className="pm-hoja__acc">
              <a className="pm-hoja__btn" href={verHistorico}>Ver histórico <span aria-hidden="true">→</span></a>
              {S.estado === "alerta" ? <a className="pm-hoja__btn pm-hoja__btn--acento" href={`${baseApp()}/parcelas?guia=${F.id}`} onClick={queHago}>¿Qué hago?</a> : null}
            </div>
            {mini ? (
              <aside className="pm-hoja__mini">
                <svg viewBox="0 0 100 100" role="group" aria-label={`Minimapa de ${F.nombre}: ${lista.length} sensores`}>
                  {mini.d ? <path d={mini.d} /> : null}
                  {lista.map((x) => {
                    const pt = mini.puntos.get(x.id);
                    if (!pt) return null;
                    const el = x.id === S.id;
                    return (
                      <g key={x.id}>
                        {el ? <path className="pm-hoja__cono" d="M0 0L-13 -32Q0 -38 13 -32Z" transform={`translate(${pt[0].toFixed(1)} ${pt[1].toFixed(1)}) rotate(${rumbo.toFixed(1)})`} /> : null}
                        <circle
                          cx={pt[0]} cy={pt[1]} r={el ? 4.2 : 3.4} className={el ? "is-sel" : undefined} aria-current={el ? "true" : undefined}
                          role="button" tabIndex={0} aria-label={`${x.nombre}${x.zona ? ` (${x.zona})` : ""}`}
                          onClick={() => cambiar(x.id)}
                          onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); e.stopPropagation(); cambiar(x.id); } }}
                        />
                      </g>
                    );
                  })}
                </svg>
              </aside>
            ) : null}
          </div>
        ) : null}
      </section>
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
