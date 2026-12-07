# Contrato del repositorio de datos (B6, #13)

> **Versión:** 1.4 (07/12/2026: `ParcelAccess.es_propietario`, que sale de `visible_parcels`; la 1.3, del 05/12/2026, añadió `set_parcel_group` y `parcel_owner`, para pasar una finca personal a un grupo; la 1.2 añadió invitaciones a un grupo, `alert_parcel`, `element_parcel` y `list_alerts(parcel_ids=...)`; la 1.1 añadió grupos y permisos, sección 4.6; la 1.0 del 24/11/2026 cerró la #13)
> **Código:** `demeter/db/repositorio.py` y `demeter/db/conexion.py` · **Pruebas:** `tests/test_repository.py`
> **Autor:** David
> **Tablas:** [`docs/modelo-datos.md`](modelo-datos.md) v1.6 · **API:** [`docs/api-contrato.md`](api-contrato.md)

Este documento fija **qué funciones ofrece la capa de consultas a la base de datos**, con qué
parámetros y qué devuelven. Sirve para que la API (Alex), el motor de alertas (Mario L.), la
interfaz (Nieto) y el simulador y el seed (David) escriban contra ella sin esperar al código.

El repositorio sustituye a `demeter/api/sample_data.py`: donde las rutas llaman hoy a
`d.readings(...)`, pasarán a llamar a `repo.readings(...)`.

## 1. Cómo se usa

```python
from demeter.db import repositorio as repo

repo.save_reading("t001", timestamp, 21.5)
repo.readings("t001", limit=50)
```

## 2. Reglas generales

1. **Una sesión por llamada.** Cada función abre y cierra la suya. Lo que devuelve ya está
   construido y no depende de ninguna sesión abierta. **Única excepción:** `save_reading` acepta
   la sesión de quien la llama (ver 4.1), para que la ingesta guarde la lectura y evalúe sus
   alertas en una sola transacción.
2. **Devuelve los esquemas de la API** (`s.Reading`, `s.Sensor`, `s.Alert`...), así que las rutas
   casi no cambian. **Única excepción: las consultas de usuario para el login**, que devuelven
   el modelo `User` de la base de datos porque necesitan `password_hash`, que `s.User` no lleva.
3. **Fechas siempre en UTC y con zona horaria.** La base de datos rechaza fechas sin zona. Si a
   una función le llega una fecha sin zona, la **trata como UTC**. Las que devuelve llevan zona.
   Quien cree fechas debe usar `datetime.now(timezone.utc)`, nunca `datetime.now()`.
4. **Lo que no existe no es un error en las lecturas:** una consulta de un elemento devuelve
   `None` y una de varios devuelve una lista vacía.
5. **Las escrituras sobre algo que no existe** (guardar una lectura de un sensor inexistente,
   crear una zona en una parcela inexistente) lanzan `NotFoundError`. La API debería comprobar
   antes la existencia, como hace ya con `_parcel()` y `_sensor()`.
6. **El repositorio guarda y consulta, no decide.** Las reglas (cuándo se abre una alerta, el
   estado `ok/LOW/HIGH` de un sensor, los permisos, el reparto de agua, la predicción) siguen en
   `demeter/services/` y en la API. Ahí se combinan las funciones de este documento.
7. **Dar de baja es desactivar** (decisión 24 del modelo). Nada de aquí borra parcelas, sensores
   ni usuarios. Lo único que se borra es un elemento del terreno (`delete_element`).

## 3. Diferencias con `sample_data.py`

No todas las funciones son una sustitución directa:

| `sample_data` | Repositorio | Por qué cambia |
|---|---|---|
| `readings(sensor)` recibe un objeto `Sensor`; `since` y `limit` se aplican después en Python | `readings(sensor_id, since=None, limit=100)` filtra **en SQL** | La tabla llegará a unas 600.000 filas: no se puede cargar entera para recortarla |
| `last_reading(sensor)` | `last_reading(sensor_id)` | Se pide por código, sin construir el sensor antes |
| `sensor_by_id(id)` | `get_sensor(sensor_id)` | Nombres con verbo, como el resto |
| Estado `ok/LOW/HIGH/sin_datos` calculado en `sample_data` | No está en el repositorio | Es de `alert_rules.card_status` (Mario L.) |
| `water`, `weather`, `prediction`, `irrigation` | No están en el repositorio | Se calculan a partir de lecturas y depósitos (decisión 26 del modelo) |

## 4. Funciones

### 4.1 Lecturas, parcelas y sensores (entrega 1)

| Función | Devuelve | Qué hace |
|---|---|---|
| `save_reading(sensor_id, timestamp, value, session=None, battery=None)` | `s.IngestResult` | Guarda una lectura. Si ya existe una con el mismo sensor y hora, **no es un error**: devuelve `stored=False, duplicate=True`. Además actualiza `sensors.last_seen_at`, **solo si la lectura es más reciente** que la que había (una lectura atrasada se guarda pero no mueve `last_seen_at`). Un valor no finito (`NaN`, `inf`) lanza `ValueError`. **Con `session`**, trabaja dentro de esa transacción y **no hace `commit`** (sí actualiza `last_seen_at` dentro de ella): la ingesta guarda, llama a `evaluar_lectura` del motor y confirma una sola vez. **`battery`** (opcional, #178): el % de batería del sensor en esa lectura; fuera de 0 a 100 o no finita lanza `ValueError` y no se guarda nada; una lectura repetida conserva la de la primera |
| `save_readings_bulk(lecturas, chunk_size=20_000)` | `int` | **Carga masiva** de lecturas `(sensor_id, hora, valor)` para el histórico de la demo (`python -m simulator.historico`): ~600.000 lecturas en unos 4 s. **No genera alertas** (es historia) y es **todo o nada**: una sola transacción. Devuelve cuántas se guardaron; las repetidas (mismo sensor y hora) se ignoran y no cuentan, así que repetir la carga no duplica. Sensor inexistente: `NotFoundError`. Valor no finito: `ValueError`. Fija `sensors.last_seen_at` en la última lectura de cada sensor, **solo hacia delante** (sin esto los sensores saldrían «sin señal»). Acepta un generador: se consume por trozos. **No la usa la ingesta en tiempo real** (esa va por `save_reading`, que sí pasa por el motor de alertas) |
| `readings(sensor_id, since=None, limit=100)` | `list[s.Reading]` | Las últimas `limit` lecturas posteriores a `since` (exclusivo), **de la más antigua a la más reciente**. Rellena `type` y `unit` con los del sensor, y `battery` si la lectura la traía |
| `last_reading(sensor_id)` | `s.Reading \| None` | La lectura más reciente de un sensor |
| `last_readings(parcel_id)` | `dict[str, s.Reading]` | La última lectura de cada sensor de la parcela, en una sola consulta. Sirve para el dashboard. Los sensores sin datos no aparecen |
| `list_parcels(include_inactive=False)` | `list[s.Parcel]` | Por defecto, solo las parcelas **activas**. Con `include_inactive=True`, también las desactivadas (para que un admin pueda verlas y reactivarlas) |
| `get_parcel(parcel_id)` | `s.ParcelDetail \| None` | Una parcela con su contorno (el texto GeoJSON ya convertido a `s.Polygon`) |
| `create_parcel(owner_id, name, location, crop, latitude, longitude, boundary=None, area_m2=None, group_id=None)` | `s.ParcelDetail` | Crea una parcela **activa** del propietario y la devuelve con su contorno. El centro y la superficie los calcula la API y llegan hechos. `boundary` y `area_m2` van juntos (los dos o ninguno). Propietario inexistente: `NotFoundError`. Datos no válidos (nombre de 1 a 100 caracteres, textos vacíos, coordenadas fuera de rango, superficie negativa): `ValueError`. **Sin `group_id` la finca es personal** (solo la ve su propietario); con `group_id` es del grupo (grupo inexistente: `NotFoundError`; quién puede crear en él lo decide la API con `group_role`). **Nombre repetido**: `AlreadyExistsError` si en el mismo **ámbito** (el grupo, o las personales de ese propietario) ya hay una parcela **activa** con ese nombre, sin distinguir mayúsculas, acentos ni espacios de más; una parcela de baja libera su nombre. No crea sensores ni depósitos |
| `set_boundary(parcel_id, boundary, area_m2)` | `s.ParcelDetail \| None` | Guarda el contorno dibujado y su superficie. La superficie la calcula la API (`geo.polygon_area_m2`) y el repositorio solo la guarda |
| `parcel_owner(parcel_id)` | `int \| None` | El `id` del propietario de la parcela, o `None` si no existe |
| `set_parcel_group(parcel_id, group_id)` | `s.ParcelDetail \| None` | **Pasa una finca personal a un grupo** para que la vean sus miembros. `None` si la parcela no existe; `NotFoundError` si el grupo no existe; `ValueError` si la finca ya es de un grupo (solo va en un sentido: personal → grupo); `AlreadyExistsError` si ya hay una parcela **activa** con ese nombre en el grupo (una de baja no ocupa nombre). El propietario no cambia. Quién puede hacerlo (el dueño, siendo admin o técnico del grupo) lo decide la API |
| `set_parcel_active(parcel_id, active)` | `s.Parcel \| None` | Da de baja (`False`) o reactiva (`True`) una parcela **y todos sus sensores**, en una sola transacción: o cambia todo o no cambia nada. `None` si la parcela no existe. **Reactivar** una parcela cuyo nombre ya usa otra parcela activa de su mismo ámbito (su grupo, o las personales de su propietario) lanza `AlreadyExistsError` y no cambia nada |
| `parcel_sensors(parcel_id)` | `list[s.Sensor]` | Todos los sensores de la parcela, incluidos los desactivados (llevan `is_active=False`) |
| `get_sensor(sensor_id)` | `s.Sensor \| None` | Un sensor por su código |
| `update_sensor(sensor_id, changes)` | `s.Sensor \| None` | Cambia **solo los campos que vienen en el diccionario** `changes`: `threshold_low`, `threshold_high`, `latitude`, `longitude`, `is_active`. Un valor `None` explícito deja el campo vacío. Cualquier otra clave lanza `ValueError`. La API pasa `body.model_dump(exclude_unset=True)` |

### 4.2 Alertas (entrega 2)

Abrir, cerrar y buscar la alerta activa **no está en el repositorio**: lo hace el motor de
alertas de Mario L. (`demeter/services/alerts.py`), dentro de la transacción de la ingesta. Por
eso se quitaron `open_alert`, `resolve_alert` y `get_active_alert` (decisión del 24/11/2026). El
repositorio ofrece lo que necesitan la pantalla de alertas y el estado de conexión de los sensores.

| Función | Devuelve | Qué hace |
|---|---|---|
| `list_alerts(parcel_id=None, unread_only=False, alert_type=None, sensor_id=None, active=None, limit=20, offset=0, opened_since=None, parcel_ids=None)` | `tuple[list[s.Alert], int]` | Alertas, **las más recientes primero** (a igual hora, desempata el id), y el **total** que cumple los filtros sin contar la paginación (para `X-Total-Count`). `active=True` solo activas, `False` solo resueltas, `None` todas. `opened_since`: solo las abiertas en esa fecha **o después** (incluida; una fecha sin zona se toma como UTC), para «últimos 7 días». `parcel_ids`: solo las de los sensores de esas parcelas (se combina con `parcel_id` con un «y»); **lista vacía = ninguna**, `None` = sin filtro: es lo que recibe quien no ve ninguna finca. Con `limit <= 0` la página va vacía y el total es el real. `offset` negativo: `ValueError` |
| `alert_parcel(alert_id)` | `int \| None` | La parcela de la alerta (la de su sensor), o `None` si no existe. Para que la API compruebe el acceso a la finca antes de tocar una alerta |
| `set_acknowledged(alert_id, acknowledged)` | `s.Alert \| None` | Marca una alerta como leída o no leída. No la resuelve. `None` si no existe |
| `acknowledge_all(parcel_id)` | `int` | Marca como leídas todas las alertas sin leer de la parcela y devuelve cuántas ha marcado. Repetirla devuelve 0 |
| `sensors_last_seen()` | `list[tuple[str, datetime \| None]]` | Solo lectura. Código y `last_seen_at` de los **sensores activos de parcelas activas**, por código. `None` = nunca ha enviado datos ("esperando", no caído). Para el estado conectado / esperando / sin señal |

### 4.3 Usuarios, terreno y costes (entrega 3)

| Función | Devuelve | Qué hace |
|---|---|---|
| `get_user_by_username(username)` | `models.User \| None` | Para el login con contraseña. **Modelo de BD, con `password_hash`**. Un usuario que solo entra con Google devuelve `password_hash=None` |
| `get_user_by_email(email)` | `models.User \| None` | Para el registro y la recuperación. Pasa el correo a minúsculas antes de buscar |
| `get_user_by_google_sub(google_sub)` | `models.User \| None` | Para el login con Google. **Es la única forma de enlazar una cuenta de Google**: nunca se enlaza por correo |
| `get_user(user_id)` | `models.User \| None` | Por id. La API lo usa en cada petición para leer rol y estado |
| `list_users()` | `list[s.User]` | Todos los usuarios, sin contraseña. Con `requested_role` (solicitud de rol pendiente) en cuanto el esquema `s.User` lo declare: el repositorio ya lo pasa |
| `create_user(username, email, role, password_hash=None, google_sub=None, email_verified=False, requested_role=None)` | `s.User` | Crea un usuario. Exige `password_hash` **o** `google_sub` (si no, `ValueError`; la base de datos también lo rechaza). Guarda el `email` sin espacios y en minúsculas. Rechaza un `username` vacío o con `@` y un `role` que no sea `admin`, `tecnico` o `lector` (`ValueError`). `requested_role` es la solicitud «quiero ser técnico» del registro: solo `None` o `tecnico`, y solo con `role="lector"` (si no, `ValueError`). Si `username`, `email` o `google_sub` ya existen, lanza `AlreadyExistsError`. Recibe el `password_hash` ya calculado: nunca la contraseña en claro |
| `update_user(user_id, changes)` | `s.User \| None` | Cambia `role`, `is_active`, `email_verified`, `password_hash`, `google_sub` o `requested_role`, igual que `update_sensor`. `is_active` (cuenta habilitada) y `email_verified` (correo confirmado) son cosas distintas. `None` en `role`, `is_active` o `email_verified`: `ValueError`. No deja al usuario sin `password_hash` **y** sin `google_sub` (`ValueError`). `google_sub` de otro usuario: `AlreadyExistsError`. **`requested_role` solo admite `None`** (descartar la solicitud, p. ej. `{"requested_role": None}` desde `PATCH /api/users/{id}`); otro valor es `ValueError`, porque pedir un rol se hace al registrarse. **La solicitud se cierra sola** (`requested_role` pasa a `None`) cuando el cambio sube `role` a `tecnico` o `admin` o da de baja al usuario (`is_active=False`); dejarlo como `lector` **no** la cierra. Reactivar la cuenta no la devuelve |
| `set_username(user_id, username)` | `s.User \| None` | Cambia el nombre de usuario (`update_user` no lo edita: es la identidad de la cuenta). Le quita los espacios de los extremos. Vacío o con `@`: `ValueError`. Otro usuario que ya lo usa: `AlreadyExistsError`; el suyo propio no cuenta como repetido. `None` si el usuario no existe. No toca nada más |
| `set_email(user_id, email, email_verified)` | `s.User \| None` | Cambia el correo (se guarda sin espacios y en minúsculas) y deja `email_verified` como se indique: quien llama decide si queda verificado (la API lo pone a `True` al confirmar el enlace del correo nuevo, o cuando lo cambia un admin). Vacío: `ValueError`. De otro usuario, sin mirar mayúsculas: `AlreadyExistsError`; el suyo propio no cuenta. `None` si el usuario no existe |
| `count_parcels_owned(user_id)` | `int` | Cuántas parcelas pertenecen al usuario, **también las dadas de baja**. Un usuario que no existe: 0. Es lo que impide borrar a un propietario |
| `delete_user(user_id)` | `bool` | Borra un usuario **de verdad** (no se puede deshacer; para algo reversible, `is_active`). `True` si lo borró, `False` si no existía. `InUseError` si es propietario de alguna parcela (también de baja) o ha programado o cerrado algún riego: hay que pasar o borrar eso antes, o darlo de baja. Libera su nombre y su correo. **Si está en grupos, lo saca de ellos** al borrarlo, salvo que sea el último administrador de alguno (`LastAdminError`); si ha creado un grupo, `InUseError` |
| `get_terrain(parcel_id)` | `s.Terrain \| None` | Todo lo del editor 3D: parcela, zonas, elementos, sensores (también los desactivados) y depósitos. Devuelve también las parcelas de baja, como `get_parcel` |
| `create_zone(parcel_id, body, area_m2)` | `s.Zone` | Crea una zona. La API calcula `area_m2`. Parcela inexistente: `NotFoundError` |
| `create_element(parcel_id, body)` | `s.TerrainElement` | Crea un árbol, bancal o camino. Parcela inexistente: `NotFoundError` |
| `delete_element(element_id)` | `bool` | Borra un elemento. `False` si no existía |
| `element_parcel(element_id)` | `int \| None` | La parcela del elemento del terreno, o `None` si no existe. Para comprobar el acceso a la finca antes de borrarlo |
| `tanks(parcel_id)` | `list[s.Tank]` | Depósitos, por id, con el nivel sacado de la última lectura de su sensor. Sin sensor o sin lecturas, `level_pct` y `available_l` quedan en `None` (no se sabe, que no es vacío). `available_l` se redondea a 1 decimal. El porcentaje no se recorta a 0-100 |
| `transactions(parcel_id)` | `list[s.Transaction]` | Movimientos, los más recientes primero (por fecha; a igual fecha, el último apuntado) |
| `create_transaction(parcel_id, body)` | `s.Transaction` | Crea un movimiento. Parcela inexistente: `NotFoundError` |
| `balance(parcel_id)` | `s.Balance` | Ingresos, gastos y saldo, redondeados a 2 decimales al final. `by_category` con ingresos en positivo y gastos en negativo, compensados dentro de cada categoría. Sin movimientos (o parcela inexistente): todo a 0 |

### 4.4 Riegos programados

Nada riega de verdad: un riego es un recordatorio con estado (`programado` → `hecho` | `cancelado`). El repositorio **solo guarda y consulta**; las reglas (que no se pisen dos riegos, que la hora no haya pasado ni esté a más de 30 días, que un riego cerrado no se reabra, `is_due`) las aplica la API.

| Función | Devuelve | Qué hace |
|---|---|---|
| `create_irrigation(parcel_id, zone_id, start_at, minutes, created_by)` | `s.IrrigationPlan` | Guarda un riego `programado` con `created_at` = ahora (UTC). `zone_id=None`: toda la parcela. Parcela, usuario o zona inexistentes: `NotFoundError`; **una zona de otra parcela cuenta como inexistente**. `minutes` no finito o ≤ 0: `ValueError`. Un `start_at` sin zona se toma como UTC. **No comprueba solapes**: eso es de la API |
| `get_irrigation(plan_id)` | `s.IrrigationPlan \| None` | Un riego por su id |
| `list_irrigations(parcel_id, status=None, limit=50, offset=0)` | `(list[s.IrrigationPlan], int)` | Los riegos de la parcela por hora de inicio (el más próximo primero; el id desempata) y el total sin paginar, para `X-Total-Count`. `status` desconocido u `offset` negativo: `ValueError`. Con `limit <= 0`, página vacía y total real. Parcela inexistente: `([], 0)` |
| `close_irrigation(plan_id, status, closed_at, closed_by)` | `s.IrrigationPlan \| None` | Pasa a `hecho` o `cancelado` y guarda quién y cuándo. `None` si no existe. Otro `status`: `ValueError`. `closed_by` inexistente: `NotFoundError`. **No comprueba el estado anterior**: cerrar uno ya cerrado lo sobrescribe; eso lo vigila la API |

**Borrar usuarios:** `delete_user` lanza `InUseError` si el usuario ha programado o cerrado algún riego (`created_by` / `closed_by`), además de si es propietario de una parcela. La base de datos no deja borrarlo y lo que corresponde es darlo de baja (`is_active`).

`is_due` sale siempre `False` del repositorio: depende de la hora actual y lo calcula la API (`_plan_view`).

**`DbIrrigationStore`** tiene los 4 métodos de `IrrigationStore` (`demeter/services/riegos.py`: `create`, `get`, `list`, `close`) y delega en las funciones de arriba. Para usar la base de datos en lugar de la versión en memoria, `get_irrigation_store` (en `routes.py`) solo tiene que devolver `DbIrrigationStore()`. Los tests de `test_repository.py` pasan el mismo guion contra `InMemoryIrrigationStore` y contra `DbIrrigationStore`, para que el cambio no se note.

### 4.5 Catálogo de cultivos (#173)

Van en un módulo aparte, **`demeter/db/cultivos.py`**, con las mismas reglas y los mismos errores. Como la API todavía no tiene esquemas de cultivos, devuelven `dataclass` congeladas propias (`Cultivo`, `Plantacion`) o tuplas: datos sin conexión, válidos con la sesión cerrada. Los nombres de cultivo se comparan **normalizados** con `crop_key`: sin mayúsculas, sin espacios de más y sin tildes ni diéresis, pero conservando la «ñ». Así «Maíz», «maiz » y «MAÍZ» son el mismo cultivo, y «piña» y «pina» no.

| Función | Devuelve | Qué hace |
|---|---|---|
| `crop_range(crop_name, sensor_type)` | `(min, max) \| None` | **La del motor de alertas (#176).** El rango del cultivo *llamado así* para ese tipo. `crop_name` es lo que devuelve `umbrales.cultivo_del_sensor` (texto libre o `None`), y el resultado va tal cual como `rango_cultivo` de `umbrales.umbral_efectivo`. `None` si no hay cultivo, el catálogo no lo conoce o no tiene rango para ese tipo. Una sola consulta |
| `list_crops()` | `list[Cultivo]` | Todo el catálogo, por orden alfabético |
| `get_crop(crop_id)` / `find_crop(name)` | `Cultivo \| None` | Por id o por nombre (escrito de cualquier forma) |
| `crop_ranges(crop_id)` | `dict[str, (min, max)]` | Todos los rangos de un cultivo, por tipo de sensor. Vacío si no tiene |
| `create_crop(name, scientific_name=None, kc=None, description=None)` | `Cultivo` | Alta en el catálogo. Nombre de 1 a 100 caracteres y `kc` en (0, 2]: si no, `ValueError`. Nombre repetido (normalizado): `AlreadyExistsError` |
| `set_crop_range(crop_id, sensor_type, min_value, max_value)` | `(min, max)` | Fija el rango; si ya había uno para ese tipo, lo **sustituye**. Cultivo inexistente: `NotFoundError`. Los dos lados vacíos, `min > max`, valor no finito o tipo vacío: `ValueError`. El tipo no es lista cerrada (el pH entra sin tocar nada) |
| `create_planting(crop_id, parcel_id, planted_at, zone_id=None)` | `Plantacion` | Apunta una plantación. `zone_id=None`: toda la finca. Cultivo, finca o zona inexistentes, o **zona de otra finca**: `NotFoundError`. `planted_at` debe ser `date` sin hora (`ValueError`). El mismo cultivo ya plantado y activo en el mismo sitio: `AlreadyExistsError`. Cultivos distintos en el mismo sitio sí se admiten |
| `end_planting(planting_id, ended_at)` | `Plantacion \| None` | La da por terminada. `None` si no existe. Fecha anterior a la plantación, con hora o plantación ya terminada: `ValueError` |
| `active_plantings(parcel_id)` | `list[Plantacion]` | Lo plantado ahora (sin `ended_at`): primero lo de finca entera y luego por zona, y por fecha |

**Quitar zonas en el editor:** `replace_crop_zones` borra, en la misma transacción, las plantaciones de las zonas que desaparecen. Los riegos siguen protegiendo su zona (`ZoneInUseError`), y si saltan no se toca nada.

**`sensors.custom_thresholds`** (booleano, `False` por defecto) no tiene función propia aquí. La lee y la escribe la parte de sensores de la API (Alex, #176), con `umbrales.es_umbral_propio` al guardar.

### 4.6 Grupos y permisos (decisiones 39 a 43)

Quién ve cada finca y con qué rol **se calcula**, siempre con estas funciones (`modelo-datos.md`, sección 3.6): administrador de la plataforma = `admin` en todas; finca personal = su propietario es `admin`; finca de grupo = el rol de la persona en el grupo; cuenta de baja = nada. El repositorio **calcula**; qué puede hacer cada rol lo decide la API. Reciben ids (no objetos) y devuelven `dataclass` congeladas, que siguen siendo válidas con la sesión cerrada.

| Función | Devuelve | Qué hace |
|---|---|---|
| `parcel_role(user_id, parcel_id)` | `str \| None` | `'admin'`, `'tecnico'`, `'lector'` o `None`. **`None` vale igual para «la finca no existe», «no es tuya» y «cuenta de baja»**: la API contesta 404 en los tres casos y no revela qué fincas hay. Con la finca dada de baja devuelve el rol igualmente |
| `visible_parcels(user_id, include_inactive=False)` | `list[ParcelAccess]` | Las fincas que la persona puede ver, por `id`, con su `role`, su `group` (`GroupRef(id, name)` o `None` si es personal) y `es_propietario` (`True` si la creó quien pregunta, aunque sea de un grupo; el administrador de la plataforma no es propietario de lo que no es suyo), **en una sola consulta**: es lo que necesita la lista de fincas (`mi_rol`, `puede_editar`, grupo, `es_propietario`). Por defecto solo las activas; con `include_inactive=True` también las de baja **de entre las que ya puede ver** |
| `visible_parcel_ids(user_id, include_inactive=False)` | `list[int]` | Solo los `id`. Para filtrar listas que no llevan `parcel_id` (alertas, dashboard, exportación, WebSocket) |
| `parcel_group(parcel_id)` | `GroupRef \| None` | El grupo de una finca (`None` si es personal o no existe) |
| `destinatarios_de_finca(parcel_id)` | `list[s.User]` | A quién avisar por correo: los miembros `admin` y `tecnico` del grupo, o el propietario si es personal. **Solo cuentas activas**; no filtra por correo verificado ni descarta direcciones de ejemplo (eso lo hace `avisos_correo`). Un administrador de la plataforma que no es miembro **no** sale. Finca inexistente: lista vacía |
| `group_role(user_id, group_id)` | `str \| None` | El rol **en el grupo**, o `None`. Solo mira la pertenencia: no tiene en cuenta si es administrador de la plataforma. Para decidir quién crea fincas en un grupo o gestiona sus miembros |
| `create_group(name, created_by)` | `GroupRef` | Crea el grupo y a su creador como `admin`, **en una sola transacción**. Nombre de 1 a 100 caracteres (`ValueError`), no único. Creador inexistente: `NotFoundError` |
| `get_group(group_id)` | `GroupRef \| None` | Un grupo |
| `user_groups(user_id)` | `list[UserGroup]` | Sus grupos, por `id`, con su rol en cada uno |
| `group_members(group_id)` | `list[Membership]` | Quién está y con qué rol (`user_id`, `username`, `role`) |
| `add_member(group_id, user_id, role)` | `Membership` | Mete a alguien. Rol no válido: `ValueError`. Grupo o persona inexistentes: `NotFoundError`. Ya está: `AlreadyExistsError` |
| `set_member_role(group_id, user_id, role)` | `Membership \| None` | Cambia su rol en el grupo. `None` si no está. **`LastAdminError`** si es el último `admin` y se le baja |
| `remove_member(group_id, user_id)` | `bool` | Lo saca del grupo. `False` si no estaba. **`LastAdminError`** si es el último `admin`. No toca las fincas: siguen siendo del grupo |

**Invitaciones** (decisiones 45 y 46, y `modelo-datos.md` sección 3.7). Un administrador del grupo reparte un código de un solo uso; quien lo acepta entra con el rol de la invitación. Quién puede invitar lo decide la API; el repositorio solo crea, lista, anula y acepta.

| Función | Devuelve | Qué hace |
|---|---|---|
| `create_invitation(group_id, created_by, role, email=None, days=7)` | `Invitation` | Crea la invitación con un código aleatorio (`secrets.token_urlsafe(16)`). `email` la ata a esa cuenta (se guarda en minúsculas). Rol no válido: `ValueError`. Grupo inexistente: `NotFoundError` |
| `group_invitations(group_id)` | `list[Invitation]` | Las **vigentes** (sin aceptar, sin anular y sin caducar), las más nuevas primero |
| `revoke_invitation(group_id, invitation_id)` | `bool` | La anula. `False` si no existe, es de otro grupo o ya no estaba vigente |
| `accept_invitation(code, user_id)` | `tuple[GroupRef, str]` | Mete a la persona en el grupo con el rol de la invitación y gasta el código, **en una transacción**. `NotFoundError("Invitación no válida")` para todos los motivos de rechazo (no existe, caducó, se anuló, ya se usó, otro correo o cuenta de baja): no se dice por qué. `AlreadyExistsError` si ya está en el grupo (la invitación no se gasta). Que el correo de quien acepta esté verificado lo comprueba la API |

«Ya se usó» se decide con `accepted_at`, no con `accepted_by` (que queda vacío al borrar la cuenta de quien aceptó, decisión 46): el código sigue gastado.

Tipos de retorno (en `demeter/db/repositorio.py`): `GroupRef(id, name)`, `ParcelAccess(parcel_id, role, group, es_propietario=False)`, `Membership(user_id, username, role)`, `UserGroup(group, role)`, `Invitation(id, group_id, code, role, email, created_at, expires_at)`.

**Todavía no hay**: borrar o renombrar un grupo ni mover una finca de grupo. Un grupo con fincas, miembros o invitaciones tampoco se puede borrar en la base de datos (`RESTRICT`).

## 5. Errores

Se importan de `demeter.db.repositorio`:

- `NotFoundError`: una escritura apunta a algo que no existe.
- `InUseError`: no se puede borrar porque otra cosa depende de ello (`delete_user` con parcelas, riegos o grupos creados).
- `LastAdminError` (es un `InUseError`: quien traduce uno a 409 traduce el otro): un grupo no puede quedarse sin administrador (`set_member_role`, `remove_member` y `delete_user`).
- `AlreadyExistsError`: se intenta crear algo único que ya existe (`username`, `email` o `google_sub`) o repetir el nombre de una parcela activa de su mismo ámbito, el grupo o las personales del propietario (`create_parcel` y reactivar con `set_parcel_active`); también meter a alguien que ya está en el grupo (`add_member`).

## 6. Preguntas abiertas y decisiones

### Pendientes

| Para | Pregunta |
|---|---|
| Alex | Cuando `s.User` tenga `email` y `email_verified`, saldrán solos: el repositorio ya los pasa |

### Cerradas (24/11/2026)

- **Entrega 3 implementada.** El repositorio rellena `is_active` en las parcelas: la API puede
  quitar el cálculo que hacía con consultas aparte.
- **Entrega 2 ajustada al motor de alertas** (Alex; pendiente de confirmar por Mario L.): se
  quitan `open_alert`, `resolve_alert` y `get_active_alert`, que hace el motor. Se queda
  `sensors_last_seen` como solo lectura. `list_alerts` devuelve `(página, total)` y
  `acknowledge_all` devuelve cuántas marcó.
- `save_reading` admite `session` para guardar la lectura y sus alertas en una transacción.
- `save_reading` rechaza valores no finitos.
- La entrega 3 se mantiene completa: Alex necesita todas sus funciones.

### Cerradas (23/11/2026)

- **Frecuencia de lecturas: una por minuto por sensor**, con OFFLINE a los 10 minutos sin
  datos (Alex y Mario L.). Unas 20.000 lecturas al día y 600.000 en 30 días con 14 sensores.

- `get_user` y `get_user_by_username` devuelven el modelo `User` con `password_hash`.
- `create_user` se queda como está, llamada con argumentos por nombre.
- `DbUserStore` lo escribe Alex en `demeter/api/auth.py` cuando entre la entrega 3, y trata
  `password_hash=None` (usuario solo de Google) como contraseña incorrecta.
- Los esquemas de la API llevarán `email` y `email_verified`, pero **no** `google_sub`, que no
  sale por la API.
- `list_parcels` oculta las parcelas desactivadas salvo con `include_inactive=True`.
- Dar de baja o reactivar una parcela arrastra a sus sensores, en el repositorio y en una
  sola transacción (`set_parcel_active`).

Este contrato se publica antes que el código para que cada uno pueda programar contra él. Si
alguna firma no os encaja, decidlo **antes** de que se implemente.
