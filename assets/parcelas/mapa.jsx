// Mapa de la pantalla de parcelas (C4, issue #31): MapLibre GL con teselas de OpenStreetMap o la
// ortofoto PNOA del IGN y el relieve de AWS Open Data, envuelto como componente React y registrado en Reflex desde
// demeter/components/mapa_parcelas.py.
//
//  · Cada finca se dibuja con su contorno (parcels.boundary) si lo tiene, y si no como un círculo en
//    su centro. El color es su estado: verde en margen, terracota fuera de margen, gris sin señal.
//  · Capas: «estado», «humedad» (la última humedad del suelo), «depositos» (nivel del depósito) y
//    «sin_senal» (solo resalta las fincas con algún sensor callado).
//  · Encima van marcadores HTML: una etiqueta por finca y, en la destacada, la tarjeta con su foto,
//    qué hacer y «Abrir panel». La finca fuera de margen late (no con «reducir movimiento»).
//  · Sin WebGL el componente lo dice y la lista de abajo sigue sirviendo.
//
//  · Relieve: sombreado siempre y, con «3D», el terreno levantado y la cámara inclinada.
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
const VISTA_3D = { pitch: 62, bearing: -18 };
const CENTRO_COSTA = [-3.6, 36.74]; // Costa Tropical, por si aún no hay fincas
const COLOR = { ok: "#2f8a63", alerta: "#b33a12", sin_senal: "#8a9499", sin_datos: "#b7c0c4" };

// Polígono GeoJSON de la finca o, si no tiene contorno, null (se pinta como punto).
const contorno = (f) => (f.boundary && f.boundary.type === "Polygon" ? f.boundary : null);

function datos(fincas) {
  const poligonos = [];
  const puntos = [];
  for (const f of fincas) {
    const props = { id: f.id, estado: f.estado, humedad: f.humedad ?? -1, deposito: f.deposito ?? -1, sin_senal: f.n_sin_senal };
    const poly = contorno(f);
    if (poly) poligonos.push({ type: "Feature", geometry: poly, properties: props });
    if (f.lon != null && f.lat != null) {
      puntos.push({ type: "Feature", geometry: { type: "Point", coordinates: [f.lon, f.lat] }, properties: { ...props, con_contorno: !!poly } });
    }
  }
  return {
    poligonos: { type: "FeatureCollection", features: poligonos },
    puntos: { type: "FeatureCollection", features: puntos },
  };
}

// Margen al encuadrar: la tarjeta de la finca destacada sale por encima de su punto (≈ 250 px) y
// mide 260 de ancho, así que hace falta sitio arriba y a los lados. En un mapa pequeño (móvil) se
// recorta para que siga cabiendo.
function margen(caja) {
  const h = caja?.clientHeight || 560;
  const w = caja?.clientWidth || 900;
  return { top: Math.min(300, h * 0.55), bottom: Math.min(70, h * 0.12), left: Math.min(170, w * 0.3), right: Math.min(170, w * 0.3) };
}

function limites(fincas) {
  const b = new maplibregl.LngLatBounds();
  let alguna = false;
  for (const f of fincas) {
    const poly = contorno(f);
    if (poly) for (const [lon, lat] of poly.coordinates[0]) { b.extend([lon, lat]); alguna = true; }
    else if (f.lon != null && f.lat != null) { b.extend([f.lon, f.lat]); alguna = true; }
  }
  return alguna ? b : null;
}

// Colores de cada capa (expresiones de MapLibre sobre las propiedades de la finca).
const colorEstado = ["match", ["get", "estado"], "ok", COLOR.ok, "alerta", COLOR.alerta, "sin_senal", COLOR.sin_senal, COLOR.sin_datos];
const colorHumedad = ["case", ["<", ["get", "humedad"], 0], COLOR.sin_datos,
  ["interpolate", ["linear"], ["get", "humedad"], 15, "#b33a12", 25, "#d2a033", 35, "#7fae5a", 60, "#3d86a8"]];
const colorDeposito = ["case", ["<", ["get", "deposito"], 0], COLOR.sin_datos,
  ["interpolate", ["linear"], ["get", "deposito"], 0, "#b33a12", 20, "#d2a033", 50, "#7fb6c9", 100, "#2f6f91"]];

function pintura(capa) {
  const color = capa === "humedad" ? colorHumedad : capa === "depositos" ? colorDeposito : colorEstado;
  const apagada = capa === "sin_senal" ? ["case", [">", ["get", "sin_senal"], 0], 1, 0.25] : 1;
  return { color, apagada };
}

