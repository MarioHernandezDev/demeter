// App del móvil de Demeter: manda lecturas a la API como si fueran sensores. Toda la lógica está en logica.js.
// No lleva los sensores escritos: pregunta al servidor qué fincas hay y manda solo a los sensores que tiene cada una.
import {
  fincasDesdeApi, sensoresDe, etiquetaFinca, seleccionValida, normalizarBase, validarValor, estadoUmbral, peticion,
  puedeEnviar, describirRespuesta, formatear, valorAutomatico,
} from "./logica.js?v=2";

const CLAVE_ALMACEN = "demeter-movil";
const CLAVE_FINCA = "demeter-movil-finca";
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- ajustes (se guardan en el móvil)
function leer(clave) {
  try {
    return JSON.parse(localStorage.getItem(clave));
  } catch {
    return null;
  }
}
function guardar(clave, valor) {
  try {
    localStorage.setItem(clave, JSON.stringify(valor));
  } catch {
    /* sin almacenamiento (modo privado): la app sigue, pero hay que elegirlo cada vez */
  }
}

// Si la app se sirve desde el portátil, el servidor de Demeter suele estar en esa misma máquina: puerto 8000 con
// `reflex run` y 3000 con Docker. Si no hay nada guardado, se prueba cuál responde (detectarBase, más abajo).
const ajustes = { base: "", clave: "", token: "", usuario: "", ...(leer(CLAVE_ALMACEN) || {}) };

// En la app de Android (apk/, Capacitor) la página vive en https://localhost dentro del móvil: el servidor de Demeter
// no está ahí, está en internet. Por defecto se usa el del instituto; la clave de ingesta la pone cada uno.
const SERVIDOR_APK = "https://demeter.ieszaidinvergeles.es/sites/demeter";
const esApk = () => Boolean(window.Capacitor?.isNativePlatform?.());

async function detectarBase() {
  if (ajustes.base || !location.hostname) return;
  if (esApk()) {
    ajustes.base = SERVIDOR_APK;
    $("base").value = SERVIDOR_APK;
    return;
  }
  let elegida = `${location.protocol}//${location.hostname}:3000`; // por defecto, la de Docker
  for (const puerto of [8000, 3000]) {
    const candidata = `${location.protocol}//${location.hostname}:${puerto}`;
    try {
      const r = await fetch(`${candidata}/api/health`, { signal: AbortSignal.timeout(1500) });
      if (r.ok) { elegida = candidata; break; }
    } catch {
      /* no responde (o el CORS no la deja): se prueba la siguiente */
    }
  }
  if (!ajustes.base) { // por si la escribió el usuario mientras tanto
    ajustes.base = elegida;
    $("base").value = elegida;
  }
}

function pintarAvisoInicial() {
  $("aviso-inicial").hidden = Boolean(ajustes.clave && ajustes.token);
}

// ---------------------------------------------------------------- fincas y sensores (los dice el servidor)
const estado = { fincas: [], seleccion: "todas", sensores: [] };

function tarjeta(codigo) {
  return document.querySelector(`#sensores li[data-codigo="${CSS.escape(codigo)}"]`);
}

function pintarSelector() {
  const sel = $("finca");
  sel.replaceChildren();
  for (const f of estado.fincas) {
    const o = document.createElement("option");
    o.value = String(f.id);
    o.textContent = etiquetaFinca(f);
    sel.appendChild(o);
  }
  if (estado.fincas.length > 1) {
    const o = document.createElement("option");
    o.value = "todas";
    o.textContent = `Todas las fincas · ${estado.fincas.reduce((n, f) => n + f.sensores.length, 0)} sensores`;
    sel.appendChild(o);
  }
  sel.disabled = estado.fincas.length === 0;
  sel.value = estado.seleccion;
}

function pintarSensores() {
  estado.sensores = sensoresDe(estado.fincas, estado.seleccion);
  const lista = $("sensores");
  lista.replaceChildren();
  if (!estado.sensores.length) {
    const li = document.createElement("li");
    li.className = "vacio";
    li.textContent = estado.fincas.length ? "Esta finca todavía no tiene sensores dados de alta." : "No hay fincas que mostrar.";
    lista.appendChild(li);
  }
  let ultima = null;
  for (const s of estado.sensores) {
    if (estado.seleccion === "todas" && s.fincaId !== ultima) { // en «todas», un título por finca
      ultima = s.fincaId;
      const cab = document.createElement("li");
      cab.className = "grupo";
      cab.textContent = s.finca;
      lista.appendChild(cab);
    }
    lista.appendChild(crearTarjeta(s));
  }
  pintarTarjetasAuto();
  if (auto.activo) estadoAuto("ok", textoAuto());
}

