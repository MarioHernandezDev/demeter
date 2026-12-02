# «Pregúntale a Demetreo»: chatbot de árbol de decisiones

Está al final de la página de **Insights**. No es una inteligencia artificial: Demetreo pregunta y
el usuario **responde con botones**. Cada botón lleva a otro punto del árbol, así que nunca hay
preguntas que no entienda ni respuestas inventadas, y se puede probar entero.

## Qué sabe responder

| Desde el inicio | Qué hace |
|---|---|
| ¿Riego hoy? | El consejo de riego real de la finca, el porqué y el agua que queda |
| Me ha saltado un aviso | Qué hacer ante tierra seca o encharcada, calor, helada, humedad, depósito bajo o sensor sin señal (los mismos consejos que la guía de Parcelas), o qué avisos hay ahora |
| ¿Qué va a pasar mañana? | Qué sensores se van a salir de sus límites en 24 h, según la predicción |
| ¿Cómo va el dinero? | Ingresos, gastos y saldo de la finca |
| ¿Cómo se usa la app? | Dónde se hace cada cosa (mapa, límites, programar riego, apuntar gastos, descargar datos) con enlace directo |

Las respuestas con datos reales usan la parcela que está abierta en Insights.

## Cómo añadir una pregunta

1. Añade un nodo en `ARBOL` (`demeter/services/chatbot.py`): texto de Demetreo, opciones
   `(etiqueta, destino)` y, si hace falta, `enlace` a una pantalla o `dato` real.
2. Añade una opción que lleve a él desde otro nodo.
3. `pytest tests/test_chatbot.py`: falla si queda algún enlace roto, un callejón sin salida o un
   nodo al que no se puede llegar.

| Pieza | Fichero |
|---|---|
| Árbol y frases con datos | `demeter/services/chatbot.py` |
| Estado de la conversación | `demeter/state/chatbot_state.py` |
| Caja del chat | `demeter/components/chatbot.py` (estilos en `assets/app/insights.css`) |
| Pruebas | `tests/test_chatbot.py` |
