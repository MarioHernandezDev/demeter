# Demeter · app de sensores para Android (APK)

La app del móvil de [`movil/`](../movil/README.md) empaquetada como APK con [Capacitor](https://capacitorjs.com/). Se
instala en el móvil y manda lecturas al servidor de Demeter como si fuera un sensor de la finca.

Dentro del APK la página no necesita servidor propio ni CORS: el servidor por defecto es el del instituto
(`https://demeter.ieszaidinvergeles.es/sites/demeter`, en `movil/app.js`) y las llamadas salen del propio móvil
(`CapacitorHttp`). **La clave de ingesta no va dentro del APK** (el repositorio es público): se escribe una vez en el
engranaje de la app (`DEMETER_INGEST_KEY` del servidor).

## Compilar

Hace falta JDK 17, el SDK de Android (plataforma 34 y build-tools 34.0.0) y Node. Con eso:

```bash
sh apk/construir.sh
```

Deja `apk/demeter-sensores.apk` (versión de pruebas, firmada con la clave de depuración). El script usa
`~/Android/Sdk` y `~/.local/share/demeter-apk/jdk` si existen; si no, `ANDROID_HOME` y `JAVA_HOME`.

El proyecto de Android que genera Capacitor (`apk/android/`) y los `.apk` no se suben al repositorio: se regeneran.

## Instalar en el móvil

1. Pasa `demeter-sensores.apk` al móvil (cable, Telegram, Drive…).
2. Ábrelo y permite «instalar apps de origen desconocido» para ese programa cuando Android lo pida.
3. Abre «Demeter Sensores», pulsa el engranaje, pega la clave de ingesta y pulsa «Guardar». Después, en «Cuenta», entra con tu usuario y contraseña de Demeter: la app solo enseña las fincas de esa cuenta que puede editar. La sesión caduca a los 60 min; la contraseña no se guarda.

Con el cable y la depuración USB activada también vale `adb install -r apk/demeter-sensores.apk`.

## Para la demo

Los sensores que mueva el móvil se mezclan con los del simulador del servidor si este sigue en marcha:
`sudo supervisorctl stop demeter-simulador`.
