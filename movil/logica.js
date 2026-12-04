// Lógica pura de la app del móvil: sin DOM, para poder probarla con Node (pruebas/test_logica.mjs).
// La app solo habla con la API de Demeter por HTTP: POST /api/sensors/{codigo}/data con la cabecera X-API-Key.

// Qué fincas y sensores hay lo dice el servidor (GET /api/ingest/sensors): la app no lleva códigos escritos, así que
// manda solo a los sensores que tiene cada finca, también a los que se den de alta desde el editor.
//
// De cada TIPO de sensor se sabe lo que no cambia: el rango físico que acepta la API (fuera de él, 422), el recorrido del
// deslizador y un valor normal por defecto. Los umbrales de alerta, en cambio, son de cada sensor y los trae la API.
const TIPOS = {
  temperatura: { orden: 0, nombre: "Temperatura", min: -50, max: 100, desde: -10, hasta: 50, paso: 0.5, normal: 22 },
  humedad_suelo: { orden: 1, nombre: "Humedad del suelo", min: 0, max: 100, desde: 0, hasta: 100, paso: 1, normal: 40 },
  humedad_ambiente: { orden: 2, nombre: "Humedad ambiente", min: 0, max: 100, desde: 0, hasta: 100, paso: 1, normal: 55 },
  luminosidad: { orden: 3, nombre: "Luminosidad", min: 0, max: 200, desde: 0, hasta: 150, paso: 1, normal: 60 },
  nivel_deposito: { orden: 4, nombre: "Nivel del depósito", min: 0, max: 100, desde: 0, hasta: 100, paso: 1, normal: 70 },
};
// Un tipo que esta app no conoce (uno nuevo del servidor): un rango prudente en vez de romperse.
const TIPO_DESCONOCIDO = { orden: 9, nombre: "Sensor", min: 0, max: 100, desde: 0, hasta: 100, paso: 1, normal: 50 };

const redondear = (valor, paso) => Math.round(valor / paso) * paso;

/** El sensor tal como lo usa la app, a partir de uno de la API (`{id, type, unit, description, threshold_low, threshold_high}`).
 *  `normal` es un valor dentro de los umbrales y `alerta` uno que los rompe (lo que ponen los botones rápidos). */
export function sensorDesdeApi(api) {
  const tipo = TIPOS[api.type] ?? TIPO_DESCONOCIDO;
  const bajo = api.threshold_low ?? null;
  const alto = api.threshold_high ?? null;
  const { min, max, paso } = tipo;
  const limitar = (v) => Math.min(max, Math.max(min, redondear(v, paso)));

  let normal = tipo.normal;
  if (bajo !== null && alto !== null) normal = (bajo + alto) / 2;
  else if (alto !== null) normal = Math.min(normal, alto * 0.8);
  else if (bajo !== null) normal = Math.max(normal, bajo * 2);
  normal = limitar(normal);

  let alerta = normal; // sin umbrales no hay forma de provocar una alerta
  if (bajo !== null) alerta = limitar(Math.min(bajo - paso, alto !== null ? bajo - 0.15 * (alto - bajo) : bajo * 0.5));
  else if (alto !== null) alerta = limitar(Math.max(alto + paso, alto * 1.2));

  return {
    codigo: api.id, tipo: api.type, nombre: tipo.nombre, descripcion: api.description ?? "", unidad: api.unit,
    min, max, paso, bajo, alto, normal, alerta,
    desde: Math.min(tipo.desde, alerta, normal), hasta: Math.max(tipo.hasta, alerta, normal),
  };
}

/** Lo que devuelve la API → una lista de fincas con sus sensores, en un orden estable (por tipo y por código). */
export function fincasDesdeApi(catalogo) {
  return (catalogo?.parcels ?? []).map((p) => ({
    id: p.id, nombre: p.name, lugar: p.location ?? "", cultivo: p.crop ?? "",
    sensores: (p.sensors ?? []).map(sensorDesdeApi)
      .sort((a, b) => (TIPOS[a.tipo]?.orden ?? 9) - (TIPOS[b.tipo]?.orden ?? 9) || a.codigo.localeCompare(b.codigo)),
  }));
}

/** Los sensores de la selección: una finca (su id) o `"todas"`. Cada uno lleva la finca a la que pertenece. */
export function sensoresDe(fincas, seleccion) {
  const elegidas = seleccion === "todas" ? fincas : fincas.filter((f) => String(f.id) === String(seleccion));
  return elegidas.flatMap((f) => f.sensores.map((s) => ({ ...s, finca: f.nombre, fincaId: f.id })));
}

/** El texto de cada opción del selector: «Finca La Costa · 5 sensores». */
export function etiquetaFinca(finca) {
  const n = finca.sensores.length;
  return `${finca.nombre} · ${n} ${n === 1 ? "sensor" : "sensores"}`;
}

/** La selección que vale: la guardada si sigue existiendo; si no, la primera finca (o «todas» si no hay ninguna). */
export function seleccionValida(fincas, guardada) {
  if (guardada === "todas" && fincas.length > 1) return "todas";
  const existe = fincas.some((f) => String(f.id) === String(guardada));
  return existe ? String(guardada) : fincas.length ? String(fincas[0].id) : "todas";
}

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
    // Se conserva la ruta si el servidor cuelga de una subcarpeta (https://host/sites/demeter); «/api» sobra.
    const ruta = u.pathname.replace(/\/+$/, "").replace(/\/api$/i, "");
    return u.origin + ruta;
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