function cerrarSesion() {
  ajustes.token = "";
  guardar(CLAVE_ALMACEN, ajustes);
  pintarAvisoInicial();
  if (typeof pintarSesion === "function") pintarSesion();
}

async function cargarFincas() {
  const msg = $("fincas-estado");
  const poner = (tipo, texto) => { msg.className = tipo ? `msg ${tipo}` : "msg"; msg.textContent = texto; };
  const base = normalizarBase(ajustes.base);
  if (!base || !ajustes.clave || !ajustes.token) {
    estado.fincas = [];
    poner("", "Escribe la dirección y la clave, y entra con tu cuenta, en los ajustes (⚙) para ver tus fincas.");
  } else {
    poner("", "Buscando fincas…");
    try {
      const r = await fetch(`${base}/api/ingest/sensors`, {
        headers: { "X-API-Key": ajustes.clave, Authorization: `Bearer ${ajustes.token}` },
      });
      if (r.status === 401) {
        const detalle = (await r.json().catch(() => ({}))).detail || "";
        if (/clave/i.test(detalle)) throw new Error("La clave de ingesta no es correcta");
        cerrarSesion(); // la sesión caduca a los 60 min: hay que volver a entrar
        throw new Error("Tu sesión ha caducado: vuelve a entrar en los ajustes (⚙)");
      }
      if (r.status === 404) throw new Error("Este servidor no tiene /api/ingest/sensors: hay que actualizar Demeter");
      if (!r.ok) throw new Error(`El servidor responde ${r.status}`);
      estado.fincas = fincasDesdeApi(await r.json());
      const n = estado.fincas.reduce((total, f) => total + f.sensores.length, 0);
      poner("ok", `${estado.fincas.length} ${estado.fincas.length === 1 ? "finca" : "fincas"} · ${n} sensores`);
    } catch (e) {
      estado.fincas = [];
      poner("error", e instanceof TypeError
        ? "No se puede conectar con el servidor: revisa la dirección y el puerto (con reflex run, el 8000; con Docker, el 3000), la wifi y DEMETER_CORS_ORIGINS"
        : e.message);
    }
  }
  estado.seleccion = seleccionValida(estado.fincas, leer(CLAVE_FINCA));
  pintarSelector();
  pintarSensores();
}

function iniciarFincas() {
  $("finca").addEventListener("change", (e) => {
    estado.seleccion = e.target.value;
    guardar(CLAVE_FINCA, estado.seleccion);
    pintarSensores();
  });
  $("recargar").addEventListener("click", cargarFincas);
}

// ---------------------------------------------------------------- envío
const ultimoEnvio = new Map();
const hora = () => new Date().toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/** Manda una lectura a la API. Devuelve `{tipo, texto, status}` (tipo: ok, repetida o error). */
async function mandar(sensor, valor) {
  const base = normalizarBase(ajustes.base);
  if (!base) return { tipo: "error", status: -1, texto: "Escribe la dirección del servidor en los ajustes (⚙)" };
  if (!ajustes.clave) return { tipo: "error", status: -1, texto: "Falta la clave de ingesta en los ajustes (⚙)" };
  const { url, opciones } = peticion(base, ajustes.clave, sensor, valor);
  let status = 0;
  let cuerpo = null;
  try {
    const r = await fetch(url, opciones);
    status = r.status;
    cuerpo = await r.json().catch(() => null);
  } catch {
    status = 0; // sin red, servidor apagado o CORS sin permitir esta página
  }
  return { ...describirRespuesta(status, cuerpo), status };
}

async function enviar(sensor, li) {
  const salida = li.querySelector(".resultado");
  const boton = li.querySelector(".enviar");
  const resultado = (tipo, texto) => {
    salida.dataset.tipo = tipo;
    salida.textContent = texto;
  };

  const v = validarValor(sensor, li.querySelector("input[type=range]").value);
  if (!v.ok) return resultado("error", v.error);
  if (!puedeEnviar(ultimoEnvio.get(sensor.codigo), Date.now())) return resultado("repetida", "Espera un segundo entre lecturas");

  ultimoEnvio.set(sensor.codigo, Date.now());
  boton.disabled = true;
  resultado("", "Enviando…");
  const d = await mandar(sensor, v.valor);
  resultado(d.tipo, d.tipo === "ok" ? `${formatear(v.valor, sensor.unidad)} enviado a las ${hora()}` : d.texto);
  setTimeout(() => { boton.disabled = false; }, 1000);
}

