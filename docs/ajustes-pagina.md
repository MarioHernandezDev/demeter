# Página de Ajustes: márgenes de los sensores (`/ajustes`, issue #172)

La pantalla ya funcionaba con datos reales (C5, #32). Esta revisión la hace **más fácil de entender y
de usar**, con el mismo diseño que Alertas y Parcelas.

## Qué ha cambiado y por qué

| Antes | Ahora | Por qué |
|---|---|---|
| «Mi cuenta», «Usuarios» y «API» eran pastillas sueltas a la derecha | **Secciones de Ajustes** como pestañas, con la actual marcada | Se ve dónde estás y qué más hay en Ajustes |
| Había que saber qué es un margen | **«¿Cómo funciona?»** plegable en tres pasos: elige finca, ajusta, guarda | Lo entiende quien entra por primera vez |
| Todos los sensores seguidos, en orden de tipo | **Lo que necesita atención arriba** (fuera de margen, luego sin señal), con **filtro** (Todos · Necesitan atención · En margen, con su número) y **buscador** por nombre o código | Con muchas fincas y sensores, lo urgente no se pierde |
| Había que inventarse los números | **«Usar recomendado (8 – 35 ºC)»**: pone el margen de partida del tipo de sensor; luego se pulsa Guardar | Un punto de partida razonable con un clic |
| «Guardar» gris sin explicación | Una **pista** bajo los botones: «Cambia el mínimo o el máximo y pulsa Guardar», «Corrige el valor marcado…» o «Tienes cambios sin guardar» | Un botón desactivado siempre dice por qué |
| Los cambios sin guardar se perdían al irse | **Barra fija abajo** «Tienes cambios sin guardar en N sensores» con **Guardar todo** y **Descartar**, y **aviso del navegador** al salir con cambios | No se pierde trabajo y no hay que buscar tarjeta a tarjeta |
| Botones de 40 px | **44 px** (el mínimo cómodo para el dedo) | Accesibilidad táctil |

Lo que ya estaba bien se mantiene: la barra del margen arrastrable (también con el teclado), la frase de
cuántas lecturas de la semana habrían quedado fuera, el «Restablecer», los permisos (solo técnico y
administrador cambian márgenes) y el modo oscuro.

## Márgenes recomendados

Son los mismos con los que nace cada sensor en el seed (`THRESHOLDS` en `demeter/db/seed.py`). Una prueba
(`tests/test_ajustes_ayudas.py`) avisa si alguien cambia uno y no el otro.

| Tipo | Recomendado |
|---|---|
| Temperatura | 8 – 35 ºC |
| Humedad del suelo | 25 – 60 % |
| Humedad del aire | 30 – 85 % |
| Luminosidad | hasta 100 klx |
| Nivel del depósito | desde 20 % |

## Accesibilidad

- Navegación de secciones con `aria-current`, filtros con `aria-pressed` y buscador con su etiqueta.
- La pista y la barra de cambios pendientes se anuncian al lector de pantalla (`role="status"`).
- Todo se hace con teclado; el foco se ve; objetivos táctiles de 44 px; movimiento reducido respetado.

## Código

| Pieza | Fichero |
|---|---|
| Página | `demeter/pages/ajustes.py` |
| Estado | `demeter/state/ajustes.py` (filtro, búsqueda, pendientes, «Guardar todo», «Descartar», «Usar recomendado») |
| Textos y cálculos (funciones puras) | `demeter/state/ajustes_vista.py` (`RECOMENDADO`, `filtrar`, `pista`, `frase_pendientes`) |
| Estilos y arrastre | `assets/ajustes/ajustes.css` (bloque 9), `assets/ajustes/ajustes.js` (aviso al salir) |
| Pruebas | `tests/test_ajustes.py`, `tests/test_ajustes_ayudas.py` |
