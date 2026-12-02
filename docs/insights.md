# Página de Insights (E7, issue #6 · idea #58)

`/insights?parcela=ID` (en la barra, «Insights»; en el móvil se llega desde el panel). Junta en
una pantalla todo lo que Demeter **calcula** de una parcela, de lo más urgente a lo más «de oficina»:

| Bloque | Qué enseña | De dónde sale |
|---|---|---|
| **Riego de hoy** | Regar, esperar o no regar (va a llover), el porqué (humedad, lluvia, depósitos) y el horario por zonas | `GET /api/parcels/{id}/irrigation` (E5) |
| **Próximas 24 horas** | Una gráfica por sensor: lo más probable, el margen de error y sus límites; avisa si va a salirse y a qué hora, o si ya está fuera | `GET /api/sensors/{id}/prediction` (E4) |
| **Sensores de suelo** | Qué parte de la finca vigilan y cuántos harían falta | `GET /api/parcels/{id}/sensor-placement` (idea #57) |
| **Economía** | Ingresos, gastos (el agua aparte) y saldo por periodo; desglose por categoría y lista de movimientos | `GET /api/parcels/{id}/transactions` (idea #58) |
| **Pregúntale a Demetreo** | Chatbot de árbol de decisiones con datos reales de la finca | `demeter/services/chatbot.py` |

Arriba: selector de parcela, «Ver panel» y **Descargar lecturas** (CSV o «Para Excel», la última
semana; ver [exportacion.md](exportacion.md)).

**Apuntar movimientos**: «+ Apuntar» en Economía (solo técnico y administrador, como exige la API)
guarda un gasto o un ingreso con su categoría, importe, fecha y concepto.

## Dónde está el código

| Pieza | Fichero |
|---|---|
| Página | `demeter/pages/insights.py` |
| Estado (pide a la API) | `demeter/state/insights_state.py` |
| Textos y gráficas (funciones puras) | `demeter/state/insights_vista.py` |
| Estilos | `assets/app/insights.css` |
| Pruebas | `tests/test_insights_vista.py` |
