# Pendientes (revisión del 7/12)

Cada fase es un PR. Se marca `[x]` al fusionarse en main.

## Fase 1 — Borrar parcela
- [x] Traer `feature/borrar-parcela` (commit ab03892, DELETE `/api/parcels/{id}` + botón con confirmación) a main; tiene conflictos con main.
- [ ] Decidir: ¿se conservan lecturas y alertas históricas al borrar? (hoy: lo que haga `repositorio.py` de la rama).
- [x] Evento WebSocket `deleted` al borrar; el panel abierto vuelve a Parcelas con un aviso.
- [ ] Probar el diálogo en móvil.

## Fase 2 — Crear parcela
- [x] Poder borrar las líneas dibujadas (deshacer / borrar vértice).
- [x] Si falla al crear («hay un tree fuera de la parcela») no quedarse atascado: mostrar el error y dejar volver a editar.

## Fase 3 — Zoom con la rueda en el 3D
- [x] `assets/gemelo/vista3d.jsx`: revisar `OrbitControls` (zoom con rueda) — caso que contó David.

## Fase 4 — Datos y rendimiento
- [x] #177 Resumen de 24 h (mín/media/máx) en «Datos de la finca».
- [ ] #225 Primera carga lenta del panel, y su parte de #229.

## Fase 5 — Riego y detección
- [x] Litros por árbol para el riego y el simulador.
- [x] Detección de árboles en segundo plano: `job_id`, `GET /api/gemelo/trabajos/{id}` y progreso por WebSocket (`…/ws`).

## Fase 6 — Gemelo digital
- [x] Fase 5 del gemelo: consentimiento, `POST /ejemplos`, versiones del modelo y correcciones por hectárea.
- [ ] Fase 6 del gemelo: móvil, modo oscuro, accesibilidad y rendimiento (revisión en móvil real y Lighthouse).
- [ ] Decisión 7 del plan: qué hacer con `demo/gemelo/`.

## Fase 7 — Entrega (sin código)
- [x] Comprobar los READMEs (`README.md`, `apk/`, `movil/`, `alembic/`): rutas, comandos, opciones y cifras del seed cuadran con el código (7/12).
- [ ] Decidir quién manda el enlace de la entrega.

## Ya en el código (solo confirmar)
- [ ] Detectar árboles: botón «Detectar en la ortofoto» (`demeter/pages/parcela_nueva.py:638`).
- [ ] Zona de árboles a clics en la capa Zonas.
- [ ] Botón «Atrás» en el asistente de crear parcela.
