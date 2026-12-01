# Cuenta y sesión: lo que hay hecho y lo que falta en la interfaz

La **lógica** de registrarse, verificar el correo, recuperar la contraseña y gestionar la propia cuenta
está hecha y probada. Las pantallas existen pero son **funcionales y sin diseño**: quien lleve la interfaz las
viste sin tocar la lógica. Esta página dice qué hay, qué lee cada pantalla y qué enlaces faltan por poner.

- Lógica: `demeter/state/cuenta.py` (`CuentaState`) y `demeter/state/auth.py` (`AuthState`, el login).
- Pantallas: `demeter/pages/cuenta.py`. Reutilizan la caja de cristal del login (`assets/login/login.css`).
- La API que usan ya existía: `docs/api-contrato.md`, secciones de cuentas y usuarios.

## Pantallas

| Ruta | Para qué | Quién llega | Sesión |
|---|---|---|---|
| `/registro` | Crear cuenta (usuario, correo, contraseña ×2) | Enlace «Crear cuenta» del login | no (con sesión, redirige al panel) |
| `/recuperar` | Pedir el enlace para elegir otra contraseña | Enlace «¿Has olvidado tu contraseña?» | no (con sesión, redirige a `/cuenta`) |
| `/restablecer?token=…` | Elegir la contraseña nueva | Enlace del correo | no |
| `/verificar?token=…` | Verifica el correo, **abre sesión** y lleva al panel. Sin token o caducado, ofrece reenviar | Enlace del correo de bienvenida | no |
| `/confirmar-correo?token=…` | Confirma el correo nuevo | Enlace del correo de «cambiar correo» | no |
| `/cuenta` | Cambiar usuario y correo, cambiar contraseña, eliminar cuenta | Menú de usuario | **sí** |

Los tres destinos de los correos (`/verificar`, `/restablecer`, `/confirmar-correo`) **tienen que seguir
existiendo y ser públicos** (`PUBLIC_ROUTES` en `auth.py`): los enlaces que reciben los usuarios apuntan ahí. Hay
una prueba (`tests/test_cuenta.py`) que falla si falta alguno.

## Lo que falta poner en la interfaz (enlaces)

1. **Login** (`demeter/pages/login.py`): dos enlaces bajo el formulario.
   - «¿Has olvidado tu contraseña?» → `/recuperar`.
   - «Crear cuenta» → `/registro`. Si el servidor tiene el registro cerrado, `/registro` ya lo dice; si se
     quiere ocultar el enlace, `GET /api/auth/config` devuelve `registration_enabled`.
2. **Menú del usuario / Ajustes**: un enlace «Mi cuenta» → `/cuenta`. Hoy `/cuenta` solo se alcanza escribiendo la
   dirección. El bloque «Cuenta» de Ajustes (maqueta) debería enlazar ahí en vez de mostrar datos fijos.
3. **Pantalla de Alertas y de Ajustes**: siguen siendo maqueta con datos de ejemplo (las llevan otros).
4. Opcional: quitar la línea «Demo: tecnico / demo1234» del login en producción.

## Lo que ya hace el login

- Entra con **usuario o con correo** (lo decide la API).
- 403 «Tienes que verificar tu correo…» y 429 «Demasiados intentos…» se enseñan con el texto de la API. Convendría
  añadir al lado del 403 un enlace a `/verificar` (sin token enseña «reenviar el correo»).
- Una sesión caducada (la API responde 401) cierra la sesión y vuelve al login, a la página donde estaba.

## Qué lee cada pantalla de `CuentaState`

Variables (todas de solo lectura para la interfaz):

| Variable | Qué es |
|---|---|
| `error` | Texto del último fallo, listo para enseñar (rojo, `role="alert"`) |
| `aviso` | Texto del último éxito (`role="status"`) |
| `hecho` | La acción terminó bien: la página puede ocultar el formulario |
| `loading` | Hay una petición en curso: desactivar el botón |
| `registro_abierto`, `verifica_correo` | Qué ofrece el servidor (solo se cargan en `/registro`) |
| `perfil_usuario`, `perfil_correo`, `perfil_rol`, `perfil_verificado` | Datos de «mi cuenta» |
| `correo_pendiente` | Se pidió cambiar el correo y falta abrir el enlace del correo nuevo |

Formularios: cada `<form>` manda sus campos con `on_submit=CuentaState.<evento>`. Los `name` **no se pueden cambiar**:

| Evento | Campos (`name`) |
|---|---|
| `registrar` | `username`, `email`, `password`, `password2` |
| `reenviar_verificacion` | `email` |
| `pedir_recuperacion` | `email` |
| `restablecer` | `password`, `password2` (el token lo lee de la dirección) |
| `guardar_perfil` | `username`, `email` |
| `cambiar_password` | `actual`, `password`, `password2` |
| `eliminar_cuenta` | `password` |

Eventos de carga (`on_load`): `abrir_registro`, `abrir_recuperar`, `abrir`, `verificar_correo`,
`confirmar_cambio_correo`, `abrir_cuenta`. Cada uno deja el estado limpio al entrar.

## Reglas y mensajes

- Usuario: 3–30 caracteres, letras, números, `.`, `-`, `_`. Se guarda en minúsculas.
- Contraseña: 8–72 caracteres. (72 es el límite de bcrypt: una más larga se rechaza, no se recorta.)
- El estado valida lo evidente **antes** de llamar a la API y da el mensaje en cristiano; el resto de los errores
  salen del texto que manda la API.
- **No revelar qué correos tienen cuenta:** registro, recuperar y reenviar responden siempre lo mismo. No hay que
  cambiar esos textos para «ayudar» diciendo «ese correo no existe».
- Cambiar la contraseña (desde «mi cuenta») o restablecerla **cierra las demás sesiones**. En esta, se guarda el token
  nuevo y todo sigue funcionando.
- Eliminar la cuenta no se puede deshacer; la API no deja si eres el último admin o tienes parcelas (409) y el
  mensaje lo explica.

## Límites de intentos y la IP

La API limita intentos (login, registro, recuperar…) por IP. Como la interfaz llama a la API desde la misma
máquina, el estado **reenvía la IP real del navegador** en `X-Forwarded-For`, y la API solo la acepta cuando la
petición llega desde `localhost` (`_client_ip` en `routes.py`). Desde fuera esa cabecera se ignora. Si algún día
se pone un proxy delante, hay que revisar esto.

## Probarlo a mano

Sin SMTP configurado, los correos no salen: el enlace aparece en el registro del servidor. Con
`reflex run`, crea una cuenta en `/registro`, copia del registro el enlace `…/verificar?token=…` y ábrelo.
