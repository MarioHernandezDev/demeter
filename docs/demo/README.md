# Demo de Demeter

| Documento | Para qué |
|---|---|
| [guion.md](guion.md) | Qué se enseña y qué se dice, minuto a minuto, y respuestas a preguntas típicas del jurado |
| [plan-b.md](plan-b.md) | Qué hacer si algo falla: Docker sin internet, segundo portátil y vídeo de respaldo |
| [ensayo-red.md](ensayo-red.md) | Montar la demo con la app del móvil mandando lecturas al portátil: punto de acceso, clave de ingesta, cortafuegos y lista del ensayo |

Arranque rápido de la demo completa (app + base de datos + simulador):

```bash
docker compose up --build
```

Usuarios de prueba: `admin`, `tecnico` y `lector` (contraseña de la demo en el seed).
