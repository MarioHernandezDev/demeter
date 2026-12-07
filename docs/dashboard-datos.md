# Datos de la finca en el panel (issue #122)

**Responsable:** Mario Luna · **Rama:** `feature/dashboard-insights` · **Depende de:** D5 (`/alertas` con datos reales)

La página `/insights` desaparece. Lo que enseñaba pasa al panel (`/dashboard?parcela=ID`). Todo lo
que va **debajo del gemelo digital** (lo de Insights y lo que ya tenía el panel: «Hoy», sensores,
histórico y agua) vive ahora en un único bloque, **«Datos de la finca»**, con un riel de iconos a la
izquierda y una sola sección a la vista a la derecha.

## Hecho cuando (del issue)

- [x] El dashboard muestra consejo de riego, predicción y economía de la parcela.
- [x] El botón de exportar lecturas está en el dashboard (`GET /api/parcels/{id}/export.csv`).
- [ ] PR revisada por otro miembro, CI en verde y unida a `main`.

---

## Por qué un riel y no «todo debajo»

El panel ya es largo: centro de mando (gemelo 3D, lectura, capas, 7 días, riego), «Hoy en…»,
tarjetas de sensor, gráfica grande y agua. Si se pegaban debajo los cinco bloques de Insights, el
panel pasaba a tener **nueve** secciones seguidas y el usuario tenía que bajar mucho para llegar a
la economía. El miedo era un panel «a reventar».

La solución, sacada del vídeo de referencia (panel de cristal con riel lateral oscuro):

- **Un único bloque** que enseña **una sección cada vez**: debajo del gemelo ya no hay una lista
  larga de secciones, solo este bloque.
- **Riel vertical** con icono y nombre de cada sección (al principio eran solo iconos con tooltip,
  pero no se entendía qué hacía cada uno) y una pastilla de tinta que marca la sección activa y se
  desliza al cambiar. Es `sticky`: en una sección larga (Sensores) acompaña al bajar.
- Al cambiar de sección, las tarjetas **entran en cascada** (fundido + subir + desenfoque 6 → 0,
  la misma animación `cm-entra` del centro de mando) y **las cifras cuentan** desde 0.
- Todo con los tokens de Demeter (`--dm-*`, `--p-*`, `.glass`, `.kick`, `.pill`, Geist Mono para
  etiquetas, Mona Sans para cifras). Nada del granate del vídeo: el riel usa la tinta (`--ink`) y
  el acento es el terracota de los avisos.

```
┌───────────────────────────── centro de mando (gemelo 3D) ─────────────────────────────┐
└───────────────────────────────────────────────────────────────────────────────────────┘
 DATOS DE LA FINCA ─────────────────────────────── [Descargar lecturas] [Para Excel]
┌────┬──────────────────────────────────────────────────────────────────────────────────┐
│ ✓  │  Hoy · Sensores · Predicción · Riego · Economía                                  │
│ ∿  │  ← una sola vista; las tarjetas entran en cascada y las cifras cuentan           │
│ ↗  │                                                                                  │
│ 💧 │                                                                                  │
│ €  │                                                                                  │
└────┴──────────────────────────────────────────────────────────────────────────────────┘
 (pie de página: debajo ya no hay nada más)
```

## Las cinco secciones del riel

