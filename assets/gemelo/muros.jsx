// Editor de muros de bancal (paso «Bancales» del asistente «Añadir parcela», fase 3 del gemelo
// digital, docs/plan-gemelo-digital.md). Se monta sobre el mapa de EditorContorno (contorno.jsx) y
// añade sus capas: los muros detectados o dibujados, el muro que se está dibujando y la selección.
//
//  · Herramientas: Revisar (V) — tocar un muro lo selecciona —, Dibujar (D) y Borrar (B).
//    Deshacer / rehacer (Ctrl+Z / Ctrl+Y), «Siguiente por revisar» (N), «Es correcto» (C),
//    Imán al relieve (M, solo si hay MDT02 en la zona).
//  · Colores: verde = seguro o revisado, ámbar discontinuo = dudoso (confianza < 0,7), cian =
//    pegado al relieve, azul claro = dibujado a mano.
//  · Los muros llegan de Reflex (detección, imán) con `entrada` + `version`: cada versión nueva
//    sustituye a lo que hay, con su deshacer. Cada cambio vuelve a Reflex con onMuros y se guarda
//    como borrador en el navegador (por parcela), para no perder nada si se recarga la página.
import { useCallback, useEffect, useRef, useState } from "react";
import maplibregl from "maplibre-gl";
import { AvisoDibujo } from "./dibujo.jsx";

const UMBRAL_DUDA = 0.7;
const COLOR = { ok: "#8fd46a", duda: "#f2b134", ajustado: "#5fd8e6", manual: "#9cc9ff", borrar: "#f07a45" };
const R = 6371008.8;
const MENSAJES_DETECCION = [
  "Descargando la ortofoto del IGN…",
  "Leyendo el relieve de la ladera…",
  "Buscando los bordes de los muros…",
  "Uniendo tramos y descartando caminos…",
  "Casi está…",
];

const fc = (features) => ({ type: "FeatureCollection", features });
const clave = (parcela) => `demeter_bancales_${parcela}`;

function longitud(coords) {
  if (!coords || coords.length < 2) return 0;
  const k = Math.cos((coords[0][1] * Math.PI) / 180);
  let s = 0;
  for (let i = 1; i < coords.length; i++) {
    const dx = ((coords[i][0] - coords[i - 1][0]) * Math.PI / 180) * R * k;
    const dy = ((coords[i][1] - coords[i - 1][1]) * Math.PI / 180) * R;
    s += Math.hypot(dx, dy);
  }
  return s;
}

export const esDudoso = (m) => m.origen === "auto" && !m.revisado && (m.conf ?? 1) < UMBRAL_DUDA;
const estadoDe = (m) => (esDudoso(m) ? "duda" : m.origen === "ajustado" ? "ajustado" : m.origen === "manual" ? "manual" : "ok");

function leerBorrador(parcela) {
  if (!parcela) return null;
  try {
    const b = JSON.parse(localStorage.getItem(clave(parcela)) || "null");
    return Array.isArray(b) ? b : null;
  } catch (e) { return null; }
}

function guardarBorrador(parcela, muros) {
  if (!parcela) return;
  try { localStorage.setItem(clave(parcela), JSON.stringify(muros)); } catch (e) { /* sin almacenamiento */ }
}

const Icono = ({ d, size = 18 }) => (
  <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {d.map((x, i) => <path key={i} d={x} />)}
  </svg>
);
const I = {
  revisar: ["M4 4l7 17 2.5-7.5L21 11z"],
  dibujar: ["M3 17c3-6 6 2 9-3s5-6 9-4", "M3 21h18"],
  borrar: ["M3 6h18", "M8 6V4h8v2", "M19 6l-1 14H6L5 6"],
  iman: ["M6 3v8a6 6 0 0 0 12 0V3", "M6 7h4", "M14 7h4"],
  deshacer: ["M9 14 4 9l5-5", "M4 9h10.5a5.5 5.5 0 0 1 0 11H11"],
  rehacer: ["m15 14 5-5-5-5", "M20 9H9.5a5.5 5.5 0 0 0 0 11H13"],
  siguiente: ["M12 3v4", "M12 17v4", "M3 12h4", "M17 12h4", "M12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z"],
  ok: ["m5 12 5 5 9-10"],
};

const CAPAS = ["muros-sel", "muros-halo", "muros-linea", "muros-duda", "muros-toque", "nuevo-linea", "nuevo-puntos"];

