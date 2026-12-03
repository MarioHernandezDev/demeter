// App del móvil de Demeter: manda lecturas a la API como si fueran sensores. Toda la lógica está en logica.js.
import {
  SENSORES, normalizarBase, validarValor, estadoUmbral, peticion, puedeEnviar, describirRespuesta, formatear,
  valorAutomatico,
} from "./logica.js";

const CLAVE_ALMACEN = "demeter-movil";
const $ = (id) => document.getElementById(id);

// ---------------------------------------------------------------- ajustes (se guardan en el móvil)
function leerAjustes() {
  try {
    return JSON.parse(localStorage.getItem(CLAVE_ALMACEN)) || {};
  } catch {
    return {};
  }
}
function guardarAjustes(a) {
  try {
    localStorage.setItem(CLAVE_ALMACEN, JSON.stringify(a));
  } catch {
    /* sin almacenamiento (modo privado): la app sigue, pero hay que escribirlo cada vez */
  }
}

// Si la app se sirve desde el portátil, el servidor de Demeter suele estar en esa misma máquina: puerto 8000 con
// `reflex run` y 3000 con Docker. Si no hay nada guardado, se prueba cuál responde (detectarBase, más abajo).
const ajustes = { base: "", clave: "", ...leerAjustes() };

async function detectarBase() {
  if (ajustes.base || !location.hostname) return;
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
  $("aviso-inicial").hidden = Boolean(ajustes.clave);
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

async function enviar(sensor, tarjeta) {
  const salida = tarjeta.querySelector(".resultado");
  const boton = tarjeta.querySelector(".enviar");
  const resultado = (tipo, texto) => {
    salida.dataset.tipo = tipo;
    salida.textContent = texto;
  };

  const v = validarValor(sensor, tarjeta.querySelector("input[type=range]").value);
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
// Cada segundo manda una lectura a cada sensor que no esté en pausa. El valor sigue poco a poco al del deslizador, con
// una onda lenta y algo de ruido (logica.js). Así ningún sensor se queda sin datos y salta «sin señal» a los 10 min.
const auto = { activo: false, timer: null, inicio: 0, enviadas: 0, errores: 0, suavizado: new Map(), enVuelo: new Set(), pausados: new Set(), wake: null };

function estadoAuto(tipo, texto) {
  const p = $("auto-estado");
  p.className = tipo ? `msg ${tipo}` : "msg";
  p.textContent = texto;
}

function pintarTarjetasAuto() {
  document.querySelectorAll("#sensores li").forEach((li) => {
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
  const trabajos = SENSORES.filter((s) => !auto.pausados.has(s.codigo) && !auto.enVuelo.has(s.codigo)).map(async (sensor) => {
    const li = document.querySelector(`[data-codigo=${sensor.codigo}]`);
    const objetivo = validarValor(sensor, li.querySelector("input[type=range]").value);
    if (!objetivo.ok) return null;
    const actual = auto.suavizado.get(sensor.codigo) ?? objetivo.valor;
    const { suavizado, emitido } = valorAutomatico(sensor, actual, objetivo.valor, segundos, Math.random() * 2 - 1);
    auto.suavizado.set(sensor.codigo, suavizado);
    auto.enVuelo.add(sensor.codigo);
    const d = await mandar(sensor, emitido);
    auto.enVuelo.delete(sensor.codigo);
    const salida = li.querySelector(".resultado");
    if (d.tipo === "error") {
      auto.errores += 1;
      salida.dataset.tipo = "error";
      salida.textContent = d.texto;
    } else {
      auto.enviadas += d.tipo === "ok" ? 1 : 0;
      salida.dataset.tipo = "ok";
      salida.textContent = `Auto: ${formatear(emitido, sensor.unidad)} · ${hora()}`;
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
  const activos = SENSORES.length - auto.pausados.size;
  estadoAuto(sin ? "error" : "ok", sin
    ? "Sin conexión con el servidor: sigue intentándolo cada segundo"
    : `Enviando ${activos} de ${SENSORES.length} sensores, una lectura por segundo · ${auto.enviadas} enviadas`);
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
  li.innerHTML = `
    <div class="sensor-cab"><h3>${sensor.nombre}</h3><code>${sensor.codigo}</code></div>
    <div class="valor"><output aria-live="off"></output><span class="etiqueta"></span></div>
    <input class="deslizador" type="range" min="${sensor.desde}" max="${sensor.hasta}" step="${sensor.paso}"
           value="${sensor.normal}" aria-label="${sensor.nombre} en ${sensor.unidad}">
    <div class="rapidos">
      <button type="button" data-rapido="normal">Valor normal</button>
      <button type="button" data-rapido="alerta">Provocar alerta</button>
    </div>
    <button type="button" class="enviar">Enviar lectura</button>
    <button type="button" class="pausa" aria-pressed="false" hidden>Pausar este sensor</button>
    <p class="resultado" role="status" aria-live="polite"></p>`;
  const rango = li.querySelector("input");
  const salida = li.querySelector("output");
  const etiqueta = li.querySelector(".etiqueta");
  const pintar = () => {
    const valor = Number(rango.value);
    const estado = estadoUmbral(sensor, valor);
    salida.textContent = formatear(valor, sensor.unidad);
    etiqueta.dataset.estado = estado;
    etiqueta.textContent = { normal: "Normal", bajo: "Por debajo del umbral", alto: "Por encima del umbral" }[estado];
  };
  rango.addEventListener("input", pintar);
  li.querySelectorAll("[data-rapido]").forEach((b) =>
    b.addEventListener("click", () => {
      // el valor de alerta puede caer fuera del recorrido del deslizador (p. ej. 120 klx): se amplía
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
  });
  pintar();
  return li;
}

// ---------------------------------------------------------------- pantalla de ajustes
function iniciarAjustes() {
  const panel = $("ajustes");
  const abrir = $("abrir-ajustes");
  const estado = $("estado-conexion");
  $("base").value = ajustes.base;
  $("clave").value = ajustes.clave;

  const alternar = (mostrar) => {
    panel.hidden = !mostrar;
    abrir.setAttribute("aria-expanded", String(mostrar));
    if (mostrar) $("base").focus();
  };
  abrir.addEventListener("click", () => alternar(panel.hidden));
  if (!ajustes.clave) alternar(true);

  $("guardar").addEventListener("click", () => {
    ajustes.base = $("base").value.trim();
    ajustes.clave = $("clave").value.trim();
    guardarAjustes(ajustes);
    pintarAvisoInicial();
    estado.className = "msg ok";
    estado.textContent = "Guardado en este móvil";
    if (ajustes.clave) alternar(false);
  });

  $("probar").addEventListener("click", async () => {
    const base = normalizarBase($("base").value);
    if (!base) {
      estado.className = "msg error";
      estado.textContent = "Escribe la dirección del servidor";
      return;
    }
    estado.className = "msg";
    estado.textContent = "Probando…";
    try {
      const r = await fetch(`${base}/api/health`);
      const d = await r.json().catch(() => ({}));
      estado.className = r.ok ? "msg ok" : "msg error";
      estado.textContent = r.ok ? `Conectado (Demeter ${d.version ?? ""})`.trim() : `El servidor responde ${r.status}`;
    } catch {
      estado.className = "msg error";
      estado.textContent = "No se puede conectar: revisa la dirección y el puerto (con reflex run, el 8000; con Docker, el 3000), "
        + "la wifi y DEMETER_CORS_ORIGINS en el servidor";
    }
  });
}

// ---------------------------------------------------------------- arranque
const lista = $("sensores");
SENSORES.forEach((s) => lista.appendChild(crearTarjeta(s)));
iniciarAjustes();
iniciarAuto();
pintarAvisoInicial();
detectarBase();
