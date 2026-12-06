# Primeros pasos y qué hacer después de bajar cambios

Los comandos de esta guía se han probado desde cero sobre un clon limpio de `main` (instalar, migrar, seed y toda la
batería de pruebas, sin errores). Hay dos situaciones: montar el proyecto por primera vez y ponerlo al día cuando otros
han subido cosas.

## 1. Montarlo por primera vez

Hace falta Python (probado con 3.12) y Node (solo para las pruebas de JavaScript). Desde la raíz del repositorio:

```bash
python -m venv .venv
source .venv/bin/activate          # en Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # en Windows: copy .env.example .env
reflex db migrate                  # crea las tablas
python -m demeter.db.seed          # 3 fincas, 14 sensores, 3 usuarios (admin, tecnico, lector)
reflex run                         # interfaz en http://localhost:3000, API en http://localhost:8000
```

- Los usuarios de prueba son `admin`, `tecnico` y `lector`; la contraseña de la demo está en el seed.
- El `.env` no se sube a git. Todo tiene valor por defecto, así que se puede dejar tal cual.
- Si quieres ver el panel con datos, no basta el seed (no crea lecturas):

  ```bash
  python -m demeter.db.reset_demo --si --historico     # borra la base y deja 30 días de lecturas inventadas
  python -m simulator --rapido                         # y que se mueva en directo (otra terminal)
  ```

  `reset_demo` **borra la base de datos** que apunte `DEMETER_DATABASE_URL` (por defecto `data/demeter.db`). Cierra
  `reflex run` antes.
- **Una finca de demostración completa** (aguacate en Salobreña, con 3D, árboles, riego, sensores y 30 días de lecturas), para
  usarla con la app del móvil: `python -m demeter.db.finca_demo` con Demeter en marcha. Ver [demo/finca-los-cerros.md](demo/finca-los-cerros.md).
- Con Docker, todo en uno: `docker compose up --build` (web y API en <http://localhost:3000>; el simulador, aparte: `docker compose --profile simulador up`).

## 2. Después de bajar cambios de `main`

```bash
git checkout main && git pull
pip install -r requirements.txt    # si cambió; es barato y evita sorpresas (se añadieron numpy, scipy y pillow)
reflex db migrate                  # SIEMPRE: han ido entrando migraciones nuevas
```

**El síntoma de olvidarse `reflex db migrate`:** las pantallas que usan la base de datos fallan, o la API responde
**503** diciendo que la base no está preparada, o sale un error de columna que no existe (`requested_role`,
`water_source`, `kind`…). No es un bug: falta migrar.

Si trabajas en una rama tuya, trae `main` antes de abrir la PR (`git merge origin/main`) y, si hay migraciones
nuevas de otra persona, migra de nuevo.

## 3. Pruebas antes de abrir una PR

```bash
ruff check .                                   # lo mismo que corre el CI (pip install ruff)
python -m pytest -q                            # toda la batería (unos 2 minutos)
for f in tests/js/*.mjs; do node "$f"; done    # pruebas de JavaScript (no corren en el CI)
node movil/pruebas/test_logica.mjs             # app del móvil, si la tocas
```

El CI corre `ruff` y `pytest` en Linux y en Windows en cada PR. Las pruebas de JavaScript solo las corre quien las
lance a mano.

## 4. Cosas que sorprenden

- **Migraciones:** una sola cabeza. Quien añada una la cuelga de la última de `main` (`python -m alembic heads` debe
  dar una). Dos ramas con migración nueva a la vez acaban en dos cabezas.
- **El puerto de la API:** con `reflex run`, la API está en el **8000**; con Docker, todo va por el **3000**.
- **Correos de verdad:** si tu `.env` tiene `DEMETER_SMTP_HOST`, una alerta que se abra manda un correo real. Para
  probar sin enviar nada, deja `DEMETER_SMTP_HOST=` vacío. Sin simulador en marcha, la vigilancia abre una alerta
  `OFFLINE` a los 10 min en cada sensor (`DEMETER_SIN_VIGILANCIA=1` la apaga mientras pruebas).
- **La clave de ingesta** de los sensores es `demo-ingest-key` por defecto: solo vale en local. En un servidor
  público hay que cambiarla (`DEMETER_INGEST_KEY`).
- **App del móvil:** está en [`movil/`](../movil/README.md) y necesita `DEMETER_CORS_ORIGINS` con la dirección
  desde la que se abre.

Más detalle: [arquitectura](arquitectura.md), [contrato de la API](api-contrato.md), [demo](demo/README.md) y
[CI](ci.md).
