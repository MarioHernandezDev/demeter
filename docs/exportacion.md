# Exportar el histórico a CSV (E6, issue #8)

Hay dos maneras de sacar los datos de los sensores a una hoja de cálculo:

| Desde | Qué baja | Para qué |
|---|---|---|
| **La web**: panel de la parcela → gráfica → «Exportar CSV ↓» | Las **medias por tramo** del rango que se ve (24 h, 7 d o 30 d) | Un resumen rápido de lo que enseña la gráfica |
| **La web**: panel de la parcela → «Datos de la finca» → «Descargar lecturas» (o «Para Excel») | **Todas las lecturas** de la parcela, una fila por lectura | Analizar los datos en Excel |
| **La API**: `GET /api/sensors/{id}/export.csv` | **Todas las lecturas** de un sensor | Programas, scripts, análisis |
| **La API**: `GET /api/parcels/{id}/export.csv` | Lo mismo, de **todos los sensores** de la parcela | Igual, de una vez |

## Parámetros de la API

| Parámetro | Por defecto | Notas |
|---|---|---|
| `from` | 7 días antes de `to` | Fecha ISO 8601, incluida. Sin zona horaria = UTC. |
| `to` | ahora | Fecha ISO 8601, incluida (un `to` al segundo incluye ese segundo entero). |
| `format` | `csv` | `csv`: coma y punto decimal. `excel`: punto y coma, coma decimal y BOM, para abrirlo con doble clic en Excel en español. |

Como mucho **92 días** por descarga (si no, 422). Mismos permisos que el histórico: cualquier
usuario con sesión; un lector no recibe los sensores dados de baja.

```bash
TOKEN=$(curl -s -X POST localhost:8000/api/auth/login -H 'Content-Type: application/json' \
  -d '{"username":"lector","password":"demo1234"}' | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
curl -OJ -H "Authorization: Bearer $TOKEN" "localhost:8000/api/parcels/1/export.csv?format=excel&from=2026-11-01"
```

## Columnas

| Columna | Ejemplo |
|---|---|
| `sensor_id` | `h001` |
| `tipo` | `humedad_suelo` |
| `unidad` | `%` |
| `fecha_utc` | `2026-12-02T10:00:00Z` |
| `fecha_local` | `2026-12-02 11:00:00` (hora de España, con su horario de verano) |
| `valor` | `22.5` (o `22,5` en formato `excel`) |

Código: `demeter/services/export.py` · Pruebas: `tests/test_export.py`.
