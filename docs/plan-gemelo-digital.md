# Plan: el gemelo digital entra en la web

> Rama `feature/gemelo-digital` (sale de `main`).
> Punto de partida: la demo de `demo/gemelo/` (servidor propio en el puerto 8765, Leaflet + three.js) funciona bien:
> dibujar el terreno → generar plano → detectar bancales → corregir → ajustar al relieve → ver en 3D → guardar como ejemplo.
> Objetivo: llevar todo ese flujo a la app como el asistente de **«+ Añadir parcela»** en `/parcelas`, con un editor
> intuitivo y bonito, y dejar preparado que **en el futuro se pueda entrenar el detector desde la propia app**.

---

## 1. Qué tenemos y qué falta

| Pieza | Estado | Dónde |
|---|---|---|
| Botón «+ Añadir parcela» | Existe pero **desactivado** (falta el endpoint) | `demeter/pages/parcelas.py:99` |
| Esquema `ParcelCreate` (contorno → centro y m² en servidor) | Hecho | `demeter/api/schemas.py:122` |
| Endpoint `POST /api/parcels` | **Falta** | `demeter/api/routes.py` |
| Terreno: `zones`, `terrain_elements`, `tanks` + `GET /terrain`, `POST zones/elements` | Hecho | `demeter/models/terreno.py`, `routes.py:884` |
| Detección de muros (visión + MDT) | Hecho, en la demo | `demo/gemelo/bancales_cv.py`, `modelo.py` |
| Imán «Ajustar al relieve» (MDT02) | Hecho, opcional (necesita los `.tif`) | `demo/gemelo/relieve.py`, `mdt_fino.py` |
| Guardar ejemplo / evaluar / entrenar | Hecho como scripts | `dataset_io.py`, `evaluar.py`, `entrenar*.py` |
| Editor 3D (malla, alturas, textura ortofoto) | Hecho, en un HTML de 660 líneas | `demo/gemelo/index.html` |
| Mapa con MapLibre + three en la app | Hecho (patrón de componente React local) | `assets/parcelas/mapa.jsx`, `components/mapa_parcelas.py` |

**Conclusión:** el algoritmo está; lo que hay que construir es (a) mover el motor a un paquete de la app con su API,
(b) un editor nuevo en React con la estética de Demeter y (c) el guardado en la base de datos.

---

## 2. Experiencia de usuario: asistente «Añadir parcela»

Pulsar **«+ Añadir parcela»** abre `/parcelas/nueva`: pantalla completa con el mapa de fondo, una barra de pasos arriba
y un panel flotante (lateral en escritorio, hoja inferior deslizable en móvil). Se puede salir en cualquier momento:
el borrador se guarda en el navegador y al volver se ofrece «Continuar donde lo dejaste».

```
 ① Ubicar  ──  ② Contorno  ──  ③ Datos  ──  ④ Bancales  ──  ⑤ Gemelo 3D  ──  ⑥ Listo
```

### ① Ubicar
- Buscador de municipio / paraje / coordenadas, botón «Mi ubicación».
- Fondo ortofoto PNOA por defecto; capa opcional «Lindes del Catastro».
- Texto guía corto: «Acerca el mapa hasta ver tus árboles».

### ② Contorno
- Clic para poner vértices; doble clic o clic en el primero para cerrar. Vértices arrastrables, clic en el punto medio
  de un lado para añadir uno, tecla Supr para quitarlo.
- Superficie en vivo (`1,82 ha`) y aviso suave si pasa del límite del detector (~450 m de lado).
- *(Futuro)* «Usar la linde del Catastro»: clic en la parcela catastral y se copia el contorno.

### ③ Datos
- Nombre, paraje/municipio (prerrellenado por geocodificación inversa si hay), cultivo (chips: aguacate, mango,
  chirimoya, olivo, otro…).
- Al pulsar **Siguiente** se crea la parcela (`POST /api/parcels`) — así, aunque el usuario lo deje aquí, la finca ya
  existe y aparece en el mapa. Lo del terreno es opcional y se puede retomar desde el panel de la parcela.

### ④ Bancales (el corazón del editor)
- Botón grande **«✨ Detectar bancales»** con progreso con pasos reales («Descargando ortofoto… Leyendo el relieve…
  Buscando muros…»), porque tarda 5–10 s.
