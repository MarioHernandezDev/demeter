#!/bin/sh
# Trae lo último de main y reinicia Demeter en el servidor:  sh /srv/demeter/codigo/despliegue/actualizar.sh
set -e
cd /srv/demeter/codigo
git pull --ff-only
../venv/bin/pip install -q -r requirements.txt
sudo supervisorctl restart demeter demeter-simulador
echo "Reiniciando: tarda ~1-2 min en compilar. Mira el registro con: tail -f /srv/demeter/logs/demeter.log"
