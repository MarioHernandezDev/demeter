<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/marca/logo-blanco.png">
  <img src="assets/marca/logo-negro.png" alt="Logotipo de Demeter" height="96">
</picture>

# Demeter

### El gemelo digital de tu finca de aguacates

**Sensores en tiempo real · alertas · consejo de riego · terreno en 3D**

<img src="assets/login/img/demetreo-3.webp" alt="Demetreo, la mascota de Demeter: un aguacate con corona de laurel" height="170">

[![CI](https://github.com/MarioHernandezDev/demeter/actions/workflows/ci.yml/badge.svg)](https://github.com/MarioHernandezDev/demeter/actions/workflows/ci.yml)
[![Licencia GPL v3](https://img.shields.io/badge/licencia-GPL%20v3-b33a12)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![Reflex](https://img.shields.io/badge/interfaz-Reflex-5646ED)](https://reflex.dev)
[![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![SQLite](https://img.shields.io/badge/datos-SQLite-003B57?logo=sqlite&logoColor=white)](https://www.sqlite.org)
[![Docker](https://img.shields.io/badge/despliegue-Docker-2496ED?logo=docker&logoColor=white)](#con-docker)

**[Ver la app en línea](https://demeter.ieszaidinvergeles.es/sites/demeter/)** ·
**[Ponerla en marcha](#instalación-rápida-un-solo-golpe)** ·
**[Capturas](#capturas)** ·
**[App del móvil](#ejecución-en-local)** ·
**[La API](#la-api-ejemplos-con-curl)** ·
**[Documentación](#documentación)**

<br>

### Mira Demeter en un minuto

[![Tráiler de Demeter: crear una parcela, dibujar el contorno, plantar árboles, colocar sensores, ver el gemelo 3D, riego, predicción, economía, alertas y catálogo](docs/capturas/trailer.gif)](docs/capturas/trailer.mp4)

<sub>De crear la parcela a verla en 3D con sensores, riego y alertas. [Verlo en vídeo (mp4)](docs/capturas/trailer.mp4)</sub>

</div>

Proyecto del concurso **Agrotech 2026** (II Reto Agrotech Startup), hecho con software libre: Python y
[Reflex](https://reflex.dev), una API REST con FastAPI, base de datos SQLite, control de versiones con git y código
publicado en GitHub.

## Índice

1. [🥑 Qué hace](#qué-hace)
2. [📸 Capturas](#capturas)
3. [🧰 Tecnologías](#tecnologías)
4. [⚡ Instalación rápida](#instalación-rápida-un-solo-golpe) · [🛠️ paso a paso](#instalación-paso-a-paso)
5. [▶️ Ejecución en local](#ejecución-en-local)
6. [🌳 Ver la demo completa](#ver-la-demo-completa)
7. [⏱️ De cero a la app con datos](#de-cero-a-la-app-con-datos-resumen-para-una-demo-en-directo)
8. [🐳 Con Docker](#con-docker)
9. [📡 El simulador de sensores](#el-simulador-de-sensores)
10. [🔌 La API: ejemplos con curl](#la-api-ejemplos-con-curl)
11. [⚙️ Configuración](#configuración)
12. [🧪 Pruebas](#pruebas)
13. [🗂️ Estructura del proyecto](#estructura-del-proyecto)
14. [📚 Documentación](#documentación)
15. [👥 Equipo y licencia](#equipo-y-licencia)

## Qué hace

Un agricultor o un técnico puede ver en una sola web cómo está su finca y qué tiene que hacer hoy.

| | | |
|---|---|---|
| 📡 **Sensores en directo**<br>Temperatura, humedad del suelo y ambiente, luminosidad y nivel del depósito. Cada lectura actualiza el panel al momento, sin recargar. | 🚨 **Alertas**<br>Se abren cuando una lectura sale de su umbral o un sensor deja de enviar datos, y se cierran solas al volver a la normalidad. Se ven en la app; Demeter no envía correos. | 💧 **Consejo de riego**<br>Cuántos litros y minutos regar hoy según la humedad del suelo, la previsión de lluvia y el agua de los depósitos, con simulación del efecto y riego programable. |
| 🌳 **Gemelo digital 3D**<br>El terreno de la finca con su relieve, los bancales y los árboles, y los sensores colocados donde están. | 📈 **Predicción a 24 h**<br>La evolución probable de cada sensor, la previsión del tiempo y las tareas de la parcela con su día. | 💶 **Agua y economía**<br>Depósitos con su reparto por sectores, ingresos y gastos, el coste estimado del riego de hoy y unas recomendaciones calculadas con lo que ya sabe la app. |

Y además:

- **Umbrales por sensor y por cultivo:** cada sensor puede tener su umbral, o seguir el margen del cultivo plantado.
- **Catálogo de 101 cultivos** en 14 categorías, con sus márgenes de aviso por tipo de sensor, calendario de siembra y cosecha, enfermedades y plagas a vigilar y buenos compañeros. Los valores son **orientativos** (márgenes de
  aviso, no el óptimo agronómico) y no están validados por un agrónomo. Ver [catálogo de cultivos](docs/catalogo-cultivos.md).
- **Tres roles:** el lector ve; el técnico edita terreno, umbrales y riegos; el administrador lo puede todo, también los
  usuarios.
- **Exportación** de las lecturas a CSV (también para Excel) y un asistente de ayuda dentro de la app.
- **App del móvil de sensores** (web y APK para Android): manda lecturas a la API como si el móvil fuera un sensor, y se ven al momento en el panel. Con `reflex run` ya arranca sola en <http://localhost:8080> ([cómo usarla](#ejecución-en-local)), ideal para enseñar la demo en directo.

## Capturas

Todas son de la **Parcela por defecto**, la finca de ejemplo que trae la demo (9.600 m² de aguacate), con datos inventados.

### Mapa de fincas

![Mapa con todas las fincas, su estado y las últimas 24 horas](docs/capturas/mapa.webp)

*Todas las fincas en un mapa, ordenadas por urgencia, con su estado de un vistazo y la línea de tiempo de las últimas 24 horas.*

### Datos de la finca

| | |
|---|---|
| ![Consejo de riego del día: humedad, lluvia, depósitos y reparto del agua por sectores](docs/capturas/riego.webp) | ![Predicción a 24 horas de cada sensor, con su margen de error](docs/capturas/prediccion.webp) |
| *Riego de hoy: humedad, lluvia, depósitos y reparto del agua por sectores.* | *Predicción a 24 h de cada sensor, con la sombra del margen de error.* |
| ![Economía de la finca: recomendaciones, ingresos, gastos y movimientos](docs/capturas/economia.webp) | ![Alertas de las fincas con su estado y filtros](docs/capturas/alertas.webp) |
| *Economía: recomendaciones, ingresos, gastos y movimientos.* | *Alertas: activas y resueltas, con filtros por finca y tipo.* |

### Cultivos, grupos y acceso

| | | |
|---|---|---|
| ![Catálogo de cultivos con los márgenes de aviso del aguacate](docs/capturas/cultivos.webp) | ![Grupos de la finca y sus miembros](docs/capturas/grupos.webp) | ![Pantalla de entrada con Demetreo](docs/capturas/login.webp) |
| *Catálogo de cultivos y sus márgenes.* | *Grupos y permisos.* | *Entrada, con Demetreo.* |

## Tecnologías

<div align="center">

[![Python](https://img.shields.io/badge/Python-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org)
[![Reflex](https://img.shields.io/badge/Reflex-5646ED?style=for-the-badge)](https://reflex.dev)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![SQLite](https://img.shields.io/badge/SQLite-003B57?style=for-the-badge&logo=sqlite&logoColor=white)](https://www.sqlite.org)
[![NumPy](https://img.shields.io/badge/NumPy-013243?style=for-the-badge&logo=numpy&logoColor=white)](https://numpy.org)
[![SciPy](https://img.shields.io/badge/SciPy-8CAAE6?style=for-the-badge&logo=scipy&logoColor=white)](https://scipy.org)
[![pytest](https://img.shields.io/badge/pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white)](https://pytest.org)
[![Ruff](https://img.shields.io/badge/Ruff-D7FF64?style=for-the-badge&logo=ruff&logoColor=black)](https://docs.astral.sh/ruff/)
[![GitHub Actions](https://img.shields.io/badge/GitHub_Actions-2088FF?style=for-the-badge&logo=githubactions&logoColor=white)](https://github.com/features/actions)
[![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com)
[![nginx](https://img.shields.io/badge/nginx-009639?style=for-the-badge&logo=nginx&logoColor=white)](https://nginx.org)

</div>

| Parte | Tecnología |
|---|---|
| Interfaz | Python con [Reflex](https://reflex.dev) 0.11 |
| API | FastAPI (documentación automática en `/docs`) y WebSocket para el tiempo real |
| Base de datos | SQLite con SQLModel / SQLAlchemy; migraciones con Alembic |
| Gemelo digital | NumPy, SciPy y Pillow sobre el relieve y la ortofoto del IGN |
| Pruebas y calidad | pytest y ruff, en GitHub Actions (Linux y Windows) |
| Despliegue | Docker, o nginx y supervisor en un servidor |

### Cómo encajan las piezas

```mermaid
flowchart LR
    S["📡 Sensores<br>simulador · móvil · APK"] -- "lecturas con<br>X-API-Key" --> A["⚙️ API<br>FastAPI"]
    A <--> D[("🗄️ SQLite<br>SQLModel + Alembic")]
    A -- "WebSocket<br>lecturas y alertas" --> U["🖥️ Interfaz<br>Reflex · 3D"]
    G["🌳 Gemelo 3D<br>relieve del IGN"] --> A
    A --> M["🚨 Alertas · 💧 Riego · 📈 Predicción"]
```

## Instalación rápida (un solo golpe)

Si no quieres ir paso a paso, hay un script que hace **todo lo de la instalación** y arranca la app: crea el entorno
virtual, instala las dependencias, crea el `.env` y lanza `reflex run`. Solo necesitas tener antes **Python 3.12** y
**git** (en Windows, también **Node.js**; el script te lo dice si falta). Descarga el código y ejecuta el de tu sistema:

| Sistema | Qué hacer |
|---|---|
| 🪟 **Windows 10/11** | Clona el repositorio y **haz doble clic en `iniciar.bat`** (o, en una terminal, `.\iniciar.bat`) |
| 🍎 **macOS** | `./iniciar.sh` |
| 🐧 **Linux** (Ubuntu, Debian, Arch, CachyOS…) | `./iniciar.sh` |

```bash
git clone https://github.com/MarioHernandezDev/demeter.git
cd demeter
./iniciar.sh                       # en Windows: iniciar.bat
```

La primera vez tarda unos minutos (Reflex baja sus herramientas y compila la interfaz). Cuando termine, entra en
<http://localhost:3000> con `admin` / `demo1234`: la base de datos, la «Parcela por defecto» y los sensores simulados
se preparan solos. Las veces siguientes arranca en segundos. Si prefieres hacerlo a mano, sigue con el paso a paso.

## Instalación paso a paso

**Antes de empezar** (en un ordenador recién formateado): hace falta **Python 3.12** (la versión con la que se ha
probado), **git** y **conexión a internet** (la primera vez Reflex descarga sus herramientas y compila la interfaz: unos
minutos). En Linux y macOS Reflex trae sus propias herramientas; **en Windows hace falta instalar Node.js** (sin él, el
arranque se queda en un bucle y no llega a levantar la web). Instálalo según tu sistema:

| Sistema | Qué instalar |
|---|---|
| Windows 10/11 | En PowerShell: `winget install Python.Python.3.12 Git.Git OpenJS.NodeJS.LTS` (cierra y abre la terminal después) y, **una sola vez**, permite ejecutar scripts: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned` |
| macOS | `brew install python@3.12 git` |
| Ubuntu / Debian | `sudo apt install python3 python3-venv git unzip` (necesita Python 3.12: Ubuntu 24.04 ya lo trae) |
| Arch / CachyOS | `sudo pacman -S git unzip uv`. En el paso 2 crea el entorno con `uv venv --python 3.12 .venv` y instala con `uv pip install -r requirements.txt` |

Lo demás se descarga solo: `pip install -r requirements.txt` trae Reflex y el resto de librerías de Python, y el primer
`reflex run` baja Bun y los paquetes de la interfaz y la compila. Si ya los tienes de otra vez, el arranque es mucho más
rápido.

Comprueba que funciona: `python --version` debe decir 3.12 y `git --version` debe responder. En Windows, si `python`
no se reconoce, usa `py -3.12` en su lugar.

**1. Descarga el código**

```bash
git clone https://github.com/MarioHernandezDev/demeter.git
cd demeter
```

**2. Crea un entorno virtual e instala las dependencias**

```bash
python -m venv .venv
```

Activa el entorno con el comando de **tu** terminal (copia solo uno).

En bash o zsh (Linux, macOS):

```bash
source .venv/bin/activate
```

En fish:

```fish
source .venv/bin/activate.fish
```

En Windows (cmd o PowerShell):

```bat
.venv\Scripts\activate
```

> **Windows, si falla al activar:** el error «la ejecución de scripts está deshabilitada en este sistema» es de PowerShell.
> Ejecuta una vez `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`, responde `S` y cierra y abre la
> terminal. No hace falta ser administrador. Alternativa sin tocar nada: usar el «Símbolo del sistema» (cmd) y
> `.venv\Scripts\activate.bat`. Si `reflex run` no termina de arrancar, comprueba que `node --version` responde; si no, instala
> Node.js con `winget install OpenJS.NodeJS.LTS` y abre una terminal nueva.

Y con el entorno ya activo, instala las dependencias:

```bash
pip install -r requirements.txt
```

El entorno hay que activarlo en **cada terminal nueva**: sin él no existe el comando `reflex` ni se encuentran las
dependencias (verás `(.venv)` al principio del prompt cuando está activo).

**3. Crea tu fichero de configuración**

```bash
cp .env.example .env               # en Windows: copy .env.example .env
```

Todas las variables tienen un valor por defecto que sirve en local, así que puedes dejarlo tal cual. El `.env` no se sube
a git. Si vas a poner la app en un servidor, lee antes [Configuración](#configuración).

**4. No hay nada más que preparar**

Con `DEMETER_DEMO=1` (viene en `.env.example`), la **primera vez que arrancas la app** se crea sola la base de datos: las
tablas, los datos de ejemplo (3 fincas, 14 sensores y 3 usuarios), 7 días de lecturas y la **«Parcela por defecto»** con su
gemelo 3D. No hace falta ningún comando de base de datos. Tarda alrededor de un minuto y la terminal avisa con
«Demeter: demo lista». Si la base de datos ya tiene usuarios, no se toca.

Los tres usuarios de ejemplo (administrador, técnico y lector) **solo valen en local**; su usuario y su contraseña están en
la lista `USERS` de [`demeter/db/seed.py`](demeter/db/seed.py) y la pantalla de entrada enseña la cuenta de prueba.

<details>
<summary>¿Prefieres hacerlo a mano (por ejemplo, en un servidor)?</summary>

Con `DEMETER_DEMO=0` la app no prepara nada sola. Entonces:

```bash
reflex db migrate                  # crea las tablas
python -m demeter.db.seed          # 3 fincas, 14 sensores, 3 usuarios de ejemplo y el catálogo de cultivos
```

Para la demo completa con la «Parcela por defecto», mira [Ver la demo completa](#ver-la-demo-completa).

</details>

## Ejecución en local

```bash
reflex run
```

- La interfaz queda en <http://localhost:3000>.
- La API queda en <http://localhost:8000>, y su documentación interactiva en <http://localhost:8000/docs>.

La primera vez tarda un poco más: compila la interfaz (1-3 min) y prepara la demo (alrededor de 1 min más; espera al aviso
«Demeter: demo lista» en la terminal antes de entrar). Para parar la aplicación, `Ctrl+C`.

**Las lecturas se mueven solas.** `.env.example` trae `DEMETER_SIMULADOR=1`: al arrancar, la app lanza también los sensores
simulados (en modo rápido: un día en 24 minutos) para el seed y para la «Parcela por defecto», sin abrir otra terminal. Se
paran al cerrar la app. Si no los quieres, pon `DEMETER_SIMULADOR=0` en el `.env`.

**La app del móvil de sensores** (la página que manda lecturas como si fuera un sensor) también arranca sola, con
`DEMETER_MOVIL=1`, en <http://localhost:8080>. En sus ajustes ⚙ pon la dirección del servidor (`http://localhost:8000`), la
clave de ingesta (`DEMETER_INGEST_KEY`, en el `.env`) y entra con una cuenta de Demeter. Para abrirla desde el móvil, en la
misma wifi, añade la dirección del portátil a `DEMETER_CORS_ORIGINS`. Si la usas, pon `DEMETER_SIMULADOR=0` para que el
simulador no pise sus lecturas. Más detalle en [movil/README.md](movil/README.md).

**Cada vez que bajes cambios nuevos**, ejecuta antes `reflex db migrate`: van entrando migraciones y, si te la saltas, la
API responde 503 o falla con un error de columna que no existe.

## Ver la demo completa

Con `reflex run` ya tienes la demo: la «Parcela por defecto» (gemelo 3D, árboles, riego, depósito y sensores) se crea sola y
los sensores se mueven en directo. Esta sección es para **volver a empezar de cero** o cargar más histórico:

```bash
# Con la aplicación cerrada: rehace la base de datos con 30 días de lecturas inventadas y crea la Parcela por defecto
python -m demeter.db.reset_demo --si --historico

# Arranca la aplicación (déjala abierta)
reflex run
```

- `reset_demo` **borra la base de datos** que indique `DEMETER_DATABASE_URL` (por defecto `data/demeter.db`) y la deja como
  nueva. Cierra `reflex run` antes de lanzarlo.
- La «Parcela por defecto» sale en el mismo comando (no hace falta la app en marcha ni otro paso). El gemelo 3D necesita
  internet para bajar el relieve; sin conexión se salta ese paso y la finca funciona igual.
- Más detalle en [la finca de demostración](docs/demo/finca-los-cerros.md) y en el [guion de la demo](docs/demo/guion.md).

## De cero a la app con datos (resumen para una demo en directo)

Es el recorrido completo en el orden en que hay que hacerlo, con lo que tarda cada paso. Si ya tienes instalado Python 3.12,
git y un entorno con las dependencias (de otra vez), te saltas lo marcado como «ya instalado»; el resto no se puede omitir
porque un clon nuevo no trae ni base de datos ni interfaz compilada.

| # | Paso | Comando | Tiempo |
|---|---|---|---|
| 1 | Descargar el código | `git clone https://github.com/MarioHernandezDev/demeter.git` y `cd demeter` | segundos |
| 2 | Activar el entorno (ya instalado) | el comando de tu terminal del [paso 2](#instalación-paso-a-paso); si el entorno es nuevo, además `pip install -r requirements.txt` | segundos (con dependencias nuevas, 1-3 min) |
| 3 | Crear la configuración | `cp .env.example .env` (en Windows: `copy .env.example .env`) | segundos |
| 4 | Arrancar la app (**déjala abierta**) | `reflex run` | **2-4 min** la primera vez de un clon nuevo: compila la interfaz (1-3 min) y prepara sola la base de datos, los datos de ejemplo y la «Parcela por defecto» (~1 min) |
| 5 | Opcional | usar otra terminal solo si quieres un simulador distinto (`python -m simulator --rapido --escenario helada --en 3 --dura 10`): el normal ya arranca con la app | — |

**Sobre el `.env`:** `.env.example` ya viene preparado para la demo en local, sin tocar nada: `DEMETER_DEMO=1` (la pantalla de
entrada enseña la cuenta de prueba) y `DEMETER_SIMULADOR=1` (los sensores se mueven solos). Demeter no envía correos: las cuentas nuevas valen al momento y las alertas se ven en
`/alertas` y en el panel. En un servidor real, pon `DEMETER_DEMO=0` (con eso la app no prepara ni simula nada sola). Si cambias el `.env` con la app en marcha, párala y
vuelve a lanzar `reflex run`.

Cuando `reflex run` diga que está listo, abre <http://localhost:3000> y entra con el usuario administrador del seed (usuario y
contraseña en la lista `USERS` de [`demeter/db/seed.py`](demeter/db/seed.py)). Para tener 30 días de lecturas en vez de 7,
rehaz la base de datos con `python -m demeter.db.reset_demo --si --historico` (ver [Ver la demo completa](#ver-la-demo-completa)).

La **Parcela por defecto** es la finca de ejemplo: 9.600 m² de aguacate con gemelo 3D, 222 árboles, dos sectores de riego,
tubería y mangueras, un depósito de 40.000 L y 5 sensores. Está en el grupo «Demo», con las cuentas de prueba. **Una cuenta recién creada no ve ninguna finca** hasta que alguien
la invite a un grupo. Sus datos están en
[`demeter/db/fincas_demo/parcela_por_defecto.json`](demeter/db/fincas_demo/parcela_por_defecto.json). El depósito (la balsa)
lleva un sensor de nivel que indica cómo de lleno está. Si hace falta volver a crearla en una base que ya tiene datos:
`python -m demeter.db.finca_demo` (con la app en marcha).

## Con Docker

```bash
docker compose up --build                       # solo la app: web y API
docker compose --profile simulador up --build   # la app y, además, el simulador de sensores
```

Levanta la web y la API en <http://localhost:3000>. El simulador va aparte (en un *profile*) para que no se mezcle con las
lecturas de la app del móvil; con `--profile simulador` arranca también y manda lecturas en modo rápido (un día en 24 min). La primera vez tarda unos minutos porque compila la
interfaz. Con Docker todo pasa por el puerto 3000; con `reflex run`, la API está en el 8000.

## El simulador de sensores

El simulador manda lecturas inventadas, pero con sentido (ciclos de día y noche, lluvia, riegos), a los sensores del seed a
través de la API, igual que lo haría un sensor de verdad. La API tiene que estar en marcha.

```bash
python -m simulator                  # una ronda por minuto, en tiempo real
python -m simulator --rapido         # para la demo: un día simulado cada 24 minutos
python -m simulator --sensores t001,h001 --rondas 10
```

| Opción | Qué hace |
|---|---|
| `--rapido` | Atajo para la demo: `--intervalo 2 --velocidad 60` |
| `--intervalo` y `--velocidad` | Segundos entre rondas y tiempo simulado por cada segundo real |
| `--sensores` y `--excluir` | Solo estos sensores, o todos menos estos (códigos o nombre de finca) |
| `--rondas` | Cuántas rondas mandar; 0 es sin fin |
| `--semilla` | Para que la simulación salga igual cada vez |
| `--api-url` | Dirección de la API (también `DEMETER_API_URL`) |
| `--escenario`, `--en`, `--dura`, `--finca` | Provoca una crisis: `helada`, `ola_calor`, `fallo_riego` o `sequia` |

Por ejemplo, una helada que empieza a los 3 minutos y dura 10 en la finca de la costa:

```bash
python -m simulator --rapido --escenario helada --en 3 --dura 10 --finca costa
```

### Sensores de una parcela creada en vivo

El simulador de arriba solo mueve los sensores del seed. Para una parcela nueva (por ejemplo, la que creas en la demo con el
editor del mapa y el 3D), usa este otro comando con el **código de cada sensor nuevo**. La app asigna el código al crearlo
(`h005`, `t006`...) y lo ves en el panel de la parcela; la letra indica el tipo: `t` temperatura, `h` humedad del suelo,
`l` luminosidad, `a` humedad ambiente, `d` nivel del depósito y `p` pH del suelo.
Todos los sensores simulados mandan además su **batería** (entre el 70 y el 100 % al empezar, y va bajando con el tiempo simulado).

```bash
python -m simulator.nuevos h005 t006 --rapido
python -m simulator.nuevos d007:nivel_deposito       # si la letra no basta, el tipo se escribe tras los dos puntos
```

- Necesita `reflex run` en marcha y el entorno activado, igual que el otro simulador. Se para con `Ctrl+C`.
- Si el código no existe en la base de datos, avisa y deja de simularlo: crea antes el sensor en la parcela.
- Admite las mismas opciones de velocidad (`--rapido`, `--intervalo`, `--velocidad`), `--rondas`, `--semilla`, `--api-url` y
  `--api-key`.

La clave con la que el simulador se identifica ante la API es la de `DEMETER_INGEST_KEY` (ver
[Configuración](#configuración)). Los escenarios están explicados en [docs/simulador-escenarios.md](docs/simulador-escenarios.md).

## La API: ejemplos con curl

La API se documenta sola en <http://localhost:8000/docs> (con `reflex run`) y su contrato está en
[docs/api-contrato.md](docs/api-contrato.md). Estos ejemplos están probados contra la API en local.

**Dos formas de identificarse:**

- Los usuarios entran con **usuario y contraseña** y reciben un token (`Authorization: Bearer ...`).
- Los sensores mandan lecturas con la **clave de ingesta** en la cabecera `X-API-Key`.

En Windows PowerShell, escribe `curl.exe` en vez de `curl` (el segundo es otro programa).

```bash
API=http://localhost:8000/api
```

### Comprobar que funciona

```bash
curl $API/health
# {"status":"ok","version":"..."}
```

### Entrar y guardar el token

```bash
curl -X POST $API/auth/login -H "Content-Type: application/json" \
     -d '{"username":"<usuario>","password":"<contraseña>"}'
# {"access_token":"...","token_type":"bearer","user":{...}}

TOKEN="<el access_token de la respuesta>"
curl $API/auth/me -H "Authorization: Bearer $TOKEN"
```

### Fincas y sensores

```bash
curl $API/parcels -H "Authorization: Bearer $TOKEN"                    # lista de fincas
curl $API/parcels/1 -H "Authorization: Bearer $TOKEN"                  # una finca
curl $API/parcels/1/sensors -H "Authorization: Bearer $TOKEN"          # sus sensores
curl "$API/sensors/t001/data?limit=5" -H "Authorization: Bearer $TOKEN"   # últimas lecturas de un sensor
curl $API/sensors/t001/history -H "Authorization: Bearer $TOKEN"       # histórico agrupado, con umbrales
curl $API/parcels/1/export.csv -H "Authorization: Bearer $TOKEN"       # todas las lecturas en CSV
```

### Mandar una lectura (como un sensor)

```bash
curl -X POST $API/sensors/t001/data \
     -H "X-API-Key: $DEMETER_INGEST_KEY" -H "Content-Type: application/json" \
     -d '{"value": 21.5}'
# {"sensor_id":"t001","timestamp":"...","stored":true,"duplicate":false}
```

`DEMETER_INGEST_KEY` es la clave de tu `.env`. Sin la cabecera, o con una clave equivocada, la API responde 401. El campo
opcional `timestamp` permite mandar la hora de la lectura. Para mandar muchas de golpe, `POST /sensors/{id}/data/batch`.

### Alertas, riego y cultivos

```bash
curl $API/alerts -H "Authorization: Bearer $TOKEN"                     # alertas abiertas y cerradas
curl $API/parcels/1/irrigation -H "Authorization: Bearer $TOKEN"       # consejo de riego de la finca
curl $API/parcels/1/weather -H "Authorization: Bearer $TOKEN"          # previsión del tiempo (necesita internet)
curl $API/crops -H "Authorization: Bearer $TOKEN"                      # catálogo de cultivos
curl $API/crops/1 -H "Authorization: Bearer $TOKEN"                    # un cultivo con sus márgenes de aviso
curl $API/dashboard -H "Authorization: Bearer $TOKEN"                  # resumen del panel
```

### Escribir datos (técnico o administrador)

```bash
curl -X POST $API/parcels/1/tasks -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
     -d '{"title":"Revisar el goteo","due_on":"2026-12-10"}'
# {"id":1,"parcel_id":1,"title":"Revisar el goteo","due_on":"2026-12-10","done":false}
```

La API tiene más de 80 rutas (zonas, árboles, depósitos, plantaciones, riegos, costes, usuarios, gemelo...). Todas están en
`/docs`, con su esquema y un botón para probarlas.

## Configuración

Todo se configura con variables de entorno, en el fichero `.env` (parte de [`.env.example`](.env.example), que explica cada
una). Las principales:

| Variable | Para qué sirve |
|---|---|
| `DEMETER_DATABASE_URL` | Dónde está la base de datos. Por defecto, `sqlite:///data/demeter.db` |
| `DEMETER_INGEST_KEY` | Clave que mandan los sensores y el simulador en `X-API-Key` |
| `DEMETER_JWT_SECRET` | Secreto que firma los tokens de sesión |
| `DEMETER_PUBLIC_URL` | Dirección pública de la web (va en el enlace de las invitaciones a un grupo) |
| `DEMETER_REGISTRATION` | `1` registro abierto, `0` solo un administrador crea cuentas |
| `DEMETER_GOOGLE_CLIENT_ID` | Entrar con Google (opcional) |
| `DEMETER_DEMO` | Modo demo: la entrada enseña la cuenta de prueba y, con la base de datos vacía, `reflex run` la prepara sola (datos de ejemplo y «Parcela por defecto»). Apagado por defecto; en un servidor, déjalo a 0 |
| `DEMETER_SIMULADOR` | Con `1` (y el modo demo encendido), `reflex run` lanza también los sensores simulados en modo rápido |
| `DEMETER_MOVIL` | Con `1` (y el modo demo encendido), `reflex run` sirve también la app del móvil de sensores en el puerto 8080 |

> **Importante en un servidor:** los valores de ejemplo del `.env` son solo para local. Antes de publicar la app, cambia
> `DEMETER_INGEST_KEY` y `DEMETER_JWT_SECRET` por valores largos y aleatorios, y no subas nunca tu `.env` a git.
> Para generar un secreto: `python -c "import secrets; print(secrets.token_urlsafe(48))"`.

La guía para ponerla en un servidor está en [docs/despliegue.md](docs/despliegue.md).

## Pruebas

```bash
pip install ruff
ruff check .                                   # estilo y errores, lo mismo que corre el CI
python -m pytest -q                            # toda la batería (unos 5 minutos)
for f in tests/js/*.mjs; do node "$f"; done    # pruebas de JavaScript (necesitan Node)
```

El CI de GitHub corre `ruff` y `pytest` en Linux y en Windows en cada Pull Request ([cómo funciona](docs/ci.md)).

## Estructura del proyecto

```
demeter/
├── demeter/
│   ├── api/          API REST y WebSocket (FastAPI)
│   ├── db/           Repositorio, datos de ejemplo, reset_demo y finca_demo
│   ├── models/       Tablas de la base de datos (SQLModel)
│   ├── services/     Motor de alertas, riego, clima
│   ├── gemelo/       Motor del gemelo digital 3D
│   ├── pages/        Páginas de la interfaz
│   ├── components/   Componentes de la interfaz
│   └── state/        Estado de las páginas (Reflex)
├── alembic/          Migraciones de la base de datos
├── simulator/        Simulador de sensores y generador de histórico
├── movil/            App web del móvil que manda lecturas
├── apk/              La misma app empaquetada para Android
├── despliegue/       Ficheros para poner la app en un servidor
├── docs/             Documentación
└── tests/            Pruebas automáticas
```

## Documentación

| Documento | Qué cuenta |
|---|---|
| [Primeros pasos](docs/primeros-pasos.md) | Montar el proyecto y ponerlo al día tras bajar cambios |
| [Arquitectura](docs/arquitectura.md) | Cómo encajan las piezas |
| [Contrato de la API](docs/api-contrato.md) | Rutas, entradas y salidas |
| [Modelo de datos](docs/modelo-datos.md) | Tablas y decisiones de diseño |
| [Catálogo de cultivos](docs/catalogo-cultivos.md) | Los 101 cultivos, su ficha y sus márgenes de aviso |
| [Alertas](docs/alertas-contrato.md) | Cómo se abren y se cierran |
| [Simulador y escenarios](docs/simulador-escenarios.md) | Provocar crisis en directo |
| [Demo](docs/demo/README.md) | Guion, plan B y finca de demostración |
| [App del móvil](movil/README.md) y [APK](apk/README.md) | Mandar lecturas desde el móvil |
| [Despliegue](docs/despliegue.md) | Ponerla en un servidor |

## Equipo y licencia

Equipo **Agrotech 2026**, con el reparto de trabajo de [`.github/CODEOWNERS`](.github/CODEOWNERS):

<table align="center">
  <tr>
    <td align="center"><a href="https://github.com/AlejandroSD2006"><img src="https://github.com/AlejandroSD2006.png?size=96" width="96" alt="AlejandroSD2006"><br><sub><b>@AlejandroSD2006</b></sub></a><br>API y arquitectura</td>
    <td align="center"><a href="https://github.com/DavidMC-35"><img src="https://github.com/DavidMC-35.png?size=96" width="96" alt="DavidMC-35"><br><sub><b>@DavidMC-35</b></sub></a><br>Base de datos, simulador y README</td>
    <td align="center"><a href="https://github.com/N13T4C0"><img src="https://github.com/N13T4C0.png?size=96" width="96" alt="N13T4C0"><br><sub><b>@N13T4C0</b></sub></a><br>Interfaz y presentación</td>
    <td align="center"><a href="https://github.com/mlunlop"><img src="https://github.com/mlunlop.png?size=96" width="96" alt="mlunlop"><br><sub><b>@mlunlop</b></sub></a><br>Alertas, dashboard y calidad</td>
    <td align="center"><a href="https://github.com/MarioHernandezDev"><img src="https://github.com/MarioHernandezDev.png?size=96" width="96" alt="MarioHernandezDev"><br><sub><b>@MarioHernandezDev</b></sub></a><br>Repositorio, CI, Docker e insights</td>
  </tr>
</table>

Software libre bajo la licencia **GNU GPL v3**. Ver [LICENSE](LICENSE).

> Los datos de la demo (lecturas, fincas y cultivos) son inventados o de ejemplo, y los márgenes del catálogo de cultivos son
> orientativos. No sustituyen el consejo de un técnico agrícola.

<div align="center">

<img src="assets/login/img/demetreo-4.webp" alt="Demetreo saltando de alegría" height="110">

*Hecho con 🥑 para el II Reto Agrotech Startup.*

</div>
