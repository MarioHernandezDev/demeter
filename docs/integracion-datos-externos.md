# Mandar datos a Demeter desde una app externa

Guía para quien construya la app que **simula la llegada de datos de sensores**. Demeter no sabe (ni
necesita saber) si una lectura viene de una placa real o de un programa: todas entran por el mismo sitio, una
petición HTTP. Esta guía dice cómo hacerla, qué responde la API y qué pasa después (alertas y correos).

> Ya existe un simulador básico en el repo (`python -m simulator --help`, carpeta `simulator/`). Sirve de
> referencia: `simulator/cliente.py` es el envío de una lectura con solo la librería estándar de Python. La app
> nueva puede reutilizarlo o hacer lo suyo siguiendo esta guía.

## 1. Lo mínimo

```bash
curl -X POST http://127.0.0.1:8000/api/sensors/t001/data \
  -H "Content-Type: application/json" \
  -H "X-API-Key: demo-ingest-key" \
  -d '{"value": 23.4}'
```

| Qué | Valor |
|---|---|
| URL base | `http://127.0.0.1:8000` en local (el servidor Reflex trae la API en el puerto 8000). En otro sitio, la dirección donde esté desplegado. |
| Ruta | `POST /api/sensors/{codigo}/data` |
| Autenticación | Cabecera `X-API-Key`. Es el valor de `DEMETER_INGEST_KEY` del servidor (`demo-ingest-key` por defecto). **No lleva usuario ni token**; la clave se pide a quien lleve el servidor, nunca se escribe en el código. |
| Cuerpo | `{"value": 23.4}` y, opcional, `"timestamp": "2026-12-01T10:15:00+00:00"` |

Python, con `requests`:

```python
import requests

r = requests.post(
    "http://127.0.0.1:8000/api/sensors/h001/data",
    json={"value": 31.5},
    headers={"X-API-Key": "demo-ingest-key"},
    timeout=5,
)
print(r.status_code, r.json())   # 200 {"stored": true, "duplicate": false, ...}
```

## 2. Los sensores

Hay que mandar a un **código de sensor que exista** (si no, 404). Con el seed de la demo son estos:

| Finca | Sensores |
|---|---|
| Finca La Costa (Carchuna) | `t001` temperatura, `h001` humedad del suelo, `l001` luminosidad, `a001` humedad ambiente, `d001` nivel del depósito |
| Huerta del Río (Almuñécar) | `t002`, `h002`, `l002`, `a002`, `d002` |
| Vega de Motril | `t003`, `h003`, `a003`, `d003` (sin luminosidad) |

Una app emisora no necesita llevar la lista escrita: `GET /api/ingest/sensors` (con la misma `X-API-Key` y una sesión, `Authorization: Bearer`) devuelve las
fincas activas de esa cuenta que puede editar y los sensores activos de cada una, incluidos los dados de alta desde el editor (ver `docs/api-contrato.md`).

La lista completa y actual sale de `GET /api/parcels/{id}/sensors` (necesita sesión) o de `demeter/db/seed.py`. La letra del
código indica el tipo: `t` temperatura, `h` humedad del suelo, `l` luminosidad, `a` humedad ambiente, `d` nivel
de depósito.

### Rangos y umbrales

La API **rechaza valores imposibles** (422, y no se guarda nada). Es el rango físico del tipo:

| Tipo | Rango aceptado | Umbrales de alerta de la demo (mín – máx) |
|---|---|---|
| temperatura (ºC) | -50 a 100 | 8 – 35 |
| humedad del suelo (%) | 0 a 100 | 25 – 60 |
| humedad ambiente (%) | 0 a 100 | 30 – 85 |
| luminosidad (klx) | 0 a 200 | – 100 |
| nivel de depósito (%) | 0 a 100 | 20 – – |

Un valor **dentro del rango físico pero fuera del umbral** sí se guarda y abre una alerta (eso es justo lo que
sirve para probar los avisos). Los umbrales los cambia un administrador por sensor (`PATCH /api/sensors/{id}`).

## 3. Respuestas

| Código | Significa | Qué hacer |
|---|---|---|
| 200 | Guardada. `"duplicate": true` si ya existía una lectura de ese sensor a esa hora (se ignora, no es un error). | Seguir. |
| 401 | `X-API-Key` falta o es incorrecta. | Revisar la clave; no reintentar en bucle. |
| 404 | El sensor no existe. | Revisar el código. |
| 422 | Valor fuera del rango físico, hora fuera de ventana o cuerpo mal formado. El `detail` dice por qué. | Corregir el dato. |
| otro / sin respuesta | El servidor está caído o hay un fallo. | Reintentar con espera creciente. |

