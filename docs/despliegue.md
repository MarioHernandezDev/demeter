# Despliegue en el servidor del instituto

Demeter está publicado en **https://demeter.ieszaidinvergeles.es/sites/demeter/** (público, sin contraseña).

## Cómo está montado

```
Internet ──https──▶ proxy del centro ──▶ nginx (panel, puerto 80)
                                           ├─ /            panel, ficheros y shell (con contraseña)
                                           ├─ /sites/xxx/  carpetas estáticas de /srv/app
                                           └─ /sites/demeter/ ──▶ Demeter en 127.0.0.1:3000 (supervisord)
```

- La máquina es un contenedor Ubuntu 26.04 **sin Docker y sin systemd**: los servicios los arranca
  `supervisord`. Por eso no usamos el `docker-compose.yml`, sino Python 3.14 en un entorno virtual.
- `/srv/app` es **público** (todo lo que hay ahí se sirve tal cual), así que Demeter vive fuera:

| Ruta | Qué es |
|---|---|
| `/srv/demeter/codigo` | el repositorio (clon de `main`) |
| `/srv/demeter/codigo/.env` | configuración y secretos (no está en git; plantilla en `despliegue/env.servidor.ejemplo`) |
| `/srv/demeter/venv` | entorno virtual de Python |
| `/srv/demeter/data/demeter.db` | la base de datos SQLite |
| `/srv/demeter/logs/` | `demeter.log` y `autoactualizar.log` |
| `/srv/demeter/home` | HOME de los servicios: Reflex guarda ahí bun y node (`/home/deploy` no es escribible) |
| `/etc/supervisor/conf.d/demeter.conf` | copia de `despliegue/supervisor-demeter.conf` |
| `/etc/nginx/snippets/demeter.conf` | copia de `despliegue/nginx-demeter.conf` (incluido desde `panel.conf`) |

## Demeter en una subcarpeta

En local la app vive en la raíz; en el servidor, en `/sites/demeter`. Lo resuelven tres piezas
(`demeter/despliegue.py`), que **no hacen nada si `DEMETER_RUTA_BASE` está vacía** (en local todo sigue igual):

1. `DEMETER_RUTA_BASE=/sites/demeter` → `frontend_path` de Reflex: páginas, enlaces y redirecciones llevan el prefijo.
2. `quitar_prefijo` (un `api_transformer`): `/sites/demeter/api/...`, `/docs` y la conexión de Reflex (`/_event`)
   llegan a la app sin el prefijo.
3. `DEMETER_API_INTERNA`: el servidor no llega a su propia dirección pública desde dentro, así que las llamadas
   que la app se hace a sí misma (`httpx` a `API_URL`) salen por `127.0.0.1`.

Además, nginx reenvía a `/sites/demeter/...` las rutas fijas que escribe el código (`/proto/app.css`,
`href="/alertas"`...) cuando vienen de una página de Demeter (cabecera `Referer`). Si añadís hojas, imágenes
o enlaces nuevos con ruta absoluta funcionarán igual; para hacerlo bien del todo, usad `ruta("/x")`
de `demeter/despliegue.py`.

## Actualizar el servidor con lo último de `main`

En el panel → **Shell**:

```bash
sh /srv/demeter/codigo/despliegue/actualizar.sh
```

Hace `git pull`, instala dependencias y reinicia. Tarda 1-2 minutos en compilar la interfaz: mientras tanto la
web da error 502. Para ver cómo va:

```bash
tail -f /srv/demeter/logs/demeter.log
```

Otras órdenes útiles:

```bash
sudo supervisorctl status                     # ¿están en marcha demeter (y demeter-autoupdate si lo activaste)?
sudo supervisorctl restart demeter            # reiniciar solo la app
```

**En el servidor no corre el simulador de sensores**: mandaría lecturas inventadas a los mismos sensores que las placas y la app de sensores y las mezclaría. Si un servidor lo tuviera de una instalación antigua, se quita al recargar la configuración (`reread` + `update`) o con `sudo supervisorctl stop demeter-simulador`. El simulador sigue existiendo para usarlo en local (`python -m simulator --rapido`, ver el README).