// ---------------------------------------------------------------- modo automático
// Cada segundo manda una lectura a cada sensor de la selección que no esté en pausa. El valor sigue poco a poco al del
// deslizador, con una onda lenta y algo de ruido (logica.js). Así ningún sensor se queda sin datos y salta «sin señal».
const auto = { activo: false, timer: null, inicio: 0, enviadas: 0, errores: 0, suavizado: new Map(), enVuelo: new Set(), pausados: new Set(), wake: null };

function estadoAuto(tipo, texto) {
  const p = $("auto-estado");
  p.className = tipo ? `msg ${tipo}` : "msg";
  p.textContent = texto;
}

function textoAuto() {
  const activos = estado.sensores.filter((s) => !auto.pausados.has(s.codigo)).length;
  const donde = estado.seleccion === "todas" ? "todas las fincas" : estado.sensores[0]?.finca ?? "";
  return `Enviando ${activos} de ${estado.sensores.length} sensores (${donde}), una lectura por segundo · ${auto.enviadas} enviadas`;
}

function pintarTarjetasAuto() {
  document.querySelectorAll("#sensores li[data-codigo]").forEach((li) => {
    const cod = li.dataset.codigo;
    li.querySelector(".enviar").hidden = auto.activo;
    const pausa = li.querySelector(".pausa");
    pausa.hidden = !auto.activo;
    pausa.setAttribute("aria-pressed", String(auto.pausados.has(cod)));
    pausa.textContent = auto.pausados.has(cod) ? "En pausa: pulsa para reanudar" : "Pausar este sensor";
  });
}

async function tick() {
  const segundos = (Date.now() - auto.inicio) / 1000;
  const trabajos = estado.sensores.filter((s) => !auto.pausados.has(s.codigo) && !auto.enVuelo.has(s.codigo)).map(async (sensor) => {
    const li = tarjeta(sensor.codigo);
    if (!li) return null;
    const objetivo = validarValor(sensor, li.querySelector("input[type=range]").value);
    if (!objetivo.ok) return null;
    const actual = auto.suavizado.get(sensor.codigo) ?? objetivo.valor;
    const { suavizado, emitido } = valorAutomatico(sensor, actual, objetivo.valor, segundos, Math.random() * 2 - 1);
    auto.suavizado.set(sensor.codigo, suavizado);
    auto.enVuelo.add(sensor.codigo);
    const d = await mandar(sensor, emitido);
    auto.enVuelo.delete(sensor.codigo);
    const salida = tarjeta(sensor.codigo)?.querySelector(".resultado"); // la tarjeta puede haber cambiado de finca mientras tanto
    if (d.tipo === "error") {
      auto.errores += 1;
      if (salida) { salida.dataset.tipo = "error"; salida.textContent = d.texto; }
    } else {
      auto.enviadas += d.tipo === "ok" ? 1 : 0;
      if (salida) { salida.dataset.tipo = "ok"; salida.textContent = `Auto: ${formatear(emitido, sensor.unidad)} · ${hora()}`; }
    }
    return d;
  });
  const res = (await Promise.all(trabajos)).filter(Boolean);
  if (!auto.activo) return;
  const grave = res.find((d) => d.tipo === "error" && (d.status === 401 || d.status === -1));
  if (grave) { // sin clave o clave mala: no tiene sentido seguir intentándolo cada segundo
    apagarAuto();
    estadoAuto("error", `Se ha parado: ${grave.texto}`);
    return;
  }
  const sin = res.some((d) => d.status === 0);
  estadoAuto(sin ? "error" : "ok", sin ? "Sin conexión con el servidor: sigue intentándolo cada segundo" : textoAuto());
}

async function pedirPantallaEncendida() {
  // Con la pantalla bloqueada el móvil frena la página y los sensores dejarían de enviar. Solo existe en HTTPS o localhost.
  try {
    if ("wakeLock" in navigator) auto.wake = await navigator.wakeLock.request("screen");
  } catch {
    auto.wake = null;
  }
  return Boolean(auto.wake);
}

