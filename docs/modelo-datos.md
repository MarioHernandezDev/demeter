# Modelo de datos — Demeter

> **Versión:** 1.5
> **Estado:** definitivo. Diseño cerrado con Alex (API), Nieto (interfaz), Mario L. (alertas) y Mario H. (datos). Cualquier cambio posterior se hace con una versión nueva y aviso al equipo. La 1.1 cambia solo `users` (acceso con Google y registro con verificación de correo, acordado con Alex). La 1.2 añade solo la tabla `irrigations` (riego programado, acordada con Alex). La 1.3 añade solo la columna `users.requested_role` (solicitud de rol al registrarse, acordada con Alex el 01/12/2026). La 1.4 añade el catálogo de cultivos (`crops`, `crop_ranges`, `plantings`) y la columna `sensors.custom_thresholds` (umbrales por cultivo, acordado con Alex el 03/12/2026). La 1.5 añade los grupos de personas que comparten fincas (`groups`, `group_members` y `parcels.group_id`, acordado con Alex el 04/12/2026) y documenta `tasks` y `parcels.water_source`, que ya existían en el código. La 1.6 añade solo la tabla `group_invitations` (invitaciones a un grupo, acordada con Alex el 05/12/2026)
> **Tarjetas:** #11 [B1] y la idea "Modelo de datos del terreno 3D"
> **Rama:** `feature/db-users-v1-1` · **Autor:** David · **Fecha:** 23/11/2026

Este documento describe las diecisiete tablas de la aplicación, cómo se relacionan y
por qué se han diseñado así. Las tablas son el contrato que comparte todo el
equipo: cualquier cambio de nombre o de columna debe avisarse antes de hacerse.

Está alineado con el contrato de la API (`docs/api-contrato.md` y
`demeter/api/schemas.py`) y con el contrato de alertas
(`docs/alertas-contrato.md`). Donde la base de datos y la API usan nombres
distintos, se indica en la sección 6.

**Cambios respecto a la versión 1.6**

- `sensor_data` gana una columna, `battery` (sección 3.4): el % de batería del sensor en esa lectura.
  Opcional (admite nulo) y sin restricción en la base de datos. Migración `c5a9e2d7b814`.
- Un tipo de sensor nuevo, `ph` (unidad «pH», de 0 a 14), que **no necesita migración**: `sensors.type`
  es texto que valida la aplicación (`UNIDAD_POR_TIPO` en `demeter/models/sensores.py`).
- Decisión 48.

**Cambios respecto a la versión 1.5**

- Una tabla nueva, `group_invitations` (sección 3.7): el código de un solo uso con el que un
  administrador de un grupo invita a otra persona. Migración `e3b7d9a15c28`.
- Nada más cambia: ni `users`, ni `groups`, ni `group_members`.
- Decisiones 44 a 47.

**Cambios respecto a la versión 1.4**

- Tres piezas nuevas para compartir fincas (sección 3.6): `groups` (el grupo),
  `group_members` (quién está en él y con qué rol) y `parcels.group_id` (a qué grupo
  pertenece una finca; vacío = finca personal).
- `users` **no cambia**: `users.role` pasa a ser el rol en la plataforma entera y los
  permisos sobre cada finca se calculan (decisión 40). Se retira de la decisión 30 la
  frase que dejaba «cada usuario con sus propias parcelas» para más adelante.
- Se documentan dos cosas que ya estaban en el código y faltaban aquí: la tabla `tasks`
  (sección 4.7) y la columna `parcels.water_source`.
- Decisiones 39 a 43.

**Cambios respecto a la versión 1.3**

- Tres tablas nuevas para el catálogo de cultivos (sección 4.6): `crops` (el catálogo),
  `crop_ranges` (rango óptimo por cultivo y tipo de sensor) y `plantings` (qué hay
  plantado, dónde y desde cuándo). Se crean vacías; los datos llegan después.
- `sensors.custom_thresholds`: si alguien puso a mano los umbrales del sensor. Si no,
  manda el rango del cultivo plantado (decisión 34).
- Decisiones 33 a 36.

**Cambios respecto a la versión 1.1**

- Nueva tabla `irrigations` (sección 4.5): riegos programados de una parcela o de
  una zona, con su estado (`programado`, `hecho` o `cancelado`) y quién y cuándo
  los programó y los cerró. Nada riega de verdad: es un recordatorio con estado.
- Las otras nueve tablas no cambian.

**Cambios respecto a la versión 1.0**

- `users` admite tres formas de entrar: usuario y contraseña, registro con
  correo verificado y cuenta de Google. Alex lo propone y el equipo lo acepta.
- `password_hash` pasa a ser opcional (quien entra solo con Google no tiene
  contraseña).
- Nuevo `google_sub`, único y opcional: identificador de la cuenta de Google.
- `email` pasa a ser obligatorio y único, y se guarda siempre en minúsculas.
- Nuevo `email_verified`, falso hasta que se pulsa el enlace del correo.
- Una restricción de la base de datos exige que cada usuario tenga contraseña
  o cuenta de Google.
- Las otras ocho tablas no cambian.

**Cambios respecto a la versión 0.4**

- Se descarta Telegram para las alertas: `users` no necesita ninguna columna
  de mensajería (Mario L.).
- Las predicciones a 24 h y el reparto de agua se calculan al vuelo, así que no
  hay tabla nueva (Mario H.). Si más adelante se quiere un histórico de
  consejos, se añadirá una tabla `irrigation_advice`.
- Los modelos en código irán en `demeter/models/`.
- Todo el equipo confirma que dar de baja es desactivar, no borrar.
- Mario L. propone una lectura cada 5 minutos en vez de cada minuto; se
  indican las dos cifras de volumen. La decisión no afecta a las tablas.
- Se retira la sección de preguntas abiertas. Las dos que quedaban (frecuencia
  de lecturas y si al desactivar una parcela se desactivan sus sensores)
  afectan al simulador, a la regla `OFFLINE` y a la API, no a las tablas.
- Resueltas y retiradas las preguntas sobre Telegram y sobre las predicciones.

**Cambios respecto a la versión 0.3**

- `parcels`: se añade `is_active`, para poder dar de baja una parcela sin
  borrarla (petición de Alex).
- Se acuerda con Alex que dar de baja es desactivar, no borrar (decisión 24).
- Alex indica que los sensores envían una lectura por minuto; se añade el
  cálculo de volumen de `sensor_data`.
- Nuevas preguntas abiertas: qué pasa con los sensores de una parcela
  desactivada, a dónde van los avisos de Telegram y si las predicciones se
  guardan. Las dos últimas podrían añadir una columna o una tabla.

