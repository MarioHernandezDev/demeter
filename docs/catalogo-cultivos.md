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

## La ficha de cada cultivo

Además de los márgenes de aviso, cada cultivo tiene una ficha ampliada (`demeter/services/fichas_cultivo.py`):

- **Categoría y dibujo** (🥑 subtropicales, 🍋 cítricos, 🫒 olivo y vid…): las pestañas de la pantalla.
- **Calendario de 12 meses** con la siembra o plantación (🌱) y la cosecha (🧺). La pantalla marca el mes actual y
  permite filtrar «se siembra en este mes» o «se cosecha en este mes».
- **Enfermedades y plagas a vigilar**, con las condiciones que las favorecen y un consejo corto. No es un
  diagnóstico ni una receta de tratamiento.
- **Buenos compañeros y mejor lejos de**: asociaciones de cultivos que suelen citarse en agricultura ecológica.
- **Agua orientativa**: `Kc × 4 mm` de evapotranspiración de referencia al día, en litros por m², y lo que cuesta
  ese agua por hectárea y día con los 0,60 €/m³ del panel de economía.

Esta información está en código y no en la base de datos: sirve en cualquier instalación y no necesita migración.
Todo es **orientativo**: fechas, plagas y asociaciones son de conocimiento general para el sur de España y ningún
agrónomo las ha validado.

## Cómo llegan los cultivos nuevos a una base de datos que ya existe

La migración solo trae los 34 cultivos de partida. Los demás los añade `python -m demeter.db.seed` (o
`reset_demo`): es idempotente, no pisa un rango corregido a mano y no duplica nada.

## Los 101 cultivos

