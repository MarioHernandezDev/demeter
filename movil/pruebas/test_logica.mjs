// node movil/pruebas/test_logica.mjs
import assert from "node:assert/strict";
import {
  sensorDesdeApi, fincasDesdeApi, sensoresDe, etiquetaFinca, seleccionValida, ESPERA_MS, normalizarBase, urlIngesta, leerNumero, validarValor, estadoUmbral, peticion,
  puedeEnviar, detalle, describirRespuesta, formatear,
  PASO_MAX, ONDA, RUIDO, limitar, acercar, fase, valorAutomatico,
} from "../logica.js";

// Lo que devuelve GET /api/ingest/sensors con el seed (La Costa y la Vega) y una finca creada desde el editor (Los Cerros).
const s = (id, type, unit, threshold_low, threshold_high, description = "") => ({ id, type, unit, description, threshold_low, threshold_high });
const CATALOGO = {
  parcels: [
    { id: 1, name: "Finca La Costa", location: "Carchuna, Motril", crop: "aguacate", sensors: [
      s("d001", "nivel_deposito", "%", 20, null, "Balsa norte"), s("a001", "humedad_ambiente", "%", 30, 85),
      s("t001", "temperatura", "ºC", 8, 35), s("l001", "luminosidad", "klx", null, 100), s("h001", "humedad_suelo", "%", 25, 60, "Bancal 3") ] },
    { id: 3, name: "Vega de Motril", location: "Motril", crop: "tomate", sensors: [
      s("t003", "temperatura", "ºC", 8, 35), s("h003", "humedad_suelo", "%", 25, 60), s("a003", "humedad_ambiente", "%", 30, 85), s("d003", "nivel_deposito", "%", 20, null) ] },
    { id: 4, name: "Finca Los Cerros", location: "Salobreña", crop: "aguacate", sensors: [
      s("h004", "humedad_suelo", "%", 25, 60), s("h005", "humedad_suelo", "%", 25, 60), s("t004", "temperatura", "ºC", 5, 38),
      s("a004", "humedad_ambiente", "%", 30, 90), s("d004", "nivel_deposito", "%", 20, null) ] },
  ],
};
const FINCAS = fincasDesdeApi(CATALOGO);
const SENSORES = FINCAS.flatMap((f) => f.sensores);
const por = (codigo) => SENSORES.find((x) => x.codigo === codigo);
let n = 0;
const prueba = (nombre, f) => { f(); n += 1; };

prueba("los cinco sensores de la Finca La Costa, con su rango y su valor normal dentro del rango", () => {
  assert.equal(SENSORES.length, 14);
  for (const s of SENSORES) {
    assert.ok(s.min < s.max && s.desde >= s.min && s.hasta <= s.max, s.codigo);
    assert.ok(validarValor(s, s.normal).ok, `${s.codigo} normal`);
    assert.ok(validarValor(s, s.alerta).ok, `${s.codigo} alerta`);
    assert.equal(estadoUmbral(s, s.normal), "normal", `${s.codigo}: el valor normal no abre alerta`);
    assert.notEqual(estadoUmbral(s, s.alerta), "normal", `${s.codigo}: el valor de alerta sí la abre`);
  }
});

prueba("la dirección del servidor se normaliza", () => {
  assert.equal(normalizarBase("10.42.0.1:3000"), "http://10.42.0.1:3000");
  assert.equal(normalizarBase("  http://10.42.0.1:3000/  "), "http://10.42.0.1:3000");
  assert.equal(normalizarBase("https://demeter.example/api"), "https://demeter.example");
  assert.equal(normalizarBase("https://demeter.example/sites/demeter"), "https://demeter.example/sites/demeter"); // subcarpeta
  assert.equal(normalizarBase("https://demeter.example/sites/demeter/api/"), "https://demeter.example/sites/demeter");
  assert.equal(normalizarBase(""), "");
  assert.equal(normalizarBase(null), "");
  assert.equal(normalizarBase("http://"), "");
});

prueba("la dirección de ingesta", () => {
  assert.equal(urlIngesta("http://10.42.0.1:3000", "h001"), "http://10.42.0.1:3000/api/sensors/h001/data");
  assert.equal(urlIngesta("http://x", "a/b"), "http://x/api/sensors/a%2Fb/data"); // un código raro no rompe la ruta
});