- Los muros aparecen dibujándose con una animación corta. Color por confianza: verde = seguro, ámbar discontinuo =
  dudoso (revísalo). Contador «23 muros · 4 por revisar» que lleva de uno dudoso al siguiente.
- **Barra de herramientas vertical** con iconos y atajos: Seleccionar (V), Dibujar muro (D, curva suave Catmull-Rom),
  Borrar (B), Imán al relieve (M, solo si hay MDT02 en la zona; si no, se oculta), Deshacer/Rehacer (Ctrl+Z / Ctrl+Y).
- Clic en un muro → se resalta y sale un mini menú: borrar, altura ±10 cm, «ajustar este muro al relieve».
- Opción «Empezar sin detección» para quien prefiera dibujar a mano o tenga una parcela llana.

### ⑤ Gemelo 3D
- Vista dividida 2D | 3D (o conmutador en móvil). Transición animada de plano a relieve al entrar.
- Textura ortofoto / color por bancal; órbita, zoom, botón «vista inicial».
- Editar alturas de cada bancal (clic en el bancal en 3D o en el plano), con «Volver a automático».
- Respeta modo oscuro y `prefers-reduced-motion` (sin animaciones, cámara fija).

### ⑥ Listo
- Resumen: superficie, nº de bancales, desnivel total. Botón «Ver mi parcela» → `/dashboard?parcela=ID`.
- Casilla (desmarcada por defecto): **«Usar mis correcciones para mejorar el detector»** — ver §5.

### Principios de diseño
- Reutilizar los tokens de tema existentes (`assets/proto/tema.css`, `assets/parcelas/parcelas.css`): verde Demeter,
  tipografía y radios de la app; nada de estilos propios de la demo.
- Una acción principal por paso, siempre en el mismo sitio (abajo a la derecha del panel).
- Ayuda contextual mínima: un consejo por paso, descartable, y un «?» con los atajos.
- Accesible: todo usable con teclado, foco visible, textos de estado con `role="status"`, contraste AA en ambos temas.
- Estados vacíos y de error con lenguaje de agricultor: «El servicio de mapas del IGN no responde; reintentando…».

---

## 3. Arquitectura

### 3.1 Motor: paquete `demeter/gemelo/`
Mover (no copiar) desde `demo/gemelo/` los módulos de cálculo:

```
demeter/gemelo/
  __init__.py
  ign.py          # descarga ortofoto (WMS + respaldo WMTS) y MDT (WCS), con caché en disco
  deteccion.py    # ← bancales_cv.py (detectar)
  modelo.py       # ← modelo.py (clasificador; carga el modelo activo por versión)
  relieve.py      # ← relieve.py + mdt_fino.py (capa de escalones, imán)
  dataset.py      # ← dataset_io.py (guardar ejemplo)
  regiones.py     # muros + contorno → polígonos de bancal y alturas (hoy está en JS, rebuild())
```

- `demo/gemelo/server.py` pasa a importar de `demeter.gemelo` para que la demo siga funcionando igual mientras dure la
  transición. Los scripts `evaluar.py` / `entrenar*.py` se quedan en `demo/gemelo/` (herramientas de laboratorio)
  importando el paquete.
- `regiones.py` en Python: así el servidor puede calcular y guardar los bancales, y los tests los cubren.
- Dependencias nuevas en `requirements.txt`: `numpy`, `scipy`, `pillow` (y `scikit-learn` + `joblib` solo si se
  activa el modelo entrenado). Revisar el tamaño de la imagen Docker.

### 3.2 API: `/api/gemelo/*` (router nuevo, `demeter/api/gemelo.py`)

| Método y ruta | Quién | Qué hace |
|---|---|---|
| `POST /api/parcels` | editor | Crea la parcela (`ParcelCreate`). **Requisito previo**, va primero |
| `GET /api/gemelo/ortho?bbox=&w=&h=` | autenticado | JPEG de la ortofoto (con caché) |
| `GET /api/gemelo/mdt?bbox=` | autenticado | Rejilla de alturas para la malla 3D (binario `Float32`) |
| `GET /api/gemelo/relieve?s=&w=&n=&e=` | autenticado | PNG de escalones; 404 si no hay MDT02 → la UI oculta el imán |
| `GET /api/gemelo/capacidades?bbox=` | autenticado | `{mdt02: bool, modelo: "v3"}` para encender/apagar herramientas |
| `POST /api/gemelo/detectar` | editor | `{bbox, poly}` → `{muros:[{pts, conf}], segundos, modelo}` |
| `POST /api/gemelo/ajustar` | editor | Imán de muros al escalón real |
| `PUT /api/parcels/{id}/terreno` | editor | Guarda de golpe muros + bancales + alturas (reemplaza lo anterior) |
| `POST /api/gemelo/ejemplos` | editor, con consentimiento | Guarda el ejemplo etiquetado (§5) |