| Cultivo | Nombre científico | Categoría | Kc | Temperatura (ºC) | Humedad del suelo (%) | Humedad ambiente (%) |
|---|---|---|---|---|---|---|
| 🥑 Aguacate | *Persea americana* | 🥑 Subtropicales | 0.75 | 5 – 35 | 28 – 60 | 35 – 90 |
| 🥭 Mango | *Mangifera indica* | 🥑 Subtropicales | 0.70 | 6 – 36 | 25 – 60 | 30 – 85 |
| 🍈 Chirimoya | *Annona cherimola* | 🥑 Subtropicales | 0.80 | 5 – 36 | 28 – 60 | 40 – 85 |
| 🍈 Papaya | *Carica papaya* | 🥑 Subtropicales | 1.00 | 10 – 38 | 30 – 65 | 40 – 90 |
| 🍐 Guayaba | *Psidium guajava* | 🥑 Subtropicales | 0.85 | 8 – 38 | 25 – 60 | 30 – 85 |
| 🍒 Lichi | *Litchi chinensis* | 🥑 Subtropicales | 0.85 | 5 – 35 | 28 – 60 | 40 – 90 |
| 🍑 Níspero | *Eriobotrya japonica* | 🥑 Subtropicales | 0.85 | -2 – 36 | 25 – 60 | 30 – 85 |
| 🍊 Caqui | *Diospyros kaki* | 🥑 Subtropicales | 0.85 | -5 – 38 | 25 – 60 | 30 – 85 |
| 🍌 Platanera | *Musa acuminata* | 🥑 Subtropicales | 1.10 | 12 – 38 | 35 – 70 | 50 – 90 |
| 🎋 Caña de azúcar | *Saccharum officinarum* | 🌻 Industriales | 1.25 | 10 – 40 | 30 – 70 | 40 – 90 |
| 🍋 Limonero | *Citrus limon* | 🍋 Cítricos | 0.70 | 0 – 38 | 25 – 60 | 30 – 85 |
| 🍊 Naranjo | *Citrus sinensis* | 🍋 Cítricos | 0.70 | 0 – 38 | 25 – 60 | 30 – 85 |
| 🍊 Mandarino | *Citrus reticulata* | 🍋 Cítricos | 0.65 | 0 – 38 | 25 – 60 | 30 – 85 |
| 🫒 Olivo | *Olea europaea* | 🫒 Olivo y vid | 0.70 | -3 – 38 | 20 – 55 | 25 – 85 |
| 🌰 Almendro | *Prunus dulcis* | 🌰 Frutos secos | 0.90 | -2 – 38 | 20 – 55 | 25 – 80 |
| 🍇 Vid | *Vitis vinifera* | 🫒 Olivo y vid | 0.70 | 0 – 38 | 20 – 55 | 30 – 80 |
| 🍅 Tomate | *Solanum lycopersicum* | 🍅 Hortalizas de fruto | 1.05 | 5 – 35 | 30 – 65 | 35 – 85 |
| 🫑 Pimiento | *Capsicum annuum* | 🍅 Hortalizas de fruto | 1.05 | 8 – 35 | 30 – 65 | 40 – 85 |
| 🥒 Pepino | *Cucumis sativus* | 🍅 Hortalizas de fruto | 1.00 | 10 – 35 | 35 – 70 | 45 – 90 |
| 🥒 Calabacín | *Cucurbita pepo* | 🍅 Hortalizas de fruto | 0.95 | 8 – 35 | 30 – 65 | 40 – 85 |
| 🍆 Berenjena | *Solanum melongena* | 🍅 Hortalizas de fruto | 1.05 | 10 – 35 | 30 – 65 | 40 – 85 |
| 🫛 Judía verde | *Phaseolus vulgaris* | 🫘 Leguminosas | 1.05 | 8 – 32 | 30 – 65 | 40 – 85 |
| 🥬 Lechuga | *Lactuca sativa* | 🥬 Hortalizas de hoja | 1.00 | 2 – 28 | 35 – 70 | 40 – 85 |
| 🍓 Fresa | *Fragaria x ananassa* | 🫐 Frutos rojos | 0.85 | 2 – 30 | 35 – 70 | 40 – 85 |
| 🍈 Melón | *Cucumis melo* | 🍅 Hortalizas de fruto | 1.05 | 10 – 36 | 28 – 60 | 35 – 80 |
| 🍉 Sandía | *Citrullus lanatus* | 🍅 Hortalizas de fruto | 1.00 | 10 – 36 | 28 – 60 | 35 – 80 |
| 🥔 Patata | *Solanum tuberosum* | 🥕 Raíz, bulbo y tallo | 1.15 | 4 – 30 | 35 – 70 | 40 – 85 |
| 🧅 Cebolla | *Allium cepa* | 🥕 Raíz, bulbo y tallo | 1.05 | 0 – 30 | 30 – 60 | 35 – 80 |
| 🧄 Ajo | *Allium sativum* | 🥕 Raíz, bulbo y tallo | 1.00 | 0 – 30 | 25 – 55 | 30 – 80 |
| 🥕 Zanahoria | *Daucus carota* | 🥕 Raíz, bulbo y tallo | 1.05 | 2 – 30 | 30 – 65 | 35 – 85 |
| 🌽 Maíz | *Zea mays* | 🌾 Cereales y forrajes | 1.20 | 8 – 38 | 30 – 65 | 35 – 85 |
| 🥬 Espinaca | *Spinacia oleracea* | 🥬 Hortalizas de hoja | 1.00 | 0 – 26 | 35 – 70 | 40 – 85 |
| 🥦 Brócoli | *Brassica oleracea var. italica* | 🥦 Coles | 1.05 | 2 – 28 | 35 – 70 | 40 – 85 |
| 🥦 Coliflor | *Brassica oleracea var. botrytis* | 🥦 Coles | 1.05 | 2 – 28 | 35 – 70 | 40 – 85 |
| 🌵 Chumbera | *Opuntia ficus-indica* | 🥑 Subtropicales | 0.50 | -2 – 42 | 10 – 45 | 20 – 80 |
| 🍈 Higuera | *Ficus carica* | 🍑 Frutales | 0.70 | -8 – 40 | 20 – 55 | 25 – 80 |
| 🍎 Granado | *Punica granatum* | 🍑 Frutales | 0.75 | -8 – 42 | 20 – 55 | 25 – 80 |
| 🌴 Palmera datilera | *Phoenix dactylifera* | 🥑 Subtropicales | 0.90 | -3 – 45 | 20 – 55 | 15 – 75 |
| 🍈 Maracuyá | *Passiflora edulis* | 🥑 Subtropicales | 0.90 | 8 – 36 | 30 – 65 | 45 – 90 |
| 🐉 Pitaya | *Hylocereus undatus* | 🥑 Subtropicales | 0.60 | 8 – 38 | 15 – 50 | 40 – 85 |
| 🍈 Feijoa | *Acca sellowiana* | 🥑 Subtropicales | 0.80 | -8 – 36 | 25 – 60 | 35 – 85 |
| 🥝 Kiwi | *Actinidia deliciosa* | 🍑 Frutales | 1.05 | -10 – 36 | 35 – 70 | 45 – 90 |
| 🌰 Macadamia | *Macadamia integrifolia* | 🥑 Subtropicales | 0.80 | 0 – 36 | 28 – 60 | 40 – 90 |
| 🍊 Pomelo | *Citrus x paradisi* | 🍋 Cítricos | 0.70 | 0 – 38 | 25 – 60 | 30 – 85 |
| 🍋 Lima | *Citrus aurantiifolia* | 🍋 Cítricos | 0.70 | 3 – 38 | 25 – 60 | 35 – 85 |
| 🍑 Melocotonero | *Prunus persica* | 🍑 Frutales | 0.90 | -15 – 38 | 25 – 60 | 30 – 80 |
| 🍑 Albaricoquero | *Prunus armeniaca* | 🍑 Frutales | 0.85 | -15 – 38 | 22 – 58 | 30 – 80 |
| 🍑 Ciruelo | *Prunus domestica* | 🍑 Frutales | 0.90 | -15 – 36 | 25 – 60 | 30 – 80 |
| 🍒 Cerezo | *Prunus avium* | 🍑 Frutales | 0.90 | -15 – 34 | 28 – 62 | 35 – 85 |
| 🍎 Manzano | *Malus domestica* | 🍑 Frutales | 0.95 | -15 – 34 | 28 – 62 | 35 – 85 |
| 🍐 Peral | *Pyrus communis* | 🍑 Frutales | 0.95 | -15 – 34 | 28 – 62 | 35 – 85 |
| 🍐 Membrillo | *Cydonia oblonga* | 🍑 Frutales | 0.90 | -15 – 36 | 25 – 60 | 30 – 85 |
| 🌰 Nogal | *Juglans regia* | 🌰 Frutos secos | 1.05 | -15 – 36 | 28 – 62 | 35 – 85 |
| 🌰 Avellano | *Corylus avellana* | 🌰 Frutos secos | 0.90 | -15 – 34 | 28 – 62 | 40 – 90 |
| 🌰 Pistachero | *Pistacia vera* | 🌰 Frutos secos | 0.80 | -10 – 42 | 15 – 50 | 20 – 75 |
| 🌰 Castaño | *Castanea sativa* | 🌰 Frutos secos | 0.90 | -15 – 34 | 30 – 65 | 40 – 90 |
| 🫘 Algarrobo | *Ceratonia siliqua* | 🌰 Frutos secos | 0.65 | -4 – 42 | 15 – 50 | 20 – 80 |
| 🫐 Arándano | *Vaccinium corymbosum* | 🫐 Frutos rojos | 0.85 | -15 – 32 | 35 – 70 | 45 – 90 |
| 🍓 Frambuesa | *Rubus idaeus* | 🫐 Frutos rojos | 0.85 | -15 – 32 | 35 – 70 | 45 – 90 |
| 🎃 Calabaza | *Cucurbita maxima* | 🍅 Hortalizas de fruto | 0.95 | 8 – 36 | 30 – 65 | 40 – 85 |
| 🌶️ Guindilla | *Capsicum frutescens* | 🍅 Hortalizas de fruto | 1.00 | 10 – 38 | 25 – 60 | 35 – 80 |
| 🥬 Acelga | *Beta vulgaris var. cicla* | 🥬 Hortalizas de hoja | 1.00 | 0 – 30 | 35 – 70 | 40 – 85 |
| 🥬 Rúcula | *Eruca vesicaria* | 🥬 Hortalizas de hoja | 0.95 | 0 – 28 | 35 – 70 | 40 – 85 |
| 🥬 Escarola | *Cichorium endivia* | 🥬 Hortalizas de hoja | 1.00 | -2 – 28 | 35 – 70 | 40 – 85 |
| 🥬 Apio | *Apium graveolens* | 🥬 Hortalizas de hoja | 1.05 | 2 – 28 | 40 – 75 | 45 – 90 |
| 🥬 Canónigo | *Valerianella locusta* | 🥬 Hortalizas de hoja | 0.90 | -8 – 25 | 35 – 70 | 45 – 90 |
| 🥬 Col | *Brassica oleracea var. capitata* | 🥦 Coles | 1.05 | -2 – 28 | 35 – 70 | 40 – 85 |
| 🥬 Col rizada | *Brassica oleracea var. sabellica* | 🥦 Coles | 1.00 | -8 – 28 | 35 – 70 | 40 – 85 |
| 🥬 Coles de Bruselas | *Brassica oleracea var. gemmifera* | 🥦 Coles | 1.05 | -5 – 26 | 35 – 70 | 40 – 85 |
| 🥬 Lombarda | *Brassica oleracea var. capitata f. rubra* | 🥦 Coles | 1.05 | -2 – 28 | 35 – 70 | 40 – 85 |
| 🥬 Nabo | *Brassica rapa subsp. rapa* | 🥦 Coles | 0.95 | -2 – 28 | 30 – 65 | 40 – 85 |
| 🥬 Rábano | *Raphanus sativus* | 🥦 Coles | 0.90 | 0 – 28 | 35 – 70 | 40 – 85 |
| 🍠 Remolacha | *Beta vulgaris* | 🥕 Raíz, bulbo y tallo | 1.05 | 0 – 30 | 30 – 65 | 35 – 85 |
| 🧅 Puerro | *Allium porrum* | 🥕 Raíz, bulbo y tallo | 1.05 | -5 – 30 | 30 – 65 | 40 – 85 |
| 🍠 Boniato | *Ipomoea batatas* | 🥕 Raíz, bulbo y tallo | 1.05 | 10 – 38 | 25 – 60 | 40 – 85 |
| 🌱 Espárrago | *Asparagus officinalis* | 🥕 Raíz, bulbo y tallo | 0.95 | -5 – 36 | 25 – 60 | 35 – 80 |
| 🌿 Alcachofa | *Cynara cardunculus var. scolymus* | 🥕 Raíz, bulbo y tallo | 0.95 | -3 – 34 | 30 – 65 | 40 – 85 |
| 🌿 Hinojo | *Foeniculum vulgare* | 🥕 Raíz, bulbo y tallo | 1.00 | 0 – 32 | 28 – 62 | 35 – 80 |
| 🫛 Haba | *Vicia faba* | 🫘 Leguminosas | 1.00 | -5 – 28 | 30 – 65 | 40 – 85 |
| 🫛 Guisante | *Pisum sativum* | 🫘 Leguminosas | 1.00 | -3 – 28 | 30 – 65 | 40 – 85 |
| 🫘 Garbanzo | *Cicer arietinum* | 🫘 Leguminosas | 0.90 | 0 – 34 | 20 – 55 | 30 – 80 |
| 🫘 Lenteja | *Lens culinaris* | 🫘 Leguminosas | 0.90 | -2 – 32 | 20 – 55 | 30 – 80 |
| 🌱 Alfalfa | *Medicago sativa* | 🫘 Leguminosas | 0.95 | -10 – 38 | 25 – 60 | 30 – 85 |
| 🌾 Trigo | *Triticum aestivum* | 🌾 Cereales y forrajes | 1.05 | -10 – 34 | 25 – 60 | 30 – 85 |
| 🌾 Cebada | *Hordeum vulgare* | 🌾 Cereales y forrajes | 1.00 | -10 – 34 | 25 – 60 | 30 – 85 |
| 🌾 Avena | *Avena sativa* | 🌾 Cereales y forrajes | 1.00 | -10 – 32 | 25 – 60 | 35 – 85 |
| 🌾 Arroz | *Oryza sativa* | 🌾 Cereales y forrajes | 1.20 | 12 – 38 | 60 – 95 | 50 – 95 |
| 🌾 Sorgo | *Sorghum bicolor* | 🌾 Cereales y forrajes | 1.00 | 8 – 40 | 20 – 55 | 25 – 80 |
| 🌻 Girasol | *Helianthus annuus* | 🌻 Industriales | 1.05 | 2 – 38 | 25 – 60 | 30 – 80 |
| ☁️ Algodón | *Gossypium hirsutum* | 🌻 Industriales | 1.10 | 12 – 42 | 25 – 60 | 30 – 80 |
| 🍠 Remolacha azucarera | *Beta vulgaris subsp. vulgaris* | 🌻 Industriales | 1.05 | 0 – 32 | 30 – 65 | 35 – 85 |
| 🌿 Albahaca | *Ocimum basilicum* | 🌿 Aromáticas | 1.00 | 10 – 35 | 30 – 65 | 40 – 85 |
| 🌿 Romero | *Salvia rosmarinus* | 🌿 Aromáticas | 0.55 | -10 – 40 | 12 – 45 | 20 – 75 |
| 🌿 Tomillo | *Thymus vulgaris* | 🌿 Aromáticas | 0.60 | -12 – 40 | 12 – 45 | 20 – 75 |
| 🌿 Orégano | *Origanum vulgare* | 🌿 Aromáticas | 0.60 | -10 – 38 | 12 – 45 | 20 – 75 |
| 🌿 Menta | *Mentha spicata* | 🌿 Aromáticas | 1.00 | -5 – 34 | 40 – 75 | 45 – 90 |
| 🌿 Perejil | *Petroselinum crispum* | 🌿 Aromáticas | 0.90 | -3 – 30 | 30 – 65 | 40 – 85 |
| 🌿 Cilantro | *Coriandrum sativum* | 🌿 Aromáticas | 0.90 | 0 – 30 | 30 – 65 | 35 – 85 |
| 💜 Lavanda | *Lavandula angustifolia* | 🌿 Aromáticas | 0.60 | -12 – 38 | 12 – 45 | 20 – 75 |
| 🌿 Salvia | *Salvia officinalis* | 🌿 Aromáticas | 0.65 | -8 – 38 | 12 – 45 | 20 – 75 |
| 🌼 Manzanilla | *Matricaria chamomilla* | 🌿 Aromáticas | 0.85 | -5 – 32 | 25 – 60 | 30 – 80 |

El Kc de aguacate, mango, chirimoya y tomate es el de `CROP_KC` en `demeter/services/irrigation.py`: una
prueba obliga a que coincidan mientras existan las dos tablas.
