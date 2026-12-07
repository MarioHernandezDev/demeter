#!/usr/bin/env bash
# Demeter en Linux y macOS, de un solo golpe: crea el entorno, instala las dependencias, prepara el .env y arranca.
# Úsalo con:  ./iniciar.sh   (la primera vez tarda unos minutos; las siguientes arranca en segundos)
set -e
cd "$(dirname "$0")"

# Python 3.12 (la versión con la que se ha probado). En Arch/CachyOS, si no lo hay, se pide a uv.
PY=""
for c in python3.12 python3 python; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' 2>/dev/null; then
    PY="$c"; break
  fi
done

if [ ! -x .venv/bin/python ]; then
  echo "==> Creando el entorno virtual (.venv)"
  if [ -n "$PY" ]; then
    "$PY" -m venv .venv
  elif command -v uv >/dev/null 2>&1; then
    uv venv --python 3.12 .venv
  else
    echo "Falta Python 3.12. Instálalo (ver 'Instalación paso a paso' del README) y vuelve a lanzar ./iniciar.sh" >&2
    exit 1
  fi
fi

echo "==> Instalando las dependencias"
if .venv/bin/python -m pip --version >/dev/null 2>&1; then
  .venv/bin/python -m pip install -q -r requirements.txt
else  # entorno creado con uv: no trae pip
  uv pip install -q --python .venv/bin/python -r requirements.txt
fi

if [ ! -f .env ]; then
  echo "==> Creando .env a partir de .env.example"
  cp .env.example .env
fi

echo "==> Arrancando Demeter: http://localhost:3000  (usuario admin, contraseña demo1234)"
exec .venv/bin/reflex run
