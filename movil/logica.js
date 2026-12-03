// Lógica pura de la app del móvil: sin DOM, para poder probarla con Node (pruebas/test_logica.mjs).
// La app solo habla con la API de Demeter por HTTP: POST /api/sensors/{codigo}/data con la cabecera X-API-Key.

// Sensores de la Finca La Costa. `min` y `max` son el rango físico que acepta la API (fuera de él, 422);
// `bajo` y `alto` son los umbrales de alerta de la demo (docs/integracion-datos-externos.md): fuera de ellos
// la API abre una alerta. `normal` y `alerta` son los valores de los botones rápidos.
export const SENSORES = [
  { codigo: "t001", nombre: "Temperatura", unidad: "ºC", min: -50, max: 100, desde: -10, hasta: 50, paso: 0.5, bajo: 8, alto: 35, normal: 22, alerta: 40 },
  { codigo: "h001", nombre: "Humedad del suelo", unidad: "%", min: 0, max: 100, desde: 0, hasta: 100, paso: 1, bajo: 25, alto: 60, normal: 40, alerta: 15 },
  { codigo: "l001", nombre: "Luminosidad", unidad: "klx", min: 0, max: 200, desde: 0, hasta: 150, paso: 1, bajo: null, alto: 100, normal: 60, alerta: 120 },
  { codigo: "a001", nombre: "Humedad ambiente", unidad: "%", min: 0, max: 100, desde: 0, hasta: 100, paso: 1, bajo: 30, alto: 85, normal: 55, alerta: 20 },
  { codigo: "d001", nombre: "Nivel del depósito", unidad: "%", min: 0, max: 100, desde: 0, hasta: 100, paso: 1, bajo: 20, alto: null, normal: 70, alerta: 10 },
];

// Espera mínima entre dos envíos del mismo sensor: la API guarda la hora al segundo y una segunda lectura en el
// mismo segundo se descarta como repetida.
export const ESPERA_MS = 1000;