function aplicarCapa(map, capa) {
  const { color, apagada } = pintura(capa);
  map.setPaintProperty("fincas-relleno", "fill-color", color);
  map.setPaintProperty("fincas-relleno", "fill-opacity", ["*", 0.3, apagada]);
  map.setPaintProperty("fincas-borde", "line-color", color);
  map.setPaintProperty("fincas-borde", "line-opacity", apagada);
  map.setPaintProperty("fincas-punto", "circle-color", color);
  map.setPaintProperty("fincas-punto", "circle-stroke-opacity", apagada);
  map.setPaintProperty("fincas-punto", "circle-opacity", ["*", 0.35, apagada]);
}

function aplicarFondo(map, fondo) {
  map.setLayoutProperty("osm", "visibility", fondo === "satelite" ? "none" : "visible");
  map.setLayoutProperty("pnoa", "visibility", fondo === "satelite" ? "visible" : "none");
}

function aplicarTema(map) {
  const oscuro = document.documentElement.classList.contains("dark");
  map.setPaintProperty("fondo", "background-color", oscuro ? "#1c231d" : "#e9ece4");
  for (const id of ["osm", "pnoa"]) {
    map.setPaintProperty(id, "raster-brightness-max", oscuro ? 0.62 : 1);
    map.setPaintProperty(id, "raster-saturation", oscuro ? -0.45 : 0);
  }
}

const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function etiqueta(f) {
  const el = document.createElement("button");
  el.type = "button";
  el.className = `pm-tag pm-tag--${f.estado}`;
  el.innerHTML = `<i aria-hidden="true"></i>${esc(f.nombre)}`;
  el.setAttribute("aria-label", `${f.nombre}: ${f.estado_txt}. Ver en el mapa`);
  return el;
}

function tarjeta(f) {
  const el = document.createElement("div");
  el.className = `pm-card pm-card--${f.estado}`;
  const sub = [f.municipio, f.cultivo, `${f.n_sensores} sensor${f.n_sensores === 1 ? "" : "es"}`].filter(Boolean).join(" · ");
  el.innerHTML = `
    ${f.estado === "alerta" ? '<span class="pm-pulso" aria-hidden="true"></span>' : ""}
    <img src="${esc(f.foto)}" alt="" loading="lazy">
    <span class="pm-card__head"><b>${esc(f.nombre)}</b><small>${esc(f.hace_txt)}</small></span>
    <small class="pm-card__sub">${esc(sub)}</small>
    <small class="pm-card__accion">${esc(f.accion_titulo)}</small>
    <a class="pm-card__go" href="/dashboard?parcela=${f.id}">Abrir panel →</a>`;
  return el;
}