**Cambios de la versión 0.2 a la 0.3**

- `users`: se entra con `username` (único y obligatorio); `email` pasa a ser
  opcional; se elimina `name`.
- `sensors`: la clave primaria es el código de texto del reto (`"t001"`), y la
  columna `name` pasa a llamarse `description`.
- `sensor_data`, `alerts` y `tanks` apuntan al sensor con ese código de texto.
- Tipos de sensor en español, como en el reto y la interfaz.
- `sensor_data`: el índice (`sensor_id`, `recorded_at`) pasa a ser único, para
  rechazar lecturas duplicadas.
- `alerts`: se añade el tipo `OFFLINE`; se añaden `message` y `acknowledged`;
  `closed_at`, `trigger_value` y `threshold_value` pasan a llamarse
  `resolved_at`, `value` y `threshold`; y un índice único parcial impide dos
  alertas activas del mismo sensor y tipo (petición de Mario L.).
- `parcels.latitude` y `longitude` son obligatorias (origen del editor 3D).

## 1. Visión general

| Tabla | Qué guarda | Bloque | Prioridad |
|---|---|---|---|
| `users` | Personas que entran en la aplicación | Núcleo | Imprescindible |
| `parcels` | Fincas monitorizadas | Núcleo | Imprescindible |
| `sensors` | Aparatos de medida instalados | Núcleo | Imprescindible |
| `sensor_data` | Lecturas de los sensores | Núcleo | Imprescindible |
| `alerts` | Avisos del motor de alertas | Núcleo | Imprescindible |
| `zones` | Zonas de cultivo y de no cultivo | Terreno 3D | Alta (mínimo de la demo) |
| `terrain_elements` | Árboles, bancales y caminos | Terreno 3D | Alta (mínimo de la demo) |
| `tanks` | Depósitos de agua | Terreno 3D | Media (extra) |
| `transactions` | Costes e ingresos | Terreno 3D | Baja (extra) |
| `irrigations` | Riegos programados | Terreno 3D | Baja (extra) |
| `crops` | Catálogo de cultivos | Cultivos | Alta (umbrales por cultivo) |
| `crop_ranges` | Rango óptimo de cada cultivo por tipo de sensor | Cultivos | Alta (umbrales por cultivo) |
| `plantings` | Qué hay plantado, dónde y desde cuándo | Cultivos | Media |
| `groups` | Grupos de personas que comparten fincas | Grupos | Alta (varias personas, cada una con lo suyo) |
| `group_members` | Quién está en cada grupo y con qué rol | Grupos | Alta (varias personas, cada una con lo suyo) |
| `group_invitations` | Invitaciones a un grupo (código de un solo uso) | Grupos | Alta (cómo entra alguien en un grupo) |
| `tasks` | Tareas que una persona apunta en el panel de una finca | Panel | Media |

## 2. Diagrama entidad-relación

```mermaid
erDiagram
    users ||--o{ parcels : "es propietario de"
    parcels ||--o{ sensors : "tiene instalados"
    sensors ||--o{ sensor_data : "genera"
    sensors ||--o{ alerts : "provoca"
    parcels ||--o{ zones : "se divide en"
    parcels ||--o{ terrain_elements : "contiene"
    parcels ||--o{ tanks : "dispone de"
    parcels ||--o{ transactions : "registra"
    parcels ||--o{ irrigations : "programa"
    zones |o--o{ irrigations : "se riega en"
    users ||--o{ irrigations : "programa y cierra"
    sensors |o--o| tanks : "mide el nivel de"
    crops ||--o{ crop_ranges : "tiene rango óptimo"
    crops ||--o{ plantings : "se planta en"
    parcels ||--o{ plantings : "tiene plantado"
    zones |o--o{ plantings : "tiene plantado"
    users ||--o{ groups : "crea"
    groups ||--o{ group_members : "tiene"
    groups ||--o{ group_invitations : "se abre con"
    users ||--o{ group_invitations : "las crea"
    users ||--o{ group_members : "es miembro de"
    groups |o--o{ parcels : "agrupa"
    parcels ||--o{ tasks : "tiene apuntadas"
    users ||--o{ tasks : "las crea"

    users {
        int id PK
        string username UK
        string email UK
        boolean email_verified
        string password_hash "opcional"
        string google_sub UK "opcional"
        string role
        string requested_role "opcional"
        boolean is_active
        datetime created_at
    }

    parcels {
        int id PK
        int owner_id FK
        int group_id FK "opcional"
        string name
        string location
        string crop
        float latitude
        float longitude
        text boundary "opcional"
        float area_m2 "opcional"
        boolean is_active
        string water_source
        datetime created_at
    }

    sensors {
        string id PK "t001"
        int parcel_id FK
        string type
        string unit
        string description
        float threshold_low "opcional"
        float threshold_high "opcional"
        boolean custom_thresholds
        float latitude "opcional"
        float longitude "opcional"
        boolean is_active
        datetime last_seen_at "opcional"
    }

    sensor_data {
        int id PK
        string sensor_id FK
        datetime recorded_at
        float value
        float battery "opcional"
    }

    alerts {
        int id PK
        string sensor_id FK
        string type
        datetime opened_at
        datetime resolved_at "opcional"
        string message
        boolean acknowledged
        float value "opcional"
        float threshold "opcional"
    }

    zones {
        int id PK
        int parcel_id FK
        string name
        string type
        string crop "opcional"
        text boundary
        float area_m2 "opcional"
    }

    terrain_elements {
        int id PK
        int parcel_id FK
        string type
        string subtype "opcional"
        text geometry
        float height_m "opcional"
    }

    tanks {
        int id PK
        int parcel_id FK
        string level_sensor_id FK "opcional"
        string name
        float capacity_l
        float latitude "opcional"
        float longitude "opcional"
    }

    transactions {
        int id PK
        int parcel_id FK
        string kind
        string category
        float amount
        date occurred_on
        string description "opcional"
    }

    irrigations {
        int id PK
        int parcel_id FK
        int zone_id FK "opcional"
        datetime start_at
        float minutes
        string status
        int created_by FK
        datetime created_at
        datetime closed_at "opcional"
        int closed_by FK "opcional"
    }

    crops {
        int id PK
        string name
        string key UK
        string scientific_name "opcional"
        float kc "opcional"
        string description "opcional"
    }

    crop_ranges {
        int id PK
        int crop_id FK
        string sensor_type
        float min_value "opcional"
        float max_value "opcional"
    }

    plantings {
        int id PK
        int crop_id FK
        int parcel_id FK
        int zone_id FK "opcional"
        date planted_at
        date ended_at "opcional"
    }

    groups {
        int id PK
        string name
        int created_by FK
        datetime created_at
    }

    group_members {
        int group_id PK, FK
        int user_id PK, FK
        string role
        datetime created_at
    }

    group_invitations {
        int id PK
        int group_id FK
        string code UK
        string role
        string email
        int created_by FK
        datetime created_at
        datetime expires_at
        int accepted_by FK
        datetime accepted_at
        datetime revoked_at
    }

    tasks {
        int id PK
        int parcel_id FK
        string title
        date due_on
        boolean done
        int created_by FK
    }
```