prueba("se leen números con coma o punto y se rechaza lo demás", () => {
  assert.equal(leerNumero("23,5"), 23.5);
  assert.equal(leerNumero(" -4 "), -4);
  assert.equal(leerNumero(".5"), 0.5);
  for (const malo of ["", "  ", "abc", "1.2.3", "1e3", "--1", null, undefined]) assert.ok(Number.isNaN(leerNumero(malo)), String(malo));
});

prueba("el rango físico es el de la API", () => {
  const t = por("t001");
  assert.deepEqual(validarValor(t, "23,4"), { ok: true, valor: 23.4 });
  assert.deepEqual(validarValor(t, -50), { ok: true, valor: -50 }); // los extremos valen
  assert.deepEqual(validarValor(t, 100), { ok: true, valor: 100 });
  assert.equal(validarValor(t, 100.1).ok, false);
  assert.equal(validarValor(t, -50.1).ok, false);
  assert.match(validarValor(t, 150).error, /Temperatura va de -50 a 100 ºC/);
  assert.equal(validarValor(por("h001"), 101).ok, false);
  assert.equal(validarValor(por("l001"), 200).ok, true);
  assert.equal(validarValor(por("l001"), 201).ok, false);
  assert.equal(validarValor(t, "hola").error, "Escribe un número");
  assert.equal(validarValor(t, NaN).ok, false);
});

prueba("el umbral justo es normal; fuera es alerta, con uno o dos umbrales", () => {
  const h = por("h001"); // 25 a 60
  assert.equal(estadoUmbral(h, 25), "normal");
  assert.equal(estadoUmbral(h, 60), "normal");
  assert.equal(estadoUmbral(h, 24.9), "bajo");
  assert.equal(estadoUmbral(h, 60.1), "alto");
  assert.equal(estadoUmbral(por("l001"), 0), "normal"); // solo umbral alto
  assert.equal(estadoUmbral(por("l001"), 101), "alto");
  assert.equal(estadoUmbral(por("d001"), 200), "normal"); // solo umbral bajo
  assert.equal(estadoUmbral(por("d001"), 19), "bajo");
});

prueba("la petición lleva la clave en la cabecera y el valor sin hora", () => {
  const p = peticion("http://10.42.0.1:3000", "mi-clave", por("h001"), 31.5);
  assert.equal(p.url, "http://10.42.0.1:3000/api/sensors/h001/data");
  assert.equal(p.opciones.method, "POST");
  assert.equal(p.opciones.headers["X-API-Key"], "mi-clave");
  assert.equal(p.opciones.headers["Content-Type"], "application/json");
  assert.deepEqual(JSON.parse(p.opciones.body), { value: 31.5 }); // sin `timestamp`
});

prueba("un sensor no se envía más de una vez por segundo", () => {
  assert.equal(ESPERA_MS, 1000);
  assert.equal(puedeEnviar(null, 5000), true);
  assert.equal(puedeEnviar(5000, 5999), false);
  assert.equal(puedeEnviar(5000, 6000), true);
});

prueba("los errores de la API se leen como texto", () => {
  assert.equal(detalle({ detail: "Sensor no encontrado" }), "Sensor no encontrado");
  assert.equal(detalle({ detail: [{ msg: "Input should be a valid number" }, { msg: "otra" }] }), "Input should be a valid number; otra");
  assert.equal(detalle({}), "");
  assert.equal(detalle(null), "");
});

prueba("lo que se enseña tras cada respuesta", () => {
  assert.equal(describirRespuesta(200, { stored: true, duplicate: false }).tipo, "ok");
  assert.equal(describirRespuesta(200, { stored: false, duplicate: true }).tipo, "repetida");
  assert.match(describirRespuesta(401, {}).texto, /clave/);
  assert.match(describirRespuesta(404, {}).texto, /no existe/);
  assert.equal(describirRespuesta(422, { detail: "valor fuera de rango" }).texto, "valor fuera de rango");
  assert.match(describirRespuesta(422, {}).texto, /rechaza/);
  assert.match(describirRespuesta(0, null).texto, /conectar/);
  assert.equal(describirRespuesta(500, {}).texto, "Error 500 del servidor");
  for (const s of [401, 404, 422, 0, 500]) assert.equal(describirRespuesta(s, {}).tipo, "error");
});

