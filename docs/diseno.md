# Diseño · paleta, tipografía y layout (C2, #29)

La web reproduce el prototipo **«Demeter web completa con Demetreo griego»**. La paleta vive en `demeter/theme.py` (variables `--dm-*` para el código Reflex nuevo) y coincide con la de las hojas del prototipo en `assets/proto/`; una prueba (`test_la_paleta_coincide_con_la_del_prototipo`) avisa si se separan.

## Paleta

| Token | Valor | Uso | Contraste sobre `papel` |
|---|---|---|---|
| `tinta` | `#12181a` | texto principal, pestañas en móvil | 15,4:1 |
| `tinta_suave` | `#56626a` | texto secundario, etiquetas | 5,4:1 |
| `papel` | `#eceeed` | fondo | — |
| `papel_2` | `#e3e6e5` | tarjetas | — |
| `acento` | `#b33a12` | botones, enlaces, alertas | 5,1:1 (texto blanco encima: 5,9:1) |
| `ok` | `#2f8a63` | **solo** puntos de estado | 3,7:1 (no apto para texto) |
| `ok_texto` | `#1f6b4c` | texto «en rango» | 5,5:1 |
| `campo` | `#3e5a22` | fondos de marca (Demetreo) | — |
| `sin_senal` | `#8a9499` | **solo** punto, borde y mini histórico de un sensor sin señal | 2,7:1 (no apto para texto) |

Todos los textos cumplen WCAG AA (4,5:1).

## Semáforo de las tarjetas de sensor

Lo manda la API en `sensors[].status` (`GET /api/dashboard`). La tabla vive en `theme.ESTADOS_SENSOR`; las clases, en `assets/proto/app.css`.

| `status` | Etiqueta | Clase | Aspecto |
|---|---|---|---|
| `ok` | En rango | — | punto verde |
| `LOW` / `HIGH` | Bajo / Alto | `srow--warn` · `ro is-warn` | cifra y gráfica en terracota |
| `offline` | Sin señal | `srow--off` · `ro is-off` | tarjeta gris: cifra apagada en `tinta_suave`, gráfica discontinua en `sin_senal`. Gana a «bajo»/«alto» |
| `sin_datos` | Esperando datos | `srow--wait` | sin cifra ni alarma |

`offline` solo puede venir del servidor (necesita la hora de la última lectura): `Sensor.status_for` nunca lo devuelve.

## Modo oscuro

El estado es el modo de color de Reflex: clase `dark` en `<html>` y `localStorage.theme` (el script que Reflex pone en el `<head>` lo aplica antes de pintar, así que no hay parpadeo). El botón sol/luna está en las tres barras (`tema.boton_tema()`).

- **Paleta:** `assets/proto/tema.css` redefine en `html.dark` las variables del prototipo (`--ink`, `--paper`, `--muted`, `--warn`, `--off`…) y las `--dm-*`. Los botones que en claro son tinta con texto blanco pasan a ser claros con texto tinta. La cabina de la portada y las fotos no cambian; la foto de la portada se oscurece y el gemelo del panel se invierte.
- **Cambio animado:** `assets/proto/tema.js`. Una mancha de tinta sale del botón y se extiende en vetas y humo (campo de ruido en WebGL2 + View Transitions + máscara SVG con un filtro dentro). Sin View Transitions, sin WebGL2 o con «reducir movimiento», el cambio es instantáneo.

| Token oscuro | Valor | Uso | Contraste sobre `#0e1315` |
|---|---|---|---|
| `--ink` / `--dm-tinta` | `#e6ebe9` | texto principal | 15,5:1 |
| `--muted` / `--dm-tinta-suave` | `#95a3a9` | texto secundario | 7,2:1 |
| `--paper` / `--dm-papel` | `#0e1315` | fondo | — |
| `--warn` / `--dm-acento` | `#f07a45` | alertas y acento | 6,7:1 |
| `--dm-ok-texto` | `#5cc795` | texto «en rango» | 9,0:1 |
| `--off` / `--dm-sin-senal` | `#7d8b91` | **solo** punto, borde y mini histórico sin señal | 5,3:1 |

## Pantalla de carga

Demetreo, el aguacate, gira como una moneda y cambia de cara de canto (pulpa con hueso ⇄ piel), con su sombra y el texto «Cargando». Va en el `<head>` de todas las páginas (`tema.cabeza()`).

