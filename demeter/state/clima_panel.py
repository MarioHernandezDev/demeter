"""Tarjeta «7 días» del Panel con el clima real de la API (C5).

Pide ``GET /api/parcels/{id}/weather`` de la finca del panel y convierte ``daily`` en lo que
pinta :mod:`demeter.components.clima_panel`: día, icono, máxima, mínima y probabilidad de lluvia.

- ``stale: true`` (sin internet, últimos datos guardados): se avisa con «actualizado hace…».
- Sin clima (503 o sin conexión con el servidor): «Clima no disponible». Nunca se inventa.

Las funciones de formato (``dias_tarjeta``, ``aviso_clima``…) no dependen de Reflex y tienen
tests en ``tests/test_clima_panel.py``.
"""

from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import httpx
import reflex as rx

from demeter.state.auth import AuthState
from demeter.state.parcelas_vista import hace

FINCA_PANEL = "Finca La Costa"  # la finca del gemelo 3D del panel; si no existe, la primera
ZONA = ZoneInfo("Europe/Madrid")  # los días de ``daily`` son del día local de la parcela
TIMEOUT_S = 8
# Por qué no hay clima, cuando no es solo que falte internet (eso ya lo dice «Clima no disponible»).
MOTIVOS = {503: "La base de datos no está preparada: ejecuta «reflex db migrate» y el seed."}
DIAS_SEMANA = ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom")
CONDICIONES_LLUVIA = frozenset({"drizzle", "rain", "storm"})
LLUVIA_DESTACADA_PCT = 50  # a partir de aquí el día se pinta en azul aunque no sea «rain»

# Iconos de trazo (viewBox 24×24) por ``condition``. Los estilos los pone ``.fc svg`` en app.css.
_NUBE = "M7 15h10a4 4 0 0 0 .5-8A6 6 0 0 0 6 8a3.5 3.5 0 0 0 1 7z"
_RAYOS_SOL = "M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8"
_TRAZOS = {
    "sun": f'<circle cx="12" cy="12" r="4.5"/><path d="{_RAYOS_SOL}"/>',
    "partly": (
        '<circle cx="8.5" cy="8" r="3"/><path d="M8.5 2.5v1M3 8h1M4.6 4.1l.7.7M12.4 4.1l-.7.7"/>'
        '<path d="M9 19h8a3.5 3.5 0 0 0 .4-7A5 5 0 0 0 8 13.2 3 3 0 0 0 9 19z"/>'
    ),
    "cloud": '<path d="M7 18h10a4 4 0 0 0 .5-8A6 6 0 0 0 6 11a3.5 3.5 0 0 0 1 7z"/>',
    "fog": f'<path d="{_NUBE}M4 18.5h16M6 21.5h12"/>',
    "drizzle": f'<path d="{_NUBE}M9 18.5v1M13 18.5v1M17 18.5v1"/>',
    "rain": f'<path d="{_NUBE}M9 18l-1 3M13 18l-1 3M17 18l-1 3"/>',
    "snow": f'<path d="{_NUBE}M8 18.5l2 2M10 18.5l-2 2M14 18.5l2 2M16 18.5l-2 2"/>',
    "storm": f'<path d="{_NUBE}M12.5 15.5l-2 3.5h3l-2 3.5"/>',
}


def icono(condition: str | None) -> str:
    """SVG del icono; sin ``condition`` conocida, una nube (no se inventa sol ni lluvia)."""
    return f'<svg viewBox="0 0 24 24" aria-hidden="true">{_TRAZOS.get(condition or "", _TRAZOS["cloud"])}</svg>'


def _grados(valor: float | None) -> str:
    return "–" if valor is None else f"{round(valor)}º"


def etiqueta_dia(dia: date, hoy: date) -> str:
    """«Hoy» o la abreviatura del día de la semana («Mar»)."""
    return "Hoy" if dia == hoy else DIAS_SEMANA[dia.weekday()]