- Todo en EPSG:25830 internamente; la API habla GeoJSON `[lon, lat]` como el resto (`proj4` en el cliente o
  `pyproj` en servidor — decidir; ver §7).
- Límite de tamaño (~450 m de lado) validado en servidor con 422 legible.
- La detección tarda segundos: primera versión síncrona con timeout amplio; si molesta, pasar a tarea en segundo plano
  con `job_id` y progreso por el WebSocket que ya existe.
- Las imágenes (`ortho`, `relieve`) se piden con `fetch` + cabecera de autorización y se convierten en `blob:` URL,
  para no exponer el token en la URL.

### 3.3 Datos: cómo se guarda el gemelo
Reutilizar `terrain_elements` (decisión 17: una tabla, GeoJSON en texto):

| `type` | Geometría | `height_m` | Notas |
|---|---|---|---|
| `wall` *(nuevo)* | LineString | altura del muro | La «verdad» que edita el usuario |
| `terrace` | Polygon | cota media de la plataforma | Derivado de muros + contorno en `regiones.py` |

- Añadir `wall` a los tipos válidos en `ElementCreate` y en `docs/modelo-datos.md`.
- Opcional: columna `source` (`auto` | `manual` | `ajustado`) y `confidence` para medir cuánto corrige la gente.
  Requiere migración Alembic → consultarlo con David (BD).

### 3.4 Frontend: componente `EditorGemelo`
- `assets/gemelo/editor.jsx` + `demeter/components/editor_gemelo.py`, mismo patrón que `MapaParcelas` y `Cabina3D`.
- **MapLibre GL** (ya es dependencia) en lugar de Leaflet, para que el mapa se vea igual que en `/parcelas`.
  Dibujo de polígonos y líneas hecho a mano sobre capas GeoJSON (sin añadir plugins pesados).
- **three@0.160.0** (ya es dependencia) para la vista 3D; portar `buildMesh/updateMesh/setRegionHeight` de la demo.
- Partir el componente en módulos: `mapa2d.js`, `herramientas.js`, `historial.js` (deshacer/rehacer), `vista3d.js`,
  `api.js`. El estado del editor vive en el componente (muchas interacciones por segundo); Reflex solo recibe los
  eventos importantes (`on_paso`, `on_guardar`, `on_error`).
- Página `demeter/pages/parcela_nueva.py` + `demeter/state/parcela_nueva.py` (paso actual, datos del formulario,
  llamadas a la API con el token del usuario como en `state/parcelas.py`).
- Activar el botón de `parcelas.py:99` → enlace a `/parcelas/nueva`, visible solo para admin y técnico.
- Desde el panel de una parcela existente: «Editar gemelo» abre el mismo editor en el paso ④ con lo guardado.

---

## 4. Fases y PRs

Cada fase es un PR pequeño contra `main` desde ramas que salen de `feature/gemelo-digital` (o directamente esta rama,
según prefiera el equipo).

| # | Entrega | Contenido | Hecho cuando… | Estado |
|---|---|---|---|---|
| 0 | Plan | Este documento | El equipo lo revisa | ✅ |
| 1 | Alta de parcela | `POST /api/parcels` + tests; botón activo; asistente con pasos ①②③ (sin terreno) | Se crea una parcela dibujando su contorno y aparece en el mapa | ✅ |
| 2 | Motor en la app | Paquete `demeter/gemelo/`, router `/api/gemelo`, caché IGN, tests con ortofoto/MDT de fixture (sin red) | `pytest` pasa offline; la demo sigue funcionando | ✅ |
| 3 | Editor de bancales | Paso ④ completo: detectar, revisar, dibujar, borrar, imán, deshacer | Corregir una parcela real en < 5 min sin leer instrucciones | ✅ |
| 4 | Gemelo 3D y guardado | Paso ⑤⑥, `regiones.py`, `PUT /terreno`, «Editar gemelo» desde el panel | Se guarda, se recarga y se ve igual | ✅ |
| 5 | Base para entrenar | Consentimiento, `POST /ejemplos`, registro de versiones del modelo (§5) | Cada corrección aceptada queda guardada como ejemplo | ✅ |
| 6 | Pulido | Móvil, modo oscuro, accesibilidad, rendimiento (< 3 s detección si se puede), textos | Revisión en móvil real y Lighthouse sin errores de accesibilidad |  |