async function encenderAuto() {
  if (!estado.sensores.length) {
    estadoAuto("error", "No hay sensores a los que mandar: elige una finca con sensores.");
    return;
  }
  auto.activo = true;
  auto.inicio = Date.now();
  auto.enviadas = 0;
  auto.errores = 0;
  auto.suavizado.clear();
  const boton = $("auto");
  boton.setAttribute("aria-checked", "true");
  boton.textContent = "Desactivar";
  pintarTarjetasAuto();
  const pantalla = await pedirPantallaEncendida();
  estadoAuto("ok", pantalla ? "Activado. La pantalla se mantiene encendida." : "Activado. Mantén la pantalla encendida y esta página a la vista: si el móvil se bloquea, dejará de enviar.");
  tick();
  auto.timer = setInterval(tick, 1000);
}

function apagarAuto() {
  auto.activo = false;
  clearInterval(auto.timer);
  auto.timer = null;
  if (auto.wake) { auto.wake.release().catch(() => {}); auto.wake = null; }
  const boton = $("auto");
  boton.setAttribute("aria-checked", "false");
  boton.textContent = "Activar";
  pintarTarjetasAuto();
  estadoAuto("", "Apagado. Manda una lectura por segundo a cada sensor, siguiendo el deslizador.");
}

function iniciarAuto() {
  $("auto").addEventListener("click", () => (auto.activo ? apagarAuto() : encenderAuto()));
  // al volver a la página, el bloqueo de pantalla se suelta solo: se pide otra vez
  document.addEventListener("visibilitychange", () => {
    if (auto.activo && !document.hidden && !auto.wake) pedirPantallaEncendida();
  });
}

// ---------------------------------------------------------------- tarjetas
function crearTarjeta(sensor) {
  const li = document.createElement("li");
  li.dataset.codigo = sensor.codigo;
  // El esqueleto es fijo; lo que viene del servidor (código, unidad, descripción) se pone con textContent y atributos,
  // nunca dentro de HTML: la descripción de un sensor la escribe quien lo da de alta.
  li.innerHTML = `
    <div class="sensor-cab"><h3></h3><code></code></div>
    <p class="donde"></p>
    <div class="valor"><output aria-live="off"></output><span class="etiqueta"></span></div>
    <input class="deslizador" type="range">
    <div class="rapidos">
      <button type="button" data-rapido="normal">Valor normal</button>
      <button type="button" data-rapido="alerta">Provocar alerta</button>
    </div>
    <button type="button" class="enviar">Enviar lectura</button>
    <button type="button" class="pausa" aria-pressed="false" hidden>Pausar este sensor</button>
    <p class="resultado" role="status" aria-live="polite"></p>`;
  li.querySelector("h3").textContent = sensor.nombre;
  li.querySelector("code").textContent = sensor.codigo;
  const donde = li.querySelector(".donde");
  donde.textContent = sensor.descripcion && sensor.descripcion !== sensor.nombre ? sensor.descripcion : "";
  donde.hidden = !donde.textContent;
  const rango = li.querySelector("input");
  Object.assign(rango, { min: sensor.desde, max: sensor.hasta, step: sensor.paso, value: sensor.normal });
  rango.setAttribute("aria-label", `${sensor.nombre} ${sensor.codigo} en ${sensor.unidad}`);
  const salida = li.querySelector("output");
  const etiqueta = li.querySelector(".etiqueta");
  const pintar = () => {
    const valor = Number(rango.value);
    const e = estadoUmbral(sensor, valor);
    salida.textContent = formatear(valor, sensor.unidad);
    etiqueta.dataset.estado = e;
    etiqueta.textContent = { normal: "Normal", bajo: "Por debajo del umbral", alto: "Por encima del umbral" }[e];
  };
  rango.addEventListener("input", pintar);
  li.querySelectorAll("[data-rapido]").forEach((b) =>
    b.addEventListener("click", () => {
      // el valor de alerta puede caer fuera del recorrido del deslizador: se amplía
      const v = sensor[b.dataset.rapido];
      rango.min = Math.min(Number(rango.min), v);
      rango.max = Math.max(Number(rango.max), v);
      rango.value = v;
      pintar();
    }));
  li.querySelector(".enviar").addEventListener("click", () => enviar(sensor, li));
  li.querySelector(".pausa").addEventListener("click", () => {
    if (auto.pausados.has(sensor.codigo)) auto.pausados.delete(sensor.codigo);
    else auto.pausados.add(sensor.codigo);
    li.querySelector(".resultado").textContent = auto.pausados.has(sensor.codigo)
      ? "En pausa: no envía (a los 10 min saltará «sin señal»)" : "";
    pintarTarjetasAuto();
    if (auto.activo) estadoAuto("ok", textoAuto());
  });
  pintar();
  return li;
}

