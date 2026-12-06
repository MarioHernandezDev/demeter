# Arquitectura de Demeter

Documento de referencia para entender cómo encajan las piezas, qué está hecho de verdad y qué
sigue siendo de ejemplo. Los detalles de cada pieza están en sus propios documentos (enlazados).

- [Contrato de la API](api-contrato.md) · [Modelo de datos](modelo-datos.md) ·
  [Repositorio](repositorio-contrato.md) · [Alertas](alertas-contrato.md) ·
  [Predicción y riego](insights-contrato.md) · [Diseño de la interfaz](diseno.md) ·
  [Cuentas y usuarios en la interfaz](cuenta-interfaz.md) ·
  [Mandar datos desde una app externa](integracion-datos-externos.md) · [Demo](demo/README.md)

## 1. Visión general

Demeter recoge lecturas de sensores de parcela (temperatura, humedad del suelo, luminosidad,
humedad ambiente, nivel del depósito), las guarda, avisa cuando algo se sale de sus umbrales y lo
enseña en un panel web. Es **un solo proceso Python**: Reflex sirve la interfaz y, dentro del
mismo servidor, monta la API REST (FastAPI) y una tarea en segundo plano que vigila los sensores.

```mermaid
flowchart LR
    subgraph Sensores
        P[Placa / simulador]
    end
    subgraph Servidor["Servidor Reflex (un solo proceso, puerto 3000 en Docker, 8000 en local)"]
        UI["Interfaz Reflex<br/>demeter/pages · state"]
        API["API FastAPI /api<br/>demeter/api"]
        WS["WebSocket<br/>/api/ws/dashboard"]
        SVC["Servicios<br/>alertas · clima · predicción · riego"]
        REPO["Repositorio<br/>demeter/db/repositorio.py"]
        VIG["Vigilancia OFFLINE<br/>cada 60 s"]
        COR["Correo<br/>cuentas y avisos"]
    end
    DB[("SQLite<br/>data/demeter.db")]
    OM["Open-Meteo<br/>(clima real)"]
    SMTP["Servidor SMTP<br/>(opcional)"]
    NAV[Navegador]

    P -- "POST /api/sensors/{id}/data<br/>X-API-Key" --> API
    NAV <--> UI
    UI -- "httpx + token JWT" --> API
    NAV -. "token en la URL" .-> WS
    API --> SVC
    API --> REPO
    WS --> REPO
    SVC --> REPO
    VIG --> SVC
    SVC --> COR
    API --> COR
    REPO --> DB
    SVC -- "coordenadas" --> OM
    COR -- "si hay DEMETER_SMTP_HOST" --> SMTP
```

## 2. Capas y quién es dueño de qué

| Capa | Carpeta | Qué hace | Dueño |
|---|---|---|---|
| Interfaz | `demeter/pages`, `demeter/components`, `demeter/state`, `demeter/theme.py` | Páginas Reflex y sesión del usuario. Hablan con la API por HTTP, nunca con la BD | Nieto (las pantallas de cuenta y `/usuarios`: Alex) |
| API | `demeter/api` | Rutas REST, validación (`schemas.py`), login y roles (`auth.py`, `security.py`), WebSocket | Alex |
| Servicios | `demeter/services` | Reglas de negocio: motor de alertas, clima, predicción a 24 h, recomendador de riego, correo (cuentas y avisos de alertas) | Luna (alertas), Mario H. (predicción, riego), Alex (clima, correo) |
| Repositorio | `demeter/db/repositorio.py` | Único sitio que consulta la BD para la API. Devuelve esquemas de la API, no filas | David |
| Modelos y BD | `demeter/models`, `demeter/db/conexion.py`, `seed.py`, `alembic/` | Tablas SQLModel, migraciones, datos de ejemplo | David |

**Regla que mantiene todo ordenado:** la interfaz solo conoce la API, la API solo conoce el
repositorio y los servicios, y solo el repositorio y el motor de alertas tocan la base de datos.
`CODEOWNERS` fija quién revisa cada carpeta.

## 3. Cómo arranca

`rxconfig.py` define la app y la URL de la BD. `demeter/demeter.py` crea la `rx.App` y le pasa la
API como `api_transformer`, por eso `/api/...` y `/docs` salen del mismo servidor que la interfaz.
Al arrancar la API (`lifespan` en `demeter/api/app.py`) se lanza la vigilancia de sensores OFFLINE.

```bash
reflex db migrate            # crea las tablas (Alembic)
python -m demeter.db.seed    # 3 fincas, 14 sensores y 3 usuarios de ejemplo
reflex run                   # interfaz + API
docker compose up --build    # lo mismo en un contenedor, con la BD en un volumen (+ --profile simulador: con simulador)
```