function prepararCapas(map) {
  if (map.getSource("muros")) return;
  map.addSource("muros", { type: "geojson", data: fc([]) });
  map.addSource("nuevo", { type: "geojson", data: fc([]) });
  const color = ["match", ["get", "estado"], "duda", COLOR.duda, "ajustado", COLOR.ajustado, "manual", COLOR.manual, COLOR.ok];
  // Grosor según el zoom. MapLibre solo admite ["zoom"] en una interpolación de primer nivel, así
  // que lo que depende del muro (elegido o no) va dentro de cada parada, no envolviéndola.
  const segunZoom = (extra, extraSel = extra) => ["interpolate", ["linear"], ["zoom"],
    15, ["case", ["==", ["get", "sel"], true], 3 + extraSel, 2 + extra],
    18, ["case", ["==", ["get", "sel"], true], 5 + extraSel, 3.5 + extra],
    20, ["case", ["==", ["get", "sel"], true], 7 + extraSel, 5 + extra]];
  const ancho = segunZoom(0);
  const pintarEncima = (capa) => map.addLayer(capa);
  // muro elegido: un borde blanco ancho por debajo que lo destaca sobre la ortofoto
  pintarEncima({ id: "muros-sel", type: "line", source: "muros", filter: ["==", ["get", "sel"], true],
    layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": "#ffffff", "line-width": segunZoom(8), "line-opacity": 0.95 } });
  pintarEncima({ id: "muros-halo", type: "line", source: "muros", layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": "#0b120c", "line-width": segunZoom(3), "line-opacity": 0.5 } });
  pintarEncima({ id: "muros-linea", type: "line", source: "muros", filter: ["!=", ["get", "estado"], "duda"],
    layout: { "line-join": "round", "line-cap": "round" },
    paint: { "line-color": ["case", ["==", ["get", "peligro"], true], COLOR.borrar, color], "line-width": ancho } });
  pintarEncima({ id: "muros-duda", type: "line", source: "muros", filter: ["==", ["get", "estado"], "duda"],
    layout: { "line-join": "round" },
    paint: { "line-color": ["case", ["==", ["get", "peligro"], true], COLOR.borrar, COLOR.duda], "line-width": ancho, "line-dasharray": [2, 1.4] } });
  // franja invisible y ancha para que sea fácil tocar un muro con el dedo
  pintarEncima({ id: "muros-toque", type: "line", source: "muros", paint: { "line-color": "#000000", "line-width": 22, "line-opacity": 0.001 } });
  pintarEncima({ id: "nuevo-linea", type: "line", source: "nuevo", filter: ["==", ["geometry-type"], "LineString"],
    layout: { "line-join": "round", "line-cap": "round" }, paint: { "line-color": COLOR.manual, "line-width": 3, "line-dasharray": [1.5, 1] } });
  pintarEncima({ id: "nuevo-puntos", type: "circle", source: "nuevo", filter: ["==", ["geometry-type"], "Point"],
    paint: { "circle-radius": 5, "circle-color": "#ffffff", "circle-stroke-color": "#0b120c", "circle-stroke-width": 2 } });
}

// ------------------------------------------------------------------------------- componente
export function CapaMuros({ mapa, activo, visible, parcela = 0, actuales = [], entrada = [], version = 0, iman = false, ocupado = false, detectando = false, dibujar = 0, onMuros, onIman }) {
  // De dónde arranca (por orden): los muros que tiene ahora el estado de Reflex (sobrevive a recargar
  // la página), el borrador del navegador si el estado se perdió (reinicio del servidor) y, si no,
  // lo último que mandó el estado. Una lista vacía no cuenta: nunca tapa a otra con muros.
  const inicial = useRef(null);
  if (inicial.current === null) {
    const llenos = (x) => (Array.isArray(x) && x.length ? x : null);
    inicial.current = llenos(actuales) || llenos(leerBorrador(parcela)) || entrada || [];
  }
  const [muros, setMuros] = useState(inicial.current);
  const [herramienta, setHerramienta] = useState("revisar");
  const [sel, setSel] = useState(null);
  const [encima, setEncima] = useState(null);
  const [nuevo, setNuevo] = useState([]);
  const [cursor, setCursor] = useState(null);
  const [mensaje, setMensaje] = useState(0);
  const pasado = useRef([]);
  const futuro = useRef([]);
  const versionVista = useRef(version); // lo que haya mandado el estado hasta ahora ya está en `inicial`
  const cb = useRef({});
  cb.current = { onMuros, onIman };
  const est = useRef({});
  est.current = { muros, herramienta, sel, nuevo, activo, ocupado };
  const [, forzar] = useState(0); // repintar los botones de deshacer/rehacer

  // ---- historial
  const fijar = useCallback((siguientes) => {
    pasado.current.push(est.current.muros);
    if (pasado.current.length > 100) pasado.current.shift();
    futuro.current = [];
    setMuros(siguientes);
  }, []);
  const deshacer = useCallback(() => {
    const p = pasado.current.pop();
    if (!p) return;
    futuro.current.push(est.current.muros);
    setMuros(p); setSel(null); forzar((x) => x + 1);
  }, []);
  const rehacer = useCallback(() => {
    const f = futuro.current.pop();
    if (!f) return;
    pasado.current.push(est.current.muros);
    setMuros(f); setSel(null); forzar((x) => x + 1);
  }, []);

  // ---- muros nuevos desde Reflex (detección, imán)
  useEffect(() => {
    if (!version || version === versionVista.current) return;
    versionVista.current = version;
    fijar(entrada || []);
    setSel(null);
  }, [version]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- avisar a Reflex y guardar el borrador
  useEffect(() => {
    guardarBorrador(parcela, muros);
    const metros = Math.round(muros.reduce((s, m) => s + longitud(m.coordinates), 0));
    cb.current.onMuros?.({ muros, metros });
  }, [muros, parcela]);

  // ---- capas
  useEffect(() => {
    if (!mapa) return;
    prepararCapas(mapa);
  }, [mapa]);

  useEffect(() => {
    if (!mapa || !mapa.getSource("muros")) return;
    for (const id of CAPAS) if (mapa.getLayer(id)) mapa.setLayoutProperty(id, "visibility", visible ? "visible" : "none");
  }, [mapa, visible]);

  useEffect(() => {
    if (!mapa || !mapa.getSource("muros")) return;
    mapa.getSource("muros").setData(fc(muros.map((m) => ({
      type: "Feature",
      properties: { id: m.id, estado: estadoDe(m), sel: m.id === sel, peligro: herramienta === "borrar" && m.id === encima },
      geometry: { type: "LineString", coordinates: m.coordinates },
    }))));
  }, [mapa, muros, sel, encima, herramienta]);

  useEffect(() => {
    if (!mapa || !mapa.getSource("nuevo")) return;
    const linea = cursor && nuevo.length ? [...nuevo, cursor] : nuevo;
    mapa.getSource("nuevo").setData(fc([
      ...(linea.length >= 2 ? [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: linea } }] : []),
      ...nuevo.map((p) => ({ type: "Feature", properties: {}, geometry: { type: "Point", coordinates: p } })),
    ]));
  }, [mapa, nuevo, cursor]);

  // ---- acciones
  const terminarMuro = useCallback(() => {
    let p = est.current.nuevo;
    const n = p.length;
    if (n >= 2 && Math.abs(p[n - 1][0] - p[n - 2][0]) < 3e-6 && Math.abs(p[n - 1][1] - p[n - 2][1]) < 3e-6) p = p.slice(0, -1);
    if (p.length >= 2) {
      const id = `m${Date.now().toString(36)}${Math.floor(Math.random() * 1e4)}`;
      fijar([...est.current.muros, { id, coordinates: p, conf: 1, origen: "manual", revisado: true }]);
    }
    setNuevo([]); setCursor(null);
  }, [fijar]);
  const borrar = useCallback((id) => {
    if (!id) return;
    fijar(est.current.muros.filter((m) => m.id !== id));
    setSel(null); setEncima(null);
  }, [fijar]);
  const correcto = useCallback((id) => {
    if (!id) return;
    fijar(est.current.muros.map((m) => (m.id === id ? { ...m, revisado: true } : m)));
  }, [fijar]);
  const enfocar = useCallback((m) => {
    if (!mapa || !m) return;
    const b = new maplibregl.LngLatBounds();
    m.coordinates.forEach((p) => b.extend(p));
    const tapa = parseFloat(getComputedStyle(mapa.getContainer()).getPropertyValue("--pn-tapa")) || 0;
    mapa.fitBounds(b, { padding: { top: 120, bottom: 120, left: 120, right: 120 + tapa }, maxZoom: 19.5, duration: 600 });
  }, [mapa]);
  const siguienteDudoso = useCallback(() => {
    const lista = est.current.muros.filter(esDudoso);
    if (!lista.length) return;
    const i = lista.findIndex((m) => m.id === est.current.sel);
    const m = lista[(i + 1) % lista.length];
    setHerramienta("revisar");
    setSel(m.id);
    enfocar(m);
  }, [enfocar]);
  const elegir = useCallback((h) => { setHerramienta(h); setNuevo([]); setCursor(null); setEncima(null); if (h !== "revisar") setSel(null); }, []);

  // «Dibujar a mano» desde el panel (fase 5): cada vez que sube `dibujar`, herramienta Dibujar
  const dibujarVisto = useRef(dibujar);
  useEffect(() => {
    if (dibujar === dibujarVisto.current) return;
    dibujarVisto.current = dibujar;
    elegir("dibujar");
    mapa?.getCanvas()?.focus?.();
  }, [dibujar, elegir, mapa]);

  // ---- ratón / dedo
  useEffect(() => {
    if (!mapa || !activo) return undefined;
    const caja = (e) => [[e.point.x - 6, e.point.y - 6], [e.point.x + 6, e.point.y + 6]];
    const tocado = (e) => mapa.queryRenderedFeatures(caja(e), { layers: ["muros-toque"] })[0]?.properties?.id ?? null;
    const clic = (e) => {
      const { herramienta: h, ocupado: o } = est.current;
      if (o) return;
      if (h === "dibujar") { setNuevo((p) => [...p, [e.lngLat.lng, e.lngLat.lat]]); return; }
      const id = tocado(e);
      if (h === "borrar") { borrar(id); return; }
      setSel(id);
    };
    const doble = (e) => {
      if (est.current.herramienta !== "dibujar") return;
      e.preventDefault();
      terminarMuro();
    };
    const mover = (e) => {
      const h = est.current.herramienta;
      if (h === "dibujar") { setCursor([e.lngLat.lng, e.lngLat.lat]); mapa.getCanvas().style.cursor = "crosshair"; return; }
      const id = tocado(e);
      setEncima(id);
      mapa.getCanvas().style.cursor = id ? "pointer" : "";
    };
    const fuera = () => { setCursor(null); setEncima(null); };
    mapa.on("click", clic);
    mapa.on("dblclick", doble);
    mapa.on("mousemove", mover);
    mapa.getCanvas().addEventListener("mouseleave", fuera);
    return () => {
      mapa.off("click", clic); mapa.off("dblclick", doble); mapa.off("mousemove", mover);
      mapa.getCanvas().removeEventListener("mouseleave", fuera);
      mapa.getCanvas().style.cursor = "";
    };
  }, [mapa, activo, borrar, terminarMuro]);

  // ---- teclado
  useEffect(() => {
    if (!activo) return undefined;
    const tecla = (e) => {
      const t = e.target;
      if (t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.isContentEditable)) return;
      if (est.current.ocupado) return;
      const k = e.key.toLowerCase();
      const mod = e.ctrlKey || e.metaKey;
      const { herramienta: h, sel: s, nuevo: n } = est.current;
      if (mod && k === "z" && !e.shiftKey) { e.preventDefault(); deshacer(); }
      else if (mod && (k === "y" || (k === "z" && e.shiftKey))) { e.preventDefault(); rehacer(); }
      else if (mod) return;
      else if (k === "v") elegir("revisar");
      else if (k === "d") elegir("dibujar");
      else if (k === "b") elegir("borrar");
      else if (k === "n") siguienteDudoso();
      else if (k === "c" && s) correcto(s);
      else if (k === "m" && iman) cb.current.onIman?.(s ? [s] : []);
      else if (k === "enter" && h === "dibujar") { e.preventDefault(); terminarMuro(); }
      else if (k === "escape") { setNuevo([]); setCursor(null); setSel(null); }
      else if ((k === "delete" || k === "backspace") && h === "dibujar" && n.length) { e.preventDefault(); setNuevo(n.slice(0, -1)); }
      else if ((k === "delete" || k === "backspace") && s) { e.preventDefault(); borrar(s); }
    };
    window.addEventListener("keydown", tecla);
    return () => window.removeEventListener("keydown", tecla);
  }, [activo, iman, deshacer, rehacer, elegir, siguienteDudoso, correcto, terminarMuro, borrar]);

  // ---- mensajes mientras se detecta
  useEffect(() => {
    if (!ocupado) { setMensaje(0); return undefined; }
    const t = setInterval(() => setMensaje((x) => Math.min(x + 1, MENSAJES_DETECCION.length - 1)), 2600);
    return () => clearInterval(t);
  }, [ocupado]);

  if (!activo) return null;

  const dudosos = muros.filter(esDudoso).length;
  const elegido = muros.find((m) => m.id === sel);
  const ayuda = herramienta === "dibujar"
    ? (nuevo.length ? "Sigue el borde del muro. Doble clic o Intro para terminar · Esc cancela" : "Toca el mapa a lo largo del borde superior del muro")
    : herramienta === "borrar" ? "Toca un muro para borrarlo" : muros.length ? "Toca un muro para revisarlo" : "";

  return (
    <>
      {ocupado ? (
        <div className="em-escaner" role="status" aria-live="polite">
          <div className="em-escaner__barrido" aria-hidden="true" />
          <div className="em-escaner__tarjeta">
            <span className="em-girando" aria-hidden="true" />
            <b>{detectando ? MENSAJES_DETECCION[mensaje] : "Pegando los muros al relieve…"}</b>
            {detectando ? <small>La primera vez puede tardar hasta medio minuto.</small> : null}
          </div>
        </div>
      ) : null}

      {elegido && herramienta === "revisar" && !ocupado ? (
        <div className="em-pop" role="dialog" aria-label="Muro seleccionado">
          <span className={`em-pop__punto em-pop__punto--${estadoDe(elegido)}`} aria-hidden="true" />
          <span className="em-pop__txt">
            <b>{elegido.origen === "manual" ? "Dibujado a mano" : elegido.origen === "ajustado" ? "Pegado al relieve" : esDudoso(elegido) ? "Por revisar" : elegido.revisado ? "Revisado" : "Detectado"}</b>
            <small>{elegido.origen === "auto" ? `Confianza ${Math.round((elegido.conf ?? 1) * 100)} %` : ""}{elegido.origen === "auto" ? " · " : ""}{Math.round(longitud(elegido.coordinates))} m</small>
          </span>
          {esDudoso(elegido) ? (
            <button type="button" className="em-pop__btn em-pop__btn--ok" onClick={() => correcto(elegido.id)} title="Es correcto (C)"><Icono d={I.ok} size={16} />Es correcto</button>
          ) : null}
          {iman ? (
            <button type="button" className="em-pop__btn" onClick={() => cb.current.onIman?.([elegido.id])} title="Pegar al relieve (M)"><Icono d={I.iman} size={16} />Imán</button>
          ) : null}
          <button type="button" className="em-pop__btn em-pop__btn--mal" onClick={() => borrar(elegido.id)} title="Borrar (Supr)"><Icono d={I.borrar} size={16} />Borrar</button>
        </div>
      ) : null}

      <div className="em-dock-zona">
        <AvisoDibujo mapa={mapa} modo={!ocupado && herramienta === "dibujar"} trazando={nuevo.length > 0} que="el muro" />
        {ayuda && !ocupado && herramienta !== "dibujar" ? <p className="em-ayuda" role="status">{ayuda}</p> : null}
        <div className="em-dock" role="toolbar" aria-label="Herramientas de muros">
          {[["revisar", "Revisar", "V"], ["dibujar", "Dibujar", "D"], ["borrar", "Borrar", "B"]].map(([h, txt, k]) => (
            <button key={h} type="button" className="em-dock__btn" aria-pressed={herramienta === h} onClick={() => elegir(h)} title={`${txt} (${k})`} disabled={ocupado}>
              <Icono d={I[h]} /><span>{txt}</span>
            </button>
          ))}
          <span className="em-dock__sep" aria-hidden="true" />
          <button type="button" className="em-dock__btn" onClick={deshacer} disabled={ocupado || !pasado.current.length} title="Deshacer (Ctrl+Z)"><Icono d={I.deshacer} /><span>Deshacer</span></button>
          <button type="button" className="em-dock__btn" onClick={rehacer} disabled={ocupado || !futuro.current.length} title="Rehacer (Ctrl+Y)"><Icono d={I.rehacer} /><span>Rehacer</span></button>
          {iman ? (
            <>
              <span className="em-dock__sep" aria-hidden="true" />
              <button type="button" className="em-dock__btn" onClick={() => cb.current.onIman?.([])} disabled={ocupado || !muros.length} title="Pegar todos los muros al relieve (M)"><Icono d={I.iman} /><span>Imán</span></button>
            </>
          ) : null}
          {dudosos ? (
            <>
              <span className="em-dock__sep" aria-hidden="true" />
              <button type="button" className="em-dock__btn em-dock__btn--duda" onClick={siguienteDudoso} disabled={ocupado} title="Ir al siguiente muro por revisar (N)">
                <Icono d={I.siguiente} /><span>{dudosos}<em className="em-largo"> por revisar</em></span>
              </button>
            </>
          ) : null}
        </div>
        {muros.length ? (
          <ul className="em-leyenda" aria-label="Leyenda">
            <li><i style={{ background: COLOR.ok }} />Seguro</li>
            <li><i className="em-leyenda__duda" />Por revisar</li>
            <li><i style={{ background: COLOR.manual }} />A mano</li>
            {iman ? <li><i style={{ background: COLOR.ajustado }} />Relieve</li> : null}
          </ul>
        ) : null}
      </div>
    </>
  );
}
