"""Lo que pinta la página de Alertas (``/alertas``, issue #172), en funciones puras.

Reciben el JSON de la API tal cual (``GET /api/alerts`` y los sensores de cada finca) y devuelven textos ya
escritos para el agricultor. Así la página solo coloca cosas y todo esto se prueba sin navegador
(``tests/test_alertas_vista.py``).

Una alerta tiene **dos ejes independientes**, y la pantalla los enseña por separado porque se confunden mucho:

- **Activa / resuelta**: lo decide el sistema. Se cierra sola cuando el sensor vuelve a su margen.
- **Sin ver / vista**: lo decide la persona. Marcarla como vista no arregla nada; solo dice «ya lo sé».

Los consejos de «¿Qué hago?» son los mismos que da la guía de Demetreo en Parcelas
(``parcelas_vista.CONSEJOS``), para que las dos pantallas digan lo mismo.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any

from demeter.state.parcela_vista import DECIMALES, NOMBRES_TIPO, ZONA, num
from demeter.state.parcelas_vista import CONSEJO_SIN_SENAL, CONSEJOS

ROLES_EDITORES = ("admin", "tecnico")
SEMANA = timedelta(days=7)

# Filtros de la pantalla (el orden es el de los botones).
ESTADOS: dict[str, str] = {"sin_ver": "Sin ver", "activas": "Activas", "resueltas": "Resueltas", "todas": "Todas"}
TIPOS: dict[str, str] = {"todos": "Todos los tipos", "LOW": "Por debajo del mínimo", "HIGH": "Por encima del máximo",
                         "OFFLINE": "Sensor sin señal"}

# Lo que le pasa al sensor, dicho en corto (la «cara» del aviso).
QUE_PASA = {"LOW": "por debajo del mínimo", "HIGH": "por encima del máximo", "OFFLINE": "sin señal"}
ICONO = {"LOW": "bajo", "HIGH": "alto", "OFFLINE": "sin_senal"}
DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre")


def puede_marcar(role: str) -> bool:
    """Marcar como vista lo pueden hacer técnico y admin (la API lo exige igual)."""
    return role in ROLES_EDITORES


# ---------------------------------------------------------------- fechas


def fecha(iso: str | None) -> datetime | None:
    """Texto ISO 8601 (UTC) → fecha con zona de la finca. ``None`` si no se entiende."""
    if not iso:
        return None
    try:
        d = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(ZONA)


def hace(d: datetime | None, ahora: datetime) -> str:
    """«hace 3 min», «hace 2 h», «hace 4 días» (para lo reciente; luego la fecha)."""
    if d is None:
        return ""
    s = (ahora - d).total_seconds()
    if s < 60:
        return "ahora mismo"
    if s < 3600:
        return f"hace {int(s // 60)} min"
    if s < 86400:
        return f"hace {int(s // 3600)} h"
    dias = int(s // 86400)
    return f"hace {dias} día" + ("" if dias == 1 else "s")


def dia_txt(dia: date, hoy: date) -> str:
    """«Hoy», «Ayer» o «lunes 1 de diciembre»."""
    if dia == hoy:
        return "Hoy"
    if dia == hoy - timedelta(days=1):
        return "Ayer"
    return f"{DIAS[dia.weekday()]} {dia.day} de {MESES[dia.month - 1]}"


# ---------------------------------------------------------------- una alerta


def _valor(valor: float | None, tipo: str, unidad: str) -> str:
    if valor is None:
        return ""
    return f"{num(valor, DECIMALES.get(tipo, 1 if abs(valor) < 100 and valor % 1 else 0))} {unidad}".strip()


def _consejo(tipo: str, kind: str, cultivo: str, sitio: str) -> tuple[str, list[str]]:
    if kind == "OFFLINE":
        base = CONSEJO_SIN_SENAL
        datos = {"el_sensor": "el sensor", "lo_que_mide": f"la {NOMBRES_TIPO.get(tipo, 'medida').lower()}"}
    else:
        base = CONSEJOS.get((tipo, kind))
        datos = {}
        if base is None:
            return "", []
    datos.update(cultivo=cultivo or "cultivo", sitio=sitio or "la finca")
    return base["porque"].format(**datos), [p.format(**datos) for p in base["pasos"]]


def fila(alerta: dict[str, Any], sensor: dict[str, Any] | None, finca: dict[str, Any] | None,
         ahora: datetime) -> dict[str, Any]:
    """Una alerta de la API con todo lo que enseña su tarjeta, ya escrito.

    ``sensor`` es el de ``/api/parcels/{id}/sensors``; ``finca``, la de ``/api/parcels``. Pueden faltar (un sensor
    borrado): entonces la tarjeta dice lo que sabe y no enlaza al panel.
    """
    sensor = sensor or {}
    finca = finca or {}
    kind = alerta.get("type", "")
    tipo = sensor.get("type", "")
    unidad = sensor.get("unit", "")
    nombre_tipo = NOMBRES_TIPO.get(tipo, "Sensor")
    sitio = (sensor.get("description") or "").strip()
    abierta = fecha(alerta.get("timestamp"))
    resuelta = fecha(alerta.get("resolved_at"))
    activa = resuelta is None
    vista = bool(alerta.get("acknowledged"))
    porque, pasos = _consejo(tipo, kind, finca.get("crop") or "", sitio)
    valor = _valor(alerta.get("value"), tipo, unidad)
    limite = _valor(alerta.get("threshold"), tipo, unidad)
    if kind == "OFFLINE":
        medida = "Lleva más de 10 minutos sin enviar datos"
    elif valor and limite:
        medida = f"{valor} · {'mínimo' if kind == 'LOW' else 'máximo'} {limite}"
    else:
        medida = alerta.get("message", "")
    pid = finca.get("id")
    return {
        "id": str(alerta.get("id", "")),
        "kind": kind,
        "icono": ICONO.get(kind, "alto"),
        "titulo": f"{nombre_tipo} {QUE_PASA.get(kind, '')}".strip(),
        "donde": " · ".join(x for x in (sitio, finca.get("name", ""), alerta.get("sensor_id", "")) if x),
        "medida": medida,
        "activa": activa,
        "estado_txt": "Activa" if activa else f"Resuelta {hace(resuelta, ahora)}",
        "vista": vista,
        "vista_txt": "Vista" if vista else "Sin ver",
        "hace": hace(abierta, ahora),
        "cuando": abierta.strftime("%d/%m %H:%M") if abierta else "",
        "iso": abierta.isoformat() if abierta else "",
        "dia": abierta.date().isoformat() if abierta else "",
        "finca_id": str(pid) if pid is not None else "",
        "panel": f"/dashboard?parcela={pid}&sensor={alerta.get('sensor_id', '')}" if pid is not None else "",
        "porque": porque,
        "pasos": pasos,
        "etiqueta": (f"{nombre_tipo} {QUE_PASA.get(kind, '')}, {sitio or alerta.get('sensor_id', '')}, "
                     f"{'activa' if activa else 'resuelta'}, {'vista' if vista else 'sin ver'}, {hace(abierta, ahora)}"),
    }


# ---------------------------------------------------------------- listas


def filtrar(filas: list[dict[str, Any]], estado: str = "todas", finca: str = "", tipo: str = "todos") -> list[dict]:
    """Las filas que dejan pasar los filtros de la pantalla."""
    def pasa(f):
        if estado == "sin_ver" and f["vista"]:
            return False
        if estado == "activas" and not f["activa"]:
            return False
        if estado == "resueltas" and f["activa"]:
            return False
        if finca and f["finca_id"] != finca:
            return False
        return tipo in ("", "todos") or f["kind"] == tipo

    return [f for f in filas if pasa(f)]


def agrupar(filas: list[dict[str, Any]], ahora: datetime) -> list[dict[str, Any]]:
    """Por día, del más reciente al más antiguo: ``[{"dia": "Hoy", "n": "2 avisos", "alertas": [...]}]``."""
    hoy = ahora.astimezone(ZONA).date()
    grupos: dict[str, list[dict]] = {}
    for f in sorted(filas, key=lambda f: f["iso"], reverse=True):
        grupos.setdefault(f["dia"], []).append(f)
    salida = []
    for dia, lista in grupos.items():
        d = date.fromisoformat(dia) if dia else None
        salida.append({
            "dia": dia_txt(d, hoy) if d else "Sin fecha",
            "n": f"{len(lista)} aviso" + ("" if len(lista) == 1 else "s"),
            "alertas": lista,
        })
    return salida


def contar(filas: list[dict[str, Any]], ahora: datetime) -> dict[str, int]:
    """Las cifras de arriba: sin ver, activas, de los últimos 7 días y en total."""
    limite = ahora.astimezone(ZONA) - SEMANA
    return {
        "sin_ver": sum(1 for f in filas if not f["vista"]),
        "activas": sum(1 for f in filas if f["activa"]),
        "resueltas": sum(1 for f in filas if not f["activa"]),
        "semana": sum(1 for f in filas if f["iso"] and datetime.fromisoformat(f["iso"]) >= limite),
        "todas": len(filas),
    }


def frase_resumen(c: dict[str, int]) -> str:
    """Una frase para el lector de pantalla y para quien no mira las cifras."""
    if not c["todas"]:
        return "No hay ninguna alerta. Todo en orden."
    partes = []
    if c["activas"]:
        partes.append(f"{c['activas']} activa" + ("" if c["activas"] == 1 else "s"))
    if c["sin_ver"]:
        partes.append(f"{c['sin_ver']} sin ver")
    if not partes:
        return "Ninguna alerta activa ni sin ver."
    return "Tienes " + " y ".join(partes) + "."


def vacio(estado: str, hay_alguna: bool) -> tuple[str, str]:
    """Título y texto cuando el filtro no deja ninguna alerta."""
    if not hay_alguna:
        return ("Todo en orden", "No ha saltado ninguna alerta. Cuando un sensor se salga de su margen, aparecerá aquí.")
    textos = {
        "sin_ver": ("Lo has visto todo", "No queda ninguna alerta sin ver. Las anteriores siguen en «Todas»."),
        "activas": ("Ninguna alerta activa", "Todos los sensores están dentro de su margen ahora mismo."),
        "resueltas": ("Ninguna resuelta todavía", "Las alertas pasan aquí cuando el sensor vuelve a su margen."),
    }
    return textos.get(estado, ("Nada con estos filtros", "Prueba con otra finca u otro tipo, o quita los filtros."))