def dias_tarjeta(daily: list[dict], hoy: date) -> list[dict[str, str]]:
    """Los días de ``daily`` listos para pintar (todo texto, como le gusta a ``rx.foreach``)."""
    dias = []
    for d in daily[:7]:
        try:
            fecha = date.fromisoformat(str(d["date"]))
        except (KeyError, ValueError):
            continue  # un día sin fecha válida no se enseña
        prob = d.get("rain_probability_pct")
        lluvia = d.get("condition") in CONDICIONES_LLUVIA or (prob or 0) >= LLUVIA_DESTACADA_PCT
        dias.append({
            "dia": etiqueta_dia(fecha, hoy),
            "icono": icono(d.get("condition")),
            "max": _grados(d.get("temperature_max_c")),
            "min": _grados(d.get("temperature_min_c")),
            "lluvia": "–" if prob is None else f"{round(prob)} %",
            "clase": "is-rain" if lluvia else "",
            "descripcion": d.get("description") or "",
        })
    return dias


def aviso_clima(weather: dict, ahora: datetime) -> str:
    """Con ``stale``, de cuándo son los datos; si están al día, nada."""
    if not weather.get("stale"):
        return ""
    return f"Sin conexión · actualizado {hace(weather.get('updated_at'), ahora)}"


def elegir_finca(parcelas: list[dict], pedida: str = "") -> dict | None:
    """La finca del panel: la de ``?parcela=`` (``pedida``) si existe; si no, :data:`FINCA_PANEL`
    si está, y si no la primera activa."""
    activas = [p for p in parcelas if p.get("is_active", True)]
    por_id = next((p for p in activas if str(p.get("id")) == pedida), None) if pedida else None
    if por_id is not None:
        return por_id
    return next((p for p in activas if p.get("name") == FINCA_PANEL), activas[0] if activas else None)


class ClimaPanelState(rx.State):
    """Estado de la tarjeta «7 días» del panel."""

    lugar: str = ""  # localidad de la finca (``location`` de la API)
    dias: list[dict[str, str]] = []
    aviso: str = ""
    estado: str = "cargando"  # cargando | ok | sin_clima

    @rx.var
    def titulo(self) -> str:
        return f"{self.lugar} · 7 días" if self.lugar else "7 días"

    @rx.var
    def etiqueta(self) -> str:
        return f"Previsión de 7 días en {self.lugar}" if self.lugar else "Previsión de 7 días"

    @rx.event
    async def cargar(self):
        """``on_load`` del panel: busca la finca y pide su clima."""
        auth = await self.get_state(AuthState)
        if not auth.is_authenticated:
            return  # ``require_login`` ya lleva al login
        self.estado, self.aviso = "cargando", ""
        yield
        base = rx.config.get_config().api_url
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
                r = await client.get(f"{base}/api/parcels", headers=auth.headers)
                if r.status_code == 401:  # el token del navegador ya no vale: a entrar de nuevo
                    self.estado = "sin_clima"
                    yield rx.redirect("/salir")
                    return
                pedida = self.router.url.query_parameters.get("parcela", "")
                finca = elegir_finca(r.json(), pedida) if r.status_code == 200 else None
                if finca is None:
                    self.estado = "sin_clima"
                    self.aviso = MOTIVOS.get(r.status_code, "No se ha encontrado ninguna parcela.")
                    return
                self.lugar = finca.get("location") or finca.get("name") or ""
                r = await client.get(f"{base}/api/parcels/{finca['id']}/weather", headers=auth.headers)
        except httpx.HTTPError:
            self.estado = "sin_clima"
            self.aviso = "No se puede conectar con el servidor."
            return
        if r.status_code != 200:  # 503: sin internet y nada guardado
            self.estado = "sin_clima"
            return
        weather = r.json()
        self.dias = dias_tarjeta(weather.get("daily") or [], datetime.now(ZONA).date())
        self.aviso = aviso_clima(weather, datetime.now(timezone.utc))
        self.estado = "ok" if self.dias else "sin_clima"
