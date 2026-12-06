# Ensayo de red: el móvil manda lecturas al portátil (issue #130)

Cómo montar la demo con la app del móvil emitiendo datos al panel del portátil, sin depender de la wifi de
nadie. Se ensaya **al menos una vez** antes de la final. Los comandos son para Linux (NetworkManager).

```
móvil (app de sensores)  ──wifi del portátil──▶  portátil: Demeter (puerto 3000 con Docker)
                                                   └─ el panel se ve en la pantalla del portátil
```

## 1. Antes de nada

| Qué | Cómo |
|---|---|
| Clave de ingesta que **no** sea la de por defecto | En el `.env` junto a `docker-compose.yml`: `DEMETER_INGEST_KEY=<clave larga>`. Compose la usa en la app y en el simulador. Se le pasa al móvil por otro canal; no se escribe en el repo ni en el código de la app. |
| Modo demo | `DEMETER_DEMO=1` en el `.env`: el login enseña la cuenta de prueba. **Solo para la presentación**; en cualquier otro sitio se deja en `0`. |
| Que el simulador no pise al móvil | Arrancar con `docker compose up` (el simulador ya no arranca solo). Si se lanzó con `--profile simulador`, sus lecturas y las del móvil se mezclan en los mismos sensores. |
| Sensores que existen | Los códigos salen de `GET /api/parcels/{id}/sensors` o de [integración de datos externos](../integracion-datos-externos.md). Mandar a un código que no existe da 404. |

## 2. Punto de acceso del portátil

Se comparte la tarjeta wifi del portátil: **mientras sea punto de acceso no puede conectarse a otra wifi**. Si hace
falta internet (clima de Open-Meteo, ortofoto del IGN), el portátil lo recibe por cable. Sin internet la demo
funciona igual, con el riego en «esperar» y el mapa sin foto (ver [plan-b.md](plan-b.md)).

```bash
nmcli device                                   # busca la interfaz wifi (wlan0 en este portátil)
nmcli device wifi hotspot ifname wlan0 ssid Demeter password "<clave-de-8-o-mas>"
ip -4 -o addr show wlan0                       # la dirección del portátil en esa red: 10.42.0.1 casi siempre
```

Para apagarlo: `nmcli connection down Hotspot`.

## 3. Que el móvil llegue al puerto

Con Docker, la app sale en el puerto **3000** de todas las interfaces y la API cuelga de `/api`. Si el portátil
tiene cortafuegos (`ufw`), hay que dejar entrar a la red del punto de acceso, y solo a esa:

```bash
sudo ufw allow from 10.42.0.0/24 to any port 3000 proto tcp
# al terminar el ensayo:  sudo ufw status numbered   y   sudo ufw delete <número>
```

Con `reflex run` en vez de Docker, la API va en el 8000 y hay que arrancarla visible desde fuera:
`reflex run --backend-host 0.0.0.0` (y abrir el 8000 en el cortafuegos igual que arriba). Con Docker no hace falta.

**Prueba desde el móvil** (conectado a la wifi `Demeter`), en el navegador: `http://10.42.0.1:3000/api/health`.
Debe salir `{"status":"ok", ...}`. Si no sale: otra red, cortafuegos o IP distinta (repite `ip -4 -o addr show wlan0`).

## 4. La app del móvil

La app está en [`movil/`](../../movil/README.md): una página web aparte, sin instalar nada, con un control por sensor
de la finca que se elija (o de todas), que la app descubre sola. Se sirve con `python -m http.server 8080 --directory movil` y su dirección (por ejemplo
`http://10.42.0.1:8080`) va en `DEMETER_CORS_ORIGINS`.

Lo que hay que darle, y nada más:

| Dato | Valor |
|---|---|
| URL base | `http://10.42.0.1:3000` |
| Ruta | `POST /api/sensors/{codigo}/data` |
| Cabecera | `X-API-Key: <la clave del paso 1>` |
| Cuerpo | `{"value": 23.4}` (sin `timestamp`) |
| Ritmo | Una lectura por segundo y sensor como máximo (repetida en el mismo segundo no se guarda) |

Si la app del móvil es una **web** servida desde otra dirección (una PWA), el navegador pedirá permiso a la API:
hay que poner en el `.env` `DEMETER_CORS_ORIGINS=http://<dirección-de-la-web>` (ver
[api-contrato.md](../api-contrato.md)). Una app nativa no lo necesita.

Prueba rápida **sin la app**, desde cualquier equipo de la red:

```bash
curl -X POST http://10.42.0.1:3000/api/sensors/h001/data \
  -H "Content-Type: application/json" -H "X-API-Key: <clave>" -d '{"value": 31.5}'
# 200 {"stored": true, ...}   ·   401 clave mal   ·   404 sensor que no existe   ·   422 valor imposible
```

## 5. Lista del ensayo

- [ ] `.env` con clave de ingesta propia y `DEMETER_DEMO=1`; `docker compose up` (sin simulador).
- [ ] Punto de acceso `Demeter` activo y la dirección del portátil apuntada.
- [ ] Desde el móvil, `/api/health` responde.
- [ ] `curl` de prueba a `h001` da 200 y el panel (`/dashboard?parcela=1`) lo refleja **sin recargar**.
- [ ] Con la clave mal, 401. La clave de por defecto (`demo-ingest-key`) **no** funciona.
- [ ] Un valor fuera de umbral (`h001` a 15) abre la alerta; devolverlo a 40 la cierra.
- [ ] Parar el envío a un sensor 10 minutos abre `OFFLINE` (se puede ensayar una vez y no repetir en la final).
- [ ] Ensayado también **sin internet** (cable fuera): el panel sigue vivo.
- [ ] Reglas del cortafuegos que se abrieron, cerradas después.
- [ ] Apuntado quién lleva el móvil y quién el teclado.
