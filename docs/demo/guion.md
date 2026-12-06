# Guion de la demo para el jurado (ET, issue #10)

**Duración:** 8 minutos de demo + 2 de preguntas. **Quién:** uno habla y conduce, otro lleva el
teclado (y tiene el plan B listo). **Dónde:** pantalla en 1920×1080, navegador a pantalla completa,
modo claro (se ve mejor en proyector), sesión ya iniciada como `admin`.

> Idea que debe quedarse el jurado: **Demeter no solo enseña datos, le dice al agricultor qué hacer
> hoy**, y lo hace con los datos reales de su finca en la Costa Tropical.

## Antes de empezar (T−15 min)

- [ ] `docker compose up` o `reflex run` arrancado **y el simulador en marcha** (`docker compose --profile simulador up` o `python -m simulator --rapido`).
- [ ] Abiertas, en este orden, las pestañas: portada `/`, `/parcelas`, `/dashboard?parcela=1`, `/alertas`.
- [ ] Sesión iniciada como `admin` (contraseña de la demo) y comprobado que «En vivo» parpadea en Parcelas.
- [ ] Volumen del portátil activado (Demetreo habla) y notificaciones del sistema desactivadas.
- [ ] El vídeo de respaldo abierto en otra ventana (ver [plan-b.md](plan-b.md)).

## Minuto a minuto

| Min | Pantalla | Qué se hace | Qué se dice (idea, no leer) |
|---|---|---|---|
| 0:00 | Portada `/` | Bajar despacio: Sierra Nevada, la niebla, el bancal que se dibuja, la cabina de los cuatro mundos | «En la Costa Tropical se riega en bancales, con agua escasa. Demeter es el gemelo digital de esas fincas.» |
| 1:00 | `/parcelas` | El mapa con las tres fincas; capa «Humedad del suelo»; mover la franja de 24 h hacia atrás («viaje en el tiempo») | «Cada finca, cada sensor, en vivo. Y podemos ver cómo estaba hace horas.» |
| 2:00 | `/parcelas` | «Demetreo, enséñame los avisos»: dejar que lea un paso en voz alta y pulsar «Hecho, siguiente» | «Demetreo recorre las fincas por urgencia y explica qué hacer, paso a paso.» |
| 3:00 | Panel `/dashboard?parcela=1` | Gemelo 3D con los sensores flotando; elegir el de humedad del suelo; gráfica 24 h con la predicción | «Aquí está la finca en 3D. La línea discontinua es lo que creemos que va a pasar en las próximas 24 horas.» |
| 4:00 | Panel, tarjeta de riego | Mover los minutos, ver litros y humedad estimada; «Programar riego» | «El consejo no es "riega": son litros, zonas y la hora más fresca, sin gastar más agua de la que hay.» |
| 5:00 | Panel, «Datos de la finca» (bajo el gemelo) | Riel lateral: Riego (el porqué y las zonas) → Sensores (cobertura y 24 h) → Economía con el agua aparte | «Todo lo que Demeter calcula, en una pantalla: riego, predicción, dónde poner sensores y cuánto cuesta el agua.» |
| 6:00 | Panel, botón de Demetreo (abajo a la derecha) | «Pregúntale a Demetreo» → «¿Riego hoy?» → «¿Por qué?» → «Me ha saltado un aviso» → «La tierra está seca» | «Un asistente sin IA: un árbol de decisiones con los datos reales. Siempre responde algo útil y nunca se inventa nada.» |
| 7:00 | Simulador / alerta | Si el simulador ha provocado una alerta, Demetreo se asoma abajo con «¿Qué hago?»; si no, enseñar `/alertas` | «Cuando algo se sale de margen, lo sabes al momento, estés en la pantalla que estés.» |
| 7:30 | `/docs` y GitHub | Enseñar la API documentada y la pestaña Actions en verde | «Todo es API abierta, probada con más de 1.700 tests en Linux y Windows en cada cambio.» |
| 8:00 | — | Cierre | «Demeter: menos agua, menos sustos, decisiones con datos. Gracias.» |

## Preguntas que pueden hacer (y la respuesta corta)

| Pregunta | Respuesta |
|---|---|
| ¿Los datos son reales? | Los sensores de la demo los simula `simulator/` con ciclos de día y noche; el clima y el relieve son reales (Open-Meteo e IGN). Con una placa de verdad basta mandar a `POST /api/sensors/{id}/data`. |
| ¿Cómo predice? | Dos modelos explicables: lo que pasó ayer a esa hora (temperatura, luz) y la tendencia de las últimas 6 h (suelo, depósitos), con margen de error. Ver `docs/insights-contrato.md`. |
| ¿Cómo calcula el riego? | ETc de la FAO (Kc del cultivo × ET0 de Hargreaves) más lo seco que está el suelo, menos la lluvia útil; nunca más agua de la que hay en los depósitos. |
| ¿El chatbot es una IA? | No, a propósito: es un árbol de decisiones. Responde siempre lo mismo ante lo mismo, no se equivoca inventando y no cuesta dinero. |
| ¿Y si no hay internet? | Funciona en local con Docker y SQLite; sin clima, el riego dice «esperar» en vez de regar a ciegas. |
| ¿Quién puede hacer qué? | Tres roles: lector (ve), técnico (edita terreno, umbrales y riegos) y administrador (todo, también usuarios). |
