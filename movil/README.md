# Demeter · app del móvil de sensores

Una página web aparte que se abre en el móvil y **manda lecturas a Demeter como si fuera un sensor**: un control por
sensor de la finca que elijas. Sirve para la demo en directo: se mueve un
deslizador, se pulsa «Enviar lectura» y el panel del portátil se actualiza al momento. Con «Provocar alerta» se
empuja el valor fuera de umbral y se ve cómo salta la alerta.

Es un proyecto independiente: no importa nada de `demeter/` y no necesita instalar nada (HTML, CSS y JavaScript
sin dependencias). Solo habla con la API de Demeter por HTTP (`docs/integracion-datos-externos.md`).

## Cómo usarla

1. **Servidor de Demeter** en el portátil, con la clave de ingesta que quieras y dejando entrar a esta página
   (CORS; ver `docs/api-contrato.md`). En el `.env` junto a `docker-compose.yml`:

   ```
   DEMETER_INGEST_KEY=<clave larga>
   DEMETER_CORS_ORIGINS=http://10.42.0.1:8080
   ```

   Si el simulador de Docker está en marcha y la app manda a las mismas fincas, sus lecturas se mezclan con las del
   móvil: hay que excluir de él los sensores que lleve el móvil (`python -m simulator --excluir …`, issue #148). El
   simulador solo emite los sensores del seed, así que **no pisa los de una finca creada desde el editor**.

2. **Servir la página** desde el portátil (en otra terminal, desde la raíz del repositorio):

   ```bash
   python -m http.server 8080 --directory movil
   ```

3. **En el móvil**, conectado a la wifi del portátil (`docs/demo/ensayo-red.md`), abrir `http://10.42.0.1:8080`.
   Aparecen los ajustes: la dirección del servidor (la primera vez, la app prueba en la misma máquina el puerto 8000 y luego el 3000, y pone el que responda) y la **clave de
   ingesta**, que se pide a quien lleve el servidor. «Probar conexión» comprueba que llega y que el CORS está bien.
   Se guardan en el propio móvil; la clave nunca va en el código.

4. **Como una app:** en Chrome de Android, menú ⋮ → «Añadir a pantalla de inicio». Queda un icono de Demetreo que
   abre la página en pantalla completa. No es una PWA con sin conexión: es un atajo.

### Si dice «No se puede conectar con el servidor»

Es un error de red del navegador, y casi siempre es una de estas tres:

1. **Puerto equivocado.** Con `reflex run` la API está en el **8000** (`http://localhost:8000`); con Docker, todo va por
   el **3000**. La app lo detecta la primera vez; si guardaste otra dirección, escríbela a mano.
   Si cambias un archivo de la app y el navegador sigue enseñando lo viejo, recarga sin caché (Ctrl+Mayús+R).
2. **El servidor no deja entrar a esta página (CORS).** La dirección desde la que abres la app tiene que estar en
   `DEMETER_CORS_ORIGINS` del servidor, **exacta** (con el puerto: `http://localhost:8080` no es lo mismo que
   `http://127.0.0.1:8080`). Hay que reiniciar Demeter después de cambiarlo. Para pruebas en local vale `*`.
3. **El servidor no está arrancado** o el móvil no está en la misma red.

«Probar conexión» en los ajustes distingue si llega o no. Una clave mal puesta no da este error: da «La clave de
ingesta no es correcta».

## Iniciar sesión

Además de la clave de ingesta, la app pide **entrar con una cuenta de Demeter** (ajustes ⚙ → «Cuenta»). Solo así el
servidor enseña **las fincas de esa cuenta** (las suyas y las de sus grupos donde es admin o técnico; el admin de la
plataforma, todas). Se guarda en el móvil el token, no la contraseña; caduca a los 60 min y la app avisa para volver a
entrar (lo que ya está cargado sigue mandando lecturas, porque eso solo usa la clave).

## Fincas y sensores: los descubre la app

La app **no lleva los sensores escritos**. Al abrirla (y con el botón ⟳) le pregunta al servidor qué fincas hay y qué
sensores tiene cada una (`GET /api/ingest/sensors`, con la clave de ingesta). Así:

- **Elige la finca** en el selector y solo ves y mandas a **los sensores que esa finca tiene**: una finca sin luminosidad
  no tiene tarjeta de luminosidad, y una con dos sensores de suelo tiene dos.
- **«Todas las fincas»** manda a todos los sensores de todas las fincas a la vez, cada finca con su título.
- Un sensor **dado de alta desde el editor de fincas** (`h004`, `t005`…) aparece solo; no hay que tocar la app. Una finca o
  un sensor dado de baja, desaparece. Pulsa ⟳ para refrescar la lista si acabas de crear algo.
- **Los umbrales** de cada tarjeta (lo de «Por debajo del umbral») son los del sensor en el servidor. Los botones «Valor
  normal» y «Provocar alerta» salen de ellos: el normal es el punto medio y el de alerta se pasa de un umbral (en la
  temperatura, una helada).
- El deslizador arranca en ese valor normal; **la app no conoce el último valor real del sensor** (la clave de ingesta
  no da para leerlo), así que si el sensor venía de otro valor, el primero que mande puede ser un salto. Ponlo donde
  quieras antes de activar el modo automático.
- Si el servidor no tiene ese endpoint (una versión vieja de Demeter), la app lo dice y no manda nada.

## Modo automático

El interruptor «Modo automático» manda **una lectura por segundo a cada sensor**, sin tocar nada. El valor sigue poco a poco
al del deslizador (como mucho un 8 % del recorrido por segundo), con una onda lenta y algo de ruido encima, para que las
gráficas del panel se vean creíbles y no haya saltos de 5 a 95.

- **Mover el deslizador, «Valor normal» o «Provocar alerta» mientras está activo** hace que el valor se desplace hacia
  allí en unos segundos. Al cruzar el umbral se abre la alerta; al volver, se cierra.
- **«Pausar este sensor»** deja de enviar solo a ese sensor, para ensayar la alerta de «sin señal» (salta a los 10 min).
- Con el modo activo, el botón «Enviar lectura» se oculta.
- **Si no hay clave o es incorrecta, se para solo** y lo dice. Si el servidor no responde, sigue intentándolo cada segundo.
- **Mantén la pantalla encendida y la página a la vista.** Si el móvil se bloquea o la página pasa a segundo plano, el
  navegador la frena y los sensores dejarán de enviar (y a los 10 min saltará «sin señal»). La app pide al navegador que
  no apague la pantalla (Wake Lock), pero **eso solo funciona con HTTPS o en `localhost`**: con `http://10.42.0.1`
  no está disponible y hay que desactivar el bloqueo de pantalla del móvil a mano.
- No se reactiva solo al recargar la página.

## Qué hace cada cosa

| Control | Qué hace |
|---|---|
| Deslizador | Elige el valor. La etiqueta dice si cae dentro o fuera de los umbrales de la demo |
| Valor normal / Provocar alerta | Coloca el deslizador en un valor normal o en uno que abre alerta (no envía) |
| Enviar lectura | `POST /api/sensors/{codigo}/data` con `X-API-Key` y `{"value": …}`, **sin hora** (la pone el servidor) |

Reglas que respeta, por la API:

- Como mucho **una lectura por segundo y sensor** (la API guarda la hora al segundo; una segunda en el mismo
  segundo se descarta). El botón espera un segundo.
- El valor debe estar en el **rango físico** del sensor; si no, la API responde 422 y la app lo dice.
- Si un sensor pasa **10 min sin enviar**, el servidor abre una alerta `OFFLINE` (y manda correo si hay SMTP).
  Todos los sensores de la selección tienen que seguir recibiendo lecturas durante toda la demo.

Los **umbrales** vienen del servidor (de cada sensor). Lo único escrito en la app es, **por tipo de sensor**, el rango
físico que acepta la API y el recorrido del deslizador (`TIPOS` en `logica.js`, de `docs/integracion-datos-externos.md`).

## Pruebas

La lógica (rangos, umbrales, petición, mensajes de error) es pura y se prueba con Node:

```bash
node movil/pruebas/test_logica.mjs
```

## Pendiente

- Envío de histórico.
- Icono PNG (hoy es SVG; vale para «Añadir a pantalla de inicio»).
