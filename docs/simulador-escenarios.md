# Escenarios de crisis del simulador

Sirven para **provocar alertas en directo durante la demo**: durante unos minutos, los sensores de una
finca mandan valores anómalos (una helada, una ola de calor, un fallo de riego, una sequía). La API
abre la alerta cuando la lectura cruza el umbral y la cierra cuando el valor vuelve a la normalidad.
Los escenarios **solo cambian los valores que el simulador manda**: no tocan la API ni la base de datos.

Código: `simulator/escenarios.py`. Pruebas: `tests/test_simulator_escenarios.py`. Tarjeta: #16 [B5].

## Cómo se lanzan

```powershell
python -m simulator --rapido --escenario helada --en 3 --dura 10
```

Arranca normal; a los 3 minutos empieza la helada y dura 10 minutos. **Todos los minutos son reales**
(los de reloj), aunque con `--rapido` pase un día simulado cada 24 minutos.

| Opción | Qué hace | Por defecto |
|---|---|---|
| `--escenario` | `helada`, `ola_calor`, `fallo_riego` o `sequia` | (ninguno: simulación normal) |
| `--en MIN` | Minutos hasta que empieza | `0` (nada más arrancar) |
| `--dura MIN` | Minutos que dura, **con la entrada y la recuperación incluidas** (mínimo 2) | `10` |
| `--finca TEXTO` | Finca a la que afecta: el nombre o un trozo, sin mayúsculas ni tildes (`costa`, `rio`, `vega`) | la primera del seed |

`--en`, `--dura` y `--finca` sin `--escenario` se rechazan (no harían nada). Solo hay **un escenario por
ejecución**; para encadenar dos, se lanza otra vez.

## Qué provoca cada uno

Los valores son **objetivos absolutos**: el valor se lleva hacia ese número a cualquier hora del día
(con un desvío fijo, una helada a las 3 de la tarde no llegaría a cruzar el umbral).

| Escenario | Sensores que toca | Valor objetivo | Umbral que cruza | Alertas |
|---|---|---|---|---|
| `helada` | temperatura | 3 ºC | mínimo 8 ºC | temperatura baja |
| `ola_calor` | temperatura / humedad ambiente | 39 ºC / 22 % | máximo 35 ºC / mínimo 30 % | temperatura alta y humedad ambiente baja |
| `fallo_riego` | humedad del suelo | 20 % | mínimo 25 % | humedad del suelo baja |
| `sequia` | humedad del suelo / nivel del depósito | 18 % / 12 % | mínimo 25 % / mínimo 20 % | suelo bajo y depósito bajo |

Solo se tocan los sensores de la finca elegida y de esos tipos; el resto de sensores y de fincas sigue normal.

## Las tres fases

```
intensidad
    1 |          ______________
      |         /              \
    0 |________/                \________  tiempo
      espera  entra  se mantiene  sale   normal
              (1 min)             (1 min)
```

1. **Espera** (`--en`): todo normal.
2. **Entra** (1 minuto): el valor baja o sube hacia el objetivo. La alerta salta a los 40-50 segundos de
   empezar, cuando cruza el umbral.
3. **Se mantiene**: el valor está en el objetivo, con un pequeño temblor.
4. **Sale** (1 minuto): vuelve a su valor normal y **la alerta se cierra sola**.

El simulador avisa en la terminal de cada cambio de fase (líneas que empiezan por `>>>`), para saber
cuándo tiene que haber saltado la alerta.

## Para la demo

- Con `--dura 2` no hay fase de «se mantiene»: la alerta dura unos 30-40 segundos. Para que se vea en el
  dashboard y en `/alertas`, mejor **`--dura 8`** o más.
- El escenario **no se puede lanzar sobre la marcha**: se decide al arrancar el simulador. Para una crisis
  a mitad de demo, arranca el simulador con `--en` suficiente (por ejemplo `--en 5`).
- Elige la finca que quieras que sufra la crisis con `--finca`. Con 3 fincas, una en rojo y dos normales se
  ve mejor que las tres a la vez.
- Se puede repetir igual con `--semilla N`.

## Repartir los sensores con otra fuente (`--excluir`)

Si a la vez emite otra fuente (la app del móvil, `movil/`), las dos escribirían en los mismos sensores y se
pisarían. `--excluir` hace que el simulador emita **todos menos** los que lleva la otra fuente:

```powershell
python -m simulator --rapido --excluir costa          # todos menos los de Finca La Costa
python -m simulator --rapido --excluir t001,h001      # todos menos esos dos sensores
python -m simulator --rapido --excluir costa,t002     # se pueden mezclar fincas y códigos
```

- Cada elemento es un **código** del seed (`t001`) o una **finca** (nombre o trozo, sin tildes ni mayúsculas, como
  `--finca`), que excluye todos sus sensores.
- Con `--sensores`, primero se elige y luego se quita: un sensor en las dos listas se excluye.
- Se rechaza antes de arrancar un elemento desconocido, un trozo que encaje con varias fincas y una lista que no deje
  **ningún** sensor. Con `--escenario`, si la finca del escenario queda excluida, tampoco arranca.
- **En Docker** el comando del simulador está fijo en `docker-compose.yml`. Para configurarlo sin tocarlo, el simulador
  lee la variable **`DEMETER_SIMULADOR_EXCLUIR`** (misma sintaxis; `--excluir` manda sobre ella). El `docker-compose.yml`
  tiene que pasarla al contenedor (`DEMETER_SIMULADOR_EXCLUIR: ${DEMETER_SIMULADOR_EXCLUIR:-}`).
- **Los sensores excluidos tienen que recibir lecturas de la otra fuente durante toda la demo**: si no, a los 10 min
  saltará la alerta «sin señal». El simulador los lista al arrancar (`Excluidos N sensores…`).
- Un sensor de una finca creada desde el editor nunca se simula, así que no hace falta excluirlo.

## Limitaciones

- Un escenario por ejecución; no se puede lanzar a mano con el simulador ya en marcha.
- Solo afecta a los sensores del seed (`seed.SENSORS`), igual que el simulador. Un sensor creado desde el
  editor del gemelo no recibe lecturas ni escenarios mientras no esté en el seed.
- En Docker, el servicio `simulador` arranca con `--rapido` sin escenario. Para lanzar uno habría que
  cambiar su `command`; **no está probado**.

## Cómo añadir o cambiar un escenario

Todo está en la tabla `ESCENARIOS` de `simulator/escenarios.py`: nombre, descripción y el valor objetivo de
cada tipo de sensor. Un valor nuevo debe cumplir dos cosas, que comprueban las pruebas:

1. **Cruzar el umbral del seed** (`seed.THRESHOLDS`) a cualquier hora del día.
2. **Estar dentro del rango físico** de `demeter/api/ranges.py`: la API rechaza con un 422 las lecturas
   imposibles y entonces la alerta no saltaría.

Si hay que **alinear los nombres o los valores con los escenarios de la app del móvil**, este es el único
sitio que cambia.