### Notas de la fase 5 (hecha)

- Consentimiento por guardado: casilla «Compartir mis correcciones…» en el paso Bancales (sale si hubo detección,
  desmarcada por defecto). Con ella marcada, tras «Guardar y ver en 3D» se llama a
  `POST /api/parcels/{id}/gemelo/ejemplos` (422 sin `consentimiento: true`).
- El ejemplo se guarda con `demeter.gemelo.dataset.guardar_ejemplo` en `rutas.ejemplos()` (mismo formato que
  `demo/gemelo/dataset/`) y su índice en la tabla `gemelo_examples` (migración `f7a1c3e9d2b5`): parcela, usuario,
  fecha, carpeta, versión del modelo, muros detectados/guardados/añadidos/borrados y hectáreas. Si el IGN no
  responde se guardan igual las cifras (carpeta nula): la métrica «correcciones por hectárea» no se pierde.
- Modelos versionados: `data/gemelo/modelos/vN/modelo_rf.joblib` y el fichero `modelos/activo` con la versión
  («v3»); `/detectar` devuelve esa versión en `modelo`. Sin `activo`, todo sigue como antes.
- Borrar una parcela borra también sus ejemplos del índice (los ficheros en disco se quedan).
- Pendiente (§5.4-5): página «Detector» de admin con F1 por versión y reentrenar en segundo plano.

### Notas de la fase 4 (hecha)

- Bancales en el servidor (`demeter/gemelo/regiones.py`): el contorno se parte por los muros sobre una rejilla UTM
  de 0,5–1 m; cota de cada bancal = media del relieve real (corrige el desnivel subestimado del plan de mejora);
  altura de cada muro = salto entre los bancales que separa; polígonos simplificados.
- Guardado sin tablas nuevas: `terrain_elements` con `wall` (origen en `subtype`) y `terrace` (cota en `height_m`,
  `subtype = manual` si se fijó a mano). `PUT /api/parcels/{id}/terreno` sustituye el gemelo entero.
- Visor 3D (`assets/gemelo/vista3d.jsx`, three.js): pide la escena y la ortofoto directamente a la API con el token;
  elegir un bancal, ±10 cm, «Automática», vista inicial / planta y relieve ×2.
- «Editar gemelo» en el panel de la parcela abre el asistente en «Bancales» con lo guardado (`?editar=ID`).
- Probado con el IGN real en una finca de Motril: 57 muros → 77 bancales, 74 m de desnivel; cotas a mano que se conservan.
- Pendiente: árboles y caminos en el 3D; deshacer en el 3D; que la vista 3D sea también de solo lectura en el panel.

### Notas de la fase 3 (hecha)

- Paso «Bancales» entre «Datos» y «Listo»: detectar (con aviso de progreso), revisar, dibujar, borrar,
  deshacer/rehacer, «N por revisar», «Es correcto» e imán (si hay MDT02). Editor en `assets/gemelo/muros.jsx`.
- Los muros se guardan como **borrador en el navegador** (clave `demeter_bancales_<id>`): pasarlos a la parcela
  es la fase 4 (`PUT /terreno`), y desde ahí «Editar gemelo» podrá reabrirlos.
- Si se recarga la página en «Bancales», el contorno se recupera de la API (`GET /api/parcels/{id}`).
- Probado con el IGN real en una finca de Motril: 56 muros detectados, 3 dudosos; corrección con teclado y ratón.

### Notas de la fase 2 (hecha)

- El motor está en `demeter/gemelo/` (`deteccion`, `modelo`, `mdt_fino`, `relieve`, `dataset`) con una capa
  `servicio.py` que habla `[lon, lat]`. Los módulos de `demo/gemelo/` con los nombres antiguos son enlaces al
  paquete (`_paquete.py`): la demo y los scripts de laboratorio funcionan igual y con sus mismas carpetas.
