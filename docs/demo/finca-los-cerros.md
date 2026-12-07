# Finca Los Cerros: una finca de demostración completa

Una finca hecha con el editor de fincas, guardada como datos para recrearla en **cualquier servidor** con un comando. Sirve
para enseñar la app entera con una finca que tiene de todo, y para que la app del móvil ([`movil/`](../../movil/README.md))
tenga unos sensores a los que mandar lecturas con sentido.

| Qué | Cuánto |
|---|---|
| Finca | Salobreña, aguacate, **9.600 m²** (120 × 80 m con 15° de giro), agua de depósito |
| Gemelo 3D | Con el relieve del IGN y la ortofoto |
| Árboles | **222** aguacates (231 por hectárea), puestos donde están en la ortofoto |
| Sectores de riego | **2** (norte y sur, de unos 4.000 m² cada uno) |
| Riego | Una **tubería principal** desde la balsa y **6 mangueras laterales** de goteo siguiendo las filas |
| Balsa | **40.000 L**, con su sensor de nivel |
| Sensores | `h004` y `h005` (humedad del suelo, uno por sector), `t004` (temperatura), `a004` (humedad ambiente) y `d004` (nivel de la balsa) |
| Lecturas | **30 días**, una por minuto, con los mismos modelos del simulador (ciclos de día y noche, lluvia, riegos) y siempre dentro de umbrales |

## Crearla

**Sale sola** al desplegar: `python -m demeter.db.reset_demo --si --historico 7` la crea con el resto de la app (con la API
en el mismo proceso, sin la app en marcha). Lo que sigue es para crearla a mano en una base que ya tiene datos, con
Demeter en marcha (`reflex run`, o Docker) y desde la raíz del repositorio:

```bash
python -m demeter.db.finca_demo                                    # con reflex run (API en el 8000)
python -m demeter.db.finca_demo --api http://localhost:3000        # con Docker
python -m demeter.db.finca_demo --api https://demeter.ejemplo.org  # contra otro servidor
```

Pide la contraseña de un usuario **técnico o administrador** (`--usuario`, por defecto `admin`; o `DEMETER_ADMIN_PASSWORD`)
y usa la clave de ingesta para el histórico (`--clave-ingesta` o `DEMETER_INGEST_KEY`; por defecto, la de la demo). Tarda unos
**dos minutos** por las 216.000 lecturas; `--sin-historico` lo deja en segundos, `--dias 7` lo acorta.

Habla con la **API**, igual que el editor y la app del móvil, no con la base de datos. Por eso vale contra el portátil, contra
Docker o contra el servidor del instituto, y pasa por las mismas comprobaciones.

- **No duplica:** si ya hay una finca activa con ese nombre, no hace nada.
- **Si falla a medias**, la deja de baja (con un administrador) para poder repetirlo.
- **`reset_demo` la borra** junto con toda la base de datos y la vuelve a crear.
- **El gemelo 3D** necesita internet (el relieve del IGN). Sin internet se salta ese paso y la finca funciona igual; se genera
  después al abrir «Editar gemelo» en el panel de la finca. `--sin-gemelo` lo omite a propósito.
- Sus sensores **no los emite el simulador** (solo emite los del seed): los alimenta la app del móvil. Sin eso, a los 10 minutos
  sin lecturas saltaría `OFFLINE` (si la vigilancia está activa).

## Con la app del móvil

La app descubre sola la finca (`GET /api/ingest/sensors`): elige **Finca Los Cerros** en el selector y manda a sus cinco
sensores, o elige «Todas las fincas». Con el modo automático, una lectura por segundo y sensor.

## Si quieres cambiarla

Los datos están en `demeter/db/fincas_demo/los_cerros.json` (contorno, sectores, árboles, tuberías, sensores y balsa) y el
cargador en `demeter/db/finca_demo.py`. Cambiar el JSON y volver a lanzarlo, en una base nueva, la deja distinta. La prueba
`tests/test_finca_demo.py` comprueba que todo cae dentro de la finca.
