#!/bin/sh
# Actualiza Demeter solo cuando hay commits nuevos en main (supervisor lo arranca: ver supervisor-demeter.conf).
#
# Cada pocos minutos hace «git fetch» y, si origin/main ha avanzado, ejecuta actualizar.sh (que trae el código,
# aplica nginx y reinicia la app; la migración de la base de datos va en el arranque). No hace nada si no hay nada
# nuevo. NO ejecuta los tests: lo que llega a main llega al servidor, así que se revisa antes de mergear.
#
# Ajustes (variables de entorno, todos opcionales):
#   DEMETER_DIR                      carpeta del código (por defecto /srv/demeter/codigo)
#   DEMETER_AUTOUPDATE_SEGUNDOS      cada cuánto mira (por defecto 120)
#   DEMETER_AUTOUPDATE_VUELTAS       cuántas veces mira y sale (por defecto 0 = para siempre; para las pruebas)
#
# Parar (p. ej. al congelar la demo):  sudo supervisorctl stop demeter-autoupdate
# Una actualización que falla NO se reintenta en bucle: espera a que llegue un commit nuevo.
DIR="${DEMETER_DIR:-/srv/demeter/codigo}"
PAUSA="${DEMETER_AUTOUPDATE_SEGUNDOS:-120}"
VUELTAS="${DEMETER_AUTOUPDATE_VUELTAS:-0}"
RAMA=main

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') auto-actualizar: $*"; }

cd "$DIR" || { log "no existe $DIR"; exit 1; }
fallido=""
vuelta=0
while :; do
  vuelta=$((vuelta + 1))
  actual=$(git rev-parse --abbrev-ref HEAD 2>/dev/null)
  if [ "$actual" != "$RAMA" ]; then
    log "la carpeta está en «$actual», no en $RAMA: no se actualiza"
  elif git fetch -q origin "$RAMA" 2>/dev/null; then
    local_=$(git rev-parse HEAD)
    remoto=$(git rev-parse "origin/$RAMA")
    if [ "$local_" != "$remoto" ] && [ "$remoto" != "$fallido" ]; then
      if git merge-base --is-ancestor "$local_" "$remoto"; then
        log "main ha cambiado ($(echo "$local_" | cut -c1-7) -> $(echo "$remoto" | cut -c1-7)): actualizando"
        if sh "$DIR/despliegue/actualizar.sh"; then
          log "actualizado a $(git rev-parse --short HEAD)"
          fallido=""
          # actualizar.sh pudo cambiar ESTE fichero: se vuelve a leer entero en vez de seguir con el viejo
          [ "$VUELTAS" -eq 0 ] && exec sh "$DIR/despliegue/auto-actualizar.sh"
        else
          log "AVISO: actualizar.sh ha fallado con $(echo "$remoto" | cut -c1-7); no se reintenta hasta el siguiente commit"
          fallido="$remoto"
        fi
      else
        log "AVISO: el código del servidor tiene commits que no están en origin/$RAMA; no se actualiza solo"
        fallido="$remoto"
      fi
    fi
  else
    log "no se pudo consultar GitHub (sin conexión?); se reintenta"
  fi
  [ "$VUELTAS" -gt 0 ] && [ "$vuelta" -ge "$VUELTAS" ] && exit 0
  sleep "$PAUSA"
done
