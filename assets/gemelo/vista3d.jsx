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
import { useCallback, useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

const PASO_CM = 0.1;
const PIEDRA = [0.86, 0.82, 0.74];
const ELEGIDO = [1.0, 0.86, 0.42];

function b64(s, Tipo) {
  const bin = atob(s);
  const u8 = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
  return new Tipo(u8.buffer);
}

const fmt = (x, d = 2) => Number(x).toLocaleString("es-ES", { minimumFractionDigits: d, maximumFractionDigits: d });
const fmtArea = (m2) => (m2 >= 10000 ? `${fmt(m2 / 10000, 2)} ha` : `${Math.round(m2).toLocaleString("es-ES")} m²`);

export function Gemelo3D({ api = "", token = "", parcela = 0, version = 0, onAlturas, onResumen, onCaducada }) {
  const caja = useRef(null);
  const t3 = useRef(null); // { renderer, scene, camera, controls, mesh, ... }
  const datos = useRef(null); // escena decodificada + cotas actuales
  const [estado, setEstado] = useState("cargando"); // cargando | listo | error
  const [error, setError] = useState("");
  const [sel, setSel] = useState(-1);
  const [, repintar] = useState(0);
  const [exag, setExag] = useState(1);
  const cb = useRef({});
  cb.current = { onAlturas, onResumen, onCaducada };

  // ---- escena three.js (una vez)
  useEffect(() => {
    const el = caja.current;
    let renderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false });
    } catch (e) {
      setEstado("error"); setError("Este navegador no puede dibujar en 3D (le falta WebGL).");
      return undefined;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const oscuro = document.documentElement.classList.contains("dark");
    scene.background = new THREE.Color(oscuro ? 0x1b2420 : 0xc9dcea);
    scene.fog = new THREE.Fog(scene.background, 900, 2600);
    const camera = new THREE.PerspectiveCamera(42, 1, 0.5, 6000);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    controls.maxPolarAngle = Math.PI * 0.49;
    scene.add(new THREE.HemisphereLight(0xffffff, 0x5a6b3a, 1.15));
    const sol = new THREE.DirectionalLight(0xfff1d6, 1.5);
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
    const bucle = () => { if (!vivo) return; controls.update(); renderer.render(scene, camera); requestAnimationFrame(bucle); };
    bucle();
    t3.current = { renderer, scene, camera, controls, mesh: null };
    return () => {
      vivo = false; ro.disconnect(); controls.dispose();
      const m = t3.current?.mesh;
      if (m) { m.geometry.dispose(); m.material.map?.dispose(); m.material.dispose(); }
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
    for (let i = 0; i < nx * ny; i++) {
      pos.array[i * 3 + 1] = z[i] * exag;
      let k = [1, 1, 1];
      if (!dentro[i]) k = [0.55, 0.57, 0.6];
      else if (et[i] < 0) k = PIEDRA;
      else if (et[i] === sel) k = ELEGIDO;
      col.array[i * 3] = k[0]; col.array[i * 3 + 1] = k[1]; col.array[i * 3 + 2] = k[2];
    }
    pos.needsUpdate = true; col.needsUpdate = true;
    t.mesh.geometry.computeVertexNormals();
    t.mesh.geometry.computeBoundingSphere();
  }, [sel, exag]);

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
        montar(textura);
        setSel(-1);
        setEstado("listo");
        cb.current.onResumen?.({ bancales: e.bancales.length, desnivel_m: e.desnivel_m });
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
    const mat = new THREE.MeshLambertMaterial({ vertexColors: true, map: textura, color: textura ? 0xffffff : 0x8fae6a });
    t.mesh = new THREE.Mesh(geo, mat);
    t.scene.add(t.mesh);
    pintar();
    // cámara: desde el sur, algo elevada, mirando al centro de la finca
    const zc = (d.zmax + d.zmin) / 2;
    const lado = Math.max(ancho, alto);
    t.controls.target.set(0, zc * exag, 0);
    t.camera.position.set(-lado * 0.45, zc * exag + lado * 0.75, lado * 1.15);
    t.controls.minDistance = 8; t.controls.maxDistance = lado * 3;
    t.controls.update();
  };

  // ---- elegir un bancal
  useEffect(() => {
    const t = t3.current;
    if (!t) return undefined;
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
      if (!hit) { setSel(-1); return; }
      const ancho = (d.nx - 1) * d.res, alto = (d.ny - 1) * d.res;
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
    else t.camera.position.set(-lado * 0.45, zc + lado * 0.75, lado * 1.15);
    t.controls.update();
  };

  const d = datos.current;
  const elegido = d && sel >= 0
    ? { cota: d.cotas[sel], area: d.area[sel], manual: d.manual[sel], auto: d.autoConocida[sel] ? d.auto[sel] : null }
    : null;

  return (
    <div className="g3">
      <div ref={caja} className="g3__lienzo" role="img" aria-label="Gemelo digital de la parcela en 3D" />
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
          <p className="em-ayuda g3__ayuda">Arrastra para girar · rueda o pellizco para acercar · toca un bancal para cambiar su cota</p>
        </>
      ) : null}
    </div>
  );
}
