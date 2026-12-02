# Integración continua (E2, issue #2)

Cada Pull Request y cada push a `main` lanzan el workflow `.github/workflows/ci.yml` en GitHub
Actions. Se ve en la pestaña **Checks** de la PR y en **Actions** del repositorio.

| Trabajo | Qué comprueba | Cómo lanzarlo en local |
|---|---|---|
| `ruff` | Errores que rompen el programa: sintaxis, nombres sin definir, etc. (reglas en `ruff.toml`) | `ruff check .` |
| `pytest (ubuntu-latest)` | Toda la batería de pruebas en Linux | `pytest` |
| `pytest (windows-latest)` | La misma batería en Windows (fallos como el de `tzdata`) | `pytest` |

## Reglas del equipo

- **No se mergea una PR con el CI en rojo.** Si falla, se abre el detalle del trabajo en rojo,
  se arregla en la misma rama y se vuelve a subir; el CI se relanza solo.
- Antes de abrir la PR: `ruff check .` y `pytest` en local.
- Si una prueba falla solo a veces (depende de la hora o del orden), se arregla la prueba, no se
  relanza el CI hasta que salga verde.

## Ampliar ruff

Hoy `ruff.toml` solo activa los errores graves (`E9`, `F63`, `F7`, `F82`) para no obligar a
reformatear todo el código de golpe. Para endurecerlo se añade una regla cada vez a `select`
(por ejemplo `F401`, imports sin usar), se arregla lo que salga en la misma PR y se sube.
