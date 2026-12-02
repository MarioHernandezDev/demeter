# Colocación óptima de sensores (idea #57)

`GET /api/parcels/{id}/sensor-placement` dice **dónde poner sensores nuevos** para cubrir las
zonas de cultivo con los menos posibles, y qué parte de la finca queda vigilada antes y después.
Solo calcula: no crea ni mueve sensores (eso lo hace un técnico o un admin en el editor).

## Parámetros

| Parámetro | Por defecto | Qué es |
|---|---|---|
| `type` | `humedad_suelo` | Tipo de sensor: `humedad_suelo`, `temperatura`, `humedad_ambiente`, `luminosidad`, `nivel_deposito` |
| `radius_m` | el del tipo (tabla de abajo) | Hasta dónde «ve» un sensor, en metros |
| `target_pct` | 95 | Porcentaje de la superficie de cultivo que se quiere cubrir |
| `max_new` | 50 | Como mucho, cuántos sensores nuevos se proponen |

| Tipo | Alcance | Por qué |
|---|---|---|
| Humedad del suelo | 15 m | La tierra cambia de un bancal a otro |
| Temperatura y humedad del aire | 60 m | El aire es parecido en toda la finca |
| Luminosidad | 80 m | Solo cambia con sombras grandes |

## Cómo decide

1. Cubre las zonas de cultivo con una rejilla de puntos (uno cada tercio del alcance).
2. Los puntos cerca de un sensor que ya existe cuentan como cubiertos.
3. **Humedad del suelo**: cada zona de cultivo sin sensor propio recibe uno, porque el consejo de
   riego mira el sensor que cae dentro de cada zona.
4. Después elige, una y otra vez, el sitio que cubre más puntos todavía sin cubrir, hasta llegar
   al objetivo o al máximo de sensores.

Cada propuesta trae `covers_pct`, cuánto añade a la cobertura: salen ordenadas de más a menos
útil, así que si el presupuesto da para tres sensores, se ponen los tres primeros.

Código: `demeter/services/sensor_placement.py` · Pruebas: `tests/test_sensor_placement.py`.