prueba("los números se enseñan con coma y un decimal", () => {
  assert.equal(formatear(23.45, "ºC"), "23,5 ºC");
  assert.equal(formatear(40), "40");
  assert.equal(formatear(-4.04, "ºC"), "-4 ºC");
});

prueba("modo automático: el valor se acerca al objetivo poco a poco y sin pasarse", () => {
  assert.equal(acercar(22, 40, 4.8), 26.8);
  assert.equal(acercar(38, 40, 4.8), 40); // si ya está cerca, llega
  assert.equal(acercar(40, 22, 4.8), 35.2);
  assert.equal(acercar(30, 30, 4.8), 30);
  const t = por("t001"); // recorrido de -10 a 50: 60 · 0,08 = 4,8 por segundo
  let v = 22;
  let segundos = 0;
  while (v !== 40) { v = valorAutomatico(t, v, 40, segundos, 0).suavizado; segundos += 1; assert.ok(segundos < 20); }
  assert.equal(segundos, 4); // de 22 a 40 en 4 pasos de 4,8
});

prueba("modo automático: la onda y el ruido son pequeños y el valor nunca sale del rango físico", () => {
  for (const s of SENSORES) {
    const altura = (s.hasta - s.desde) * ONDA;
    for (const segundos of [0, 7, 30, 61, 89]) {
      for (const ruido of [-1, 0, 1]) {
        const { suavizado, emitido } = valorAutomatico(s, s.normal, s.normal, segundos, ruido);
        assert.equal(suavizado, s.normal);
        assert.ok(Math.abs(emitido - s.normal) <= altura * (1 + RUIDO) + 0.05, `${s.codigo} ${segundos} ${ruido}`);
        assert.ok(validarValor(s, emitido).ok, `${s.codigo} rango`);
      }
    }
  }
  const t = por("t001"); // en el extremo del rango se recorta
  assert.ok(valorAutomatico(t, 100, 100, 10, 1).emitido <= 100);
  assert.ok(valorAutomatico(t, -50, -50, 10, -1).emitido >= -50);
  assert.equal(limitar(t, 130), 100);
  assert.equal(limitar(t, -80), -50);
});

prueba("modo automático: un valor normal sigue siendo normal y uno de alerta sigue siendo alerta", () => {
  for (const s of SENSORES) {
    for (const segundos of [0, 20, 45, 70]) {
      for (const ruido of [-1, 1]) {
        assert.equal(estadoUmbral(s, valorAutomatico(s, s.normal, s.normal, segundos, ruido).emitido), "normal", `${s.codigo} normal`);
        const e = estadoUmbral(s, valorAutomatico(s, s.alerta, s.alerta, segundos, ruido).emitido);
        assert.equal(e, estadoUmbral(s, s.alerta), `${s.codigo} alerta`);
      }
    }
  }
});

prueba("modo automático: el valor lleva un decimal, es determinista y cada sensor tiene su fase", () => {
  const h = por("h001");
  const a = valorAutomatico(h, 40, 40, 12, 0.3);
  assert.deepEqual(a, valorAutomatico(h, 40, 40, 12, 0.3));
  assert.equal(a.emitido, Math.round(a.emitido * 10) / 10);
  assert.ok(PASO_MAX > 0 && PASO_MAX < 0.2);
  const fases = new Set(SENSORES.map((s) => fase(s.codigo)));
  assert.equal(fases.size, SENSORES.length);
  for (const f of fases) assert.ok(f >= 0 && f < 6.29);
});

prueba("descubrir fincas: cada finca trae solo sus sensores, en un orden estable (por tipo y código)", () => {
  assert.deepEqual(FINCAS.map((f) => f.nombre), ["Finca La Costa", "Vega de Motril", "Finca Los Cerros"]);
  assert.deepEqual(FINCAS[0].sensores.map((x) => x.codigo), ["t001", "h001", "a001", "l001", "d001"]);
  assert.deepEqual(FINCAS[2].sensores.map((x) => x.codigo), ["t004", "h004", "h005", "a004", "d004"]);
  assert.ok(!FINCAS[2].sensores.some((x) => x.tipo === "luminosidad")); // Los Cerros no tiene luminosidad: no se le manda
  assert.ok(!FINCAS[1].sensores.some((x) => x.tipo === "luminosidad"));
  assert.deepEqual(fincasDesdeApi({}), []);
  assert.deepEqual(fincasDesdeApi(null), []);
  assert.deepEqual(fincasDesdeApi({ parcels: [{ id: 9, name: "Sin sensores" }] })[0].sensores, []);
});