Si la BD no está preparada, las rutas que la usan responden **503** con lo que hay que ejecutar.

## 4. El camino de una lectura

1. La placa (o el simulador) hace `POST /api/sensors/{id}/data` con la cabecera `X-API-Key`. El
   `timestamp` es opcional (una placa sin reloj no lo manda y se usa la hora de llegada); si
   viene, debe estar entre 24 h atrás y 5 min por delante.
2. La API guarda la lectura con `save_reading(..., session=...)`. Una lectura repetida (mismo
   sensor y hora) no es un error: se ignora y devuelve `duplicate: true`.
3. **En la misma transacción** llama al motor de alertas (`evaluar_lectura`), que abre una alerta
   `LOW`/`HIGH` al salirse de los umbrales, la cierra con histéresis al normalizarse y cierra la
   `OFFLINE` si el sensor volvía a dar señal. Un duplicado, una lectura atrasada o un sensor de
   baja no generan alertas. La lectura y sus alertas se guardan juntas o no se guarda nada.
4. Cada 60 s la vigilancia abre una alerta `OFFLINE` en los sensores activos que llevan 10 min o
   más sin datos. Un sensor que nunca ha enviado nada se muestra como «sin datos», no `OFFLINE`.
5. Antes de guardar, la ingesta comprueba que el valor está dentro del **rango físico** del tipo de
   sensor (`demeter/api/ranges.py`): una lectura imposible da 422 y no entra en la BD.
6. Tras el `commit`, la ingesta avisa a los clientes conectados a `/ws/parcels/{id}` con un evento
   `reading` y un `alert` por cada alerta abierta (`demeter/services/eventos.py`, en memoria).
   Si hay SMTP configurado, las alertas **abiertas** salen también por correo
   (`demeter/services/avisos_correo.py`): un solo correo por tanda y finca, con cooldown por alerta
   y sin esperar al servidor de correo (un fallo de correo nunca rompe la ingesta).
7. El panel pide `GET /api/dashboard` o, mejor, abre `/ws/dashboard` y recibe el resumen cada vez
   que cambia algo.

El **histórico** (`POST /api/sensors/{id}/data/batch`, hasta 1000 lecturas, todo o nada) usa la
misma ruta de guardado pero **nunca genera alertas**: es historia, no lo que pasa ahora.

## 4 bis. El gemelo digital de la finca

El editor de `/parcelas` («+ Añadir parcela») dibuja el contorno sobre el mapa, genera el plano con el
relieve del IGN, detecta bancales y deja corregirlo antes de ver la finca en 3D. Todo se guarda por la
API, nunca directamente en la BD (la lógica de generación está en `demeter/gemelo`; el plan, en
[plan-gemelo-digital.md](plan-gemelo-digital.md)).

| Qué se guarda | Ruta | Quién escribe |
|---|---|---|
| Contorno, zonas (`kind`: cultivo, arboles, invernadero), muros y bancales | `GET/PUT /api/parcels/{id}/zonas`, `/terrain` | técnico |
| Árboles, invernaderos y tuberías | `GET/PUT /api/parcels/{id}/elementos?tipos=…` | técnico |
| Sensores nuevos (reciben su código, p. ej. `h004`) | `POST /api/parcels/{id}/sensors` | técnico |
| De dónde sale el agua (`deposito` o `red`) | `PATCH /api/parcels/{id}/water-source` | técnico |

`PUT .../elementos` **sustituye todos** los elementos de los tipos pedidos y comprueba que cada uno tiene
su geometría y cae dentro de la parcela (422 si no). Con `water_source = red`, el consejo de riego y el
simulador no limitan el riego por el agua del depósito. Los sensores que se crean en el editor mandan
lecturas igual que los demás, por `POST /api/sensors/{codigo}/data` con la clave de ingesta.

## 5. Seguridad

- **Usuarios:** login con `POST /api/auth/login` (nombre de usuario único). Contraseñas con
  bcrypt (máx. 72 bytes); token JWT HS256 de 60 min que solo lleva el id. El rol y si el usuario
  sigue activo se leen **en cada petición**, así que una baja o un cambio de rol valen al instante.
  El login tarda lo mismo exista o no el usuario.
- **Roles:** `lector` (solo mira), `tecnico` (edita terreno, costes, coloca sensores, cambia umbrales,
  marca alertas y programa riegos) y `admin` (todo, incluidas bajas de parcelas y la gestión de
  usuarios). Hay una prueba que recorre **todas** las rutas
  de `/openapi.json` y falla si una ruta de escritura nueva no declara sus permisos.