export function MapaParcelas({ fincas = [], destacada = 0, capa = "estado", fondo = "mapa", tresd = false, onSeleccionar }) {
  const caja = useRef(null);
  const mapa = useRef(null);
  const marcas = useRef([]);
  const encuadrado = useRef(false);
  const [listo, setListo] = useState(false);
  const [sinWebgl, setSinWebgl] = useState(false);
  const [sinRelieve, setSinRelieve] = useState(false); // no llegaron las teselas de elevación
  const elegir = useRef(onSeleccionar);
  elegir.current = onSeleccionar;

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
        style: {
          version: 8,
          sources: {
            osm: { type: "raster", tiles: [OSM], tileSize: 256, maxzoom: 19, attribution: "© colaboradores de OpenStreetMap" },
            pnoa: { type: "raster", tiles: [PNOA], tileSize: 256, maxzoom: 19, attribution: "Ortofoto PNOA: CC BY 4.0 scne.es (Instituto Geográfico Nacional)" },
            relieve: {
              type: "raster-dem", tiles: [RELIEVE], tileSize: 256, maxzoom: 15, encoding: "terrarium",
              attribution: "Relieve: Terrain Tiles (Mapzen y AWS Open Data)",
            },
            contornos: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
            centros: { type: "geojson", data: { type: "FeatureCollection", features: [] } },
          },
          layers: [
            { id: "fondo", type: "background", paint: { "background-color": "#e9ece4" } },
            { id: "osm", type: "raster", source: "osm" },
            { id: "pnoa", type: "raster", source: "pnoa", layout: { visibility: "none" } },
            // Sombreado del relieve: da volumen a las sierras también con el mapa plano.
            {
              id: "sombras", type: "hillshade", source: "relieve",
              paint: { "hillshade-exaggeration": 0.35, "hillshade-shadow-color": "#3b4a35", "hillshade-highlight-color": "#ffffff" },
            },
            { id: "fincas-relleno", type: "fill", source: "contornos", paint: { "fill-color": colorEstado, "fill-opacity": 0.3 } },
            { id: "fincas-borde", type: "line", source: "contornos", paint: { "line-color": colorEstado, "line-width": 2.5 } },
            {
              id: "fincas-punto", type: "circle", source: "centros", filter: ["!", ["get", "con_contorno"]],
              paint: {
                "circle-radius": ["interpolate", ["linear"], ["zoom"], 9, 8, 14, 26],
                "circle-color": colorEstado, "circle-opacity": 0.35,
                "circle-stroke-color": "#ffffff", "circle-stroke-width": 2.5,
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
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "bottom-right");
    map.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-right");
    map.on("load", () => { aplicarTema(map); setListo(true); });
    // Si las teselas de elevación no llegan (sin internet, red que las bloquea…), se quita el
    // relieve: con un terreno sin datos MapLibre puede esconder los marcadores. La inclinación
    // de la cámara se mantiene, así que «3D» sigue haciendo algo.
    map.on("error", (e) => {
      if (e.sourceId !== "relieve") return;
      setSinRelieve(true);
      if (map.getTerrain()) map.setTerrain(null);
      if (map.getLayer("sombras")) map.setLayoutProperty("sombras", "visibility", "none");
    });
    map.on("click", "fincas-punto", (e) => elegir.current?.(e.features[0].properties.id));
    map.on("click", "fincas-relleno", (e) => elegir.current?.(e.features[0].properties.id));
    for (const id of ["fincas-punto", "fincas-relleno"]) {
      map.on("mouseenter", id, () => { map.getCanvas().style.cursor = "pointer"; });
      map.on("mouseleave", id, () => { map.getCanvas().style.cursor = ""; });
    }
    const tema = new MutationObserver(() => map.isStyleLoaded() && aplicarTema(map));
    tema.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    mapa.current = map;
    return () => { tema.disconnect(); map.remove(); mapa.current = null; };
  }, []);

  // Datos y marcadores: cada vez que cambian las fincas o la destacada.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const d = datos(fincas);
    map.getSource("contornos").setData(d.poligonos);
    map.getSource("centros").setData(d.puntos);
    for (const m of marcas.current) m.remove();
    marcas.current = [];
    for (const f of fincas) {
      if (f.lon == null || f.lat == null) continue;
      const el = f.id === destacada ? tarjeta(f) : etiqueta(f);
      el.addEventListener("click", (ev) => {
        if (ev.target.closest("a")) return; // «Abrir panel» navega
        elegir.current?.(f.id);
      });
      const m = new maplibregl.Marker({ element: el, anchor: "bottom", offset: [0, f.id === destacada ? -18 : -14] })
        .setLngLat([f.lon, f.lat]).addTo(map);
      m.getElement().style.zIndex = f.id === destacada ? "3" : "1"; // la tarjeta, por encima de las etiquetas
      marcas.current.push(m);
    }
    if (!encuadrado.current) {
      const b = limites(fincas);
      if (b) {
        // El contenedor puede haber cambiado de tamaño desde que se creó el mapa (la página aún
        // estaba montándose): se mide de nuevo antes de encuadrar.
        map.resize();
        map.fitBounds(b, { padding: margen(caja.current), maxZoom: 13, duration: 0 });
        encuadrado.current = true;
      }
    }
  }, [fincas, destacada, listo]);

  useEffect(() => { if (mapa.current && listo) aplicarCapa(mapa.current, capa); }, [capa, listo]);
  useEffect(() => { if (mapa.current && listo) aplicarFondo(mapa.current, fondo); }, [fondo, listo]);

  // Vista 3D: el relieve se levanta y la cámara se inclina. Con «reducir movimiento», sin animación.
  useEffect(() => {
    const map = mapa.current;
    if (!map || !listo) return;
    const quieto = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (tresd) {
      if (!sinRelieve) map.setTerrain({ source: "relieve", exaggeration: EXAGERACION });
      map.easeTo({ ...VISTA_3D, duration: quieto ? 0 : 1200 });
    } else {
      map.setTerrain(null);
      map.easeTo({ pitch: 0, bearing: 0, duration: quieto ? 0 : 800 });
    }
  }, [tresd, listo, sinRelieve]);

  const centrar = () => {
    const b = mapa.current && limites(fincas);
    if (b) { mapa.current.resize(); mapa.current.fitBounds(b, { padding: margen(caja.current), maxZoom: 13 }); }
  };

  return (
    <div className="pm">
      <div ref={caja} className="pm__lienzo" role="region" aria-label="Mapa de las fincas" />
      {tresd && sinRelieve && !sinWebgl ? (
        <p className="pm__aviso pm__aviso--arriba">No se ha podido cargar el relieve: el mapa solo se inclina.</p>
      ) : null}
      {sinWebgl ? (
        <p className="pm__aviso">Este navegador no puede dibujar el mapa (le falta WebGL). La lista de abajo tiene todas las fincas.</p>
      ) : (
        <button type="button" className="pm__centrar" onClick={centrar} aria-label="Centrar en mis fincas" title="Centrar en mis fincas">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
            <circle cx="12" cy="12" r="3" /><path d="M12 2v4M12 18v4M2 12h4M18 12h4" />
          </svg>
        </button>
      )}
    </div>
  );
}
