#!/bin/sh
# Trae lo último de main y reinicia Demeter en el servidor:  sh /srv/demeter/codigo/despliegue/actualizar.sh
set -e
cd /srv/demeter/codigo
git pull --ff-only
../venv/bin/pip install -q -r requirements.txt
sudo supervisorctl restart demeter
# El simulador solo se reinicia si está en marcha: si lo paraste (sudo supervisorctl stop demeter-simulador),
# se queda parado en vez de volver a mandar lecturas de ejemplo con cada actualización.
if sudo supervisorctl status demeter-simulador | grep -q RUNNING; then
  sudo supervisorctl restart demeter-simulador
fi
echo "Reiniciando: tarda ~1-2 min en compilar. Mira el registro con: tail -f /srv/demeter/logs/demeter.log"
