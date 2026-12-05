# Plan: editor completo de la finca (segunda parte del gemelo digital)

> Rama `feature/gemelo-digital`, al día con `main` (incluye el PR del gemelo y el centro de mando 3D).
> Sigue a `docs/plan-gemelo-digital.md` (fases 0–4 hechas). Numeración de fases a continuación: 5–12.

> **Estado (diciembre de 2026).** Este plan se repartió en la hoja de ruta «Editor de fincas» (#139–#147):
> fases 1–7 hechas (asistente por datos, modo manual, pantalla «Editar finca» con catálogo, riego y depósitos,
> sensores conectados, tutorial y pulido), la 3b (#147: invernaderos, muros y caminos en «Editar finca»)
> y «Cambiar el borde» de una parcela ya creada. Queda, de la fase 11 de abajo, eliminar parcelas.

**Lista pedida**

1. Advertencia en la detección de bancales y recomendación de hacerlos a mano.
2. Poner sensores a mano.
3. Poner invernaderos a mano.
4. Riegos.
5. Poner árboles.
6. Eliminar parcelas y editar el perímetro.
7. Tutorial explicado por la mascota (el aguacate Demetreo).

**Criterio para el 3D:** three.js con **modelos muy básicos y minimalistas**, hechos en código (sin ficheros
glTF ni texturas propias): formas geométricas simples, `flatShading`, una paleta corta de la marca y
`InstancedMesh` cuando hay muchos (árboles). Todos se generan en un módulo único, `assets/gemelo/modelos3d.js`,
para que el editor, el asistente y el centro de mando usen exactamente las mismas piezas.

---

## 1. Qué hay ya y qué falta

| Pieza | Hoy | Falta |
|---|---|---|
| Árboles | `terrain_elements.type = tree` (Point, cultivo en `subtype`, altura en `height_m`) | Herramienta para ponerlos, modelo 3D |
| Sensores | `sensors.latitude/longitude`; el 3D del centro de mando ya los pinta como etiquetas; `PATCH /api/sensors/{id}` | **Crear** un sensor (`POST`), ponerlo y moverlo en el mapa, modelo 3D |
| Invernaderos | Nada (las zonas `no_crop` no dicen qué son) | Tipo nuevo, herramienta y modelo 3D |
| Riego | Consejo, simulador y riegos programados en el panel; `zones` de cultivo; `tanks` con lat/lon | Dibujar sectores de riego, tuberías y depósitos; verlos en 3D |
| Parcela | `PUT /boundary` (API), dar de baja solo admin | Pantalla para editar el perímetro; eliminar desde la interfaz |
| Bancales | Detección + corrección + guardado | Avisar de que la detección es orientativa y proponer dibujar a mano |
| Mascota | `assets/proto/mascota.js` (SVG con estados de ánimo) | Tutorial guiado |

---

## 2. Idea general: el editor por capas

Hoy el asistente tiene un paso «Bancales». Pasa a ser un **editor de la finca** con una barra de capas,
y cada capa trae sus herramientas en el mismo dock que ya existe (Revisar · Dibujar · Borrar · Deshacer):

```
 Bancales · Árboles · Invernaderos · Riego · Sensores          [2D | 3D]
```

- Se edita sobre la **ortofoto en 2D** (más preciso) y el botón **3D** enseña al momento cómo queda con los
  modelos minimalistas. Más adelante, colocar también directamente en el 3D.
- Se abre igual desde «Añadir parcela» (tras crearla) y desde **«Editar gemelo»**, que pasa a llamarse
  **«Editar finca»**.
- Un único deshacer/rehacer y un único **«Guardar»** para todas las capas (una petición por capa que cambió).
- Cada capa se guarda con el mismo mecanismo que los bancales: sustituir de una vez los elementos de esos
  tipos (`repo.replace_elements`), así nunca queda la finca a medias.

**Modelo de datos** (sin tablas nuevas salvo que el equipo prefiera lo contrario):

| `terrain_elements.type` | Geometría | `subtype` | `height_m` |
|---|---|---|---|
| `tree` (ya existe) | Point | cultivo (aguacate, mango…) | altura del árbol |
| `greenhouse` *(nuevo)* | Polygon | `multitunel` \| `raspa_amagado` \| `plano` | altura a la cumbrera |
| `pipe` *(nuevo)* | LineString | `principal` \| `lateral` | — |
| `wall`, `terrace`, `path` | ya existen | | |

Sectores de riego = `zones` de tipo `crop` (ya existen y ya los usa el consejo de riego). Depósitos = `tanks`
(ya tienen lat/lon). Sensores = `sensors` (lat/lon).

**Modelos 3D** (`assets/gemelo/modelos3d.js`):

| Objeto | Forma | Detalle |
|---|---|---|
| Árbol | Cilindro fino (tronco) + icosaedro de nivel 0 (copa) | Color y tamaño por cultivo; `InstancedMesh`; ligera variación de escala y giro para que no se vea en serie |
| Invernadero | Polígono extruido a 3–4 m + cubierta a dos aguas o en arco (multitúnel) | Blanco translúcido (`opacity` 0,55) y aristas marcadas |
| Sensor | Poste fino + cabeza pequeña (esfera o cubo) | Color por tipo (humedad, temperatura, depósito…); la etiqueta que ya existe flota encima |
| Depósito | Cilindro bajo | Relleno de agua según el nivel del sensor |
| Tubería | Línea o tubo fino a ras del suelo | Azul; la principal, más gruesa |
| Sector de riego | Tinte suave sobre la superficie | Un color por sector |

---

## 3. Fases y commits

Cada fase cierra con tests y una prueba en el navegador (como en las fases 1–4). Los commits son orientativos.

### Fase 5 · Aviso en la detección y «hazlo a mano» (pequeña) ✅
Objetivo: que nadie se fíe a ciegas del detector y que dibujar a mano sea igual de fácil.

- Antes de detectar: nota clara «La detección automática es orientativa (beta). En fincas con arbolado denso
  suele ser más rápido dibujar los muros a mano», y dos botones del mismo peso: **Detectar** y **Dibujar a mano**.
- Después de detectar: si hay muchos dudosos (> 30 %), ninguno o la parcela supera el límite, aviso en ámbar
  que recomienda revisar o dibujar a mano, con un botón que activa directamente la herramienta Dibujar.
- La mascota da el aviso en un bocadillo (prepara la fase 12).

Commits:
1. `feat(parcelas): aviso de detección orientativa y opción «Dibujar a mano» en el paso Bancales`
2. `test(parcelas): reglas del aviso de detección (sin muros, muchos dudosos, zona grande)`

### Fase 5b · Parcela llana: «¿seguro que tiene bancales?» (pequeña) ✅
Objetivo: en terreno casi plano lo normal es que no haya bancales, y el detector solo puede equivocarse.

- El servidor calcula la **pendiente media** de la parcela con el MDT del IGN (o el MDT02 si lo hay) y la
  devuelve en `GET /api/gemelo/capacidades` (`pendiente_pct`; `null` si el IGN no responde).
- Si es **casi plana (< 5 %)**, Demetreo avisa: «Tu parcela es casi plana (2 % de pendiente media): es muy posible
  que no tenga bancales». Botón **«No tiene bancales»**, que salta a la capa Árboles.
- **Antes de detectar en una parcela llana se pide confirmación**: «¿Seguro que tiene bancales?» con
  «Sí, detectar» y «No tiene bancales». Dibujarlos a mano sigue disponible sin preguntar.

Commits:
1. `feat(gemelo): pendiente media de la parcela en /api/gemelo/capacidades`
2. `feat(parcelas): aviso de parcela llana y confirmación antes de detectar bancales`
3. `test(gemelo): pendiente media y reglas del aviso de parcela llana`

### Fase 6 · Base del editor por capas y modelos 3D ✅
Objetivo: la infraestructura común, sin capas nuevas todavía (solo Bancales migrada).

- `muros.jsx` → editor genérico de capas (`capas/bancales.js`, …) con dock, selección, deshacer y borrador
  comunes; la capa Bancales funciona exactamente igual que ahora.
- `assets/gemelo/modelos3d.js` con las piezas de la tabla y una página de prueba interna para verlas.
- API genérica: `PUT /api/parcels/{id}/elementos?tipos=tree,greenhouse,pipe` (sustituye esos tipos) y
  `GET` equivalente; validación de geometría por tipo; nuevos `ElementType`.
- El visor 3D (asistente y centro de mando) acepta una lista de objetos y los coloca con la cota del terreno.
- Conmutador 2D | 3D dentro del editor.

Hecho así: en vez de reescribir el editor de muros (ya probado), el editor por capas monta dos piezas sobre
el mismo mapa: `CapaMuros` (Bancales, sin cambios) y `CapaElementos` (genérica, `assets/gemelo/elementos.jsx`,
configurada por capa en `CAPAS`). Para probar la capa genérica ya va una capa **Árboles básica** (poner, mover y
borrar árboles sueltos); la fase 7 le añade filas, marco de plantación y cultivos. La página interna de piezas no
se ha hecho: los modelos se ven en la vista previa 3D del editor.

Commits:
1. `refactor(gemelo): editor de muros → editor por capas (Bancales sin cambios)`
2. `feat(gemelo): modelos 3D minimalistas en código (árbol, invernadero, sensor, depósito, tubería)`
3. `feat(api): guardar y leer elementos del terreno por tipo (tree, greenhouse, pipe)`
4. `feat(gemelo): el visor 3D coloca objetos sobre el terreno y conmutador 2D/3D en el editor`
5. `test(gemelo): elementos por tipo, validación de geometrías y permisos`

### Fase 7 · Árboles ✅
- Herramientas: **Árbol** (un clic, un árbol), **Fila** (una línea + separación → árboles cada N m) y
  **Rellenar bancal** (marco de plantación, p. ej. 6 × 4 m, dentro del bancal elegido).
- Cultivo y altura por defecto según la parcela; cambiar el cultivo de una selección.
- Contador de árboles y densidad (árboles/ha) en el panel.
- 3D con `InstancedMesh` (miles de árboles sin perder fluidez).

Hecho: herramientas Poner, Fila (un árbol cada «entre árboles» m a lo largo de la línea) y Rellenar (marco
calle × entre árboles, con las filas paralelas al lado largo del bancal guardado, o de la finca si no hay bancales,
y sin repetir árboles a menos de 1,5 m). Cultivo de los nuevos, «Poner este cultivo a todos» y densidad. La
geometría está en `assets/gemelo/plantacion.js` y se prueba con `node tests/js/test_plantacion.mjs`.

Commits:
1. `feat(gemelo): capa Árboles (árbol suelto, fila y relleno por marco de plantación)`
2. `feat(gemelo): árboles en 3D con InstancedMesh y resumen de árboles/ha`
3. `test(gemelo): marco de plantación y filas (cuántos árboles, dentro del bancal)`

### Fase 7b · Árboles sin ir uno a uno ✅
Objetivo: poner los árboles de una finca entera en segundos (ponerlos de uno en uno es un suplicio).

- **«Rellenar todos los bancales»**: un botón que aplica el marco de plantación a todos los bancales guardados
  (o a la finca entera si no tiene bancales) de una vez, sin repetir los árboles que ya hay. Un solo paso de deshacer.
- **«Detectar árboles en la ortofoto»**: el servidor busca las copas en la foto aérea del PNOA (manchas verdes y
  más oscuras que el suelo, del tamaño de una copa) y devuelve un punto por árbol con su confianza. Para una finca
  ya plantada es lo más rápido: detectar, revisar y borrar los que sobren.
  API: `POST /api/gemelo/arboles {boundary}` → `{arboles: [{coordinates, conf}], segundos}`.

Commits:
1. `feat(gemelo): rellenar todos los bancales con el marco de plantación de un clic`
2. `feat(gemelo): detectar árboles en la ortofoto (copas) y API /api/gemelo/arboles`
3. `test(gemelo): detección de copas con ortofoto sintética y relleno de todos los bancales`

### Fase 8 · Invernaderos ✅ (#147, con muros y caminos)
- Hecho en «Editar finca»: el invernadero se pone tocando (rectángulo de 30 × 20 m) y, elegido, se cambian
  su tipo, ancho, largo, giro y altura. Caminos y muros se trazan punto a punto como las tuberías; los
  caminos van con `PUT …/elementos` (tipo `path`) y los muros con `PUT …/terreno` (solo si cambiaron:
  rehacen los bancales). Se avisa si una construcción pisa árboles o cruza un muro de bancal.
- Dibujar el polígono (como el contorno) o un **rectángulo con giro** (lo más habitual), tipo y altura.
- No pueden salirse de la parcela; aviso si pisan un bancal o árboles.
- 3D: extrusión translúcida con cubierta según el tipo.

Commits:
1. `feat(gemelo): capa Invernaderos (polígono o rectángulo con giro, tipo y altura)`
2. `feat(gemelo): invernaderos en 3D (multitúnel y raspa y amagado)`
3. `test(gemelo): invernaderos dentro de la parcela y superficie cubierta`

### Fase 9 · Sensores a mano ✅

**Lista de sensores** (catálogo para elegir antes de ponerlo en el mapa):

| Sensor | Código | Unidad | Para qué | Umbrales de partida |
|---|---|---|---|---|
| Humedad del suelo | `h…` | % | Cuándo regar cada bancal o sector | bajo 25 · alto 60 |
| Temperatura | `t…` | ºC | Heladas y golpes de calor | bajo 5 · alto 38 |
| Humedad ambiente | `a…` | % | Hongos y estrés por aire seco | bajo 30 · alto 90 |
| Luminosidad | `l…` | klx | Sombreo e invernaderos | — |
| Nivel de depósito | `d…` | % | Agua disponible para regar | bajo 20 |


- API: `POST /api/parcels/{id}/sensors` (técnico o admin): tipo, nombre y posición; el servidor genera el
  código (`h007`, `t012`…) y devuelve cómo conectarlo (clave de ingesta y ejemplo de petición).
- Capa Sensores: colocar, **arrastrar para moverlo** (`PATCH` lat/lon) y dar de baja (no se borra:
  conserva sus lecturas). Aviso si queda fuera de la parcela o de cualquier sector de riego.
- 3D: poste + cabeza con el color del tipo; la etiqueta con el valor que ya existe en el centro de mando.

Commits:
1. `feat(api): crear sensores desde la app (código generado y datos de conexión)`
2. `feat(gemelo): capa Sensores (poner, mover y dar de baja en el mapa)`
3. `feat(gemelo): sensores en 3D con su valor en directo`
4. `test(api): alta de sensores, códigos únicos, permisos y parcela de baja`

### Fase 9b · De dónde sale el agua: depósito o red ✅

En la Costa Tropical el agua de riego llega de dos formas: de un **depósito o balsa** propios (y entonces
importa cuántos litros quedan) o **directamente de la red** (agua pública o comunidad de regantes, por
turnos o con contador), sin depósito; ahí un sensor de nivel no tiene sentido.

- Parcela: campo nuevo `water_source` = `deposito` | `red` (migración; las que ya existen se quedan en
  `deposito`). `PATCH /api/parcels/{id}/water-source` (técnico dueño o admin).
- Depósitos: `POST /api/parcels/{id}/tanks` `{name, capacity_l, latitude, longitude, level_sensor_id?}` y
  `PATCH /api/tanks/{id}`. La tabla `tanks` ya existía (litros = capacidad × nivel % del sensor `d…`).
- Editor, capa Sensores: arriba «¿De dónde sale el agua?» con dos opciones. Con **depósito**: nombre y
  **tamaño en litros** (o m³); al poner un sensor «Nivel de depósito» se enlaza a ese depósito. Con
  **red**: la tarjeta de nivel de depósito se apaga y explica por qué.
- Riego: con `red` no se avisa de «no hay agua en los depósitos» (`enough_water` siempre cierto; el
  aviso pasa a ser informativo: «agua de red: comprueba tu turno»).

Commits:
1. `feat(api): origen del agua de la parcela y alta de depósitos`
2. `feat(gemelo): «¿De dónde sale el agua?» y tamaño del depósito en la capa Sensores`
3. `feat(riego): con agua de red no se limita por depósito`
4. `test: origen del agua, depósitos y simulador con red`

### Fase 9c · Zonas (cultivo, árboles, invernadero) y dónde poner los sensores ✅

**Zonas**: capa nueva «Zonas» en el editor; se dibujan como polígonos (clics + Intro) de tres tipos:
**cultivo** (hortícola al aire libre), **árboles** (frutales) e **invernadero**. Si la parcela entera es de un
tipo, «Toda la parcela» crea la zona con su contorno sin redibujarlo (ver `plan-zona-parcela-entera.md`). Se guardan en la tabla
`zones` que ya existía (`type="crop"`) con una columna nueva `kind` (migración; las de antes se leen por su
cultivo: aguacate, mango… → árboles; hortalizas → cultivo). `GET/PUT /api/parcels/{id}/zonas` guarda la
lista entera conservando los ids (los riegos apuntan a su zona: una zona con riegos no se puede quitar, 409).

**Recomendación de sensores** (`POST /api/gemelo/sensores-recomendados`, solo calcula). Todo en UTM 25830
(metros de verdad) y con el relieve del MDT del IGN (5 m, o MDT02 si está), interpolado bilineal:

1. **Rejilla** dentro de cada zona: un punto cada 1–5 m (≤ 2500 por zona), quitando una franja de **4 m
   junto al borde** (el borde se riega, se calienta y le da el viento distinto: no representa la zona).
2. **Relieve en cada punto**: cota, pendiente y **TPI** (cota menos la media en 15 m: negativo = hondonada,
   más húmeda y donde se acumula el aire frío; positivo = loma, más seca).
3. **Humedad del suelo = sectores homogéneos**. Nº de sensores por zona = el mayor de
   ⌈m² / m² por sensor⌉ (árboles 5000, cultivo 2500, invernadero 2000) y 1 + ⌊desnivel / 6 m⌋ (la parte
   alta de una ladera se seca antes que la baja), entre 1 y 8. Los puntos se agrupan con **k-means**
   (k-means++, 8 arranques, semilla fija) en el espacio (x, y, cota, TPI) escalado para que los grupos
   salgan compactos y a la misma altura. El sensor va en el **punto más típico de su grupo** (el más
   cercano al centro del grupo en ese espacio), evitando taludes (pendiente por encima de la mediana del
   grupo penaliza). En **árboles** se lleva al árbol más cercano (≤ 8 m) y se pone **a 60 cm del tronco,
   ladera abajo** (bulbo húmedo del gotero). Profundidad: árboles 30 cm; cultivo e invernadero 15 cm.
4. **Temperatura al aire libre**: en el **punto más frío probable** de las zonas de cultivo y árboles (el
   más bajo y más hondo: cota + TPI mínimos), a 1,5 m con protector solar; prioridad alta con cultivos
   que se hielan (aguacate, mango, chirimoya, cítricos). Con más de 15 m de desnivel o más de 3 ha, otro en
   lo más alto (golpes de calor y viento). **Humedad ambiente** junto al de temperatura (opcional).
5. **Invernadero**: una «estación» con temperatura, humedad ambiente y luminosidad en el **punto más
   alejado de las paredes** (lejos de puertas y ventanas), a 1,5–2 m; más su humedad del suelo (paso 3).
6. **Depósitos** sin sensor: un «Nivel de depósito» en el depósito.
7. **Lo que ya hay cuenta**: un sensor de humedad que cae en un grupo ya lo cubre; uno de temperatura,
   humedad o luz a menos de 40 m al aire libre (o dentro del mismo invernadero) también. Esos se devuelven
   como «ya cubierto por h004» y no se proponen.
8. Sin zonas dibujadas se usa la parcela entera (tipo según su cultivo) y se avisa de que dibujarlas afina.

Cada propuesta lleva coordenadas (7 decimales, ~1 cm), tipo, zona, prioridad, por qué y cómo
colocarlo (profundidad o altura). En el editor: «Recomendar dónde ponerlos» enseña la lista y
«Ponerlos en el mapa» los añade como sensores nuevos para moverlos o quitarlos antes de guardar.

Commits:
1. `feat(api): tipo de zona (cultivo, árboles, invernadero) y GET/PUT de zonas`
2. `feat(gemelo): algoritmo de recomendación de sensores con relieve y API`
3. `feat(gemelo): capa Zonas y «Recomendar dónde ponerlos» en el editor`
4. `test: zonas y recomendación de sensores`

### Fase 10 · Riego ✅ (#143)
- **Sectores**: dibujar zonas de cultivo (`zones`) con su cultivo; el consejo de riego ya las usa.
- **Tuberías** (principal y laterales) y **depósitos** (`tanks`: capacidad y sensor de nivel).
- Desde un sector: «Programar riego» (lleva al flujo que ya existe en el panel, con el sector elegido).
- 3D: sectores tintados, tuberías finas y depósitos con su nivel.

Commits:
1. `feat(gemelo): capa Riego (sectores de cultivo, tuberías y depósitos)`
2. `feat(gemelo): riego en 3D (sectores, tuberías y nivel de los depósitos)`
3. `feat(panel): programar un riego desde un sector del gemelo`
4. `test(gemelo): sectores dentro de la parcela, depósitos y consejo por sector`

### Fase 11 · Editar el perímetro ✅ (#145) y eliminar parcelas
- **Editar perímetro** ✅: «Cambiar el borde» (en «Editar finca» y en las capas del panel) abre el paso
  «Contorno» del asistente (`/parcelas/nueva?contorno=ID`) con el borde que ya tiene, para arrastrar sus
  puntos. Al guardar (`PUT /boundary`) sigue a los bancales para rehacerlos con el borde nuevo, y «Editar
  finca» avisa de lo que queda fuera (árboles, tuberías, zonas, sensores) para moverlo o quitarlo.
- **Eliminar parcela** desde el panel, con confirmación escribiendo su nombre:
  - técnico o admin → **dar de baja** (se puede deshacer; conserva el histórico, según la decisión 24);
  - admin → además **eliminar para siempre** (borra elementos, zonas y sensores con sus lecturas), solo
    desde una parcela ya dada de baja. *Pendiente de que el equipo lo apruebe: cambia la decisión 24.*

Commits:
1. `feat(parcelas): editar el perímetro de una parcela existente y recalcular su gemelo`
2. `feat(api): DELETE /api/parcels/{id} (solo admin, tras la baja) y baja para el técnico`
3. `feat(panel): dar de baja o eliminar una parcela con confirmación`
4. `test(api): perímetro nuevo, elementos fuera y borrado en cascada`

### Fase 12 · Tutorial con Demetreo ✅ (#145, en «Editar finca»)
- Hecho reutilizando la guía de Demetreo de `/parcelas`: el mismo bocadillo (`parc-guia`, de
  `parcelas.css`), la misma mascota (`window.demeterMascota`) y las mismas teclas (← → Esc). Seis pasos;
  sale sola la primera vez en ese navegador (`rx.LocalStorage`) y se repite con el botón «?» (ayuda). Sin voz ni foco
  atenuado (la voz vive dentro de `parcelas.js`). Lo de abajo era la idea inicial.
- Después: guía con foco (`components/guia.py`, `state/guia.py`) en «Editar finca» y en cada paso del
  asistente de parcela nueva. Cada paso ilumina lo que explica (`data-foco`), oscurece el resto y lleva el
  bocadillo a su lado; sale sola la primera vez de cada pantalla, se repite con «?» y «Omitir» la apaga en todas.
- Componente de **visita guiada**: el aguacate de `mascota.js` aparece en una esquina con un bocadillo y
  señala (foco con el resto atenuado) el elemento de cada paso: buscador, dibujar contorno, detectar o dibujar
  muros, capas, 3D y guardar.
- Pasos cortos (una frase), con Siguiente / Saltar; su estado de ánimo cambia según el paso (contento al
  terminar, preocupado en los avisos).
- Se lanza solo la primera vez (por usuario: `rx.LocalStorage`) y con un botón «?» se repite cuando se quiera;
  hay también ayuda puntual por capa.
- Accesible: navegable con teclado, `aria-live`, sin animaciones con «reducir movimiento».

Commits:
1. `feat(ui): visita guiada con la mascota (bocadillo, foco y pasos)`
2. `feat(parcelas): tutorial del asistente y del editor de la finca contado por Demetreo`
3. `test(ui): el tutorial se muestra una vez, se puede repetir y se salta`

### Fase 13 · Pulido ✅ (#145)
- Hecho: en el móvil, el 3D arriba y el catálogo como cajón inferior (se sube con su asa y baja solo al
  elegir una tarjeta); botones del 3D con texto en el móvil; etiquetas y guía con los colores del tema
  oscuro; elegir algo ya no rehace todos los objetos del 3D (el anillo va aparte) y la lista solo se
  serializa cuando cambia. Los árboles ya iban con `InstancedMesh`.
- Móvil (dock y capas), modo oscuro, rendimiento del 3D con muchos objetos, textos y documentación
  (`api-contrato.md`, `modelo-datos.md`, este plan).

Commit: `chore(gemelo): pulido del editor de la finca (móvil, rendimiento y documentación)`

---

## 4. Orden y tamaño orientativo

| Fase | Qué | Tamaño | Depende de |
|---|---|---|---|
| 5 | Aviso detección | S | — |
| 5b | Parcela llana: ¿seguro que tiene bancales? | S | 5 |
| 6 | Base por capas + modelos 3D | L | — |
| 7 | Árboles | M | 6 |
| 8 | Invernaderos | M | 6 |
| 9 | Sensores | M | 6 |
| 10 | Riego | L | 6 (mejor tras 9) |
| 11 | Perímetro y eliminar | M | — |
| 12 | Tutorial | M | 5–10 (para contar lo que ya existe) |
| 13 | Pulido | S | todo |

Las fases 5 y 11 son independientes y pueden ir primero o en paralelo; 7–10 necesitan la 6.

---

## 5. Decisiones abiertas

1. **«Riegos»**: este plan entiende dibujar sectores, tuberías y depósitos y programar desde el gemelo.
   ¿Era eso, o algo distinto (p. ej. programar riegos desde el propio editor)?
2. **Eliminar parcelas para siempre**: rompe la decisión 24 (no se borra, se da de baja). ¿Se permite a un
   admin, o «eliminar» en la interfaz debe ser solo la baja?
3. **Sensores reales o simulados**: ¿el sensor creado a mano debe poder recibir lecturas del simulador
   (`simulator/`) para la demo?
4. **Invernaderos**: ¿basta con los tipos multitúnel, raspa y amagado, y plano?
5. **Tutorial**: ¿una vez por usuario o una vez por navegador?