// ---------------------------------------------------------------- pantalla de ajustes
function iniciarAjustes() {
  const panel = $("ajustes");
  const abrir = $("abrir-ajustes");
  const info = $("estado-conexion");
  $("base").value = ajustes.base;
  $("clave").value = ajustes.clave;

  const alternar = (mostrar) => {
    panel.hidden = !mostrar;
    abrir.setAttribute("aria-expanded", String(mostrar));
    if (mostrar) $("base").focus();
  };
  abrir.addEventListener("click", () => alternar(panel.hidden));
  if (!ajustes.clave || !ajustes.token) alternar(true);

  $("guardar").addEventListener("click", () => {
    ajustes.base = $("base").value.trim();
    ajustes.clave = $("clave").value.trim();
    guardar(CLAVE_ALMACEN, ajustes);
    pintarAvisoInicial();
    info.className = "msg ok";
    info.textContent = "Guardado en este móvil";
    if (ajustes.clave && ajustes.token) alternar(false);
    cargarFincas(); // con otro servidor o otra clave puede haber otras fincas
  });

  const sesion = $("estado-sesion");
  window.pintarSesion = () => {
    sesion.className = ajustes.token ? "msg ok" : "msg";
    sesion.textContent = ajustes.token ? `Sesión iniciada: ${ajustes.usuario}` : "Sin sesión: entra para ver tus fincas";
    $("salir").hidden = !ajustes.token;
  };
  pintarSesion();
  $("salir").addEventListener("click", () => {
    cerrarSesion();
    cargarFincas();
  });
  $("entrar").addEventListener("click", async () => {
    const base = normalizarBase($("base").value);
    const usuario = $("usuario").value.trim();
    const contrasena = $("contrasena").value;
    if (!base || !usuario || !contrasena) {
      sesion.className = "msg error";
      sesion.textContent = "Escribe la dirección del servidor, el usuario y la contraseña";
      return;
    }
    sesion.className = "msg";
    sesion.textContent = "Entrando…";
    try {
      const r = await fetch(`${base}/api/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: usuario, password: contrasena }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok) {
        sesion.className = "msg error";
        sesion.textContent = r.status === 401 ? "Usuario o contraseña incorrectos" : (d.detail || `El servidor responde ${r.status}`);
        return;
      }
      ajustes.base = base;
      ajustes.token = d.access_token;
      ajustes.usuario = d.user?.username || usuario;
      guardar(CLAVE_ALMACEN, ajustes);
      $("contrasena").value = ""; // la contraseña no se guarda en ningún sitio
      pintarSesion();
      pintarAvisoInicial();
      if (ajustes.clave) alternar(false);
      cargarFincas();
    } catch {
      sesion.className = "msg error";
      sesion.textContent = "No se puede conectar con el servidor: revisa la dirección y la wifi";
    }
  });

  $("probar").addEventListener("click", async () => {
    const base = normalizarBase($("base").value);
    if (!base) {
      info.className = "msg error";
      info.textContent = "Escribe la dirección del servidor";
      return;
    }
    info.className = "msg";
    info.textContent = "Probando…";
    try {
      const r = await fetch(`${base}/api/health`);
      const d = await r.json().catch(() => ({}));
      info.className = r.ok ? "msg ok" : "msg error";
      info.textContent = r.ok ? `Conectado (Demeter ${d.version ?? ""})`.trim() : `El servidor responde ${r.status}`;
    } catch {
      info.className = "msg error";
      info.textContent = "No se puede conectar: revisa la dirección y el puerto (con reflex run, el 8000; con Docker, el 3000), "
        + "la wifi y DEMETER_CORS_ORIGINS en el servidor";
    }
  });
}

// ---------------------------------------------------------------- arranque
iniciarAjustes();
iniciarAuto();
iniciarFincas();
pintarAvisoInicial();
detectarBase().then(cargarFincas);