- `assets/proto/carga.css`: pseudo-elementos de `<html>` (`::before` fondo, sombra y texto; `::after` el aguacate), así se ve desde el primer pintado, sin JavaScript. Tiene versión oscura; con «reducir movimiento» solo late.
- `assets/proto/carga.js`: pone `dm-listo` en `<html>` cuando la página está pintada (`.dm-shell`), los scripts del prototipo han terminado (`prototipo.py` marca `<html data-dm-scripts>` mientras cargan), las fuentes están y el documento ha cargado.
- Tiempos: al abrir la web se ve como mínimo 700 ms; al navegar dentro de la app solo sale si la página nueva tarda más de 180 ms; nunca pasa de 8 s.
- Dibujos: `assets/proto/img/carga/aguacate-frente.svg` y `aguacate-dorso.svg`.

## Tipografía

- **Mona Sans** (variable, ancho 75–125): interfaz. El nombre «DEMETER» de la portada va en ancho 75 %.
- **Instrument Serif** cursiva: acentos en titulares («*uno pide agua.*»). **DM Serif Display**: el nombre del pie.
- **Geist Mono**: cifras de sensores, etiquetas y fechas.

Se cargan desde Google Fonts (`theme.GOOGLE_FONTS`); si no hay red, caen a las fuentes del sistema.

## Cómo está montado

