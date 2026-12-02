"""Exportar el histórico de lecturas a CSV (E6, issue #8).

Lo usan ``GET /api/sensors/{id}/export.csv`` (un sensor) y ``GET /api/parcels/{id}/export.csv``
(todos los sensores de una parcela). Son **lecturas tal cual**, una fila por lectura, no las
medias por tramo de las gráficas (para eso está «Exportar CSV» del panel).

Dos formatos, porque «abrir con Excel» en España y «leer con un programa» piden cosas distintas:

- ``csv`` (por defecto): separador coma y punto decimal. Lo entiende cualquier programa
  (Python, R, Google Sheets, LibreOffice).
- ``excel``: separador punto y coma, coma decimal y marca BOM al principio, para que Excel en
  español lo abra con doble clic con las columnas separadas y los acentos bien.

Columnas: ``sensor_id``, ``tipo``, ``unidad``, ``fecha_utc``, ``fecha_local`` (Europe/Madrid) y
``valor``. Todo son funciones puras salvo :func:`sensor_rows`, que lee de la base de datos.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator
from datetime import datetime, timedelta, timezone
from typing import Literal, Optional
from zoneinfo import ZoneInfo

from demeter.api import schemas as s

Formato = Literal["csv", "excel"]

LOCAL_TZ = ZoneInfo("Europe/Madrid")
COLUMNS = ("sensor_id", "tipo", "unidad", "fecha_utc", "fecha_local", "valor")
DEFAULT_SPAN = timedelta(days=7)  # sin «from»: la última semana
MAX_SPAN = timedelta(days=92)  # un trimestre como mucho por descarga
MAX_ROWS_PER_SENSOR = 200_000  # ~4,5 meses a una lectura por minuto: de sobra para MAX_SPAN


class ExportError(ValueError):
    """Ventana de fechas no válida (la API la convierte en un 422)."""


def utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def window(start: Optional[datetime], end: Optional[datetime], now: datetime) -> tuple[datetime, datetime]:
    """La ventana a exportar. Sin ``end``, hasta ahora; sin ``start``, la semana anterior a ``end``.

    Lanza :class:`ExportError` si ``start`` es posterior a ``end`` o si se pide más de ``MAX_SPAN``.
    """
    end = utc(end) if end is not None else utc(now)
    start = utc(start) if start is not None else end - DEFAULT_SPAN
    if start > end:
        raise ExportError("«from» no puede ser posterior a «to»")
    if end - start > MAX_SPAN:
        raise ExportError(f"Como mucho se exportan {MAX_SPAN.days} días de una vez")
    return start, end


def _iso_utc(dt: datetime) -> str:
    return utc(dt).strftime("%Y-%m-%dT%H:%M:%SZ")


def _iso_local(dt: datetime) -> str:
    return utc(dt).astimezone(LOCAL_TZ).strftime("%Y-%m-%d %H:%M:%S")


def rows_for(sensor: s.Sensor, readings: Iterable[tuple[datetime, float]]) -> Iterator[tuple]:
    """Una fila por lectura de ``sensor``, en el orden de ``COLUMNS``."""
    for when, value in readings:
        yield (sensor.id, sensor.type, sensor.unit, _iso_utc(when), _iso_local(when), value)


def _number(value: float, formato: Formato) -> str:
    text = f"{value:.6g}" if abs(value) < 1e6 else f"{value:.1f}"
    return text.replace(".", ",") if formato == "excel" else text


def to_csv(rows: Iterable[tuple], formato: Formato = "csv") -> str:
    """El CSV completo (cabecera incluida) en el formato pedido."""
    out = io.StringIO()
    writer = csv.writer(out, delimiter=";" if formato == "excel" else ",", lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for row in rows:
        writer.writerow([*row[:-1], _number(float(row[-1]), formato)])
    text = out.getvalue()
    return "﻿" + text if formato == "excel" else text


def filename(base: str, start: datetime, end: datetime) -> str:
    """Nombre del fichero: ``h001_2026-11-25_2026-12-02.csv`` (fechas locales)."""
    clean = "".join(c if c.isalnum() or c in "-_" else "_" for c in base) or "lecturas"
    a, b = (utc(x).astimezone(LOCAL_TZ).date().isoformat() for x in (start, end))
    return f"{clean}_{a}_{b}.csv"


def sensor_rows(sensor: s.Sensor, start: datetime, end: datetime) -> list[tuple]:
    """Filas de un sensor entre ``start`` y ``end`` (ambas incluidas), leídas de la base de datos."""
    from demeter.services import history  # aquí: así las funciones puras no necesitan la BD

    readings = history.readings_between(sensor.id, start=start, end=end, limit=MAX_ROWS_PER_SENSOR)
    return list(rows_for(sensor, readings))
