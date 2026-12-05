# Plan: barra de navegación nueva

Rama `feature/nav-logo`. Una fase, un commit (o pocos). Se marca `[x]` al cerrar cada una.

## Fase 1 — Logo según el modo `[x]`
- Fuera el circulito; logo negro en modo claro, blanco en oscuro (`assets/marca/logo-{negro,blanco}.png`).
- `components/layout.py::_marca` pinta los dos y el CSS enseña el que toca.

## Fase 2 — Barra sin Panel ni Parcelas `[x]`
- `SECCIONES` solo con Alertas (campana) y Ajustes (engranaje), como iconos.

## Fase 3 — Parcelas es la vista principal `[x]`
- Tras entrar (`HOME_AFTER_LOGIN`) y desde «Ver el panel» de la portada se va a `/parcelas`.
- `/dashboard` sin `?parcela=` redirige a `/parcelas`: al panel solo se entra eligiendo parcela.
- Los enlaces del chatbot al panel sin finca elegida llevan a `/parcelas`.

## Fase 4 — Repaso `[ ]`
- Enlace «Gemelo» de la portada (`ANCLAS_PORTADA`): hoy cae en `/parcelas` por la redirección; decidir si se queda o se quita.
- Probar a mano: login → parcelas → abrir panel → volver; modo claro/oscuro; móvil.