/** La dirección del servidor como la escribe quien usa la app → `http://host:puerto` sin barra final, o "". */
export function normalizarBase(texto) {
  let t = String(texto ?? "").trim();
  if (!t) return "";
  if (!/^https?:\/\//i.test(t)) t = "http://" + t;
  try {
    const u = new URL(t);
    if (!u.hostname) return "";
    return u.origin;
  } catch {
    return "";
  }
}

/** Dirección de ingesta de un sensor. */
export function urlIngesta(base, codigo) {
  return `${base}/api/sensors/${encodeURIComponent(codigo)}/data`;
}

/** Lee un número escrito a mano (admite coma decimal). Devuelve NaN si no lo es. */
export function leerNumero(texto) {
  const t = String(texto ?? "").trim().replace(",", ".");
  if (t === "" || !/^[-+]?\d*\.?\d+$/.test(t)) return NaN;
  return Number(t);
}

/** ¿Vale este valor para el sensor? `{ok: true, valor}` o `{ok: false, error}`. */
export function validarValor(sensor, entrada) {
  const valor = typeof entrada === "number" ? entrada : leerNumero(entrada);
  if (!Number.isFinite(valor)) return { ok: false, error: "Escribe un número" };
  if (valor < sensor.min || valor > sensor.max) {
    return { ok: false, error: `${sensor.nombre} va de ${sensor.min} a ${sensor.max} ${sensor.unidad}` };
  }
  return { ok: true, valor };
}

/** Dónde cae un valor respecto a los umbrales de la demo: "bajo", "alto" o "normal" (en el umbral es normal). */
export function estadoUmbral(sensor, valor) {
  if (sensor.bajo != null && valor < sensor.bajo) return "bajo";
  if (sensor.alto != null && valor > sensor.alto) return "alto";
  return "normal";
}

/** La petición HTTP completa de una lectura. No lleva `timestamp`: la API pone la hora de llegada. */
export function peticion(base, clave, sensor, valor) {
  return {
    url: urlIngesta(base, sensor.codigo),
    opciones: {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-API-Key": clave },
      body: JSON.stringify({ value: valor }),
    },
  };
}

/** ¿Ha pasado la espera mínima desde el último envío de este sensor? */
export function puedeEnviar(ultimoMs, ahoraMs, espera = ESPERA_MS) {
  return ultimoMs == null || ahoraMs - ultimoMs >= espera;
}

/** El texto de un error de la API (`detail` puede ser un texto o la lista de errores de validación). */
export function detalle(cuerpo) {
  const d = cuerpo && cuerpo.detail;
  if (typeof d === "string") return d;
  if (Array.isArray(d)) return d.map((e) => e.msg).filter(Boolean).join("; ");
  return "";
}

/** Lo que hay que enseñar tras una respuesta de la API: `{tipo: "ok" | "repetida" | "error", texto}`. */
export function describirRespuesta(status, cuerpo) {
  if (status === 200) {
    return cuerpo && cuerpo.duplicate
      ? { tipo: "repetida", texto: "Ya había una lectura en este segundo (no se guarda)" }
      : { tipo: "ok", texto: "Lectura guardada" };
  }
  if (status === 401) return { tipo: "error", texto: "La clave de ingesta no es correcta" };
  if (status === 404) return { tipo: "error", texto: "Ese sensor no existe en el servidor" };
  if (status === 422) return { tipo: "error", texto: detalle(cuerpo) || "El servidor rechaza ese valor" };
  if (status === 0) {
    return {
      tipo: "error",
      texto: "No se puede conectar con el servidor. Revisa la dirección y el puerto (con reflex run, el 8000; con Docker, "
        + "el 3000) y que el servidor tenga esta página en DEMETER_CORS_ORIGINS",
    };
  }
  return { tipo: "error", texto: `Error ${status} del servidor` };
}

/** Un número para enseñar: coma decimal y sin ceros de más. */
export function formatear(valor, unidad = "") {
  const t = String(Math.round(valor * 10) / 10).replace(".", ",");
  return unidad ? `${t} ${unidad}` : t;
}

// ---------------------------------------------------------------- modo automático
// El valor que se manda cada segundo sigue al del deslizador (el «objetivo») poco a poco, con una onda lenta y algo de
// ruido encima: una curva creíble en las gráficas, y no saltos de 5 a 95. Todo es puro: el azar entra como parámetro.

/** Lo que el valor puede acercarse al objetivo en un segundo, como fracción del recorrido del deslizador. */
export const PASO_MAX = 0.08;
/** Altura de la onda lenta, como fracción del recorrido. */
export const ONDA = 0.015;
/** Lo que dura una vuelta de la onda, en segundos. */
export const PERIODO_S = 90;
/** El ruido, como fracción de la altura de la onda. */
export const RUIDO = 0.35;

/** Un valor dentro del rango físico del sensor. */
export function limitar(sensor, valor) {
  return Math.min(sensor.max, Math.max(sensor.min, valor));
}

/** Da un paso desde `actual` hacia `objetivo` sin pasarse (como mucho `maxPaso`). */
export function acercar(actual, objetivo, maxPaso) {
  const d = objetivo - actual;
  return Math.abs(d) <= maxPaso ? objetivo : actual + Math.sign(d) * maxPaso;
}

/** Un número distinto por sensor (entre 0 y 2π) para que las ondas de los sensores no vayan a la vez. */
export function fase(codigo) {
  let h = 0;
  for (const c of String(codigo)) h = (h * 31 + c.charCodeAt(0)) % 628;
  return h / 100;
}

/**
 * El siguiente valor automático de un sensor.
 * @param actual    el valor suavizado del segundo anterior (sin onda ni ruido)
 * @param objetivo  el del deslizador
 * @param segundos  lo que lleva activado el modo automático
 * @param ruido     un número entre -1 y 1 (en la app, aleatorio)
 * @returns `{suavizado, emitido}`: `suavizado` se guarda para el siguiente paso; `emitido` es lo que se manda.
 */
export function valorAutomatico(sensor, actual, objetivo, segundos, ruido) {
  const recorrido = sensor.hasta - sensor.desde;
  const suavizado = acercar(actual, objetivo, recorrido * PASO_MAX);
  const altura = recorrido * ONDA;
  const onda = altura * Math.sin((2 * Math.PI * segundos) / PERIODO_S + fase(sensor.codigo));
  const bruto = suavizado + onda + ruido * altura * RUIDO;
  return { suavizado, emitido: Math.round(limitar(sensor, bruto) * 10) / 10 };
}
