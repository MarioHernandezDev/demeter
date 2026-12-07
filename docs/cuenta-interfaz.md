# Cuenta y sesión en la interfaz

Registrarse y gestionar la propia cuenta (Demeter no envía correos): la lógica está en
`demeter/state/cuenta.py` (`CuentaState`) y el login en `demeter/state/auth.py` (`AuthState`); las pantallas, en
`demeter/pages/cuenta.py`. La API que usan ya existía (`docs/api-contrato.md`, cuentas y usuarios).

## Pantallas

| Ruta | Para qué | Quién llega | Sesión |
|---|---|---|---|
| `/login` | Entrar (usuario **o correo**) | Portada, «Ver el panel» | no |
| `/registro` | Crear cuenta (usuario, correo, contraseña ×2) | «Crear cuenta» del login | no (con sesión, al panel) |
| `/cuenta` | Cambiar usuario y correo, cambiar contraseña, eliminar cuenta | El nombre de usuario de la barra | **sí** |
| `/usuarios` | **Solo admin:** ver, buscar, crear, cambiar el rol, dar de baja y eliminar usuarios | «Usuarios» de la barra (escritorio) o la tarjeta «Administración» de `/cuenta` | **sí, admin** |

## Diseño

- **Pantallas de acceso** (`/login`, `/registro`):
  una sola escena, `login.acceso(...)`: fondo Aurora, Demetreo y la caja de cristal. Para una pantalla nueva de este
  tipo basta llamar a `acceso(kicker, titulo, *contenido, saludo=..., pie=...)`. Demetreo (`assets/login/demetreo.js`)
  sigue los campos de id `pl4-username` y `pl4-password` y comenta el `<p id="pl4-err">`; ninguno es obligatorio.
- **`/cuenta`**: pantalla de la app, como el panel: misma cabecera (`pd-cab`), migas y tarjetas sobre `papel-2`;
  solo añade los formularios (`assets/app/cuenta.css`). Usa los colores del tema (`--dm-*`), así que el modo
  oscuro funciona sin más.
- La barra enlaza el nombre de usuario con `/cuenta`. El bloque «Cuenta» de la maqueta de Ajustes sigue siendo
  estático (lo lleva quien haga esa pantalla): debería enlazar a `/cuenta`.

## Qué lee cada pantalla de `CuentaState`

| Variable | Qué es |
|---|---|
| `error` | Texto del último fallo, listo para enseñar (`role="alert"`) |
| `aviso` | Texto del último éxito (`role="status"`) |
| `hecho` | La acción terminó bien: la pantalla oculta el formulario |
| `loading` | Hay una petición en curso: desactiva el botón |
| `registro_abierto` | Qué ofrece el servidor (se carga en `/registro`) |
| `perfil_usuario`, `perfil_correo`, `perfil_rol` | Datos de «mi cuenta» |

Cada `<form>` manda sus campos con `on_submit=CuentaState.<evento>`. Los `name` **no se pueden cambiar** sin cambiar
el estado:

| Evento | Campos (`name`) |
|---|---|
| `registrar` | `username`, `email`, `password`, `password2` |
| `guardar_perfil` | `username`, `email` |
| `cambiar_password` | `actual`, `password`, `password2` |
| `eliminar_cuenta` | `password` |

Eventos de carga (`on_load`): `abrir_registro`, `abrir`, `abrir_cuenta`. Cada uno deja el estado limpio al entrar.

## Reglas y mensajes

- Usuario: 3–30 caracteres, letras, números, `.`, `-`, `_`. Se guarda en minúsculas.
- Contraseña: 8–72 caracteres (72 es el límite de bcrypt: una más larga se rechaza, no se recorta).
- El estado valida lo evidente **antes** de llamar a la API y da el mensaje en cristiano; el resto de errores salen
  del texto que manda la API.
- **No revelar qué correos tienen cuenta:** el registro responde siempre lo mismo. No hay que
  cambiar esos textos para «ayudar» diciendo «ese correo no existe».
- El login enseña el motivo de un 429 («Demasiados intentos»).
- Cambiar la contraseña (desde «mi cuenta») **cierra las demás sesiones**. En esta se guarda el
  token nuevo y todo sigue funcionando. Una sesión caducada (401) cierra la sesión y vuelve al login, a la página donde estaba.
- Eliminar la cuenta no se puede deshacer; la API no deja si eres el último admin o tienes parcelas (409) y el
  mensaje lo explica.

## Límites de intentos y la IP

La API limita intentos (login, registro…) por IP. Como la interfaz llama a la API desde la misma máquina,
el estado **reenvía la IP real del navegador** en `X-Forwarded-For`, y la API solo la acepta cuando la petición llega
desde `localhost` (`_client_ip` en `routes.py`). Desde fuera esa cabecera se ignora. Si algún día se pone un proxy
delante, hay que revisar esto.

## Probarlo a mano

Con `reflex run`, crea una cuenta en `/registro` y entra con ella en `/login`: vale al momento.

## Usuarios (solo administradores)

Pantalla `/usuarios` (`demeter/pages/usuarios.py`, lógica en `demeter/state/usuarios.py`, `UsuariosState`). Usa la API
`/api/users` (solo admin), que es quien decide: un no admin que abra la dirección es redirigido al panel, y si
llamara a la API por otro camino recibiría 403.

- **Lista** con búsqueda (nombre o correo), filtro por rol y por estado. Cada fila: nombre, correo,
  rol, y las acciones. La propia fila lleva «Tú» y no deja cambiar el propio rol, darse de baja ni eliminarse
  (la API tampoco).
- **Rol:** el selector de la fila lo cambia al instante; vale con las sesiones ya abiertas (la API lee el rol en
  cada petición).
- **Dar de baja** (reversible, corta el acceso) y **Eliminar** (para siempre) piden **confirmación en la propia
  fila**. Eliminar no se permite si el usuario tiene parcelas ni si es el último admin: el mensaje de la API lo explica.
- **Nuevo usuario:** usuario, correo, contraseña inicial y rol. La cuenta vale al momento.
- Toda cuenta que se registra empieza como **lector**; un admin la sube de rol aquí.
- **Solicitudes de rol:** en `/registro` hay una casilla «Quiero ser técnico» (campo `requested_role`). Quien la marca
  sigue siendo lector, pero aparece en Usuarios con la insignia **«Pide ser técnico»**, y la cabecera cuenta cuántas
  hay («1 pide ser técnico»; pulsarlo filtra a esas personas). En su fila: **«Aprobar como técnico»** (sube el rol y la
  solicitud se cierra sola) y **«Descartar»** (la cierra sin cambiar el rol). Al atender la última, el filtro se quita
  solo. En «Mi cuenta» el interesado ve «Pediste ser técnico · pendiente de revisión» mientras no haya respuesta.
- Mensajes de error y éxito: `error` / `aviso` del estado, como en el resto de pantallas de cuenta.