- Carpetas configurables por variables de entorno (`demeter/gemelo/rutas.py`); por defecto todo en `data/gemelo/`
  (fuera de git). Para que la app use el MDT02 de la demo: `DEMETER_MDT02_DIR=demo/gemelo/mdt02`.
- Caché en disco de ortofoto y MDT (`data/gemelo/cache`, se poda sola por encima de 1,5 GB): una parcela ya vista
  se detecta en menos de 1 s en vez de 5–10 s.
- Pruebas sin red con un terreno sintético (`tests/gemelo_sintetico.py`), también con un GeoTIFF MDT02 sintético.
- Pendiente para fases siguientes: la primera ortofoto puede tardar ~20 s si el WMS del IGN no responde (espera
  20 s antes de pasar a las teselas WMTS); detección en segundo plano si molesta la espera.

---

## 5. Entrenar desde la app (preparado ahora, activado más adelante)

No se entrena nada en esta rama, pero se dejan las piezas para que sea solo «encender»:

1. **Recogida**: al guardar el terreno, si el usuario dio su consentimiento, se guardan los muros detectados
   (`muros_auto`) y los corregidos (`muros`), con la ortofoto y el MDT del recorte — mismo formato que
   `demo/gemelo/dataset/` hoy, para que `evaluar.py` y `entrenar.py` sirvan sin cambios.
2. **Almacenamiento**: carpeta `data/gemelo/ejemplos/` (ignorada en git) en la primera versión; más adelante,
   almacenamiento de objetos. La BD guarda solo el índice (tabla `gemelo_examples`: parcela, usuario, fecha, ruta,
   versión del modelo que detectó, nº de muros añadidos/borrados).
3. **Modelos versionados**: `data/gemelo/modelos/vN/` con `modelo.json|joblib` + `metricas.json` (F1 en el conjunto
   reservado). Un fichero `activo` dice cuál se usa; `/detectar` devuelve la versión para poder medir.
4. **Futuro — página de admin «Detector»**: gráfica F1 por versión, nº de ejemplos nuevos, botón «Reentrenar» que lanza
   `entrenar.py` en segundo plano y **solo promueve el modelo si mejora el F1**; botón «Volver a la versión anterior».
5. **Aprendizaje activo** (futuro): priorizar para revisión las parcelas con muchos muros de confianza media.

Las correcciones del agricultor son la métrica de verdad: «muros borrados + muros dibujados» por hectárea se puede
registrar desde el primer día, aunque no se entrene.

---

## 6. Riesgos

| Riesgo | Mitigación |
|---|---|
| El IGN cae o va lento (502) | Caché en disco de ortofoto y MDT por bbox; respaldo WMTS que ya existe; reintentos con mensaje claro |
| MDT02 pesa cientos de MB y no está en el repo | Es opcional: `capacidades` lo detecta y la UI oculta el imán; el detector funciona sin él |
| `scipy`/`numpy` engordan la imagen Docker | Medirlo en la fase 2; si es mucho, imagen aparte para el motor |
| Detección lenta bloquea un worker | Timeout + límite de tamaño; pasar a tarea en segundo plano si hace falta |
| Editor demasiado complejo para el usuario | Detección automática primero, corregir después; un consejo por paso; prueba con 2–3 agricultores en la fase 3 |
| Ejemplos con datos de terceros | Consentimiento explícito; PNOA/MDT son CC BY 4.0 (citar la fuente en la UI) |

---

## 7. Decisiones abiertas (para el equipo)

1. **¿Qué roles pueden añadir parcelas?** Propuesta: admin y técnico (el lector no).
2. **Muros en `terrain_elements` como `wall`**, ¿y añadimos `source`/`confidence` (migración)? → David.
3. **Proyección**: `proj4` en el navegador (como la demo) o `pyproj` en el servidor. Propuesta: servidor en UTM,
   API en `[lon, lat]`, `proj4` en el cliente solo para dibujar.
4. **Detección síncrona o en segundo plano** desde la primera versión → Alex (API).
5. **¿El paso ④/⑤ es obligatorio?** Propuesta: no; una parcela sin gemelo es válida y se completa después.
6. **Dónde viven los ejemplos y modelos** cuando haya despliegue real (disco, BD, nube).
7. **Retirar la demo** `demo/gemelo/` cuando la fase 4 esté en `main`, o mantenerla como laboratorio para entrenar.