### Que se actualice solo cuando se mergea en `main`

`despliegue/auto-actualizar.sh` (servicio `demeter-autoupdate` de supervisor) mira `origin/main` cada 2 minutos
(`DEMETER_AUTOUPDATE_SEGUNDOS`) y, si hay commits nuevos, ejecuta `actualizar.sh`. No necesita abrir nada hacia
fuera: es el servidor el que pregunta a GitHub. **Arranca con el servidor** (`autostart=true`): si reinician el
contenedor, vuelve a vigilar solo. Se puede parar a mano (`stop`) hasta el siguiente reinicio.

```bash
# al cambiar la configuración (o la primera vez): copiarla y cargarla
sudo cp /srv/demeter/codigo/despliegue/supervisor-demeter.conf /etc/supervisor/conf.d/demeter.conf
sudo supervisorctl reread && sudo supervisorctl update

sudo supervisorctl status demeter-autoupdate  # debe decir RUNNING
sudo supervisorctl stop demeter-autoupdate    # pararlo (p. ej. al congelar la demo)
tail -f /srv/demeter/logs/autoactualizar.log  # qué hace
```

Qué hay que saber:

- **Cada actualización reinicia la app** y la web da 502 durante 1-2 minutos. No lo dejes encendido durante una presentación (`stop` justo antes; si reinician el contenedor, vuelve a arrancar).
- **No ejecuta los tests**: lo que llega a `main` llega al servidor. Se protege con la revisión de las PR.
- Una actualización que **falla** (por ejemplo una migración) se intenta una sola vez y espera a un commit nuevo; el
  fallo queda en el registro. Mira el registro tras mergear algo que toque la base de datos.
- Solo actualiza si la carpeta está en `main` y no tiene commits propios que no estén en GitHub: nunca pisa cambios hechos a mano.
- Si `actualizar.sh` cambia el propio script, se vuelve a leer entero. Si cambia `supervisor-demeter.conf`, hay
  que repetir el `reread` y el `update` de arriba (no se hace solo).

## Instalarlo desde cero (lo que se hizo la primera vez)

```bash
sudo apt-get install -y python3.14-venv unzip
sudo mkdir -p /srv/demeter && sudo chown deploy:deploy /srv/demeter && cd /srv/demeter
git clone https://github.com/MarioHernandezDev/demeter.git codigo
python3 -m venv venv && venv/bin/pip install -r codigo/requirements.txt
mkdir -p data logs home
cp codigo/despliegue/env.servidor.ejemplo codigo/.env      # y rellenar DEMETER_JWT_SECRET
chmod 600 codigo/.env
sudo cp codigo/despliegue/supervisor-demeter.conf /etc/supervisor/conf.d/demeter.conf
sudo cp codigo/despliegue/nginx-demeter.conf /etc/nginx/snippets/demeter.conf
# en /etc/nginx/conf.d/panel.conf (se guardó copia en panel.conf.bak-demeter), dentro de server { ... }:
#     include /etc/nginx/snippets/demeter.conf;
sudo nginx -t && sudo nginx -s reload
sudo supervisorctl reread && sudo supervisorctl update
```

Sin correo configurado (SMTP), las cuentas nuevas no reciben el enlace de verificación (sale en `demeter.log`).

## Cuidado

- La máquina es del centro y no hay nadie que la arregle rápido: antes de tocar nginx, `sudo nginx -t`.
- Si `/sites/demeter/` da **404 de nginx** con la app en marcha (`curl http://127.0.0.1:3000/sites/demeter/` da 200), el panel ha regenerado `panel.conf` y ha perdido la línea `include /etc/nginx/snippets/demeter.conf;`. `actualizar.sh` la vuelve a poner (y copia el snippet) cada vez que se ejecuta; se puede lanzar solo para eso.
- La base de datos es un fichero: para empezar de cero, parad la app y borrad `/srv/demeter/data/demeter.db`.