- **Sensores:** la ingesta no usa usuario sino la cabecera `X-API-Key` (`DEMETER_INGEST_KEY`),
  comparada en tiempo constante. Un token de usuario, aunque sea de admin, no vale para ingerir.
- **WebSocket:** el navegador no puede poner cabeceras, así que el JWT va en la URL; se cierra
  con código 1008 si el token no vale, caduca o el usuario es dado de baja.
- **Gestión de usuarios:** cada uno cambia su nombre, correo (con confirmación en el correo nuevo) y
  contraseña, y puede eliminar su cuenta; un admin los lista, edita, da de baja y elimina. Cambiar la
  contraseña cierra las demás sesiones (el token lleva una huella de la contraseña).
- **Cuentas nuevas:** el registro propio y Google crean siempre `lector`; solo un admin sube de rol.
  Google se identifica por su `sub`, nunca por el correo. El enlace de verificación es un token
  con propósito que no vale como sesión. Login y registro tienen límite de intentos (en memoria).
- **Solicitud de rol:** al registrarse se puede marcar «Quiero ser técnico» (`users.requested_role`,
  solo `tecnico`). No da ningún permiso: el admin la ve en `/usuarios`, la aprueba (cambia el rol) o
  la descarta. Quien la hizo ve el aviso en «Mi cuenta».
- **Pantallas de cuenta y usuarios:** `/registro`, `/recuperar`, `/restablecer`, `/verificar`,
  `/confirmar-correo` y `/cuenta` (cualquier usuario) y `/usuarios` (solo admin: crear, cambiar el
  rol, dar de baja, eliminar y mandar el enlace para elegir contraseña; el admin nunca ve ni elige
  contraseñas). Los tres destinos de los correos son públicos a propósito. Detalle en
  [cuenta-interfaz.md](cuenta-interfaz.md).
- **IP del cliente:** el límite de intentos usa la IP real del navegador, que la interfaz reenvía en
  `X-Forwarded-For`; la API solo hace caso a esa cabecera si la petición llega desde `localhost`.
- **Secretos:** `DEMETER_JWT_SECRET` (sin él se genera uno al arrancar y los tokens caducan al
  reiniciar). El valor de ejemplo de `.env.example` se rechaza con un aviso.
- **Privacidad:** a Open-Meteo solo salen las coordenadas de la parcela redondeadas a 2 decimales.

## 6. Decisiones de diseño cerradas

- **Baja, no borrado.** Desactivar una parcela desactiva todos sus sensores; reactivarla los
  reactiva. Quien no es admin no ve lo dado de baja (404). Se conservan las lecturas.
- **Una BD, SQLite.** Un fichero, sin servidor. El código usa un `INSERT … ON CONFLICT DO NOTHING`
  específico de SQLite para que una lectura repetida no estropee la transacción.
- **Los datos simulados se dicen simulados.** Nada se inventa sin avisar: si no hay clima real,
  la API responde 503 / `weather: null` en vez de un valor de ejemplo.
- **El repositorio devuelve esquemas de la API** y abre una sesión por llamada, salvo si quien llama
  le pasa la suya para hacer varias cosas en una transacción (lectura + alertas).
- **El correo avisa solo al abrir una alerta**, no al cerrarla. El histórico no avisa. Se descartó
  Telegram: el correo ya cubre el aviso fuera de la app, sin depender de un servicio más.
- **Dos WebSockets, dos usos.** `/ws/parcels/{id}` manda **eventos sueltos** (`reading`, `alert`) y
  la ingesta avisa por dentro en cuanto guarda, sin sondeo (milisegundos). `/ws/dashboard` manda el
  **resumen completo** y mira la BD cada 2 s, enviando solo si cambió algo. Los avisos van en memoria
  y en un solo proceso; con varios servidores haría falta un bus de mensajes.
- **Una lectura imposible se rechaza, no se guarda.** Cada tipo de sensor tiene un rango físico; fuera
  de él es un error de la placa y abriría alertas falsas y estropearía las medias.

## 7. Qué está hecho de verdad y qué es de ejemplo