| Pieza | Dónde | Qué hace |
|---|---|---|
| Barra y pestañas | `demeter/components/layout.py` (Reflex) | Sección activa con `aria-current`, alertas sin leer (`UIState`), usuario y «Salir» (`AuthState`). Tres variantes: `app`, `portada` y `acceso`. En móvil (≤ 760 px) la navegación pasa a una píldora de cuatro pestañas abajo. |
| Login | `demeter/pages/login.py` (Reflex) + `assets/login/` | Variante «Aurora» del prototipo de login: fondo WebGL (`fondo.js`), caja de cristal y Demetreo, que llega corriendo, sigue el usuario con los ojos y se tapa los ojos con la contraseña (`demetreo.js`). El formulario envía a `AuthState.login` (C3 #30 lo conecta a la API). |
| Contenido de cada pantalla | `demeter/pages/plantillas/*.html` | Maqueta del prototipo con datos de ejemplo, insertada con `prototipo.contenido()`. |
| Modo oscuro | `demeter/components/tema.py` + `assets/proto/tema.css` y `tema.js` | Botón sol/luna de la barra y lo que va en el `<head>` de todas las páginas (`tema.cabeza()`, desde `demeter/demeter.py`). |
| Estilos, scripts e imágenes | `assets/proto/` | `proto.css`, `app.css` y `mascota.css`; `intro.js` (portada: niebla y bancal en líneas con Three.js), `sierra.js` (portada: en la primera visita de la sesión la sierra se dibuja en líneas antes de que entre la foto), `twin.js` (gemelo 3D del panel), `app.js` (gráficas, mapa, alertas y umbrales de ejemplo) y `mascota.js` (Demetreo griego: pie, aviso y 404). |
| Cabina de los mundos (portada) | `demeter/components/cabina3d.py` + `assets/cabina3d/cabina3d.jsx` | Componente React con three.js (dependencia npm, va empaquetada). Cabina de nave que gira con una ventana por mundo, paralaje por profundidad y postprocesado (dithering, grano, viñeta). Datos en `assets/proto/cabina/mundos.json`. Sin WebGL, si la escena falla o con «reducir movimiento», usa la versión CSS de `assets/proto/cabina/` (GSAP desde cdnjs). Se mete en `inicio.html` con `prototipo.contenido_con_centro()` en el marcador `@mundos`. |
| Gemelo con scroll (portada) | `assets/proto/scroll-split.js` + `.ss` en `proto.css` | Bancal en terrazas con three.js (copiado en `assets/proto/vendor/`, sin CDN) que al bajar se parte en tres paneles y se dan la vuelta: medir, avisar y regar. Se pausa fuera de pantalla. |
| Cambio de página | `proto.css` (`dm-enter`) | Cada pantalla entra desenfocada y se enfoca en 0,55 s. |
| Parcelas | `demeter/pages/parcelas.py` + `demeter/state/parcelas.py` y `parcelas_vista.py` + `assets/parcelas/` | Ya no es maqueta: datos de la API (ver abajo). |

**Cómo se sustituye una plantilla:** la rama de cada pantalla (por ejemplo `feature/dashboard-graficas` en el panel) rehace su contenido con componentes Reflex y datos de la API, borra su `.html` de `plantillas/` y deja de llamar a `prototipo.contenido()`. La barra y las pestañas no se tocan.

`intro.js` y `twin.js` llevan Three.js dentro cada uno (≈ 540 kB). Se puede sacar a un archivo común más adelante si pesa en la demo.

## Parcelas (C4, #31)

Diseño «Atlas de campo»: el mapa ocupa toda la pantalla y los paneles flotan encima (barra de mando arriba,
fincas por urgencia a la izquierda, capas a la derecha, últimas 24 horas abajo).

- **Datos.** Por cada parcela se pide a la vez `GET /api/parcels/{id}` (contorno), `GET /api/dashboard?parcel_id=`
  (sensores, sus 20 últimas lecturas, alertas y clima) y `GET /api/parcels/{id}/irrigation`. Las tarjetas las arma
  `parcelas_vista.py` (funciones puras, con pruebas). Con la página abierta se refresca cada 10 s («En vivo»).
- **Estado de una finca:** el peor de sus sensores. Orden: fuera de margen → sin señal → esperando datos → en margen.
- **Tarjeta:** foto según el cultivo (`FOTOS_CULTIVO`, imágenes del prototipo mientras la BD no guarde una), un
  punto por sensor, el sensor crítico con su mini gráfica y la línea del umbral, qué hacer, depósito y próxima
  lluvia (Open-Meteo). La frase de riego de la API solo se usa cuando falta agua: hoy es de datos de ejemplo.
- **Mapa** (`assets/parcelas/mapa.jsx`, MapLibre GL, BSD-3): fondo OpenStreetMap o ortofoto PNOA del IGN por WMTS
  (CC BY 4.0 scne.es). Relieve con las teselas Terrarium de AWS Open Data: sombreado siempre y, con «3D», terreno
  levantado y cámara inclinada; si no llegan, se quita el relieve y avisa. Todo cita su fuente y necesita internet.
  Para la demo se puede cambiar el relieve por el MDT del IGN recortado a la Costa Tropical y guardado en el repo. Capas Estado, Humedad del suelo, Depósitos, Riego hoy y Sin señal (las dos primeras y «Riego hoy» enseñan el valor en el marcador: «18 %», «69 %», «1.200 L» o «No regar»). Cada
  finca es su contorno si lo tiene o un círculo en su centro. La destacada lleva tarjeta con «Abrir panel»
  (`/dashboard?parcela=<id>`; el panel aún no lee el parámetro) y late si está fuera de margen.
  **Un solo criterio de riego.** `bloque_riego` (`state/parcelas_vista.py`) interpreta el consejo de la API para la
  ficha y `marca_riego` lo reutiliza para la capa «Riego hoy» (`riego_marca`, `riego_marca_litros`, `riego_marca_txt`):
  «regar» y «no regar» salen del mismo bloque y con el sensor de suelo sin señal ambos callan («sin dato»). Lo único
  que la capa añade es «No hace falta» cuando la API espera con humedad del suelo y previsión reales; la ficha, que
  solo enseña órdenes, ahí no dice nada.
- **Mapa, detalle.** Los marcadores (nombre, estado y dato corto) y la ficha se actualizan por diferencia: un refresco
  no los recrea. Cada finca se pinta con relleno y borde según su estado; las «sin señal» van rayadas y con borde
  discontinuo. Los colores salen de los tokens `--p-*` de `parcelas.css` (igual que la leyenda) y se repintan al
  cambiar el tema. Pasar el ratón por una ficha de la lista la resalta en el mapa sin mover la cámara. La cámara
  vuela solo cuando el usuario elige una finca («Ver en el mapa», marcador o buscador), dejándola fuera del panel
  izquierdo. El 3D inclina la cámara con suavidad, el cambio de capa se hace «en ola» de oeste a este y con
  «reducir movimiento» todo es directo. Ganchos para animaciones: `.maplibregl-canvas` y los eventos de `window`
  `parc:mapa-listo` y `parc:marcadores`.
- **Paneles.** Buscador tipo paleta (tecla `/`) en la barra de mando, «Por urgencia» con filtros y fichas, control
  de capas vertical con leyenda y 3D, franja plegable de *Las últimas 24 horas* y «Hoy toca» como cajón lateral.
  - *Las últimas 24 horas*: una fila por finca y una casilla por hora con su peor estado (en margen, cerca del
    límite —a menos de un 10 % del umbral—, fuera de margen, algún sensor callado o sin lecturas). Sale de
    `GET /api/sensors/{id}/data?since=` de cada sensor, pedido cada 5 min. La API da como mucho 1000 lecturas
    por sensor: con una por minuto, la tira cubre unas 16 h. Las casillas sin lecturas son un tono casi igual al
    fondo (sin recuadro) y una finca sin ninguna lectura en 24 h muestra «Sin lecturas en 24 h» en su fila.
  - *Hoy toca*: una tarea por alerta activa (regar, revisar un sensor callado, rellenar el depósito…). Tacharla
    hace `PATCH /api/alerts/{id}` (alerta leída para todo el equipo); solo admin y técnico. Se ven cinco y el
    resto enlaza a Alertas.
- **Movimiento** (`assets/parcelas/parcelas.js` + `movimiento.css`, sin tocar el texto ni las clases de los nodos de React).
  La entrada empieza cuando se va la pantalla de carga (`html.dm-listo`): los paneles entran en cascada (barra de mando →
  «Por urgencia» → fichas → capas → franja de 24 h con las casillas en barrido → «Hoy toca» → Demetreo → ficha del mapa;
  fundido + desplazamiento + blur, ≲ 1,8 s). Son animaciones CSS pausadas hasta `html.parc-go`, así que no hay destello.
  Sobre el mapa, un canvas lo revela en semitono (dithering Bayer 8×8 a tinta y papel, celda 16 → 2 px); sin mapa
  listo o sin poder leer su canvas, usa un semitono procedural. Luego se dibujan los contornos (capa SVG temporal) y los
  marcadores brotan. Las cifras cuentan con `@property`, los sparklines se dibujan y las fichas se reordenan con FLIP
  (clave estable por finca). El refresco de 10 s no vuelve a animar nada. En el móvil la hoja se arrastra con
  pointer events y un muelle y avisa a Reflex pulsando un botón oculto (`poner_hoja`). Lo que se hace con el teclado
  no se anima y con «reducir movimiento» solo quedan fundidos de ≤ 160 ms.
- **Fichas | Lista:** un control pequeño en la cabecera de «Por urgencia» (`modo_lista`). En Lista cada finca es una
  fila de 50 px (punto, nombre y cultivo, acción, cifra del sensor crítico y chevron); pulsarla es «Ver en el mapa»
  y la ficha del mapa lleva «Abrir panel», así que no hay acordeón que duplique la ficha. La fila comparte clase,
  `key` y `data-id` con la ficha: orden, filtros, FLIP y resaltado cruzado siguen igual.
- **Riego en la ficha:** el bloque con gota sale solo con una orden real de `GET /api/parcels/{id}/irrigation`
  (`irrigate` → «Hoy: riega 1.200 L · Bancal 3 · 10:35»; `skip` → «No riegues: lluvia el jueves»). Con `wait` no se
  pinta nada, y tampoco si la humedad del suelo está sin señal (no se riega a ciegas). Siempre dice que es una
  estimación. Sin enlace «Ver riego»: el detalle está en el panel, en «Datos de la finca».
- **Sin señal:** con 3 o más sensores callados (o la mitad) en una finca, un aviso único arriba del panel con
  «Ver cuáles»; las fichas cubiertas lo resumen en una línea gris. La mini gráfica se corta donde se perdió la señal
  (resto punteado) y dice «sin datos desde las HH:MM» en hora de Madrid.
- **«Hoy toca» agrupado:** una tarea por finca y tipo («5 sensores sin señal», «humedad del suelo fuera de margen (2)»);
  tacharla marca como leídas todas sus alertas (`marcar_grupo`, mismo PATCH en bucle). Pastilla: «3 tareas · 14 avisos».
- **Selector de cultivo** propio (botón + popover `role="listbox"`, teclado, clic fuera); los recuentos salen de las
  fincas sin aplicar el filtro de cultivo.

- **Viaje en el tiempo** (momento de la demo). Arrastrar o pulsar sobre la franja de *Las últimas 24 horas* fija una hora y el
  mapa pinta cada finca con el estado que tenía entonces (`tira[h].estado`, mismos colores que la capa Estado; «cerca del
  límite» en ámbar), con el punto y el dato de esa hora en los marcadores. Una etiqueta «Hace 9 h · 01:00», una viñeta ámbar
  muy suave y la ficha apartada dicen que no es el presente; «Ahora» (en la franja y en la etiqueta) vuelve con un
  fundido. «Reproducir» recorre las 24 horas en 7 s con el cabezal moviéndose y al final vuelve al presente.
  **Decisión: va todo en el cliente**, sin prop ni evento de Reflex. `parcelas.js` lleva la hora fijada y emite
  `parc:hora` (`{hora, texto, hm, reproduce}`; `-1` = presente); `mapa.jsx` repinta con los datos `tira` que ya tiene en
  `fincas`. Así la reproducción va a 60 fps sin ida y vuelta al servidor y el refresco de 10 s no la interrumpe (solo
  pone al día los datos). Los colores se mezclan en JS (≈ 200 ms) y se pasan a MapLibre por feature-state, porque sus
  cambios no se animan solos. El estado vive en `<html>` (`parc-viaje`, `parc-reproduce`, `data-parc-h`) para que el CSS
  cambie botones y apague las horas futuras sin tocar nodos de React. Accesible: la escala de la franja es un
  `slider` (← → hora a hora, Inicio/Fin, espacio reproduce y pausa, Escape vuelve a Ahora; `aria-valuetext` «hace 9
  horas»). Con «reducir movimiento» la reproducción salta cada 400 ms y no hay mezcla de colores. En el móvil, al fijar
  una hora o reproducir la hoja baja a «asomada» para ver el mapa.
- **Demetreo** (`mascota.js`) avisa en el mapa cuando hay una finca fuera de margen; en esta pantalla solo se oculta su pie.
- **Aviso de alerta nueva** (todas las pantallas con sesión). `state/avisos.py` mira `GET /api/alerts` cada 10 s
  desde el layout y, cuando el motor abre una alerta nueva, Demetreo se asoma por abajo (`mascota.js`) con la
  misma frase que la tarjeta de la finca («Falta agua en Bancal 3 · El suelo está al 18 % (mínimo 25 %). Revisa el
  riego.») y «Ver en el panel» de esa finca. Usa el margen que había cuando saltó. Si entran varias, «3 alertas
  nuevas». Lo que ya había al entrar no se avisa. De paso pone el contador real de la barra en todas las pantallas.
  Las alertas de ejemplo del prototipo solo salen en las pantallas sin datos de la API (botón «Simular alerta»).
- **Guía de Demetreo** («enséñame los avisos», momento de la demo). Si alguna finca está fuera de margen o sin señal, la
  burbuja de encima de la franja dice cuál es la más urgente y ofrece «Enséñame las N». Al pulsarla, en su sitio sale
  un bocadillo con Demetreo de pie encima (pose «señal», apuntando al mapa con el cetro). Recorre una a una las fincas
  con avisos, de la más urgente a la menos. En cada paso el mapa vuela a la finca, la resalta y abre su ficha, y
  Demetreo dice qué pasa y qué hacer con los datos de su tarjeta (acción, riego si toca, «Además, …» con lo que no
  cabe). Su cara cambia con el aviso: sudando si está fuera de margen y con la interrogación si no hay señal. Al final,
  un cierre que manda a «Hoy toca».
  - **Más que la ficha:** durante la guía la ficha del mapa se esconde (el bocadillo la sustituye) y Demetreo añade
    **por qué importa** y **qué hacer, paso a paso**, según el tipo de sensor, lo que le pasa y el cultivo
    (`vista.CONSEJOS`; con orden de riego de la API, sus litros y su hora). Son consejos generales de campo.
  - **«Hecho, siguiente»** (admin y técnico): tacha en «Hoy toca» las tareas de esa finca (marca sus alertas como
    leídas, como el check de la agenda) y pasa a la siguiente; «Saltar» pasa sin tachar. El cierre cuenta lo
    resuelto («Has resuelto 2 de 3 avisos de hoy») y los puntos de lo hecho se pintan en verde.
  - **Voz:** el altavoz del bocadillo hace que Demetreo lea cada paso en voz alta con la voz del navegador (Web
    Speech, en español, sin servicios externos), para quien está en el campo con las manos ocupadas. Se recuerda
    (`LocalStorage`); sin voz en el navegador el botón no sale.
  - **Desde el aviso de alerta:** el botón «¿Qué hago?» del aviso de Demetreo abre `/parcelas?guia=<finca>` (sin
    recargar) y la guía empieza por esa finca.
  - **Datos:** solo interfaz, sin API nueva. `vista.fincas_guia` / `paso_guia` / `burbuja_guia` salen de las
    tarjetas, y el estado guarda `guia_ids` (fijados al empezar, para que un refresco que reordene no cambie el
    orden) y `guia_paso` (-1 = cerrada). Si un filtro esconde alguna finca con avisos, se quitan los filtros al empezar.
  - **Movimiento:** `parcelas.js` dibuja a Demetreo en el hueco vacío `[data-mascot-guia]` (con
    `window.demeterMascota`, de `mascota.js`). Sube con un rebote al abrir, da un respingo en cada paso, y el texto
    entra del lado hacia el que se avanza. Al cerrar, una copia del bocadillo se encoge. No toca nodos de React.
  - **Teclado:** ← → para pasar y Escape para salir (en captura, para que no cierre además la ficha). El foco entra
    en el bocadillo y vuelve al botón de la burbuja.
  - **Espacio:** mientras dura la guía las capas se apartan. En el escritorio la ficha evita la columna del bocadillo
    (`--parc-der`); en tableta y móvil la ficha se esconde (`--parc-ficha: oculta`) porque el bocadillo ya lo cuenta.
  - **Sin choques:** el aviso emergente de alerta de `mascota.js` espera a que termine la guía
    (`<main data-guia="1">`). Con «reducir movimiento», saltos de cámara y cambios sin animación.
- **Móvil:** el mapa llena la pantalla y la lista va en una hoja inferior (asomada, media, completa) en lugar del
  selector Mapa/Lista; capas tras un botón flotante; zoom con los dedos. Las tres alturas de la hoja cuentan desde el
  borde de arriba de las pestañas de la app (`--parc-tabs`) y «asomada» (`--parc-asoma`) deja ver el asa, el título y
  el resumen: nunca queda contenido útil detrás de las pestañas.
- **Tipografía:** la de la app (`theme.FUENTES`), con cifras tabulares; la coma decimal de las cifras grandes se
  pinta aparte (`partes_valor`) para que no deje un hueco.
- **Pendiente:** escuchar el WebSocket en vez de refrescar,
  y que el panel abra la finca pedida.

## Vista desde el sensor (Parcelas, #31)

Con una finca elegida el mapa enseña sus sensores y se puede «entrar» en uno (`assets/parcelas/mapa.jsx` y `mapa.css`,
con los datos que ya trae `sensor_mapa`; sin API nueva).

- **Qué ve el usuario.** La finca con sus sensores como puntos (verde en margen, acento y latiendo fuera de margen, gris sin
  señal). Al tocar uno, o «Ver desde dentro» en la ficha, los paneles se apartan, el fondo pasa a ortofoto con relieve y
  la cámara baja inclinada hasta el sensor mirando al centro de la finca; los sensores se levantan como postes con su
  lectura. Abajo, la ficha del sensor: estado, tres cifras (ahora, margen, desde cuándo), gráfica de 24 h y minimapa con
  el cono de visión; arriba, la miga «← Finca» y «Girar». La cámara gira despacio; arrastrar (ratón o dedo) mira
  alrededor sin mover el mapa. ← → cambian de sensor, Escape (o la miga, o la ×) vuelve a la cámara de antes.
- **Decisiones.** Los sensores sin coordenadas se reparten en corro dentro de la finca, con un sitio fijo según su id.
  Los paneles de la página (de React) se apartan con WAAPI y vuelven con `cancel()`, nunca con clases ni estilos.
  Ortofoto y relieve solo existen en la vista (el terreno se queda si estaba el 3D). El cielo sale de la paleta del
  tema. Al entrar se apagan el arrastre y el teclado del mapa y el zoom va al centro; al salir se restauran.
  Con «reducir movimiento» (`quieto()`) la cámara salta, no hay giro ni transiciones. Con una finca elegida
  Demetreo no pinta su bocadillo (`seleccionada != 0`). En móvil (≤ 760 px) la hoja va a ancho completo y sin minimapa.
- **Tiempos.** Bajar 2,3 s (arranca a los 120 ms); ortofoto en 1,2 s; miga a los 0,55 s y hoja a los 1,25 s;
  postes desde los 0,9 s; giro de 2,2 °/s; cambiar de sensor 1,5 s; volver 1,7 s.

## Ajustes: márgenes de los sensores (C5, #32)

`/ajustes` es la pantalla para decidir **cuándo avisa cada sensor**. En la interfaz se dice siempre «margen» (en la API
y el código, `threshold_low` / `threshold_high`). Mismo sistema visual que Parcelas (superficies, radios 24/16/10,
sombras de anillo, curvas `--ease-out`), con variables propias `--a-*` en `assets/ajustes/ajustes.css`; la tipografía es la de la app.

- **Estructura:** título y una frase de ayuda (qué es el margen; se aplica desde la siguiente lectura y no toca alertas
  pasadas), selector de finca (solo las activas; `?parcela=2` abre una) y una tarjeta por sensor: nombre legible (el código,
  `t001`, pequeño y atenuado), estado (En margen · Fuera de margen · Sin señal · Esperando datos), última lectura y su edad.
  Lo que la maqueta tenía de «Cuenta, datos y API» vive en `/cuenta`, `/usuarios` y `/docs`: aquí solo tres enlaces breves.
- **Barra del margen:** la banda verde es el margen; debajo, el rango de la semana (`/history?range=7d`): verde la parte
  que habría quedado dentro, terracota la que habría saltado; raya = media, punto = última lectura. La frase «Con este
  margen, el X % de las lecturas de la semana habría quedado fuera» se recalcula **sin llamar a la API** mientras se escribe (`AjustesState.filas`). El % es una estimación con mín./media/máx. de cada hora
  (`ajustes_vista.pct_fuera`), y la pantalla lo dice.
- **Editar:** dos campos numéricos (coma o punto; vacío = sin límite → `null`), validación en línea (número válido; mínimo <
  máximo; con el orden al revés la barra sigue enseñando lo guardado), «Guardar» solo si hay cambios válidos (manda **solo el
  lado cambiado**), «Guardando…», «Guardado» en una región `role="status"` que se recoge a los 2,5 s, «Restablecer», y los
  errores de la API traducidos (403, 422, red caída, sesión caducada).
- **Arrastrar:** cada extremo de la banda es un `role="slider"`: se arrastra con el puntero (zona táctil de 44 px) o se mueve
  con ← → (Mayús ×10, Inicio/Fin). Siempre **rellena los campos**, que son la fuente de verdad (`assets/ajustes/ajustes.js`).
- **Permiso en un solo sitio:** `ajustes_vista.puede_editar_umbrales(rol)` (admin y técnico: la regla de `PATCH
  /api/sensors/{id}` desde la PR #106). El lector lo ve todo, con campos de solo lectura, sin botones ni asas y una nota
  discreta: «Solo un técnico o un admin puede cambiar los márgenes».
- **Movimiento:** la banda y las marcas se deslizan 260 ms (`left`/`width` con `--ease-out`; sin transición mientras se
  arrastra), «Guardado» entra con un trazo de 320 ms, los esqueletos laten suave. Con «reducir movimiento» todo es instantáneo.
- **Estados:** esqueletos al cargar, «No hay sensores en esta parcela», «Todavía no hay parcelas», aviso con «Reintentar» si
  falla la API. Responsive: 2 columnas desde ~1100 px, 1 en tableta y móvil (campos lado a lado hasta 360 px).

## Rutas

| Ruta | Acceso | Qué es |
|---|---|---|
| `/` | pública | portada. «Ver el panel en vivo» → `/dashboard` con sesión, `/login?next=/dashboard` sin ella |
| `/login` | pública | acceso (lo conecta a la API C3 #30) |
| `/dashboard`, `/parcelas`, `/alertas`, `/ajustes` | con sesión | panel con gemelo 3D, parcelas con mapa, alertas y márgenes de los sensores |
| cualquier otra | pública | 404 con Demetreo |
