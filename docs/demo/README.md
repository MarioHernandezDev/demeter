# Demo de Demeter

| Documento | Para qué |
|---|---|
| [guion.md](guion.md) | Qué se enseña y qué se dice, minuto a minuto, y respuestas a preguntas típicas del jurado |
| [plan-b.md](plan-b.md) | Qué hacer si algo falla: Docker sin internet, segundo portátil y vídeo de respaldo |
| [finca-los-cerros.md](finca-los-cerros.md) | Una finca de demostración completa (gemelo 3D, árboles, riego, sensores y 30 días de lecturas) que se recrea con un comando, para usarla con la app del móvil |
| [ensayo-red.md](ensayo-red.md) | Montar la demo con la app del móvil mandando lecturas al portátil: punto de acceso, clave de ingesta, cortafuegos y lista del ensayo |

Arranque rápido de la demo completa (app + base de datos + simulador):

```bash
docker compose --profile simulador up --build   # sin «--profile simulador», solo la app (para usar el móvil)
```

Usuarios de prueba: `admin`, `tecnico` y `lector` (contraseña de la demo en el seed).
