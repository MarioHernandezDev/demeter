# Catálogo de cultivos

> **Issue #173** (partes a y b) · Autor: David · Datos en `demeter/db/cultivos_datos.py`

## Aviso: valores orientativos

Los rangos y el Kc de esta tabla son **orientativos**. Los he puesto de conocimiento general (el Kc, a partir
de las tablas de la FAO-56 y del `CROP_KC` que ya usa el riego) y **ningún agrónomo los ha validado**. Valen
para la demo y para probar el mecanismo de umbrales por cultivo; para decisiones reales de cultivo hay que
revisarlos con quien sepa.

## Qué es un rango

Es el **margen de aviso**: fuera de él, el motor de alertas abre una alerta. **No es el óptimo agronómico.**
Si lo fuera (un aguacate rinde mejor entre 20 y 28 ºC), la demo estaría dando alertas todo el día, porque el
simulador oscila entre 9 y 29 ºC. Por eso la temperatura mínima es la de «aquí ya hay riesgo de daño por
frío» y no la de «aquí crece cómodo».

Solo hay rangos de `temperatura` (ºC), `humedad_suelo` (%) y `humedad_ambiente` (%). La luminosidad y el nivel
del depósito no dependen del cultivo: esos sensores siguen con su propio umbral.

## Cómo se usan

- El motor de alertas (`demeter/services/umbrales.py`) decide el umbral de un sensor: si alguien lo cambió a
  mano (`sensors.custom_thresholds`), manda el del sensor; si no, el rango del cultivo plantado; y si no hay
  cultivo o rango, el del sensor, como siempre.
- Para saber qué cultivo hay, el motor lee el **texto** del cultivo de la zona o de la finca
  (`zones.crop` o `parcels.crop`) y lo busca con `demeter.db.cultivos.crop_range(nombre, tipo)`. La búsqueda
  ignora mayúsculas, espacios de más y tildes (pero conserva la «ñ»): «Maíz», «maiz» y «MAÍZ» son el mismo.
- **`plantings` es informativa.** Nadie decide nada con ella todavía y **no se mantiene sola**: si se crea
  una finca o una zona nueva, no aparece una plantación. Quien necesite el cultivo de una finca debe
  buscarlo por el nombre, no por `plantings`.

## De dónde salen los datos

| Situación | Qué pasa |
|---|---|
| Base de datos nueva (`reset_demo`) | La migración `b91e5d3a7c42` mete los cultivos; después `cultivos_datos.seed_cultivos` planta las 3 fincas del seed. |
| Base de datos que ya tenía fincas | La misma migración crea una plantación por finca y por zona de cultivo a partir de su texto, con la fecha de alta de la finca. Si el texto no casa con ningún cultivo de la lista, se **deja como estaba**: no se crea cultivo ni plantación y el texto sigue en la finca o la zona (su sensor sigue con su umbral). |
| Fincas creadas después (por ejemplo, Los Cerros con `finca_demo`) | Su cultivo sigue funcionando por el texto, pero **no tienen plantación**. |

La migración es idempotente: no duplica un cultivo que ya exista ni pisa un rango corregido a mano. Su bajada
**vacía** las tres tablas.

También marca `sensors.custom_thresholds = True` en los sensores cuyo umbral se apartaba del de partida de su
tipo (temperatura 8/35, humedad del suelo 25/60, humedad ambiente 30/85, luminosidad —/100, depósito 20/—):
alguien lo había cambiado antes de que existiera la marca, y no debe pasar a seguir el rango del cultivo sin
que nadie lo decida. La bajada no lo deshace.

## Cómo añadir o cambiar un cultivo

1. Para una base de datos ya migrada: `cultivos.create_crop(...)` y `cultivos.set_crop_range(...)`.
2. Para que lo traiga todo `reset_demo`: añádelo a `CULTIVOS` en `cultivos_datos.py`. **Editar esa lista no
   cambia las bases de datos que ya se migraron**, y la migración `b91e5d3a7c42` **no se toca**: lleva su
   propia copia congelada de los 34 cultivos, para que haga siempre lo mismo. Si un cambio tiene que llegar a
   bases ya migradas, se escribe una migración nueva.
3. Si es de los 3 de la demo (aguacate, mango o tomate), pasa `tests/test_cultivos_datos.py`: comprueba que el
   histórico de 30 días queda dentro del rango y que cada escenario lo cruza.

## Los cultivos

