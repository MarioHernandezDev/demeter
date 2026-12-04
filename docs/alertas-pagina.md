# Página de Alertas (`/alertas`, issue #172)

Sustituye a la maqueta del prototipo, que enseñaba siempre las mismas seis alertas de noviembre.
Ahora todo sale de la API y se actualiza solo cada 30 segundos.

## Qué ve el usuario, de arriba abajo

| Bloque | Qué hace | Por qué así |
|---|---|---|
| **Cabecera** | Qué es una alerta en una frase y el atajo «Cambiar márgenes» (a Ajustes) | Lo primero que pregunta quien llega es «¿por qué ha saltado?» y «¿cómo lo cambio?» |
| **Tres cifras** | Sin ver · Activas ahora · En total. **Son botones**: pulsar una filtra la lista | Una cifra que no se puede pulsar obliga a buscar el filtro aparte |
| **Filtros** | Estado (Sin ver, Activas, Resueltas, Todas), finca y tipo. «Quitar filtros» y «Marcar todas como vistas» | Se abre en «Sin ver»: lo pendiente primero |
| **Lista por días** | «Hoy», «Ayer», «lunes 30 de noviembre»… de lo más reciente a lo más antiguo | Así se ve de un vistazo si algo se repite |
| **Cada alerta** | Qué le pasa al sensor («Humedad del suelo por debajo del mínimo»), dónde, el valor frente a su margen y cuánto hace | Frases, no códigos (`LOW`, `h001`): el código va al final por si lo pide el técnico |
| **Acciones** | «Marcar como vista», «¿Qué hago?» (pasos de la guía de Demetreo) y «Ver en el panel» (abre ese sensor) | Cada alerta lleva a la acción, no solo informa |

## Dos cosas distintas que antes se mezclaban

- **Activa / Resuelta**: lo decide el sistema. Una alerta se resuelve sola cuando el sensor vuelve a su margen.
- **Sin ver / Vista**: lo decide la persona. Marcarla como vista **no arregla nada**: solo dice «ya lo sé».

Cada alerta enseña las dos con su chip (texto y color, nunca solo color).

## Permisos

Marcar como vista lo pueden hacer **técnico y administrador** (la API responde 403 al lector). El lector
ve una nota que lo explica en vez de botones que fallarían.

## Accesibilidad

- Todo son botones y enlaces de verdad: se usa entero con el teclado y el foco se ve.
- Cada alerta tiene una etiqueta completa para el lector de pantalla: «Humedad del suelo por debajo del
  mínimo, Bancal 3, activa, sin ver, hace 9 min».
- Los filtros dicen cuál está puesto (`aria-pressed`) y «¿Qué hago?» si está abierto (`aria-expanded`).
- Tras marcar una alerta, el cambio se anuncia en una región `aria-live`.
- Objetivos táctiles de 44 px, estado indicado con texto además de color y movimiento reducido respetado.
- En el móvil las cifras siguen en una fila y los filtros de estado pasan a una rejilla de 2×2.

## Datos y código

| Pieza | Fichero |
|---|---|
| Página | `demeter/pages/alertas.py` |
| Estado (pide a la API, filtra y marca) | `demeter/state/alertas_state.py` |
| Textos, filtros y grupos (funciones puras) | `demeter/state/alertas_vista.py` |
| Estilos (prefijo `.avs-`, porque `.al` ya es del CSS del prototipo) | `assets/alertas/alertas.css` |
| Pruebas | `tests/test_alertas_vista.py`, `tests/test_alertas_pagina.py` |

Endpoints que usa: `GET /api/parcels`, `GET /api/parcels/{id}/sensors`, `GET /api/alerts?limit=200`,
`PATCH /api/alerts/{id}` y `POST /api/alerts/ack-all?parcel_id=…`. `?finca=ID` en la dirección abre la página
ya filtrada por esa finca.
