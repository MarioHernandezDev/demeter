#!/bin/sh
# Trae lo último de main y reinicia Demeter en el servidor:  sh /srv/demeter/codigo/despliegue/actualizar.sh
set -e
cd /srv/demeter/codigo
git pull --ff-only
../venv/bin/pip install -q -r requirements.txt
# nginx: el panel del centro puede regenerar panel.conf (p. ej. al reiniciar el contenedor) y perder el include de
# Demeter, y entonces /sites/demeter da 404. Se pone la regla al día y se recarga SOLO si la configuración es válida.
PANEL=/etc/nginx/conf.d/panel.conf
SNIPPET=/etc/nginx/snippets/demeter.conf
if [ -f "$PANEL" ]; then
  sudo cp despliegue/nginx-demeter.conf "$SNIPPET"
  grep -q "snippets/demeter.conf" "$PANEL" || sudo sed -i '/server_name _;/a\    include /etc/nginx/snippets/demeter.conf;' "$PANEL"
  if sudo nginx -t >/dev/null 2>&1; then
    sudo nginx -s reload
  else
    echo "AVISO: nginx -t falla; no se recarga nginx. Revisa $PANEL y $SNIPPET" >&2
  fi
fi
sudo supervisorctl restart demeter
# El simulador solo se reinicia si está en marcha: si lo paraste (sudo supervisorctl stop demeter-simulador),
# se queda parado en vez de volver a mandar lecturas de ejemplo con cada actualización.
if sudo supervisorctl status demeter-simulador | grep -q RUNNING; then
  sudo supervisorctl restart demeter-simulador
fi
echo "Reiniciando: tarda ~1-2 min en compilar. Mira el registro con: tail -f /srv/demeter/logs/demeter.log"
