// App del móvil de Demeter: manda lecturas a la API como si fueran sensores. Toda la lógica está en logica.js.
import {
  SENSORES, normalizarBase, validarValor, estadoUmbral, peticion, puedeEnviar, describirRespuesta, formatear,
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

async function enviar(sensor, tarjeta) {
  const salida = tarjeta.querySelector(".resultado");
  const boton = tarjeta.querySelector(".enviar");
  const resultado = (tipo, texto) => {
    salida.dataset.tipo = tipo;
    salida.textContent = texto;
  };

  const v = validarValor(sensor, tarjeta.querySelector("input[type=range]").value);
  if (!v.ok) return resultado("error", v.error);
  const base = normalizarBase(ajustes.base);
  if (!base) return resultado("error", "Escribe la dirección del servidor en los ajustes (⚙)");
  if (!ajustes.clave) return resultado("error", "Falta la clave de ingesta en los ajustes (⚙)");
  if (!puedeEnviar(ultimoEnvio.get(sensor.codigo), Date.now())) return resultado("repetida", "Espera un segundo entre lecturas");

  ultimoEnvio.set(sensor.codigo, Date.now());
  boton.disabled = true;
  resultado("", "Enviando…");
  const { url, opciones } = peticion(base, ajustes.clave, sensor, v.valor);
  let status = 0;
  let cuerpo = null;
  try {
    const r = await fetch(url, opciones);
    status = r.status;
    cuerpo = await r.json().catch(() => null);
  } catch {
    status = 0; // sin red, servidor apagado o CORS sin permitir esta página
  }
  const d = describirRespuesta(status, cuerpo);
  const hora = new Date().toLocaleTimeString("es-ES", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
  resultado(d.tipo, d.tipo === "ok" ? `${formatear(v.valor, sensor.unidad)} enviado a las ${hora}` : d.texto);
  setTimeout(() => { boton.disabled = false; }, 1000);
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
pintarAvisoInicial();
detectarBase();