prueba("descubrir fincas: los umbrales de cada sensor son los que trae la API, no unos escritos en la app", () => {
  assert.equal(por("t001").bajo, 8);
  assert.equal(por("t004").bajo, 5); // el sensor de una finca del editor tiene los umbrales del catálogo, distintos del seed
  assert.equal(por("t004").alto, 38);
  assert.equal(por("a004").alto, 90);
  assert.equal(por("l001").bajo, null);
  assert.equal(por("d004").alto, null);
  assert.equal(por("h001").descripcion, "Bancal 3");
});

prueba("el valor normal y el de alerta salen de los umbrales de cada sensor", () => {
  assert.equal(por("h001").normal, 43); // el punto medio de 25 y 60 (42,5), redondeado al paso del deslizador
  assert.ok(por("t004").normal > 5 && por("t004").normal < 38);
  assert.ok(por("t004").alerta < 5 && por("t004").alerta >= -50); // una helada
  assert.ok(por("h004").alerta < 25);
  assert.ok(por("l001").alerta > 100 && por("l001").alerta <= 200); // solo umbral alto: se pasa de él
  assert.ok(por("d004").alerta < 20 && por("d004").alerta >= 0); // solo umbral bajo: se queda por debajo
  // un sensor sin ningún umbral no tiene forma de provocar una alerta: el botón no cambia nada
  const libre = sensorDesdeApi({ id: "x1", type: "temperatura", unit: "ºC", threshold_low: null, threshold_high: null });
  assert.equal(libre.alerta, libre.normal);
  assert.equal(estadoUmbral(libre, libre.alerta), "normal");
});

prueba("un tipo que la app no conoce no la rompe", () => {
  const raro = sensorDesdeApi({ id: "p001", type: "presion", unit: "hPa", threshold_low: null, threshold_high: null });
  assert.equal(raro.codigo, "p001");
  assert.ok(raro.min < raro.max && validarValor(raro, raro.normal).ok);
});

prueba("elegir finca o todas: los sensores de la selección llevan su finca", () => {
  assert.deepEqual(sensoresDe(FINCAS, "4").map((x) => x.codigo), ["t004", "h004", "h005", "a004", "d004"]);
  assert.ok(sensoresDe(FINCAS, "4").every((x) => x.finca === "Finca Los Cerros" && x.fincaId === 4));
  assert.equal(sensoresDe(FINCAS, 1).length, 5); // vale el número y el texto
  assert.equal(sensoresDe(FINCAS, "todas").length, 14);
  assert.deepEqual(sensoresDe(FINCAS, "99"), []);
  assert.deepEqual(sensoresDe([], "todas"), []);
  // un código no se repite entre fincas, así que mandar a todas no manda dos veces al mismo sensor
  const todos = sensoresDe(FINCAS, "todas").map((x) => x.codigo);
  assert.equal(new Set(todos).size, todos.length);
});

prueba("el selector: etiquetas y la selección que vale", () => {
  assert.equal(etiquetaFinca(FINCAS[0]), "Finca La Costa · 5 sensores");
  assert.equal(etiquetaFinca({ nombre: "Una", sensores: [1] }), "Una · 1 sensor");
  assert.equal(seleccionValida(FINCAS, "4"), "4");
  assert.equal(seleccionValida(FINCAS, "todas"), "todas");
  assert.equal(seleccionValida(FINCAS, "99"), "1"); // la finca guardada ya no existe: la primera
  assert.equal(seleccionValida(FINCAS, null), "1");
  assert.equal(seleccionValida([], "4"), "todas");
  assert.equal(seleccionValida([FINCAS[0]], "todas"), "1"); // con una sola finca, «todas» no tiene sentido
});

console.log(`${n} pruebas de la app del móvil correctas`);