Lectura del diagrama: un usuario tiene muchas parcelas. De cada parcela cuelgan
sus sensores, zonas, elementos de terreno, depósitos, movimientos económicos,
riegos programados y tareas. Una parcela puede pertenecer a un grupo; las personas
entran en los grupos mediante `group_members`, que lleva el rol de cada una.
Cada sensor genera muchas lecturas y muchas alertas. Un depósito puede tener
asociado un sensor que mide su nivel.

## 3. Tablas del núcleo

### 3.1 `users`

Personas que pueden entrar en la aplicación.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `username` | texto | Sí | Nombre con el que se inicia sesión. Único y **sin el carácter `@`**. Quien entra con Google recibe uno generado a partir de su correo |
| `email` | texto | Sí | Correo. Único y siempre en minúsculas, para que `Ana@x.com` y `ana@x.com` no sean dos cuentas |
| `email_verified` | booleano | Sí | Falso hasta que la persona pulsa el enlace del correo. Es independiente de `is_active` |
| `password_hash` | texto | No | Contraseña cifrada con bcrypt. Nunca en claro. Vacío si solo entra con Google |
| `google_sub` | texto | No | Identificador de su cuenta de Google. Único. Vacío si no usa Google |
| `role` | texto | Sí | `admin`, `tecnico` o `lector` |
| `requested_role` | texto | No | Solicitud «quiero ser técnico» marcada al registrarse. Solo puede valer `tecnico` y solo en un `lector`. Vacío = sin solicitud. **Es solo un aviso para el administrador: no concede ningún permiso** |
| `is_active` | booleano | Sí | Si es falso, no puede entrar. Permite desactivar sin borrar |
| `created_at` | fecha y hora | Sí | Fecha de alta (UTC) |

**Restricciones** (las dos las impone la propia base de datos):

- Cada usuario debe tener `password_hash` o `google_sub` (o los dos), porque un
  usuario sin ninguno de los dos no podría entrar nunca.
- Una solicitud de rol solo existe si es `tecnico` y el usuario es `lector`
  (`ck_users_solicitud_rol`). Así no puede quedar una solicitud huérfana de
  alguien que ya es técnico o admin, ni se puede pedir ser admin.

**Cuándo se cierra la solicitud** (lo hace `update_user`, no cada pantalla): al subir
el `role` a `tecnico` o `admin`, al dar de baja al usuario (`is_active` a falso) o al
descartarla a mano (`requested_role` vacío). Dejar al usuario como `lector` **no** la
cierra: sigue pendiente hasta que se descarte. Reactivar una cuenta no la devuelve.

**Reglas que cumple el código que escribe en `users`** (la base de datos no las
comprueba):

- `email` se pasa a minúsculas antes de guardar.
- `username` no puede contener `@`. El login acepta usuario o correo en el mismo
  campo; si un usuario pudiera llamarse como el correo de otro, los dos
  quedarían en conflicto al entrar.
- Las cuentas de Google se enlazan **solo por `google_sub`**, nunca por correo.
  Si no, alguien podría registrarse con el correo de otra persona y quedarse
  con su cuenta.

### 3.2 `parcels`

Fincas monitorizadas.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `owner_id` | entero | Sí | `id` del usuario propietario (clave foránea a `users`) |
| `name` | texto | Sí | Nombre de la finca |
| `location` | texto | Sí | Municipio o paraje, para mostrar en listas |
| `crop` | texto | Sí | Cultivo principal (aguacate, mango, tomate…) |
| `latitude` | decimal | Sí | Latitud del centro. Origen de coordenadas del editor 3D |
| `longitude` | decimal | Sí | Longitud del centro |
| `boundary` | texto | No | Contorno de la parcela: polígono en GeoJSON |
| `area_m2` | decimal | No | Superficie en metros cuadrados, calculada en el servidor |
| `is_active` | booleano | Sí | Si la parcela está en servicio. Darla de baja es desactivarla, no borrarla |
| `water_source` | texto | Sí | De dónde sale el agua de riego: `deposito` (depósito o balsa propios, por defecto) o `red` (agua pública o comunidad de regantes: no se limita el riego por agua guardada) |
| `group_id` | entero | No | `id` del grupo al que pertenece (clave foránea a `groups`, `RESTRICT`). **Vacío = finca personal**: solo la ve su propietario. Con índice |
| `created_at` | fecha y hora | Sí | Fecha de alta (UTC) |

Con grupo, `owner_id` sigue siendo quien creó la finca, pero deja de mandar: lo que cada
persona puede hacer en ella lo dice su rol en el grupo (decisión 40). **El nombre de una
finca activa es único dentro de su ámbito**: el grupo, o las fincas personales de ese
propietario (decisión 42). Lo comprueba el repositorio, no la base de datos.

### 3.3 `sensors`

Aparatos instalados en una parcela. Cada sensor mide una sola magnitud.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | texto | Sí | Código del sensor, formato del reto (`"t001"`). Clave primaria |
| `parcel_id` | entero | Sí | `id` de la parcela (clave foránea a `parcels`) |
| `type` | texto | Sí | Qué mide. Lista cerrada (ver sección 5) |
| `unit` | texto | Sí | Unidad de medida. La asigna el código según `type` |
| `description` | texto | Sí | Texto corto para mostrar ("Estación norte"). Puede ir vacío |
| `threshold_low` | decimal | No | Por debajo de este valor se abre una alerta `LOW` |
| `threshold_high` | decimal | No | Por encima de este valor se abre una alerta `HIGH` |
| `custom_thresholds` | booleano | Sí | Si alguien puso a mano los umbrales. `False` por defecto: entonces, si hay cultivo plantado con rango para su tipo, manda el rango del cultivo (sección 4.6) |
| `latitude` | decimal | No | Dónde está instalado. Se introduce a mano |
| `longitude` | decimal | No | Ídem |
| `is_active` | booleano | Sí | Si está en servicio |
| `last_seen_at` | fecha y hora | No | Momento de su última lectura (UTC). Vacío = nunca ha enviado datos, y entonces no cuenta como caído |