| Área | Estado |
|---|---|
| Parcelas, sensores, umbrales, baja en cascada | **BD** |
| Lecturas: ingesta, histórico, consulta | **BD** |
| Alertas (motor, listado, leer, «leer todas») y dashboard | **BD** |
| WebSocket del dashboard y eventos por parcela | **BD** |
| Clima y previsión (24 h y 7 días) | **Real** (Open-Meteo; caché en memoria y en disco, sirve el último conocido hasta 48 h sin internet) |
| Login y usuarios (alta, roles, baja) | **BD** (`DbUserStore`); entrada por usuario o por correo |
| Registro, verificación y recuperación por correo, solicitud de rol, `/usuarios` | **BD** + SMTP si está configurado (sin él, el enlace sale en el registro del servidor) |
| Avisos de alertas por correo | **Real** con `DEMETER_SMTP_HOST`; sin él no se envía nada y la alerta se ve en la app |
| Predicción a 24 h y consejo de riego | **BD** + clima real (cálculo de Mario H. sobre lecturas, zonas, depósitos y previsión guardados) |
| Terreno, zonas, elementos (árboles, invernaderos, tuberías), sensores del editor, depósitos y agua, costes | **BD** |

**Ya no queda ninguna ruta con datos de ejemplo.** `demeter/api/sample_data.py` solo lo usan los
usuarios de ejemplo de las pruebas (`DemoUserStore`) y las pruebas de predicción y riego, que lo usan
para generar series de lecturas (fixture `datos_ejemplo` de `tests/conftest.py`).

Consecuencia: sin lecturas la finca está «en blanco» y la API lo dice (`sin_datos`, nivel `null`,
predicción 404, consejo `wait`). Lo que llena la base de datos es el simulador (David) o las placas.

## 8. Variables de entorno

| Variable | Para qué | Por defecto |
|---|---|---|
| `DEMETER_DATABASE_URL` | BD | `sqlite:///data/demeter.db` |
| `DEMETER_INGEST_KEY` | Clave de los sensores (`X-API-Key`) | `demo-ingest-key` |
| `DEMETER_JWT_SECRET` | Firma de los tokens | aleatorio al arrancar |
| `DEMETER_JWT_MINUTES` | Duración del token | `60` |
| `DEMETER_PUBLIC_URL` | Dirección de la web (enlaces del correo) | `http://localhost:3000` |
| `DEMETER_REGISTRATION` | `0` cierra el registro propio y la creación de cuentas por Google | `1` |
| `DEMETER_REQUIRE_VERIFIED_EMAIL` | `0` deja entrar sin verificar el correo | `1` |
| `DEMETER_SMTP_HOST`, `_PORT`, `_USER`, `_PASSWORD`, `_FROM` | Correo saliente; sin host el enlace sale en el registro | no definidas |
| `DEMETER_ALERT_EMAILS`, `DEMETER_ALERT_EMAIL_COOLDOWN_MIN` | Quién recibe el correo de las alertas y cada cuántos minutos puede repetirse la misma | admins y técnicos verificados; `60` |
| `DEMETER_GOOGLE_CLIENT_ID` | ID de cliente OAuth de Google; sin él no hay «Entrar con Google» | no definida |
| `DEMETER_DEMO` | `1` enseña la cuenta de prueba en el login (solo para la presentación) | `0` |
| `DEMETER_WEATHER_URL` | Servidor del clima | Open-Meteo |
| `DEMETER_WEATHER_CACHE` | Fichero donde se guarda el último clima | `data/clima_cache.json` |
| `DEMETER_SEED` | Rellenar con datos de ejemplo al arrancar en Docker | `1` en `docker-compose.yml` |
| `DEMETER_SIN_VIGILANCIA` | `1` desactiva la vigilancia OFFLINE (pruebas) | no definida |

## 9. Pruebas

`pytest` ejecuta todo con una BD en memoria y el seed (`tests/conftest.py`) y sin tocar internet
(el clima falla salvo que la prueba lo simule). Las pruebas que necesitan una finca «con vida» usan
la fixture `datos_ejemplo`. La cobertura de `demeter/api` es superior al 95 %.

## 10. Límites conocidos y siguientes pasos

- **Un solo proceso y SQLite.** Para varios servidores haría falta otro motor y un aviso entre
  procesos en el WebSocket.
- **Claves de ingesta:** hoy hay una global. El plan es una clave por dispositivo (placa) y un
  endpoint por lotes por dispositivo; la placa pertenecería a una parcela.
- **Cuentas:** registro con correo (con verificación), recuperación de contraseña, login con Google,
  «Mi cuenta» y la gestión de usuarios ya están en la API y en la interfaz. El correo solo sale por
  SMTP si se configura, y la cooldown de los avisos vive en memoria (al reiniciar se vuelve a avisar).
- **Compartir parcelas** entre usuarios (visores o miembros): pendiente de decidir con el equipo.
