# Contrato de la API (A1, #20)

Código: `demeter/api/` · Pruebas: `tests/test_api_contract.py` · Rama: `feature/api-contrato`

**Todas las rutas leen y escriben en la base de datos** (repositorio de David, #13): usuarios,
parcelas, sensores, lecturas, alertas, dashboard, terreno, costes, agua, predicción y riego. El
clima es real (Open-Meteo). Los esquemas (`schemas.py`) no cambian. Lo único que ya no existe es el
«dato de ejemplo»: sin lecturas, un sensor está en `sin_datos`, un depósito sin nivel (`null`) y la
predicción da 404; nada se inventa.

Para que la API funcione, la BD tiene que estar preparada:

```
reflex db migrate               # crea las tablas
python -m demeter.db.seed       # 3 fincas, 14 sensores y 3 usuarios (se puede repetir)
```

Si no lo está, esas rutas responden `503` diciendo qué ejecutar.

## Probarlo

```
pip install fastapi uvicorn pydantic bcrypt pyjwt
uvicorn demeter.api.app:api --reload      # http://127.0.0.1:8000/docs
```

En `/docs`: `POST /api/auth/login` con `admin` / `demo1234` → copia el `access_token` → «Authorize».
Usuarios de ejemplo: `admin`, `tecnico`, `lector` (misma contraseña). El login es real: contraseñas
con bcrypt y token JWT firmado que caduca a los 60 min (`DEMETER_JWT_MINUTES`; el secreto va en
`DEMETER_JWT_SECRET`). El token solo lleva el id: el rol y si el usuario sigue activo se leen en
cada petición, así que una baja o un cambio de rol valen al instante. Los usuarios están en la
tabla `users` (`DbUserStore` en `demeter/api/auth.py`). Se puede entrar con el **nombre de usuario
o con el correo** (un texto con `@` se toma como correo; el correo no distingue mayúsculas). Un
usuario que solo entra con Google no tiene contraseña: con contraseña siempre da 401. Ingesta: cabecera
`X-API-Key: demo-ingest-key` (variable de entorno `DEMETER_INGEST_KEY` para cambiarla).

**CORS (solo si lo pide una web de otro origen).** Un navegador solo deja que una página llame a la API desde
otra dirección si la API lo permite. Una app nativa del móvil no lo necesita; una web servida aparte (una PWA) sí.
Se activa con `DEMETER_CORS_ORIGINS`: direcciones separadas por comas y sin barra final
(`http://10.42.0.1:8080,http://localhost:5173`). Sin definir, está apagado y la API responde igual que antes.
Permite todos los métodos y cabeceras (`Authorization`, `X-API-Key`, `Content-Type`) pero **no credenciales**:
la API no usa cookies. `*` abre la API a cualquier origen; úsalo solo para pruebas.

## Convenciones

- Fechas ISO 8601 en UTC con `Z`. Un sensor envía una lectura por minuto (OFFLINE salta a los 10 min). Coordenadas lat/lon; en GeoJSON `[lon, lat]`.
- m², litros, euros. Ids de sensor en texto (`"t001"`); el resto, enteros.
- Errores: 401 sin token/credenciales, 403 sin permiso, 404 no existe, 409 conflicto con el estado
  (p. ej. editar una parcela dada de baja), 422 datos inválidos, 503 BD sin preparar.
- Dar de baja es **desactivar, no borrar**. Una parcela de baja solo la ve un admin (al resto le da
  404) y al desactivarla se desactivan todos sus sensores; al reactivarla se reactivan todos.

## Endpoints

**Permisos de escritura: se deciden por finca, no por cuenta.** Donde las tablas dicen «tecnico» hace falta poder editar esa finca (`puede_editar`: ser admin o técnico en ella). El dueño de una finca personal lo es siempre, aunque su cuenta sea de rol `lector`; en una finca de grupo vale su rol en el grupo. Quien la ve pero no puede editarla recibe **403** y quien no la ve, **404**. Crear una finca (`POST /api/parcels`) y las herramientas que solo calculan (`/api/gemelo/*`) valen con cualquier sesión; en un grupo se pide ser admin o técnico de él. Los sensores dados de baja solo los ve quien puede editar la finca. Solo lo marcado «admin» (usuarios, dar de baja fincas) sigue dependiendo del rol de la cuenta.

| Método y ruta | Rol mínimo | Para qué |
|---|---|---|
| GET `/api/health` | — | Estado |
| POST `/api/auth/login` · GET `/api/auth/me` | — · cualquiera | Sesión. El login admite usuario o correo; 10 fallos seguidos (misma IP y usuario) bloquean 5 min (429); sin el correo verificado, 403 |
| GET `/api/auth/config` | público | Qué formas de entrar hay: `registration_enabled`, `email_verification_required`, `google_enabled` y `google_client_id`. La interfaz lo lee para enseñar u ocultar «Crear cuenta» y «Entrar con Google» |
| POST `/api/auth/register` | público | **Crear cuenta**: `{username, email, password}` → 202 siempre con el mismo mensaje. Rol `lector`; envía el enlace de verificación. Nombre repetido 409; correo repetido, misma respuesta 202 sin crear nada; 429 tras 5 cuentas por hora y por IP; 403 si el registro está cerrado |
| POST `/api/auth/verify-email` | público | `{token}` del enlace del correo → verifica y **abre sesión** (devuelve `LoginResponse`). 400 si está caducado (48 h), manipulado, es de otro correo o la cuenta está de baja |
| POST `/api/auth/resend-verification` | público | `{email}` → 202 siempre igual; solo envía si la cuenta existe y no está verificada. 3 por hora |
| POST `/api/auth/google` | público | **Entrar con Google**: `{id_token}` del botón de Google → `LoginResponse`. Crea la cuenta (rol `lector`) la primera vez. 503 sin configurar, 401 token inválido, 409 si el correo ya tiene cuenta con contraseña |
| POST `/api/auth/google/link` | cualquiera | Con sesión: enlaza tu cuenta a una de Google **con el mismo correo**. 422 si no coincide, 409 si esa cuenta de Google es de otro usuario |
| DELETE `/api/auth/google/link` | cualquiera | Quita el enlace con Google. 409 si es la única forma de entrar (la cuenta no tiene contraseña) |
| POST `/api/auth/forgot-password` | público | `{email}` → 202 siempre igual; envía el enlace para elegir contraseña si la cuenta existe. 3 por hora |
| POST `/api/auth/reset-password` | público | `{token, new_password}` con el token del enlace. **Solo sirve una vez**, cierra las sesiones abiertas y da el correo por verificado. 400 si caducó, ya se usó o está manipulado |
| POST `/api/auth/confirm-email-change` | público | `{token}` del enlace enviado al correo nuevo → cambia el correo y lo verifica. 400 caducado o la cuenta cambió de correo; 409 si otro usuario ya lo tiene |
| GET `/api/users?q&role&is_active&limit&offset` | admin | Los usuarios, también los de baja (con `email` y `email_verified`, nunca la contraseña). Se buscan por texto (nombre o correo), rol o estado; `X-Total-Count` trae cuántos cumplen el filtro |
| POST `/api/users` | admin | Crea un usuario: `username` (sin `@`), `email`, `password` (8–72), `role`. La contraseña se guarda con bcrypt. Nombre o correo repetidos (sin mirar mayúsculas): 409 |
| PATCH `/api/users/{id}` | admin | Cambia `role`, `is_active` (baja o reactivación), `username` o `email` (solo lo enviado; un correo cambiado por un admin queda verificado). Un admin no puede quitarse a sí mismo el rol ni darse de baja, ni dejar la app sin admin (409). Nombre o correo ya usados: 409; `null`: 422 |
| DELETE `/api/users/{id}` | admin | **Elimina** un usuario para siempre (distinto de la baja, que se deshace). 409 si es uno mismo (usa `/users/me`), el último admin o si tiene parcelas. Sus sesiones dejan de valer al instante |
| POST `/api/users/{id}/password-reset` | admin | Envía al usuario el enlace para elegir una contraseña nueva (el admin no la ve). 409 si está de baja |
| PATCH `/api/users/me` | cualquiera | **Mi perfil**: `{username?, email?}`. El nombre cambia al momento; el correo **no** hasta abrir el enlace que se envía al correo nuevo (`email_change_pending`). Responde igual si el correo ya existe. El rol no se cambia aquí |
| POST `/api/users/me/password` | cualquiera | `{current_password, new_password}` → cambia la contraseña, **cierra las demás sesiones** y devuelve un token nuevo. 403 si la actual no vale; 409 si la cuenta solo entra con Google |
| DELETE `/api/users/me` | cualquiera | **Eliminar mi cuenta** para siempre: `{password}` (o `{confirm: "mi-usuario"}` si solo entra con Google). 403 si no coincide; 409 si soy el último admin o tengo parcelas. 204 |
| GET `/api/parcels` · `/api/parcels/{id}` | lector (por finca) | Parcelas (`?include_inactive=true` solo admin). Cada una lleva **lo que puede hacer quien pregunta sobre ella**: `mi_rol` (`admin`, `tecnico` o `lector`), `puede_editar` (`true` para admin y técnico) y `grupo_id` / `grupo_nombre` (`null` si es personal) y `es_propietario` (`true` si la creó quien pregunta, aunque sea de un grupo; solo el propietario puede pasarla a un grupo con `PUT /api/parcels/{id}/group`, ni siquiera el admin de plataforma si no es suya). El front debe decidir por finca con esto, no con el rol de la cuenta. Sale del grupo de la finca (el rol que tienes en él) o, si es personal, de ser su dueño (admin de ella); el admin de la plataforma es admin de todas (`demeter/services/acceso.py`). **Cada cuenta solo ve sus fincas y las de sus grupos: el resto da 404**, y un lector del grupo que intenta editar recibe 403. Las alertas sin `parcel_id` y el dashboard sin `parcel_id` (primera finca visible) también se limitan a las visibles. También lo llevan el detalle, el dashboard (`parcel`), la creación y el resto de respuestas de una finca |
| GET `/api/groups` | lector | **Mis grupos**: `[{id, name, mi_rol, puede_crear_fincas}]` (`puede_crear_fincas` es `true` para admin y técnico del grupo). Sirve para elegir dónde crear una finca |
| POST `/api/groups` | sesión | **Crear un grupo**: `{"name"}` → 201 con el grupo y sus miembros; quien lo crea queda como **admin** del grupo. 422 si el nombre está vacío o pasa de 100 caracteres |
| GET `/api/groups/{id}` | miembro | El grupo con `members: [{user_id, username, role, email?}]`. El correo (`email`) solo lo ve un admin del grupo. 404 si no eres miembro |
| PATCH `/api/groups/{id}/members/{user_id}` | admin del grupo | **Cambiar el rol** de un miembro: `{"role": "admin"|"tecnico"|"lector"}` → el grupo. 403 si no eres admin del grupo; 404 si esa persona no está; **409 si es el último admin** y se le baja (un grupo conserva siempre un administrador); 422 si el rol no vale |
| DELETE `/api/groups/{id}/members/{user_id}` | admin del grupo, o uno mismo | **Sacar a alguien o salirse** (`user_id` = tu id): 204. Un admin saca a cualquiera; el resto solo a sí mismo (403 si no). 409 si es el último admin. Las fincas siguen siendo del grupo y quien sale deja de verlas |
| POST `/api/groups/{id}/invitations` | admin del grupo | **Invitar**: `{"role"?: "tecnico", "email"?}` → 201 `{id, code, url, role, email, created_at, expires_at}`. El `code` es de **un solo uso** y caduca a los 7 días; `url` es el enlace (`{DEMETER_PUBLIC_URL}/unirse?codigo=…`) para repartirlo como se quiera. Con `email`, solo la cuenta con ese correo puede aceptarla y, si hay SMTP, se le envía el enlace. 403 si no eres admin del grupo; 404 si no eres miembro; 422 si el rol o el correo no valen |
| GET `/api/groups/{id}/invitations` | admin del grupo | Las invitaciones **vigentes** (sin usar, anular ni caducar), las nuevas primero |
| DELETE `/api/groups/{id}/invitations/{invitation_id}` | admin del grupo | **Anular** una invitación vigente: 204 (404 si no existe o ya no estaba vigente) |
| POST `/api/invitations/accept` | sesión | **Aceptar**: `{"code"}` → el grupo, con tu rol. Hace falta el **correo verificado** (403). 404 si el código no vale (no existe, caducó, se anuló, ya se usó o es de otro correo: no se dice cuál); 409 si ya estás en el grupo (y el código no se gasta) |
| POST `/api/parcels` | tecnico | **Añadir parcela**: `{"name", "location", "crop", "boundary"?, "latitude"?, "longitude"?, "group_id"?}` → 201 con la parcela (activa, propietario = quien la crea). Con `group_id` la finca es del grupo (404 si no eres miembro o no existe, 403 si eres lector en él); sin él es personal. **El centro y los m² los calcula el servidor** del contorno (centro de masas); con contorno, un centro enviado se ignora. Sin contorno hay que dar `latitude` y `longitude`. No crea sensores ni depósitos. 409 si ya tienes una parcela **activa** con ese nombre (sin mirar mayúsculas ni espacios de más; una de baja libera el nombre); 422 si falta el contorno y el centro, el contorno no encierra superficie o los datos no valen; 403 si eres lector |
| PUT `/api/parcels/{id}/group` | dueño + admin/técnico del grupo | **Pasar una finca personal a un grupo**: `{"group_id"}` → la finca (ya con `grupo_id` y `grupo_nombre`). Desde ese momento la ven los miembros del grupo, cada uno con su rol; el propietario no cambia. **Solo en un sentido**: una finca que ya es de un grupo da **409** y no se puede volver a hacer personal. 403 si no eres el propietario o eres lector en el grupo; 404 si no ves la finca o el grupo no existe o no eres miembro; 409 también si ya hay una finca activa con ese nombre en el grupo (cámbiale el nombre antes) o si la finca está de baja |
| PATCH `/api/parcels/{id}` | admin | Dar de baja o reactivar (`{"is_active": false}`), con todos sus sensores. Reactivar da 409 si ya usas ese nombre en otra parcela activa. **409** al reactivarla si otra parcela activa del mismo propietario ya usa su nombre |
| PUT `/api/parcels/{id}/boundary` | tecnico | Contorno dibujado (calcula m²). 409 si está de baja; 422 si el contorno no es válido o el repositorio lo rechaza (contorno y superficie van juntos, rangos) |
| GET `/api/parcels/{id}/sensors` | lector | Sensores (los de baja solo los ve admin o tecnico) |
| POST `/api/parcels/{id}/sensors` | tecnico | **Dar de alta un sensor a mano**: `{"type", "latitude", "longitude", "description"?, "threshold_low"?, "threshold_high"?}`. El servidor pone el código (prefijo del tipo + número libre: `h004`), la unidad y, si no se envían, los umbrales de partida del catálogo (`demeter/services/sensores_catalogo.py`). 201. Parcela de baja: 409 |
| PATCH `/api/sensors/{id}` | tecnico (admin y técnico; el lector recibe 403) | **Nombre** (`description`, hasta 100 caracteres; `null` o vacío lo quita) / umbrales / colocar en el mapa / activar. Solo cambia lo enviado; `null` vacía el campo; el mínimo debe ser menor que el máximo |
| GET `/api/sensors/{id}/data?from&to&since&limit` | lector | Lecturas de la BD, de antigua a reciente. `from` y `to` (ISO 8601, **ambas incluidas**; sin zona = UTC; `from` > `to` da 422) y/o `since` (excluida). Con más de `limit` (1–1000, 100 por defecto) salen las más recientes de la ventana. Un lector no ve las de un sensor de baja |
| GET `/api/sensors/{id}/history?range=24h\|7d\|30d` | lector | Histórico **agregado** para las gráficas: por tramo (10 min, 1 h o 6 h, alineados al reloj) mínimo, media, máximo y nº de lecturas, de antiguo a reciente, **sin los tramos vacíos** (un hueco es un hueco en los datos). Trae `summary` del rango (`min`, `avg`, `max`, `count`; `null` sin datos) y los umbrales, para enseñar «cómo fue la semana» junto a los límites. Sobre 600 000 lecturas tarda unos 45 ms |
| POST `/api/sensors/{id}/data` | `X-API-Key` | Ingesta en vivo. `timestamp` opcional (si falta, hora de llegada; si viene, entre 24 h atrás y 5 min por delante, o 422). Repetida: `stored=false, duplicate=true`. Guarda la lectura y evalúa las alertas en una sola transacción; una lectura atrasada o de un sensor de baja se guarda pero no alerta. **El valor debe estar dentro del rango físico del tipo** (422 si no y no se guarda nada): temperatura -50 a 100 ºC; humedad del suelo y del ambiente y nivel de depósito 0 a 100 %; luminosidad 0 a 200 klx; **pH 0 a 14**. **`battery` opcional** (0 a 100, % de batería del sensor): quien no la manda no se entera; fuera de rango, 422 y no se guarda nada. Se guarda con la lectura, sale en `last` de cada sensor del dashboard y viaja en el evento `reading`. `GET /sensors/{id}/data` **no** la devuelve (conserva los cinco campos del reto). Tras guardar, avisa por WebSocket (`/ws/parcels/{id}`) y, si hay SMTP configurado, por correo a los administradores y técnicos (ver «Avisos por correo») |
| POST `/api/sensors/{id}/data/batch` | `X-API-Key` | Carga de histórico: `{"readings": [{timestamp, value}, …]}`, 1 a 1000 por llamada, todo o nada, horas de 2000 en adelante. **No genera alertas**. Devuelve `received`, `stored`, `duplicates`. Una sola lectura fuera del rango físico rechaza todo el lote (422). No avisa por WebSocket |
| GET `/api/ingest/sensors` | `X-API-Key` **y** sesión | **A qué se puede mandar lecturas**: `{"parcels": [{id, name, location, crop, sensors: [{id, type, unit, description, threshold_low, threshold_high}]}]}`. Las fincas activas **que la cuenta de la sesión puede editar** (las suyas y las de sus grupos donde es admin o técnico; el admin de plataforma, todas) y, de cada una, **solo sus sensores activos** (el código `id` es al que se manda en `POST /sensors/{id}/data`). Es para una app que emite lecturas, como la del móvil: en vez de llevar los códigos escritos, pregunta qué fincas tiene la cuenta y manda solo a lo que tiene cada una, también a los sensores que se den de alta desde el editor. Pide la clave de ingesta **y** `Authorization: Bearer` (de `POST /auth/login`): con una sola de las dos da 401. La clave sigue siendo una para todos (el envío `POST /sensors/{id}/data` solo la pide a ella). Solo trae lo necesario para emitir: sin coordenadas, superficies ni contornos |
| GET `/api/dashboard?parcel_id=` | lector | Desde la BD: por sensor, último valor, `status` (`ok`/`LOW`/`HIGH`/`offline`/`sin_datos`) y `recent` (últimos 20 valores); `effective_low`, `effective_high` y `threshold_source` (`sensor`/`cultivo`) dicen con qué umbral se calculó el `status`: el del sensor si es propio (`custom_thresholds`) y, si no, el rango del cultivo plantado donde está; las 5 alertas más recientes (activas primero); `unread_alerts` = todas las sin leer de la parcela. `weather` es el clima real (o `null` si no se pudo obtener) y `water` sigue siendo de ejemplo hasta el endpoint de agua |
| WS `/api/ws/dashboard?parcel_id=&token=` | lector | El mismo resumen en vivo: se envía al conectar y cada vez que cambia algo (mira la BD cada 2 s). Ver «WebSocket» |
| WS `/api/ws/parcels/{id}?token=` | lector | **Eventos en directo** de la parcela: `reading` por cada lectura guardada y `alert` por cada alerta que se abre, en milisegundos. Ver «WebSocket por parcela» |
| GET `/api/alerts` | lector | Alertas, las más recientes primero. Filtros: `parcel_id`, `unread_only`, `type` (`LOW`/`HIGH`/`OFFLINE`, otro valor da 422), `sensor_id`, `active` (true activas, false resueltas), `since` (solo las abiertas desde esa fecha ISO 8601; sin zona = UTC), `limit` (1–200, por defecto 20) y `offset`. Cabecera `X-Total-Count` con el total sin paginar |
| PATCH `/api/alerts/{id}` | tecnico | Marcar vista (`{"acknowledged": true}`); no la resuelve, eso lo decide el motor |
| POST `/api/alerts/ack-all?parcel_id=` | tecnico | Marca como leídas todas las de la parcela. Devuelve `{"updated": n}` (repetir da 0); 404 si la parcela no existe |
| GET `/api/parcels/{id}/weather` | lector | Clima **real** de Open-Meteo: `current`, `forecast` (24 h, hora a hora, en UTC) y `daily` (**7 días**, día local de la parcela: máxima, mínima, probabilidad y mm de lluvia, `condition` para el icono). Cuenta con la finca 3 y respeta las parcelas de baja. 503 si no hay internet ni nada guardado |
| GET `/api/parcels/{id}/water` | lector | Depósitos y agua disponible. El nivel es el último valor del sensor de cada depósito (`null` si aún no hay lecturas; no es lo mismo que vacío). `distribution` es una propuesta proporcional a los m² de cultivo; el reparto de verdad es `/irrigation`. `water_source`: `deposito` o `red`. `soil_type`: `arenoso`, `franco` o `arcilloso` |
| PATCH `/api/parcels/{id}/water-source` | tecnico | **De dónde sale el agua**: `{"water_source": "deposito" \| "red"}`. `red` = agua pública o de la comunidad de regantes, sin depósito: el consejo de riego y el simulador no limitan por agua guardada (`enough_water` siempre cierto, con un aviso de revisar el turno o el contador). Las parcelas existentes son `deposito`. Devuelve la parcela |
| PATCH `/api/parcels/{id}/soil-type` | tecnico | **Tipo de suelo**: `{"soil_type": "arenoso" \| "franco" \| "arcilloso"}` (#128). El consejo de riego y el simulador lo usan: en arena se riega antes y más, en arcilla se espera más y se da menos (tabla en `docs/insights-contrato.md`). Las parcelas existentes son `franco`. 422 con otro valor; devuelve la parcela |
| POST `/api/parcels/{id}/tanks` | tecnico | **Dar de alta un depósito o balsa**: `{"capacity_l", "name"?, "latitude"?, "longitude"?, "level_sensor_id"?}` → 201. `level_sensor_id` debe ser un sensor `nivel_deposito` de la misma parcela (422 si no). Litros disponibles = `capacity_l` × nivel % de ese sensor |
| PATCH `/api/tanks/{id}` | tecnico | Cambiar nombre, tamaño, posición o sensor de nivel. Solo cambia lo enviado; `level_sensor_id: null` lo deja sin sensor. 404 si no existe |
| DELETE `/api/tanks/{id}` | tecnico | Quitar un depósito (204). Su sensor de nivel y sus lecturas se quedan |
| GET `/api/parcels/{id}/terrain` | lector | Todo para el editor 3D: parcela con contorno, zonas, elementos, sensores (un lector no ve los de baja) y depósitos |
| GET `/api/gemelo/capacidades?s&w&n&e` | lector | **Gemelo digital**: qué hay en esa caja (`mdt02`: relieve fino de 2 m, para el imán y detectar por relieve; `modelo`: modelo entrenado activo o `null`; `lado_max_m`). 422 si la caja no es válida o pasa de ~450 m |
| POST `/api/gemelo/detectar` | tecnico | `{"boundary": Polygon, "fuente": "orto"\|"relieve"}` → `muros` (`coordinates` `[[lon, lat], ...]` y `conf` 0–1: por debajo de 0,7, revisar), `segundos`, `modelo`. **No guarda nada**. Tarda unos segundos (la ortofoto y el MDT del IGN se guardan en caché). 422 zona de más de ~450 m de lado; 409 `fuente=relieve` sin MDT02; 502 el IGN no responde; 503 el detector está ocupado |
| POST `/api/gemelo/ajustar` | tecnico | Imán: `{"boundary", "muros": [[[lon, lat], ...], ...]}` → cada muro pegado a la arista superior del escalón real (hasta 3 m), en el mismo orden, con `movido_m`; `sin_escalon` cuenta los que no tenían escalón cerca (no se mueven). 409 sin MDT02 |
| POST `/api/gemelo/sensores-recomendados` | tecnico | **Dónde poner los sensores**: `{"boundary", "cultivo"?, "zonas": [{"nombre", "tipo": "cultivo"\|"arboles"\|"invernadero", "cultivo"?, "boundary"}], "arboles": [[lon, lat]], "sensores": [{"tipo", "codigo", "lon", "lat"}], "depositos": [{"nombre", "lon", "lat"}]}` → `recomendaciones` (`tipo`, `coordinates` [lon, lat], `zona`, `prioridad` alta\|media\|baja, `motivo`, `colocacion`, `cota_m`, `representa_m2`, `ya_hay`: código del sensor que ya cubre ese sitio), `relieve` (MDT02, MDT05 o `null`), `avisos`, `segundos`. Humedad del suelo por sectores homogéneos (k-means con cota y TPI del MDT), temperatura en el punto más frío probable, estación en cada invernadero y nivel en los depósitos sin sensor; algoritmo en `demeter/gemelo/sensores_sitio.py`. Sin zonas usa la parcela entera; si el IGN no responde calcula sin relieve y lo avisa. **No guarda nada** |
| GET `/api/gemelo/ortofoto?s&w&n&e&ancho` | lector | JPEG de la ortofoto PNOA en UTM (norte arriba), `ancho` 64–2048 px: textura del gemelo 3D. 502 si el IGN no responde |
| GET `/api/gemelo/mdt?s&w&n&e` | lector | Alturas para la malla 3D: MDT02 si lo hay, si no el MDT de 5 m. `datos` = float32 little-endian en base64, filas de norte a sur; `x0`, `y1` (UTM EPSG:25830), `celda_m`, `min`, `max`, `fuente` |
| GET `/api/gemelo/relieve?s&w&n&e` | lector | PNG con los escalones del MDT02 en cian sobre un sombreado suave. 404 sin MDT02 |
| PUT `/api/parcels/{id}/terreno` | tecnico | **Guardar el gemelo**: `{"muros": [{"coordinates": [[lon, lat], ...], "origen": "auto"\|"manual"\|"ajustado"}], "alturas": [{"punto": [lon, lat], "cota_m": 2.5}]}` → `muros` (con `altura_m`), `bancales` (`contorno`, `area_m2`, `cota_m` sobre el bancal más bajo, `manual`, `punto` dentro) y `desnivel_m`. Los bancales salen de partir el contorno por los muros (los cortos se prolongan hasta el borde u otro muro); la cota de cada uno es la media del relieve real (MDT02 o MDT de 5 m) salvo las fijadas en `alturas`. **Sustituye** el gemelo anterior: se guarda en `terrain_elements` como `wall` y `terrace`. 422 sin contorno o zona de más de ~450 m; 409 parcela de baja; 502 el IGN no responde |
| GET `/api/parcels/{id}/gemelo` | lector | El gemelo guardado: `muros`, `bancales` y `desnivel_m` (listas vacías si aún no tiene) |
| GET `/api/parcels/{id}/gemelo/escena` | lector | Para el visor 3D: rejilla UTM (`x0`, `y1`, `res`, `nx`, `ny`) con la superficie escalonada `z` (float32), el bancal de cada nodo `etiquetas` (int16, −1 = muro o fuera) y `dentro` (uint8), todo en base64, más los `bancales` con su cota. Sin gemelo guardado, la finca entera es un bancal |
| GET `/api/parcels/{id}/gemelo/ortofoto?ancho` | lector | JPEG de la ortofoto de exactamente la caja de la escena (textura del 3D) |
| GET `/api/parcels/{id}/elementos?tipos=tree,greenhouse,pipe,path` | lector | Elementos de la finca de esos tipos (por defecto, los cuatro): árboles (Point, cultivo en `subtype`), invernaderos (Polygon, tipo en `subtype`, altura en `height_m`), tuberías (LineString, `principal` o `lateral`) y caminos (LineString) |
| PUT `/api/parcels/{id}/elementos?tipos=…` | tecnico | `{"elementos": [ElementCreate]}` → **sustituye todos** los elementos de esos tipos (lista vacía = quitarlos). Cada uno de un tipo pedido, con su geometría y dentro de la parcela (422 si no). Muros y bancales no van por aquí (`PUT /terreno`). 409 parcela de baja |
| GET `/api/crops` | cualquiera | El catálogo de cultivos, por orden alfabético (`id`, `name`, `scientific_name`), para elegir cuál plantar |
| GET `/api/crops/{id}` | cualquiera | La ficha de un cultivo (`kc`, `description`) y sus `ranges` por tipo de sensor (`min_value`/`max_value`, un lado `null` = sin límite). Son márgenes de aviso orientativos, no el óptimo agronómico. 404 si no existe |
| GET `/api/parcels/{id}/plantings` | cualquiera | Lo que hay plantado ahora (sin fecha de fin): primero la finca entera (`zone_id` y `zone_name` vacíos) y luego por zona. Cada una trae `crop_name` y `zone_name`, para no pedir el cultivo ni la zona aparte |
| POST `/api/parcels/{id}/plantings` | tecnico | **Plantar**: `{crop_id, planted_at, zone_id?}`. Sin `zone_id` es la finca entera; la fecha puede ser futura. Cultivo, finca o zona inexistentes (o zona de otra finca) 404; el mismo cultivo ya plantado en el mismo sitio 409 (cultivos distintos sí se admiten); parcela de baja 409 |
| POST `/api/plantings/{id}/end` | tecnico | Da por terminada la plantación (`{ended_at}`): no se borra. 404 si no existe, 422 si la fecha es anterior a la siembra, 409 si ya terminó |
| POST `/api/parcels/{id}/zones` · `/elements` · DELETE `/api/elements/{id}` | tecnico | Editar terreno. La zona calcula sus m². En una parcela de baja, 409. Borrar un elemento es definitivo (lo único que se borra de verdad) |
| GET · PUT `/api/parcels/{id}/zonas` | lector · tecnico | Zonas de cultivo del editor con su tipo (`kind`: `cultivo`, `arboles`, `invernadero`; vacío en las antiguas, se deduce del cultivo). PUT `{"zonas": [{"id"?, "name", "kind", "crop"?, "boundary"}]}` deja la lista tal cual: con `id` se cambia, sin él se crea, las que faltan se quitan; m² calculados. 409 si se quita una zona con riegos apuntados (y no se cambia nada); 422 si una zona se sale de la parcela; 404 `id` de otra parcela. Las zonas de no cultivo no se tocan |
| GET/POST `/api/parcels/{id}/transactions` · GET `.../balance` | lector · tecnico | Costes e ingresos. El importe va siempre en positivo y el signo lo da `kind`. Lista: los más recientes primero. `balance`: ingresos, gastos, saldo y saldo por categoría. En una parcela de baja, 409 al apuntar |
| GET `/api/sensors/{id}/prediction` | lector | Predicción a 24 h con las últimas 72 h de lecturas. Sin datos suficientes, 404 |
| GET `/api/parcels/{id}/irrigation` | lector | Consejo de riego con zonas, humedad del suelo, depósitos y clima reales. Sin previsión del tiempo (sin internet), el consejo es `wait`: no se riega a ciegas. El sensor de humedad debe estar colocado dentro de la zona para contar para ella |
| POST `/api/parcels/{id}/irrigation/simulate` | lector | **Simulador de riego**: `{"minutes": 10, "zone_id": 3, "flow_l_min": 300}` (`zone_id` y `flow_l_min` opcionales; sin zona, todas las de cultivo) → litros, mm, humedad del suelo antes y **estimada** después, humedad «cómoda» y `suggested_minutes` para llegar a ella, agua que queda en los depósitos, `enough_water` y `warnings`. **Es una estimación** (`estimate: true`; `assumptions` dice con qué caudal, capa de suelo y eficiencia). No guarda ni riega nada, por eso vale cualquier usuario con sesión. 404 si la zona no es de cultivo de esa parcela; 422 si la parcela no tiene zonas de cultivo |
| POST `/api/parcels/{id}/irrigations` | tecnico | **Programar un riego**: `{"start_at": "2026-12-01T06:00:00Z", "minutes": 30, "zone_id": 3}` (`zone_id` opcional: sin él, toda la parcela). La hora no puede haber pasado (margen de 5 min) ni estar a más de 30 días; la zona debe ser de cultivo de esa parcela (404); no puede pisarse con otro `programado` de la misma zona o de toda la parcela (409, con el número del que choca). Parcela de baja: 409 |
| GET `/api/parcels/{id}/irrigations?status&limit&offset` | lector | Los riegos por hora de inicio (el más próximo primero), con `X-Total-Count`. `status`: `programado`, `hecho` o `cancelado`. `is_due: true` = programado y ya es la hora: toca regar y confirmar |
| PATCH `/api/irrigations/{id}` | tecnico | Cierra un riego `programado`: `{"status": "hecho"}` («ya he regado») o `{"status": "cancelado"}`. Uno ya cerrado no se reabre (409). `hecho` exige que haya llegado la hora (409 si no; se puede cancelar siempre). Guarda `closed_at` y `closed_by` |

## «Editar finca»: qué llama al guardar

La pantalla `/parcelas/finca?id=ID` (editor de fincas, #139–#145) no tiene endpoints propios: un solo
«Guardar» usa los de arriba, en este orden, y se para en el primero que falla (dice cuál y qué quedó
guardado; reintentar no duplica nada):

0. Solo si se han puesto, movido o quitado muros: `PUT /api/parcels/{id}/terreno` con todos los muros y las
   cotas puestas a mano (rehace los bancales con el relieve; tarda unos segundos).
1. `PUT /api/parcels/{id}/elementos?tipos=tree,greenhouse,pipe,path`: árboles, invernaderos, tuberías y caminos.
2. `PUT /api/parcels/{id}/zonas`: zonas (vuelven con su `id`).
3. Sensores: `POST /api/parcels/{id}/sensors` los nuevos (el servidor les da el código, p. ej. `h004`),
   `PATCH /api/sensors/{codigo}` los movidos y `{"is_active": false}` los quitados (conservan sus lecturas).
4. Depósitos: `POST /api/parcels/{id}/tanks`, `PATCH /api/tanks/{id}` y `DELETE /api/tanks/{id}`.

Además: los umbrales de un sensor con `PATCH /api/sensors/{codigo}`, «Recomendar dónde ponerlos» con
`POST /api/gemelo/sensores-recomendados`, el valor y el estado de cada sensor con `GET /api/dashboard`, y
«Cambiar el borde» (`/parcelas/nueva?contorno=ID`) con `PUT /api/parcels/{id}/boundary`. La tarjeta de
«Cómo conectarlo» enseña la petición de ingesta (`POST /api/sensors/{codigo}/data`) **sin** la clave.

## Qué es nuevo respecto a `demeter/state/types.py`

Todo lo existente mantiene nombre y forma. Añadidos (la interfaz actual los ignora sin romperse):
`DashboardSummary.weather/water/unread_alerts`, alertas `OFFLINE` con `resolved_at`, `value` y `threshold`, `Sensor.latitude/longitude/is_active`,
sensor de tipo `nivel_deposito`, rol `lector`, y modelos nuevos de terreno, agua, clima y costes.
En la issue #178: el tipo de sensor `ph` (unidad «pH») y `Reading.battery` (opcional: **no sale en el JSON si el sensor no la manda**, así que quien consuma el formato del reto sigue viendo los cinco campos de siempre).

## Diferencias con el modelo de datos de David (v0.2) — a decidir

1. **Ids de sensor**: texto (`"t001"`, formato del reto) vs entero.
2. **Tipos de sensor**: en español (`temperatura`…) vs inglés.
3. **Usuarios**: `username` (Nieto/reto) vs `email`.
4. **Roles**: contrato con `admin/tecnico/lector`; el README de pantallas solo habla de admin/tecnico.
5. **Alertas**: el contrato añade `acknowledged` (para PATCH); `message` se genera al crear la alerta.
6. **Depósitos**: sensor `nivel_deposito` en %; litros = nivel % × capacidad.
7. **Umbrales**: los editan **admin y técnico** (decidido: el técnico es quien sabe el margen de cada cultivo); el lector no.
8. **Reflex**: falta enganchar con `api_transformer` cuando Mario H. suba el esqueleto.

## Solicitud de rol («Quiero ser técnico»)

> **Ya no hace falta para trabajar:** editar depende del rol en cada finca (ver «Permisos de escritura» más arriba) y todo el mundo es admin de sus propias fincas. El rol de la cuenta solo distingue ya al admin de la plataforma.

Quien se registra puede avisar al admin de que quiere ser técnico. **No concede nada**: la cuenta es lector igualmente.
Lo guarda la columna `users.requested_role` (modelo v1.3, decisión 32): solo `tecnico`, y la base de datos impide
que lo tenga alguien que no sea lector.

| Dónde | Qué |
|---|---|
| `POST /api/auth/register` | `requested_role: "tecnico"` opcional. Otro valor, 422. Un `role` en el cuerpo se ignora. Si el correo ya existe, responde igual que siempre y no crea nada. |
| `User` (`/auth/me`, `/users`) | Trae `requested_role` (`"tecnico"` o `null`). |
| `GET /api/users?requested_role=tecnico` | (admin) Solo quienes tienen la solicitud pendiente. |
| `PATCH /api/users/{id}` con `{"requested_role": null}` | (admin) **Descartar** la solicitud sin cambiar el rol. Es el único campo que admite `null`; `"tecnico"` da 422 (las solicitudes las crea quien se registra). |
| `PATCH /api/users/{id}` con `{"role": "tecnico"}` | (admin) **Aprobar**: sube el rol y la solicitud se cierra sola (también al subirlo a admin o dar de baja). Dejarlo como `lector` **no** la cierra. |

Hay que ejecutar `reflex db migrate` (o `python -m demeter.db.reset_demo`) para tener la columna.

## IP y límites de intentos

Los límites (login, registro, recuperar contraseña…) cuentan por IP. La interfaz llama a la API desde la misma
máquina y reenvía la IP real del navegador en `X-Forwarded-For`; la API **solo la acepta si la petición llega
desde `localhost`**. Desde fuera la cabecera se ignora, así que no sirve para saltarse el límite. Detrás de un
proxy hay que revisarlo. Qué hace cada pantalla de cuenta: `docs/cuenta-interfaz.md`.

## WebSocket del dashboard

`ws://<servidor>/api/ws/dashboard?parcel_id=1&token=<JWT del login>`

- El navegador no puede poner cabeceras en un WebSocket, por eso el token va en la URL.
- Cada mensaje es `{"type": "dashboard", "data": {…}}`, con `data` idéntico a `GET /api/dashboard`.
  Llega uno al conectar y otro cada vez que cambia algo (una lectura, una alerta, un estado
  `offline`…); si nada cambia, no llega nada.
- El cliente puede mandar el texto `ping` y recibe `{"type": "pong"}`.
- Se cierra con el código **1008** si el token falta o no vale, si la parcela no existe o no se
  puede ver (una de baja solo la ve un admin), y más tarde si el token caduca (60 min) o el
  usuario es dado de baja. Al caducar el token hay que volver a iniciar sesión y reconectar.
- Si la conexión se cae, el cliente reconecta y recibe el estado completo; no hay mensajes
  perdidos que recuperar. `GET /api/dashboard` sigue valiendo como alternativa por sondeo.

## Clima real (Open-Meteo)

- Sale de Open-Meteo (gratis, sin clave) con las coordenadas de la parcela, redondeadas a 2
  decimales (~1 km). No sale ningún otro dato de la parcela.
- **Qué devuelve.** `current` (ahora), `forecast` (próximas 24 h, hora a hora, en UTC) y `daily`
  (7 días empezando hoy, **por día local de la parcela**). `condition` es el tipo de icono:
  `sun`, `partly`, `cloud`, `fog`, `drizzle`, `rain`, `snow` o `storm` (nulo si no se conoce);
  `description` es el texto en español.
- **Caché.** 10 min en memoria. Cada respuesta buena se guarda también en disco
  (`data/clima_cache.json`, o donde diga `DEMETER_WEATHER_CACHE`; está en `.gitignore`).
- **Sin internet.** Se devuelve lo último guardado (también tras reiniciar el servidor) con
  `stale: true` hasta **48 h** después, con `updated_at` de cuándo se descargó, y **solo con las
  horas y los días que aún no han pasado**. La interfaz debe enseñar «actualizado hace…». Más viejo
  que eso, o sin nada guardado, `GET /weather` da **503** y el dashboard trae `weather: null` (el
  resto del dashboard funciona). Nunca se inventa un clima. Tras un fallo no se reintenta durante 60 s.
- Para una demo sin wifi: abrir la app **una vez con internet** antes, para que quede guardado.
- Cambiar de servidor (p. ej. para pruebas): variable `DEMETER_WEATHER_URL`.

## Avisos por correo

Con `DEMETER_SMTP_HOST` configurado, cada alerta que se **abre** (lectura fuera de umbral por la ingesta, o
sensor sin señal por el vigilante de `OFFLINE`) genera un correo con el diseño de la app (HTML con logo,
más versión de texto):

- **Agrupado:** las alertas que llegan juntas van en un solo correo, ordenadas por finca.
- **Sin repetir:** la misma alerta (sensor + tipo) no vuelve a avisar hasta pasados `DEMETER_ALERT_EMAIL_COOLDOWN_MIN`
  minutos (60 por defecto; la cuenta vive en memoria).
- **Destinatarios:** `DEMETER_ALERT_EMAILS` (lista separada por comas) o, si no existe, los administradores y
  técnicos activos con el correo verificado. Cada persona recibe su propio correo. Se saltan las direcciones
  de ejemplo (`@demeter.example`, `example.com`…).
- La ingesta no espera al servidor SMTP (el correo sale después de responder) y un fallo de correo nunca
  rompe la ingesta. Los correos de cuenta (verificación, cambio de correo, restablecer contraseña) usan las
  mismas plantillas (`demeter/services/correo_html.py`).

## WebSocket por parcela (eventos)

`ws://<servidor>/api/ws/parcels/1?token=<JWT del login>`

Es el canal de **eventos sueltos** (el de `/ws/dashboard` manda el resumen completo cuando algo cambia).

| Mensaje | Cuándo | Forma |
|---|---|---|
| `ready` | Al conectar | `{"type": "ready", "parcel_id": 1}` |
| `reading` | Cada lectura **nueva** guardada por `POST /sensors/{id}/data` | `{"type": "reading", "parcel_id": 1, "data": <Reading>}` |
| `alert` | Cada alerta que esa lectura **abre** | `{"type": "alert", "parcel_id": 1, "data": <Alert>}` |
| `irrigation` | Al programar un riego y al cerrarlo (hecho o cancelado) | `{"type": "irrigation", "parcel_id": 1, "data": <IrrigationPlan>}` |
| `pong` | Si el cliente manda el texto `ping` | `{"type": "pong"}` |

- Llegan en cuanto la ingesta guarda (la ingesta avisa por dentro, sin sondeo): del orden de
  milisegundos. Una lectura que abre una alerta manda primero `reading` y luego `alert`.
- **No** se avisa de duplicados ni de lecturas rechazadas, ni de la carga de histórico (`/data/batch`),
  ni de sensores dados de baja (se guardan, pero no se retransmiten).
- Las alertas que se **cierran** no generan evento: para eso, el dashboard o `GET /alerts?active=false`.
- Se cierra con el código **1008** si el token falta o no vale, si la parcela no existe o no se puede
  ver (una de baja solo la ve un admin), y más tarde si el token caduca, el usuario es dado de baja o
  la parcela se desactiva.
- Si la conexión se cae no se recupera lo perdido: al reconectar, pedir `GET /dashboard` o `GET /data?since=`.
- Todo va en memoria y en un solo proceso; con varios servidores haría falta un bus de mensajes.

## Simulador de riego

`POST /api/parcels/{id}/irrigation/simulate` responde a «si riego X minutos, ¿qué pasa?»; el
recomendador (`GET /irrigation`) responde a «¿cuánto hace falta?». Cuentas (todas explicables):

1. **Litros** = minutos × caudal (300 L/min por defecto, el mismo del recomendador).
2. **mm** = litros / m² de la zona (1 L/m² = 1 mm).
3. **Humedad que sube** (puntos) = mm × 0,9 / 300 × 100: el sensor mide la capa de arriba (~30 cm) y el
   0,9 es el agua que no se pierde (con el tipo de suelo de la parcela: arena 0,75, franco 0,9, arcilla 0,85).
   1 mm sube la humedad unos 0,3 puntos.
4. **Humedad después** = antes + lo que sube, sin pasar de 100. Avisa si pasa del máximo del sensor.
5. **Agua que queda** = disponible − litros, y `enough_water` si alcanza.

- La humedad «de antes» es la media de los sensores de suelo dentro de la zona; si no hay ninguno, la de
  la parcela; sin lecturas, es `null` y solo se calcula el agua (con un aviso).
- `suggested_minutes` lleva el suelo a la humedad cómoda (umbral bajo + 60 % del rango) **de una vez**.
  Es bastante más que la dosis diaria del recomendador, que repone lo que gasta el cultivo en un día:
  son dos preguntas distintas.
- Usa el tipo de suelo de la parcela (#128) y, con agua de red, no limita por depósito. No modela la
  pendiente ni la lluvia (fórmulas en `demeter/services/riego_simulacion.py`).

## Riego programado

Nada riega de verdad: el riego programado es un **recordatorio con estado**. Una persona programa
(`programado`), llega la hora (`is_due`), alguien riega y lo marca `hecho` con el botón «ya he regado»,
o lo `cancela`. Si algún día hay una válvula automática, sería ella quien lo marcara `hecho`.

- Estados: `programado` → `hecho` | `cancelado`. Un riego cerrado no se reabre.
- Reglas: la hora no puede haber pasado ni estar a más de 30 días; de 0 a 720 minutos; dos riegos
  `programado` no se pisan en la misma zona (ni uno de toda la parcela con otro cualquiera).
- **Se guardan en la base de datos** (tabla `irrigations`, `DbIrrigationStore` en el repositorio) y
  sobreviven a reiniciar el servidor. La versión en memoria (`InMemoryIrrigationStore`) queda como modelo de
  la interfaz y para las pruebas, que corren las mismas reglas contra las dos.
- **Quien programa o cierra un riego no se puede eliminar** (`DELETE /users/{id}` da 409): hay que darlo de baja.

**Interfaz del almacén** (`demeter/services/riegos.py`, clase `IrrigationStore`; la implementación de verdad es `DbIrrigationStore`). La versión en
memoria (`InMemoryIrrigationStore`) y sus pruebas (`tests/test_riego_programado.py`) sirven de modelo:

| Método | Qué hace |
|---|---|
| `create(parcel_id, zone_id, start_at, minutes, created_by)` | Guarda un riego `programado` con `created_at` = ahora (UTC). Devuelve `s.IrrigationPlan` |
| `get(plan_id)` | El riego o `None` |
| `list(parcel_id, status=None, limit=50, offset=0)` | `(riegos, total)` por `start_at` y luego `id`, el total sin paginar |
| `close(plan_id, status, closed_at, closed_by)` | Pasa a `hecho` o `cancelado` y guarda quién y cuándo. `None` si no existe. **No comprueba el estado anterior**: eso lo hace la API |

Tabla propuesta: `id`, `parcel_id` (FK), `zone_id` (FK, nulo), `start_at`, `minutes`, `status`,
`created_by` (FK usuarios), `created_at`, `closed_at` (nulo), `closed_by` (FK, nulo). Todas las fechas
con zona horaria (UTC). `is_due` no se guarda: la API lo calcula.

## Cuentas y roles: crear cuenta, verificar el correo y entrar con Google

**Reglas que valen para las tres formas de entrar** (contraseña, cuenta nueva, Google):

| Cómo se crea la cuenta | Rol al crearla | Correo |
|---|---|---|
| Un admin (`POST /users`) | el que elija el admin | verificado (el admin responde) |
| Registro propio (`POST /auth/register`) | **`lector`** | sin verificar hasta abrir el enlace |
| Primera vez con Google (`POST /auth/google`) | **`lector`** | verificado por Google |
| Los 3 usuarios del seed | `admin`, `tecnico`, `lector` | verificados |

- **Nadie se da a sí mismo un rol.** El cuerpo del registro no admite rol. Una cuenta nueva solo puede
  leer; **un admin la sube** con `PATCH /users/{id}` (`{"role": "tecnico"}`) y vale al instante, porque
  el rol se lee de la base de datos en cada petición. Entrar con Google no reinicia el rol.
- **Google se une por su identificador (`sub`), nunca por el correo.** Si alguien se registra en
  Google con el correo de otra persona no entra en su cuenta: si ese correo ya tiene cuenta con
  contraseña, 409. La única forma de unir las dos es con la sesión iniciada (`/auth/google/link`),
  que prueba que controlas ambas. Un usuario que solo entra con Google no tiene contraseña.
- **No se revela qué correos tienen cuenta:** el registro y el reenvío responden igual exista o no.
- **Tokens con propósito.** El enlace de verificación es un token firmado que lleva el id y
  `purpose: verify-email`; **no sirve como token de sesión** (la API lo rechaza), solo para verificar.
- **El registro puede cerrarse** (`DEMETER_REGISTRATION=0`): entonces solo un admin crea cuentas y Google
  tampoco crea cuentas nuevas (las existentes siguen entrando).

**Flujo de la interfaz**
1. Al cargar, `GET /auth/config`: enseñar «Crear cuenta» si `registration_enabled`, y el botón de Google
   (con `google_client_id`) si `google_enabled`.
2. **Crear cuenta:** `POST /auth/register` → mensaje «revisa tu correo». Una página `/verificar?token=…`
   llama a `POST /auth/verify-email`, guarda el `access_token` y entra. «No me ha llegado»:
   `POST /auth/resend-verification`.
3. **Google:** el botón de Google da un `credential` (el ID token) → `POST /auth/google`. Si responde 409,
   decir «ya tienes cuenta con ese correo: entra con tu contraseña y enlaza Google desde tu perfil».
4. Un login con 403 = «verifica tu correo» (con enlace a reenviar). Con 429, «espera unos minutos».

**Configuración** (`.env.example`): `DEMETER_PUBLIC_URL` (la dirección de los enlaces),
`DEMETER_REGISTRATION`, `DEMETER_REQUIRE_VERIFIED_EMAIL`, `DEMETER_SMTP_*` (sin `DEMETER_SMTP_HOST` el
correo no sale: **el enlace aparece en el registro del servidor**, útil en desarrollo) y
`DEMETER_GOOGLE_CLIENT_ID` (el ID de cliente OAuth de Google Cloud; sin él no hay Google). Para Google
hay que crear en Google Cloud un «ID de cliente de OAuth» de tipo *Aplicación web* y poner en «Orígenes
autorizados» la dirección de la web (p. ej. `http://localhost:3000`). Dependencia nueva: `pyjwt[crypto]`
(RS256, para comprobar la firma de Google).

## Gestión de usuarios

**Qué puede hacer cada uno**

| | `lector` / `tecnico` | `admin` |
|---|---|---|
| Ver y cambiar **su** nombre de usuario y correo | sí (`PATCH /users/me`) | sí |
| Cambiar **su** contraseña | sí (`POST /users/me/password`) | sí |
| Recuperar la contraseña si la olvida | sí (`/auth/forgot-password`) | sí |
| Eliminar **su** cuenta | sí (`DELETE /users/me`, confirmando) | sí, salvo el último admin o con parcelas |
| Ver la lista de usuarios, buscar y filtrar | no | sí |
| Cambiar rol, dar de baja, renombrar o cambiar el correo de otro | no | sí (`PATCH /users/{id}`) |
| Eliminar a otro | no | sí (`DELETE /users/{id}`) |
| Enviar a otro el enlace para cambiar su contraseña | no | sí |

**Baja o eliminar.** La *baja* (`PATCH is_active: false`) bloquea la cuenta pero se puede **deshacer** y
conserva todo: es lo normal. *Eliminar* borra la cuenta **para siempre**. No se elimina a quien tenga
parcelas (hay que pasarlas o borrarlas antes) ni al último admin activo, y nadie se elimina a sí
mismo con la ruta de admin.

**Sesiones.** El token de sesión lleva una huella de la contraseña (`pv`). Al **cambiar o restablecer la
contraseña** la huella cambia y **todas las sesiones anteriores dejan de valer**, también las de los
WebSockets; quien cambia la contraseña recibe un token nuevo. Al **eliminar** o **dar de baja** una cuenta,
sus sesiones dejan de valer al instante.

**Correos** (todos por `DEMETER_SMTP_*`; sin él, el enlace sale en el registro del servidor): verificar la
cuenta (`/verificar`), confirmar un correo nuevo (`/confirmar-correo`) y restablecer la contraseña
(`/restablecer`). Los tres son tokens firmados con propósito, que **no valen como sesión**, y la interfaz
necesita una página para cada uno que llame a su ruta con el `token` del enlace.

## Probar el correo (SMTP) antes de la demo

El correo (verificar la cuenta, confirmar un correo nuevo, restablecer la contraseña) solo sale de verdad
si hay un servidor SMTP configurado. Con Gmail:

1. En la cuenta de Google, activa la **verificación en 2 pasos** y crea una **contraseña de aplicación**
   (Seguridad → Verificación en 2 pasos → Contraseñas de aplicaciones). Son 16 letras; valen con o sin espacios.
2. Copia `.env.example` a `.env` y rellena `DEMETER_SMTP_HOST=smtp.gmail.com`, `DEMETER_SMTP_PORT=587`,
   `DEMETER_SMTP_USER`, `DEMETER_SMTP_PASSWORD` y `DEMETER_PUBLIC_URL` (la dirección de la web, que va en los
   enlaces). La app lee el `.env` al arrancar; `.env` no se sube a git.
3. Comprueba que sale **antes** de la demo: `python -m demeter.services.correo tu-correo@ejemplo.com`. Enseña la
   configuración (sin la contraseña), manda un mensaje de verdad y, si falla, dice por qué (contraseña de
   aplicación incorrecta, servidor inalcanzable, destinatario rechazado). Termina con 0 si salió y 1 si no.

Sin `DEMETER_SMTP_HOST` el correo **no sale**: el enlace aparece en el registro del servidor. Para una
demo sin internet, `DEMETER_REQUIRE_VERIFIED_EMAIL=0` evita depender del correo.