| Cultivo | Nombre científico | Grupo | Kc | Temperatura (ºC) | Humedad del suelo (%) | Humedad ambiente (%) |
|---|---|---|---|---|---|---|
| Aguacate | *Persea americana* | Frutal subtropical | 0.75 | 5 – 35 | 28 – 60 | 35 – 90 |
| Mango | *Mangifera indica* | Frutal subtropical | 0.70 | 6 – 36 | 25 – 60 | 30 – 85 |
| Chirimoya | *Annona cherimola* | Frutal subtropical | 0.80 | 5 – 36 | 28 – 60 | 40 – 85 |
| Papaya | *Carica papaya* | Frutal subtropical | 1.00 | 10 – 38 | 30 – 65 | 40 – 90 |
| Guayaba | *Psidium guajava* | Frutal subtropical | 0.85 | 8 – 38 | 25 – 60 | 30 – 85 |
| Lichi | *Litchi chinensis* | Frutal subtropical | 0.85 | 5 – 35 | 28 – 60 | 40 – 90 |
| Níspero | *Eriobotrya japonica* | Frutal subtropical | 0.85 | -2 – 36 | 25 – 60 | 30 – 85 |
| Caqui | *Diospyros kaki* | Frutal subtropical | 0.85 | -5 – 38 | 25 – 60 | 30 – 85 |
| Platanera | *Musa acuminata* | Frutal subtropical | 1.10 | 12 – 38 | 35 – 70 | 50 – 90 |
| Caña de azúcar | *Saccharum officinarum* | Cultivo industrial | 1.25 | 10 – 40 | 30 – 70 | 40 – 90 |
| Limonero | *Citrus limon* | Cítrico | 0.70 | 0 – 38 | 25 – 60 | 30 – 85 |
| Naranjo | *Citrus sinensis* | Cítrico | 0.70 | 0 – 38 | 25 – 60 | 30 – 85 |
| Mandarino | *Citrus reticulata* | Cítrico | 0.65 | 0 – 38 | 25 – 60 | 30 – 85 |
| Olivo | *Olea europaea* | Frutal y cultivo leñoso | 0.70 | -3 – 38 | 20 – 55 | 25 – 85 |
| Almendro | *Prunus dulcis* | Frutal y cultivo leñoso | 0.90 | -2 – 38 | 20 – 55 | 25 – 80 |
| Vid | *Vitis vinifera* | Frutal y cultivo leñoso | 0.70 | 0 – 38 | 20 – 55 | 30 – 80 |
| Tomate | *Solanum lycopersicum* | Hortícola | 1.05 | 5 – 35 | 30 – 65 | 35 – 85 |
| Pimiento | *Capsicum annuum* | Hortícola | 1.05 | 8 – 35 | 30 – 65 | 40 – 85 |
| Pepino | *Cucumis sativus* | Hortícola | 1.00 | 10 – 35 | 35 – 70 | 45 – 90 |
| Calabacín | *Cucurbita pepo* | Hortícola | 0.95 | 8 – 35 | 30 – 65 | 40 – 85 |
| Berenjena | *Solanum melongena* | Hortícola | 1.05 | 10 – 35 | 30 – 65 | 40 – 85 |
| Judía verde | *Phaseolus vulgaris* | Hortícola | 1.05 | 8 – 32 | 30 – 65 | 40 – 85 |
| Lechuga | *Lactuca sativa* | Hortícola | 1.00 | 2 – 28 | 35 – 70 | 40 – 85 |
| Fresa | *Fragaria x ananassa* | Hortícola | 0.85 | 2 – 30 | 35 – 70 | 40 – 85 |
| Melón | *Cucumis melo* | Hortícola | 1.05 | 10 – 36 | 28 – 60 | 35 – 80 |
| Sandía | *Citrullus lanatus* | Hortícola | 1.00 | 10 – 36 | 28 – 60 | 35 – 80 |
| Patata | *Solanum tuberosum* | Hortícola | 1.15 | 4 – 30 | 35 – 70 | 40 – 85 |
| Cebolla | *Allium cepa* | Hortícola | 1.05 | 0 – 30 | 30 – 60 | 35 – 80 |
| Ajo | *Allium sativum* | Hortícola | 1.00 | 0 – 30 | 25 – 55 | 30 – 80 |
| Zanahoria | *Daucus carota* | Hortícola | 1.05 | 2 – 30 | 30 – 65 | 35 – 85 |
| Maíz | *Zea mays* | Hortícola | 1.20 | 8 – 38 | 30 – 65 | 35 – 85 |
| Espinaca | *Spinacia oleracea* | Hortícola | 1.00 | 0 – 26 | 35 – 70 | 40 – 85 |
| Brócoli | *Brassica oleracea var. italica* | Hortícola | 1.05 | 2 – 28 | 35 – 70 | 40 – 85 |
| Coliflor | *Brassica oleracea var. botrytis* | Hortícola | 1.05 | 2 – 28 | 35 – 70 | 40 – 85 |

El Kc de aguacate, mango, chirimoya y tomate es el de `CROP_KC` en `demeter/services/irrigation.py`: una
prueba obliga a que coincidan mientras existan las dos tablas.