### 3.4 `sensor_data`

Lecturas recibidas. Es la tabla con más filas del sistema.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `sensor_id` | texto | Sí | Código del sensor (clave foránea a `sensors`) |
| `recorded_at` | fecha y hora | Sí | Cuándo se tomó la medida (UTC), no cuándo se guardó |
| `value` | decimal | Sí | Valor medido |
| `battery` | decimal | No | % de batería del sensor en esa lectura (0 a 100). Vacío si el sensor no la manda (#178) |

**Índice único** sobre (`sensor_id`, `recorded_at`), en ese orden. Acelera las
consultas por sensor y rango de fechas, e impide guardar dos veces la misma
lectura.

**Volumen estimado con 14 sensores:**

| Frecuencia | Lecturas al día | Lecturas cada 30 días |
|---|---|---|
| Una por minuto | unas 20.000 | unas 600.000 |
| Una cada 5 minutos | unas 4.000 | unas 120.000 |

SQLite lo soporta bien en los dos casos con el índice anterior.

### 3.5 `alerts`

Avisos generados por el motor de alertas. Una alerta se abre, dura un tiempo y
se resuelve. Las reglas exactas están en `docs/alertas-contrato.md`.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `sensor_id` | texto | Sí | Código del sensor (clave foránea a `sensors`) |
| `type` | texto | Sí | `LOW`, `HIGH` u `OFFLINE` |
| `opened_at` | fecha y hora | Sí | Cuándo se abrió (UTC) |
| `resolved_at` | fecha y hora | No | Cuándo la resolvió el sistema. Vacío = sigue activa |
| `message` | texto | Sí | Texto del aviso, generado al abrir la alerta |
| `acknowledged` | booleano | Sí | Si una persona la ha marcado como leída. Por defecto, falso |
| `value` | decimal | No | Valor que la disparó. Vacío en `OFFLINE` |
| `threshold` | decimal | No | Umbral vigente en ese momento. Vacío en `OFFLINE` |

**Índice único parcial** sobre (`sensor_id`, `type`), solo para las filas con
`resolved_at` vacío. Garantiza en la propia base de datos que un sensor tiene,
como mucho, una alerta activa de cada tipo. Sirve también para localizar rápido
la alerta activa de un sensor.

### 3.6 `groups` y `group_members`

Un **grupo** junta a personas que comparten fincas (una cooperativa, una familia, el
equipo de la demo). Cada persona tiene su propio rol **dentro del grupo**, que no tiene
por qué coincidir con el que tiene en la plataforma.

**`groups`**

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `name` | texto | Sí | Nombre del grupo. **No es único**: dos grupos pueden llamarse igual |
| `created_by` | entero | Sí | `id` de quien lo creó (clave foránea a `users`, `RESTRICT`) |
| `created_at` | fecha y hora | Sí | Fecha de alta (UTC) |

**`group_members`**

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `group_id` | entero | Sí | El grupo (clave foránea a `groups`, `RESTRICT`). Con `user_id`, clave primaria |
| `user_id` | entero | Sí | La persona (clave foránea a `users`, `RESTRICT`). Con índice propio |
| `role` | texto | Sí | `admin`, `tecnico` o `lector`, **dentro del grupo** |
| `created_at` | fecha y hora | Sí | Cuándo entró (UTC) |

**Restricciones** (las impone la propia base de datos):

- `role` solo puede valer `admin`, `tecnico` o `lector` (`ck_group_members_rol`).
- La clave primaria (`group_id`, `user_id`) impide meter dos veces a la misma persona en un grupo.
- Con `RESTRICT` no se puede borrar un grupo que tenga miembros o fincas, ni a una persona que haya
  creado un grupo. El borrado de un usuario (`delete_user`) lo saca antes de sus grupos si no
  es el último administrador de alguno.

**Quién puede hacer qué en una finca no se guarda: se calcula** (decisión 40), en este orden:

| Quién | Rol en la finca |
|---|---|
| Administrador de la plataforma (`users.role = admin`) | `admin`, en todas |
| Finca personal (`parcels.group_id` vacío) | su propietario es `admin`; nadie más la ve |
| Finca de un grupo | el `role` que la persona tiene en `group_members`; quien no está, no la ve |
| Cuenta dada de baja (`is_active` falso) | ninguno |

Esa regla vive en una función del repositorio (`parcel_role`, y `visible_parcels` para listar) y
**todas** las demás consultas de permisos pasan por ella. Quien no tiene acceso a una finca y quien
pregunta por una que no existe reciben lo mismo, para que la API conteste 404 en los dos casos y no
revele qué fincas hay. Decidir qué puede hacer cada rol (editar, solo mirar…) es cosa de la API.

**Reglas que cumple el repositorio** (la base de datos no las comprueba):

- Un grupo conserva siempre al menos un `admin`: no se puede bajar de rol ni sacar al último
  (`LastAdminError`) ni borrar a la persona que lo es. Crear el grupo y su primer administrador es
  una sola transacción, así que nunca existe un grupo sin administrador.
- Los nombres de finca son únicos por ámbito (ver `parcels`).

**El grupo «Demo».** Lo crea el seed con los tres usuarios de prueba (cada uno con su rol) y sus tres
fincas. En una base de datos que ya tiene usuarios, la migración `d6a2f8c4e175` hace lo mismo con
las cuentas `admin`, `tecnico` y `lector` y con las fincas de esas tres cuentas; el resto de personas
registradas empiezan con su espacio personal vacío, y sus fincas, si las tienen, siguen siendo suyas.
Si ninguna de las tres cuentas es administradora no se crea el grupo.

### 3.7 `group_invitations`

Cómo entra alguien en un grupo: un administrador del grupo crea una **invitación**, reparte su código
(enlace, mensaje o correo) y quien la acepta entra con el rol de la invitación.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `group_id` | entero | Sí | El grupo (clave foránea a `groups`, `RESTRICT`). Con índice |
| `code` | texto | Sí | Código de un solo uso, aleatorio (`secrets.token_urlsafe(16)`, 128 bits). **Único**, con índice |
| `role` | texto | Sí | Rol con el que entrará: `admin`, `tecnico` o `lector` (`ck_group_invitations_rol`) |
| `email` | texto | No | Si lo lleva (en minúsculas), solo la cuenta con ese correo puede aceptarla |
| `created_by` | entero | Sí | Quién invitó (clave foránea a `users`, `CASCADE`: al borrar a esa persona se van sus invitaciones) |
| `created_at` | fecha y hora | Sí | Cuándo se creó (UTC) |
| `expires_at` | fecha y hora | Sí | Caduca a los 7 días (UTC) |
| `accepted_by` | entero | No | Quién la aceptó (clave foránea a `users`, `SET NULL`) |
| `accepted_at` | fecha y hora | No | Cuándo se aceptó |
| `revoked_at` | fecha y hora | No | Cuándo la anuló un administrador |

**Vigente** quiere decir: sin aceptar, sin anular y sin caducar. Solo las vigentes se listan y se pueden
aceptar. Las aceptadas, anuladas y caducadas se quedan en la tabla (no se borran) como registro.

**Reglas que cumple el repositorio** (la base de datos no las comprueba):

- Aceptar es una sola transacción: el código se gasta y la persona entra en el grupo a la vez.
- Quien ya está en el grupo no la gasta (`AlreadyExistsError`).
- «Gastada» se decide con `accepted_at`, no con `accepted_by`: este queda vacío (`SET NULL`) si se borra la cuenta de quien
  aceptó, y no por eso el código vuelve a valer.
- Un código que no existe, caducó, se anuló, se usó o es de otro correo falla igual (`NotFoundError`): no
  se le dice a nadie por qué. La API además pide el correo verificado de quien acepta.

## 4. Tablas del terreno 3D

### 4.1 `zones`

Partes en que se divide una parcela.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `parcel_id` | entero | Sí | `id` de la parcela (clave foránea a `parcels`) |
| `name` | texto | Sí | Nombre de la zona |
| `type` | texto | Sí | `crop` (cultivo) o `no_crop` (no cultivo) |
| `crop` | texto | No | Qué se cultiva, si es zona de cultivo |
| `boundary` | texto | Sí | Contorno de la zona: polígono en GeoJSON |
| `area_m2` | decimal | No | Superficie, calculada en el servidor |

### 4.2 `terrain_elements`

Objetos que se colocan en el editor 3D. Los sensores **no** están aquí: se leen
de la tabla `sensors`.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `parcel_id` | entero | Sí | `id` de la parcela (clave foránea a `parcels`) |
| `type` | texto | Sí | `tree` (árbol), `terrace` (bancal), `path` (camino), `wall` (muro de bancal), `greenhouse` (invernadero) o `pipe` (tubería de riego) |
| `subtype` | texto | No | Detalle: el cultivo de un árbol (aguacate, mango, chirimoya…), el tipo de invernadero (`multitunel`, `raspa`, `plano`) o de tubería (`principal`, `lateral`) |
| `geometry` | texto | Sí | Forma en GeoJSON: punto, línea o polígono |
| `height_m` | decimal | No | Altura en metros, para el 3D |

En «Editar finca» (`/parcelas/finca`) se ponen juntos árboles, tuberías, zonas, depósitos y sensores, pero se
guardan cada uno en su tabla: árboles y tuberías aquí, las zonas en `zones`, los depósitos en `tanks` y los
sensores en `sensors` (que se crean al pulsar Guardar, no al ponerlos). Cambiar el borde de la parcela no
mueve nada: lo que queda fuera se avisa en el editor y no se puede guardar hasta moverlo dentro o quitarlo.

### 4.3 `tanks`

Depósitos de agua. Puede haber varios por parcela.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `parcel_id` | entero | Sí | `id` de la parcela (clave foránea a `parcels`) |
| `level_sensor_id` | texto | No | Código del sensor que mide su nivel (clave foránea a `sensors`) |
| `name` | texto | Sí | Nombre del depósito ("Balsa norte") |
| `capacity_l` | decimal | Sí | Capacidad en litros |
| `latitude` | decimal | No | Dónde está |
| `longitude` | decimal | No | Ídem |

El nivel actual no es una columna: es la última lectura del sensor asociado, en
porcentaje. Los litros disponibles son `capacity_l × nivel / 100`.

### 4.4 `transactions`

Costes e ingresos de una parcela.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `parcel_id` | entero | Sí | `id` de la parcela (clave foránea a `parcels`) |
| `kind` | texto | Sí | `income` (ingreso) o `expense` (gasto) |
| `category` | texto | Sí | Concepto: agua, abono, venta… |
| `amount` | decimal | Sí | Importe en euros, siempre positivo |
| `occurred_on` | fecha | Sí | Día del movimiento |
| `description` | texto | No | Nota libre |

### 4.5 `irrigations`

Riegos programados de una parcela o de una zona. **Nada riega de verdad**: un riego
es un recordatorio con estado. Una persona lo programa (`programado`), llega la
hora, alguien riega y lo marca `hecho` («ya he regado») o lo `cancelado`. Si algún
día hay una válvula automática, sería ella quien lo marcara `hecho`.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `parcel_id` | entero | Sí | `id` de la parcela (clave foránea a `parcels`) |
| `zone_id` | entero | No | `id` de la zona (clave foránea a `zones`). Vacío: se riega toda la parcela |
| `start_at` | fecha y hora | Sí | Cuándo toca regar, en UTC |
| `minutes` | decimal | Sí | Duración en minutos, mayor que 0 |
| `status` | texto | Sí | `programado`, `hecho` o `cancelado` |
| `created_by` | entero | Sí | `id` del usuario que lo programó (clave foránea a `users`) |
| `created_at` | fecha y hora | Sí | Cuándo se programó, en UTC |
| `closed_at` | fecha y hora | No | Cuándo se marcó `hecho` o `cancelado`. Vacío mientras esté `programado` |
| `closed_by` | entero | No | `id` del usuario que lo cerró (clave foránea a `users`). Vacío mientras esté `programado` |

La base de datos vigila tres reglas con restricciones `CHECK`, por si el código fallara:

- `status` solo puede valer `programado`, `hecho` o `cancelado` (`ck_irrigations_status`).
- `minutes > 0` (`ck_irrigations_minutes`). El tope de 720 minutos lo fija la API, para
  que cambiarlo no obligue a otra migración.
- Un riego `programado` no tiene `closed_at` ni `closed_by`, y uno `hecho` o `cancelado`
  tiene los dos (`ck_irrigations_cierre`).

Que la zona sea **de la misma parcela** no lo garantiza la clave foránea: lo comprueba
el repositorio (`create_irrigation`). Que dos riegos `programado` no se pisen, que la hora
no haya pasado y que un riego cerrado no se reabra son reglas de la API. `is_due` («ya es
la hora») no se guarda: depende de la hora actual y lo calcula la API. Hay un índice
sobre (`parcel_id`, `start_at`) para listar los riegos de una parcela por hora.

### 4.6 Catálogo de cultivos: `crops`, `crop_ranges` y `plantings`

Issue #173. Sirven para que las alertas se ajusten a lo que hay plantado: un sensor de
humedad en tomates no debería avisar en el mismo punto que uno en aguacates.

**`crops`**: el catálogo.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `name` | texto | Sí | Nombre tal como se muestra («Aguacate») |
| `key` | texto | Sí | Nombre normalizado («aguacate»): sin mayúsculas, tildes ni espacios de más, con la «ñ». **Único**. Lo calcula el repositorio |
| `scientific_name` | texto | No | Para la ficha del cultivo |
| `kc` | decimal | No | Coeficiente de cultivo medio, entre 0 y 2 (lo comprueba el repositorio) |
| `description` | texto | No | Para la ficha del cultivo |

**`crop_ranges`**: rango óptimo de un cultivo para un tipo de sensor. Una fila por
cultivo y tipo.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `crop_id` | entero | Sí | Clave foránea a `crops` |
| `sensor_type` | texto | Sí | Mismos valores que `sensors.type`. No es lista cerrada en la base de datos |
| `min_value` | decimal | No | Por debajo, fuera del óptimo. Vacío: sin mínimo |
| `max_value` | decimal | No | Por encima, fuera del óptimo. Vacío: sin máximo |

**`plantings`**: qué cultivo hay en una finca, o en una zona suya, y desde cuándo.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `crop_id` | entero | Sí | Clave foránea a `crops` |
| `parcel_id` | entero | Sí | La finca (clave foránea a `parcels`) |
| `zone_id` | entero | No | La zona (clave foránea a `zones`). Vacío: toda la finca |
| `planted_at` | fecha | Sí | Fecha de plantación, sin hora |
| `ended_at` | fecha | No | Cuándo se arrancó o cosechó. Vacío: sigue plantado |

La base de datos vigila estas reglas, por si el código fallara:

- Un solo rango por cultivo y tipo (`uq_crop_ranges_crop_tipo`) y una sola `key` por cultivo.
- Un rango tiene al menos un lado (`ck_crop_ranges_algun_lado`) y, si tiene los dos,
  `min_value <= max_value` (`ck_crop_ranges_orden`).
- `ended_at >= planted_at` (`ck_plantings_fechas`).

Que la zona sea **de la misma finca** y que no se repita el mismo cultivo activo en el
mismo sitio lo comprueba el repositorio (`demeter/db/cultivos.py`). Hay índices sobre
`plantings.parcel_id` y `plantings.zone_id`. Al quitar una zona en el editor se borran
sus plantaciones.

**Datos iniciales.** La migración `b91e5d3a7c42` rellena el catálogo con 34 cultivos y sus
rangos y crea las plantaciones de las fincas y zonas que ya existan, a partir de su texto de
cultivo. Los valores son **orientativos**, sin validar por un agrónomo, y un rango es el margen
de aviso, no el óptimo agronómico. La lista completa, de dónde salen los datos y cómo
añadir un cultivo están en `docs/catalogo-cultivos.md`.

### 4.7 `tasks`

Tareas que una persona apunta en el panel de una finca para el día que elija («Podar el bancal 3», el
martes). Las tareas que salen de las alertas **no se guardan**: se calculan al vuelo.

| Columna | Tipo | Oblig. | Qué guarda |
|---|---|---|---|
| `id` | entero | Sí | Identificador único (clave primaria) |
| `parcel_id` | entero | Sí | `id` de la parcela (clave foránea a `parcels`). Con índice |
| `title` | texto | Sí | Qué hay que hacer |
| `due_on` | fecha | Sí | El día, sin hora |
| `done` | booleano | Sí | Si ya está hecha. Falso por defecto |
| `created_by` | entero | Sí | `id` de quien la apuntó (clave foránea a `users`) |

## 5. Valores de las listas cerradas

| Campo | Valores |
|---|---|
| `users.role` | `admin`, `tecnico`, `lector` |
| `users.requested_role` | `tecnico` (o vacío) |
| `group_members.role` | `admin`, `tecnico`, `lector` |
| `group_invitations.role` | `admin`, `tecnico`, `lector` |
| `parcels.water_source` | `deposito`, `red` |
| `sensors.type` (unidad) | `temperatura` (ºC), `humedad_suelo` (%), `luminosidad` (klx), `humedad_ambiente` (%), `nivel_deposito` (%), `ph` (pH) |
| `alerts.type` | `LOW`, `HIGH`, `OFFLINE` |
| `zones.type` | `crop`, `no_crop` |
| `terrain_elements.type` | `tree`, `terrace`, `path`, `wall`, `greenhouse`, `pipe` |
| `transactions.kind` | `income`, `expense` |
| `irrigations.status` | `programado`, `hecho`, `cancelado` |

Son los mismos valores que `demeter/api/schemas.py` (a falta de que Alex y Nieto
añadan `OFFLINE`, según el contrato de alertas). Si se añade uno, hay que
cambiarlo en todos los sitios.

## 6. Correspondencia con la API

La base de datos y la API coinciden en casi todo. Estas son las excepciones; la
traducción la hace la capa de repositorio (#13):

| Base de datos | API | Motivo |
|---|---|---|
| `sensor_data.recorded_at` | `Reading.timestamp` | `timestamp` es palabra reservada en algunos motores, y `recorded_at` deja claro que es el momento de la medida |
| `alerts.opened_at` | `Alert.timestamp` | La alerta tiene dos fechas (apertura y resolución); el nombre distingue cuál es |
| `users.password_hash` | (nunca se expone) | Seguridad |
| `users.google_sub` | (nunca se expone) | Es un identificador interno de la cuenta de Google |

`alerts.resolved_at`, `value` y `threshold` se llaman igual en la base de datos
y en la API.

## 7. Decisiones de diseño

**Núcleo**

1. **Una parcela, un propietario.** Se usa `owner_id`. Los roles son globales,
   y además el propietario puede editar su parcela y su terreno.
2. **Se entra con `username`, y también con el correo.** Es lo que usan el
   contrato de la API y la interfaz; el login acepta usuario o correo en el
   mismo campo. El correo es obligatorio y único (versión 1.1).
3. **El código del reto es la clave del sensor.** `"t001"` se guarda tal cual
   como clave primaria, sin traducción entre la API y la base de datos. Las
   claves foráneas que apuntan al sensor también son texto. Inconveniente
   aceptado: cambiar el código de un sensor obligaría a cambiar todas sus
   lecturas, así que el código no debe cambiar nunca.
4. **Un sensor, una magnitud.** Una estación que mida temperatura y humedad se
   registra como dos sensores. Así cada lectura es un único número.
5. **Umbrales en `sensors`.** Dependen del cultivo y se editan desde la web,
   por lo que no pueden estar fijos en el código.
6. **`last_seen_at` guardado, no calculado.** El motor busca sensores caídos
   cada 60 segundos; hacerlo buscando la última lectura en una tabla enorme
   sería costoso. Solo debe avanzar: una lectura antigua (histórico o reenvío)
   no lo retrocede.
7. **`recorded_at` es el momento de la medida.** Permite lecturas que llegan
   con retraso y la carga de 30 días de histórico (#16).
8. **Índice único (`sensor_id`, `recorded_at`).** Casi todas las consultas son
   "las lecturas de este sensor entre dos fechas", y la ingesta debe ignorar
   lecturas repetidas.
9. **Alertas con fecha de resolución.** Activa o resuelta se deduce de
   `resolved_at`; no hay una columna de estado que pueda contradecirla.
10. **"Leída" y "resuelta" son cosas distintas.** `acknowledged` lo marca una
    persona; `resolved_at` lo decide el sistema cuando el valor se normaliza o
    el sensor vuelve a enviar datos.
11. **Una alerta activa por sensor y tipo, garantizado por la base de datos.**
    Un índice único parcial lo impide aunque falle el código del motor.
12. **La alerta guarda el valor y el umbral**, además del mensaje, para que
    siga explicando por qué saltó aunque el umbral cambie después.
13. **La alerta no guarda la parcela.** Se obtiene a través del sensor.
14. **Fechas en UTC.** Evita horas duplicadas o inexistentes en los cambios de
    hora. La conversión a hora local se hace al mostrar.

**Terreno 3D**

15. **Coordenadas en latitud y longitud (WGS84).** Todas las formas se guardan
    en GeoJSON, con el orden `[longitud, latitud]`. El editor 3D convierte a
    metros tomando como origen el centro de la parcela, y al guardar vuelve a
    convertir.
16. **Los sensores viven solo en `sensors`.** El editor 3D los lee de ahí; no
    se duplican como elementos de terreno.
17. **Una sola tabla para árboles, bancales y caminos.** GeoJSON admite punto,
    línea y polígono en una misma columna `geometry`.
18. **El nivel del depósito es un sensor** de tipo `nivel_deposito`, en
    porcentaje. Reutiliza el histórico, las gráficas, las alertas y el
    simulador sin construir nada aparte.
19. **Sin altura para sensores ni depósitos.** El terreno es plano y el modelo
    3D ya tiene su tamaño.
20. **`area_m2` se guarda aunque se calcule.** La calcula el servidor a partir
    del contorno y debe actualizarse cada vez que este cambie.
21. **`amount` siempre positivo.** El signo lo indica `kind`.

**Generales**

22. **SQLite.** Sin dependencias externas: funciona sin conexión en la demo.
    No se usa ningún tipo exclusivo, por lo que podría pasarse a PostgreSQL.
    El índice parcial de `alerts` existe en ambos.
23. **Nombres de tablas y columnas en inglés y `snake_case`.** Los valores de
    las listas cerradas siguen el reto y el contrato de la API.
24. **Dar de baja es desactivar, no borrar.** `users`, `parcels` y `sensors`
    tienen `is_active`. El histórico (lecturas y alertas) se conserva siempre.
    Confirmado por todo el equipo.
25. **Sin Telegram.** Las alertas no se envían por Telegram, así que `users` no
    guarda ningún dato de mensajería.
26. **Predicciones y reparto de agua al vuelo, sin tabla.** Dependen del último
    dato y de la previsión de lluvia; un resultado guardado quedaría viejo en
    una hora. La única tabla futura prevista es `irrigation_advice`, si se
    quiere histórico de consejos.
27. **Tres formas de entrar, un solo usuario.** Usuario y contraseña (camino
    principal, funciona sin conexión), registro con correo verificado y
    cuenta de Google (estos dos necesitan internet). Una misma fila de `users`
    sirve para los tres, por eso `password_hash` y `google_sub` son opcionales.
28. **`is_active` y `email_verified` son cosas distintas.** El primero lo decide
    un administrador (dar de baja); el segundo lo decide el correo. Si se
    usara `is_active` para "pendiente de verificar", un usuario dado de baja
    podría reactivarse solo pulsando el enlace de su correo.
29. **Google se enlaza solo por `google_sub`.** Nunca por correo, para que nadie
    pueda quedarse con la cuenta de otra persona registrándose con su correo.
30. **Registro abierto: siempre `lector`.** Un usuario nuevo no puede ser
    `tecnico` ni `admin` EN LA PLATAFORMA; ese rol lo sube un administrador. Eso no
    le deja sin poder en lo suyo: en su espacio personal es administrador de sus
    propias fincas, porque los permisos por finca se calculan aparte (decisión 40).
    (Hasta la versión 1.4 esto quedaba fuera y todos veían las fincas de ejemplo en
    solo lectura.)

**Riego programado**

31. **Tabla `irrigations`, sin actuador.** Como nada riega de verdad, un riego es
    un recordatorio con estado y «hecho» lo marca una persona. Se guarda quién lo
    programó y quién y cuándo lo cerró (`created_by`, `closed_at`, `closed_by`).
    Acordado con Alex, que hace la API.

**Solicitud de rol**

32. **`users.requested_role`: pedir no es tener.** Al registrarse se puede marcar
    «quiero ser técnico». La cuenta nace `lector` igual (decisión 30); la solicitud
    es solo una marca para que el administrador sepa a quién subir. Solo se puede
    pedir `tecnico` (pedir ser admin no tiene sentido) y solo la tiene un `lector`:
    la base de datos lo impide con `ck_users_solicitud_rol`, para que ni un fallo
    de código deje una solicitud huérfana. Se cierra sola al subir el rol o dar de
    baja, y se puede descartar sin cambiar el rol; dejar al usuario como `lector`
    no la cierra. No se añade ningún usuario con solicitud al seed (alteraría los
    recuentos de las pruebas): para la demostración, mejor registrarse en directo.
    Acordado con Alex, que hace el registro, la API y la pantalla de Usuarios.

**Catálogo de cultivos**

33. **El rango va en filas, no en columnas.** `crop_ranges` tiene una fila por cultivo y
    tipo de sensor, en vez de columnas `temp_min`, `temp_max`… en `crops`. Así un tipo
    nuevo (el pH) son filas nuevas, sin migración.
34. **`custom_thresholds` en `sensors`.** Al dar de alta un sensor se le rellenan los
    umbrales de partida de su tipo, así que mirar si tiene umbrales no dice si alguien los
    puso a mano. La marca sí. Con `True` manda el umbral del sensor; con `False`, el del
    cultivo si lo hay. Al migrar, todos los sensores quedaron a `False`: nadie había
    editado umbrales todavía, y los del seed no coinciden con los de partida de
    `sensores_catalogo`, así que compararlos habría marcado como propios a los sensores
    de la demo. Acordado con Alex (#176), que la marca al guardar.
35. **Nombres de cultivo normalizados (`crops.key`).** El cultivo de fincas y zonas es texto
    libre («Maíz», «maiz»…). El catálogo guarda el nombre normalizado, único, y se busca
    por él. Se conserva la «ñ» (piña ≠ pina).
36. **`plantings.ended_at` en vez de un «activo».** Una fecha de fin dice si sigue plantado
    y además cuándo dejó de estarlo. Sin ella, al replantar una zona no habría forma
    segura de saber cuál es la plantación de ahora.
37. **Los rangos del catálogo son márgenes de aviso, no el óptimo.** Un rango sirve para
    decidir cuándo salta una alerta, así que tiene que ser más ancho que lo que el cultivo
    prefiere: con el óptimo de un aguacate (20-28 ºC), la demo daría alertas todo el día.
    Los de aguacate, mango y tomate se comprueban contra el simulador
    (`tests/test_cultivos_datos.py`).
38. **`plantings` es informativa y no se sincroniza.** El motor de alertas lee el cultivo del
    texto de la zona o la finca (`zones.crop`, `parcels.crop`) y lo busca por nombre en el
    catálogo. Mantener `plantings` al día al crear fincas y zonas tocaría el editor, y nadie
    decide nada con ella todavía. Se rellena al migrar y con `reset_demo`.

**Grupos y permisos**

39. **Los grupos son aparte de las fincas y de los usuarios.** Una finca sin grupo es
    **personal**: solo la ve su propietario. Con grupo, la ven sus miembros. Se hace así y no
    «una finca con una lista de usuarios» porque una persona entra o sale de un grupo y gana o
    pierde de golpe todas sus fincas. Acordado con Alex (04/12/2026).
40. **Los permisos se calculan, no se guardan.** `users.role` sigue siendo el rol en la
    plataforma (solo importa `admin`) y no se toca: cambiarlo habría obligado a reescribir la
    solicitud de rol (decisión 32, con su restricción en la base de datos) y a todas las
    pruebas que entran como técnico o lector. El rol en cada finca sale de `users.role`, de
    `owner_id`, de `group_id` y de `group_members.role`, en una sola función del repositorio.
    Tabla de reglas en la sección 3.6.
41. **Un grupo no se queda sin administrador.** Nadie podría gestionarlo. No se puede
    expresar como restricción de la base de datos (depende de contar filas), así que lo
    impide el repositorio y, junto a él, lo hace crear el grupo y su primer administrador
    en una sola transacción. Queda sin cubrir que se dé de baja (`is_active`) a su único
    administrador: no forma parte de esta versión.
42. **El nombre de una finca es único por ámbito, no por propietario.** Dentro de un grupo
    hay una lista común donde dos fincas con el mismo nombre se confundirían, sea quien sea
    su dueño; en lo personal sigue valiendo «mis fincas». Grupos distintos, o un grupo y un
    espacio personal, pueden repetir nombre. Lo comprueba el repositorio, como hasta ahora.
43. **404 y no 403.** Si la finca existe pero no es tuya, la API contesta como si no
    existiera, para que nadie pueda averiguar qué fincas hay. Por eso `parcel_role` da
    `None` en los dos casos.
44. **Editar depende del rol en la finca, no del de la cuenta.** Cada ruta de la API que escribe en una
    finca mira `parcel_role`: el dueño de una finca personal es `admin` de ella aunque su cuenta sea
    `lector`, y en un grupo vale su rol en él. Por eso `users.role` deja de limitar nada salvo para el
    administrador de la plataforma, y la solicitud de rol (decisión 32) queda sin función práctica (se
    retirará más adelante, no en esta versión). Acordado con Alex (05/12/2026).
45. **Se entra en un grupo por invitación, no buscando personas.** Un administrador de grupo no puede
    listar las cuentas de la plataforma (vería todos los correos): crea un código que reparte, y quien lo
    recibe lo acepta. Un código de un solo uso, que caduca, que se puede anular y, si se quiere, atado a un
    correo. Se guarda el código tal cual (no un resumen): el administrador necesita volver a verlo para
    repartirlo, y es imposible de adivinar. Acordado con Alex (05/12/2026).
46. **`created_by` de una invitación se borra con la persona; `accepted_by` queda vacío.** A diferencia de
    `groups.created_by` (`RESTRICT`), una invitación no es algo que haya que conservar para explicar el
    pasado: así dar de baja o borrar a una cuenta no queda bloqueado por las invitaciones que repartió.
47. **Una finca solo pasa de personal a un grupo, y no al revés.** Sacarla de un grupo, o cambiarla de uno
    a otro, quitaría el acceso a los demás miembros sin avisarles. El propietario no cambia al moverla
    (`set_parcel_group`). Quién puede hacerlo lo decide la API: solo el dueño de la finca, siendo admin
    o técnico del grupo de destino. Una finca de baja se puede mover sin comprobar el nombre; si al
    reactivarla ya hay otra activa con ese nombre en el grupo, la reactivación da error (decisión 42).
48. **La batería es una columna opcional de la lectura, sin `CHECK` en la base de datos; el pH es un tipo más.**
    No todos los sensores miden la batería, y las lecturas que ya había no la tienen: por eso `battery`
    admite nulo. El rango de 0 a 100 se comprueba al guardar (`save_reading`) y en la API, no con un
    `CHECK`: en SQLite, añadirlo obliga a reconstruir `sensor_data`, la tabla con más filas del sistema,
    y la migración (`add_column`) es instantánea sin él. La batería va **en la lectura**, y no en
    `sensors`, para poder ver cómo baja con el tiempo. El pH (`ph`, de 0 a 14, margen de partida de 5,5 a
    7,5) no necesita migración: `sensors.type` es texto y la lista de tipos vive en el código.
