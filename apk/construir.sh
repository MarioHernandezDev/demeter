#!/bin/sh
# Compila el APK de sensores de Demeter (versión de pruebas, firmada con la clave de depuración).
#   sh apk/construir.sh
# Necesita JDK 17 y el SDK de Android (ver apk/README.md). Deja el APK en apk/demeter-sensores.apk
set -e
cd "$(dirname "$0")"
: "${ANDROID_HOME:=$HOME/Android/Sdk}"
export ANDROID_HOME
[ -n "$JAVA_HOME" ] || { [ -d "$HOME/.local/share/demeter-apk/jdk" ] && export JAVA_HOME="$HOME/.local/share/demeter-apk/jdk"; }
[ -z "$JAVA_HOME" ] || export PATH="$JAVA_HOME/bin:$PATH"
npm install --no-audit --no-fund
[ -d android ] || npx cap add android
npx cap sync android
echo "sdk.dir=$ANDROID_HOME" > android/local.properties
(cd android && ./gradlew assembleDebug)
cp android/app/build/outputs/apk/debug/app-debug.apk demeter-sensores.apk
echo "Listo: $(pwd)/demeter-sensores.apk"