**Un segundo por sensor.** La API guarda la hora **al segundo** (`2026-12-01T12:34:56Z`) y una lectura del mismo
sensor en el mismo segundo se toma por repetida: responde 200 con `"stored": false, "duplicate": true` y **no se
guarda** (ni abre alertas). Si la app mueve un valor muy deprisa (un deslizador, por ejemplo), debe mandar como mucho
una lectura por segundo y sensor; lo ideal es mandar la última cuando el usuario suelte o cada ~1 s.

**La hora (`timestamp`).** Si no se manda, se usa la hora de llegada, y es lo más simple. Si se manda: con zona
horaria (UTC es lo más seguro; sin zona se entiende UTC) y entre **24 h atrás y 5 min por delante** de la hora
del servidor. Una lectura *más antigua que la última ya guardada* de ese sensor se guarda pero **no genera
alertas** (se considera histórico).

## 4. Qué pasa después de cada lectura

La app externa **no tiene que calcular nada**: al guardar la lectura, el servidor:

1. Abre una alerta `LOW` o `HIGH` si el valor se sale de los umbrales; la cierra cuando vuelve a la normalidad
   (con histéresis) y no duplica la que ya está abierta.
2. Cierra la alerta `OFFLINE` del sensor si la tenía.
3. Avisa **en directo** a las pantallas abiertas (WebSocket) con la lectura y la alerta.
4. Si el servidor tiene SMTP configurado, **envía un correo** con el diseño de la app (ver «Avisos por correo» en
   `docs/api-contrato.md`).

Un sensor que **deja de mandar lecturas** durante 10 min abre una alerta `OFFLINE` por sí solo (también con
correo). Para probarlo basta con que la app deje de enviar a un sensor.

## 5. Cómo hacer que la simulación sea útil

- **Cadencia realista.** Una lectura por sensor cada 10–60 s sobra. Más rápido llena la base de datos sin
  aportar nada. Para ponerse al día de golpe con datos pasados, usar el histórico:
  `POST /api/sensors/{id}/data/batch` con `{"readings": [{"timestamp": ..., "value": ...}, ...]}` (hasta 1000 por
  llamada, todo o nada). **El histórico no genera alertas ni correos.**
- **Datos creíbles.** Una curva suave con algo de ruido (temperatura que sube de día y baja de noche, humedad del
  suelo que cae poco a poco y sube tras un riego) se ve mucho mejor en las gráficas que valores aleatorios
  saltando de 5 a 95.
- **Provocar alertas a propósito.** Un modo «incidente» que empuje un sensor fuera de umbral unos minutos (p. ej.
  `h001` a 15 %) y luego lo devuelva a la normalidad prueba la alerta, el correo y su cierre.
- **Probar el OFFLINE.** Parar el envío de un sensor 10–11 min.
- **No inventar sensores.** Hoy los sensores salen del seed (`demeter/db/seed.py`); si la app necesita más, se
  añaden ahí y se avisa al equipo. Mandar a un código que no existe da 404.
- **No mezclar con datos de verdad.** Si algún día hay sensores reales, que la app externa solo simule los suyos.

## 6. Probar los avisos por correo

En el `.env` del servidor (ver `.env.example`):

```
DEMETER_SMTP_HOST=smtp.gmail.com
DEMETER_SMTP_PORT=587
DEMETER_SMTP_USER=demeterapp26@gmail.com
DEMETER_SMTP_PASSWORD=<contraseña de aplicación>     # la tiene quien lleve el correo; no va al repo
DEMETER_ALERT_EMAILS=tu-correo@ejemplo.com           # a quién avisar
DEMETER_ALERT_EMAIL_COOLDOWN_MIN=1                   # para pruebas; por defecto 60
```

Sin `DEMETER_ALERT_EMAILS`, el aviso va a los administradores y técnicos con el correo verificado, y las cuentas
de la demo (`@demeter.example`) no cuentan porque esas direcciones no existen. La misma alerta (sensor + tipo)
no vuelve a avisar hasta pasada la cooldown; las que llegan a la vez van en un solo correo, agrupadas por finca.

Comprobar que el correo sale, antes de nada: `python -m demeter.services.correo tu-correo@ejemplo.com`.

## 7. Resumen de una línea

`POST /api/sensors/{codigo}/data` + cabecera `X-API-Key` + `{"value": n}`; el resto (alertas, pantalla en directo,
correo) lo hace Demeter.