| Botón | Qué enseña | De dónde sale |
|---|---|---|
| **Hoy** (por defecto) | Lo que pide atención y las tareas de hoy | `panel_parcela._hoy` (ya estaba en el panel) |
| **Sensores** | Arriba, «Últimas 24 h»: mín/media/máx por tipo de sensor con la hora del mín y del máx (#177, `vista.resumen_24h`, sale de `/history?range=24h`, sin tablas nuevas). Debajo, las tarjetas de sensor y el histórico del elegido (24 h / 7 d / 30 d, «Exportar CSV ↓») | `_tarjetas` y `_grafica` (ya estaban). Con `&sensor=h001` en la URL el bloque se abre aquí. |
| **Predicción** | Cobertura de los sensores de suelo y las 24 h de cada sensor | Antes en Insights |
| **Riego** | Los 4 factores del consejo, el horario por zonas y el agua (depósitos y reparto) | Factores y zonas, de Insights; agua, `_agua` (ya estaba) |
| **Economía** | Ingresos, gastos, saldo, desglose, movimientos, «+ Apuntar», el agua estimada de hoy y **Recomendaciones** (`vista.recomendaciones`: autonomía del depósito, lluvia, sensores que faltan, gasto de agua que sube) | Antes en Insights |

Las secciones que ya tenía el panel llegan como argumentos de `datos_finca(hoy=…, sensores=…, agua=…)`,
así `datos_finca.py` no importa `panel_parcela.py` (que es quien lo usa) y no hay import circular.

> **Cambio de plan durante la fase 5:** al principio el bloque solo tenía Riego, Sensores y Economía
> y lo de siempre seguía suelto debajo. Al verlo, se decidió que el riel organizase **toda** la parte
> de abajo del panel. «Agua» se une a «Riego» (hablan de lo mismo: depósitos, reparto y horario por
> zonas) para quedarse en cinco botones, que caben en el móvil.

## Qué se queda, qué se quita y por qué

| Bloque de Insights | Destino | Motivo |
|---|---|---|
| Riego de hoy: título, resumen y litros | **Se quita** | Ya lo dice la barra de riego del centro de mando (`.irr`: acción, litros, minutos, lluvia, depósito). Repetirlo dos pantallas más abajo era ruido. |
| Riego de hoy: los 4 factores (humedad, prob. lluvia, lluvia 24 h, depósitos) | **Sección «Riego»** | Es el *porqué* del consejo y no sale en ningún otro sitio. Van como 4 cifras grandes que cuentan. |
| Riego de hoy: horario por zonas | **Sección «Riego»** | Información nueva (qué zona, a qué hora, cuántos litros). |
| Próximas 24 h: una gráfica por sensor | **Sección «Predicción»** | La gráfica grande del panel solo enseña un sensor; aquí se ven todos de un vistazo. |
| Sensores de suelo (cobertura) | **Sección «Predicción»**, arriba | Es una sola barra; no merece sección propia. |
| Economía (KPIs, desglose, movimientos, «+ Apuntar») | **Sección «Economía»** | Entero. La lista de movimientos se acota en altura con scroll para no estirar el bloque. |
| Pregúntale a Demetreo | **Se quita del bloque** | El chat ya es flotante en `/dashboard` (botón abajo a la derecha). |
| Descargar lecturas (CSV / Excel) | **Cabecera del bloque** | Lo pide el issue. El «Exportar CSV ↓» de la gráfica sigue: ese baja solo el rango del sensor elegido. |
| Selector de parcela y «Ver panel» | **Se quita** | El panel ya tiene su selector. |

---

## Fase 0 · Plan y rama

- Rama `feature/dashboard-insights` desde `main`.
- Este documento.
- Línea base de tests: 1902 pasan; `test_riego_programado.py::test_programar_y_cerrar_avisan_a_quien_escucha_la_parcela[bd]`
  ya fallaba en `main` antes de empezar (no lo toca este trabajo).

## Fase 1 · Estado y textos fuera de «insights» (y la página fuera)

Se renombra sin cambiar la lógica (los tests de textos siguen igual). En el mismo commit se borra
`demeter/pages/insights.py`, su import en `pages/__init__.py`, el enlace «Insights» de la barra y su
entrada en `PESTANA_DE` (`components/layout.py`): la página usaba campos que el estado ya no tiene y
así ningún commit de la rama deja la app sin compilar.

| Antes | Ahora |
|---|---|
| `demeter/state/insights_state.py` · `InsightsState` | `demeter/state/datos_finca.py` · `DatosFincaState` |
| `demeter/state/insights_vista.py` | `demeter/state/datos_finca_vista.py` |
| `tests/test_insights_vista.py` | `tests/test_datos_finca_vista.py` |

Cambios en el estado:

- Sobra lo que solo usaba la página suelta: lista de parcelas, nombre y lugar, `cambiar_parcela`.
- Nuevo `seccion` (`"hoy"` · `"sensores"` · `"prediccion"` · `"riego"` · `"economia"`) y `elegir_seccion`, que valida el valor.
- `cargar` se engancha al `on_load` de `/dashboard`, junto a `ParcelaState.cargar`. Elige la
  misma parcela (`elegir_finca` con `?parcela=`), así que los dos estados hablan de la misma finca.

Peticiones (todas a la vez con `api.get_many`; cada una puede fallar por su lado y se pinta lo que haya):

| Dato | Endpoint |
|---|---|
| Consejo de riego | `GET /api/parcels/{id}/irrigation` |
| Predicción por sensor | `GET /api/sensors/{id}/prediction` |
| Cobertura de sensores | `GET /api/parcels/{id}/sensor-placement` |
| Movimientos | `GET /api/parcels/{id}/transactions` |
| Exportar | `GET /api/parcels/{id}/export.csv?format=csv|excel` |
| Apuntar | `POST /api/parcels/{id}/transactions` (solo admin y técnico) |

> `irrigation` se pide dos veces (centro de mando y este bloque). Es una petición barata y así los
> dos estados no dependen del orden en que Reflex ejecute los `on_load`.

## Fase 2 · El bloque con riel lateral

`demeter/components/datos_finca.py` → `datos_finca()`, que `panel_parcela._detalle()` coloca justo
debajo del centro de mando; es lo único que hay ahí.

Estructura:

```
section.sec.df#datos
  header.df__cab  h2 «Datos de la finca» + frase   [Descargar lecturas] [Para Excel]
  .df__caja.glass
    nav.df__riel[role=tablist][aria-orientation=vertical]   (style --i = índice activo)
      span.df__marca            ← la pastilla de tinta que se desliza
      button.df__b[role=tab][aria-selected] × 5   (icono + span.df__lbl con el nombre)
    .df__vista[role=tabpanel]
      rx.match(seccion, hoy | sensores | prediccion | riego | economia)
```

- **Accesible**: `role="tablist"`/`tab`/`tabpanel`, `aria-selected`, `aria-controls`; el nombre
  visible de cada botón es su etiqueta.
- `rx.match` cambia los nodos del DOM al cambiar de sección: por eso las animaciones de entrada
  se repiten solas sin JavaScript.

Estilos en `assets/app/datos.css` (prefijo `.df-`, va tras `parcela.css` y reutiliza sus
variables `--p-*` y su `@keyframes cm-entra`):

- Riel: 196 px de ancho, fondo de tarjeta (`--p-card`), botones de 44 px con icono y nombre; la
  marca (tinta) se mueve con `transform: translateY(calc(var(--i) * 48px))` y la curva `--ease-out`.
- Vista: tarjetas en rejilla tipo «bento»; cada hija directa lleva `--k` (1, 2, 3…) y entra con
  `cm-entra 520ms var(--ease-out) calc(var(--k) * 70ms) backwards`.
- Móvil (≤ 760 px): el riel pasa a fila de 5 botones encima (nombre bajo el icono) y la marca se desliza en X.
- `prefers-reduced-motion`: solo un fundido corto; ni desplazamiento, ni desenfoque, ni contador.
- Modo oscuro: la marca pasa a papel claro y el botón activo a tinta.

## Fase 3 · Cifras que cuentan

`assets/proto/cuenta.js` (se carga con `prototipo.preparar(..., scripts=("mascota.js", "cuenta.js"))`).

- Busca `[data-cuenta]`; cuando un elemento aparece (o cambia su valor) anima la **primera cifra**
  de su texto desde 0 hasta el valor final en 900 ms con salida suave, respetando el formato
  español (`1.850,50 €`, `42 %`).
- Escribe sobre el **mismo nodo de texto** que pinta React (`nodeValue`), nunca reemplaza nodos:
  así React lo sigue encontrando en la siguiente actualización.
- Un único `MutationObserver` por pestaña (si Reflex vuelve a importar el script, se desconecta
  el anterior).
- Con `prefers-reduced-motion` no hace nada.

## Fase 4 · Adiós a lo que quedaba de Insights

- (La página y su enlace ya salieron en la fase 1.)
- `assets/app/insights.css` (hecho en la fase 2, con el bloque): las reglas del chat (`.dm-chat…`) pasan a `assets/app/chatbot.css`;
  van **al principio** para que los ajustes del panel flotante las sigan pisando como antes; el resto se reescribe en `datos.css`. `components/tema.py` precarga `datos.css`.
- Chatbot: los nodos con enlace a `/insights` apuntan a `/dashboard#datos` y sus textos dicen
  «en el panel, en Datos de la finca». `ruta_enlace` lleva cualquier `/dashboard…` a la finca del chat.
- Docs que nombraban Insights: `chatbot.md`, `exportacion.md`, `diseno.md`, `demo/guion.md`,
  `demo/plan-b.md`, `arquitectura.md`. `insights.md` se borra (lo sustituye este documento).
- Se mantiene el nombre **insights** donde es de la API (tag `insights` en `routes.py`,
  `docs/insights-contrato.md`, `tests/test_insights.py`): es el contrato del backend, no la página.
- Un enlace viejo a `/insights` cae en la página 404 de siempre.

## Fase 5 · Verificación

- `pytest` completo.
- Navegador: `/dashboard?parcela=1` → el bloque sale bajo el gemelo, el riel cambia de sección con
  animación, las cifras cuentan, «Descargar lecturas» baja el CSV, «+ Apuntar» guarda un gasto,
  modo oscuro y ancho de móvil.

## Dónde está el código

| Pieza | Fichero |
|---|---|
| Bloque (riel + secciones) | `demeter/components/datos_finca.py` |
| Dónde se coloca | `demeter/components/panel_parcela.py` (`_detalle`) |
| Carga en la página | `demeter/pages/dashboard.py` (`on_load`) |
| Estado (pide a la API) | `demeter/state/datos_finca.py` |
| Textos y gráficas (funciones puras) | `demeter/state/datos_finca_vista.py` |
| Estilos | `assets/app/datos.css` |
| Contador de cifras | `assets/proto/cuenta.js` |
| Pruebas | `tests/test_datos_finca_vista.py`, `tests/test_datos_finca.py` |
