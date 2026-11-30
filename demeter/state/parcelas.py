"""Estado de la pantalla ``/parcelas`` (C4, issue #31).

Pide a la API las parcelas y, de cada una, su detalle (contorno), su resumen del dashboard
(sensores, alertas, clima) y su consejo de riego, todo a la vez. Con eso
:mod:`demeter.state.parcelas_vista` arma las tarjetas.

Mientras la página está abierta, una tarea en segundo plano vuelve a pedir los datos cada
``REFRESCO_S`` segundos: así las tarjetas y el mapa cambian solos cuando llega una lectura o
salta una alerta («En vivo»). Al salir de la página la tarea se para sola.

TODO(C4 · siguiente paso): escuchar el WebSocket ``/api/ws/dashboard`` en vez de preguntar
cada pocos segundos, cuando haya una forma cómoda de abrir uno por parcela desde el servidor.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

import httpx
import reflex as rx

from demeter.state import alta_parcela as alta
from demeter.state import parcelas_vista as vista
from demeter.state.auth import AuthState

REFRESCO_S = 10  # cada cuánto se vuelven a pedir los datos con la página abierta
REFRESCO_TIRA_S = 300  # la tira de 24 h pide el histórico de cada sensor: basta cada 5 min
MAX_TAREAS = 5  # tareas que enseña «Hoy toca»; el resto, en /alertas
LECTURAS_TIRA = 1000  # máximo que da la API por sensor (con una lectura por minuto, ~16 h)
TIMEOUT_S = 8
AVISO_S = 5  # cuánto se ve el aviso «Parcela creada»

# Pone el foco en el primer elemento que exista y no esté desactivado, de la lista de ids (tras pintar el panel).
_ENFOCAR = "setTimeout(() => {{ for (const id of [{ids}]) {{ const e = document.getElementById(id); if (e && !e.disabled) {{ e.focus({{ preventScroll: true }}); break; }} }} }}, 80);"

CAPAS = ("estado", "humedad", "depositos", "sin_senal")
FONDOS = ("mapa", "satelite")
FILTROS = ("todas", "avisos", "margen")
VISTAS = ("mapa", "lista")  # heredado del selector Mapa/Lista del móvil; la hoja inferior lo sustituye
HOJAS = ("asomada", "media", "completa")  # alturas de la hoja inferior del móvil, de menos a más


async def _get(client: httpx.AsyncClient, url: str, headers: dict, **params) -> httpx.Response | None:
    """GET que no rompe la página: si la API no responde, devuelve ``None``."""
    try:
        return await client.get(url, headers=headers, params=params or None)
    except httpx.HTTPError:
        return None


async def _lecturas_24h(client: httpx.AsyncClient, base: str, headers: dict, sensores: list[str]) -> dict[str, list[dict]]:
    """Las lecturas de las últimas 24 h de cada sensor, todas a la vez."""
    desde = (datetime.now(timezone.utc) - timedelta(hours=vista.HORAS_TIRA)).isoformat()
    resps = await asyncio.gather(
        *(_get(client, f"{base}/api/sensors/{sid}/data", headers, since=desde, limit=LECTURAS_TIRA) for sid in sensores)
    )
    return {sid: (r.json() if r is not None and r.status_code == 200 else []) for sid, r in zip(sensores, resps)}


async def cargar_fincas(
    base: str, headers: dict, con_bajas: bool = False, con_tira: bool = True
) -> tuple[list[dict], str]:
    """Pide todo lo que necesita la pantalla y devuelve ``(fincas, error)``.

    ``error`` es un texto para el usuario, vacío si todo fue bien. Una parcela cuyo dashboard
    falla sale igualmente, con sus sensores «esperando datos». Con ``con_tira`` también pide el
    histórico de 24 h de cada sensor para la tira de la agenda; sin él, la tira sale vacía.
    """
    async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
        r = await _get(client, f"{base}/api/parcels", headers, **({"include_inactive": "true"} if con_bajas else {}))
        if r is None:
            return [], "No se puede conectar con el servidor. Se reintentará en unos segundos."
        if r.status_code == 401:
            return [], "La sesión ha caducado. Vuelve a entrar."
        if r.status_code == 503:
            return [], "La base de datos no está preparada: ejecuta «reflex db migrate» y el seed."
        if r.status_code != 200:
            return [], "El servidor no ha podido dar la lista de parcelas."
        parcelas = r.json()

        async def una(p: dict) -> dict:
            pid = p["id"]
            det, dash, rie = await asyncio.gather(
                _get(client, f"{base}/api/parcels/{pid}", headers),
                _get(client, f"{base}/api/dashboard", headers, parcel_id=pid),
                _get(client, f"{base}/api/parcels/{pid}/irrigation", headers),
            )
            ok = lambda resp: resp.json() if resp is not None and resp.status_code == 200 else None  # noqa: E731
            panel = ok(dash)
            lecturas = None
            if con_tira:
                ids = [snap["sensor"]["id"] for snap in (panel or {}).get("sensors") or []]
                lecturas = await _lecturas_24h(client, base, headers, ids)
            return vista.finca(p, ok(det), panel, ok(rie), datetime.now(timezone.utc), lecturas)

        fincas = await asyncio.gather(*(una(p) for p in parcelas))
    return vista.ordenar(list(fincas)), ""


class ParcelasState(rx.State):
    """Lo que enseña ``/parcelas``: tarjetas, filtros y opciones del mapa."""

    fincas: list[dict] = []
    cargando: bool = True
    error: str = ""
    actualizado: str = ""  # hora local de la última carga, «12:41:07»

    # Filtros de la lista (también deciden qué fincas salen en el mapa).
    filtro: str = "todas"
    cultivo: str = ""
    busqueda: str = ""
    ver_bajas: bool = False

    # Mapa.
    capa: str = "estado"
    fondo: str = "mapa"
    tresd: bool = False  # relieve en 3D con la cámara inclinada
    seleccionada: int = 0  # id de la finca con la tarjeta grande en el mapa (0 = la más urgente)
    resaltada: int = 0  # id de la finca bajo el ratón o con el foco en la lista (0 = ninguna); solo resalta en el mapa
    vista: str = "mapa"  # heredado: ya no hay selector Mapa/Lista, pero se conserva por compatibilidad

    # Partes plegables de la interfaz «Atlas de campo» (solo estado de la UI, no vienen de la API).
    paleta: bool = False  # desplegable de resultados del buscador
    busca_movil: bool = False  # móvil: el buscador está desplegado en la barra de mando
    tira_plegada: bool = False  # franja inferior «Las últimas 24 horas» plegada
    cajon_hoy: bool = False  # cajón lateral «Hoy toca» abierto
    capas_abiertas: bool = False  # móvil: menú de capas abierto tras el botón flotante
    hoja: str = "asomada"  # móvil: altura de la hoja inferior (asomada | media | completa)

    puede_marcar: bool = False  # admin y técnico pueden marcar alertas como leídas; el resto, no
    marcando: int = 0  # id de la alerta que se está marcando (0 = ninguna)

    # «Añadir parcela» (C7): panel con el formulario y modo «colocar» del mapa. La lógica está en
    # demeter/state/alta_parcela.py; el panel, en demeter/components/alta_parcela.py.
    puede_crear: bool = False  # admin y técnico pueden crear parcelas; un lector no (403 de la API)
    alta_abierta: bool = False
    alta_colocando: bool = False  # el mapa espera un clic para situar la chincheta
    alta_nombre: str = ""
    alta_municipio: str = ""
    alta_cultivo: str = ""
    alta_lat: str = ""  # texto tal cual (acepta coma decimal); lo rellena el clic del mapa
    alta_lon: str = ""
    alta_gen: int = 0  # sube con cada clic en el mapa: renueva los campos de coordenadas (que son «no controlados»)
    alta_errores: dict[str, str] = {}  # error en línea por campo: nombre, municipio, cultivo, coords
    alta_error: str = ""  # error general (role="alert")
    alta_enviando: bool = False
    aviso: str = ""  # aviso breve de éxito, se apaga solo
    _aviso_n: int = 0

    _vigilando: bool = False
    _tira_hace: float = 0.0  # time.monotonic() de la última vez que se pidió el histórico

    # ---------------------------------------------------------------- vistas
    @rx.var
    def visibles(self) -> list[dict]:
        return vista.filtrar(self.fincas, self.filtro, self.cultivo, self.busqueda)

    @rx.var
    def cifras(self) -> dict[str, int]:
        return vista.resumen([f for f in self.fincas if f["activa"]])

    @rx.var
    def cultivos(self) -> list[str]:
        return sorted({f["cultivo"] for f in self.fincas if f["cultivo"]})

    @rx.var
    def destacada(self) -> int:
        """La finca de la tarjeta grande: la elegida o, si no, la más urgente que se ve."""
        ids = [f["id"] for f in self.visibles]
        if self.seleccionada in ids:
            return self.seleccionada
        return ids[0] if ids else 0

    @rx.var
    def tareas(self) -> list[dict]:
        """«Hoy toca»: las tareas de las fincas que se ven, pendientes primero."""
        return vista.ordenar_tareas([t for f in self.visibles for t in f.get("tareas", [])])

    @rx.var
    def tareas_vista(self) -> list[dict]:
        """Las que caben en el bloque: las demás se ven en Alertas."""
        return self.tareas[:MAX_TAREAS]

    @rx.var
    def texto_mas_tareas(self) -> str:
        resto = len(self.tareas) - MAX_TAREAS
        if resto <= 0:
            return ""
        return f"Ver las {resto} restantes en Alertas →" if resto > 1 else "Ver la que falta en Alertas →"

    @rx.var
    def texto_tareas(self) -> str:
        total = len(self.tareas)
        if not total:
            return "Nada pendiente"
        pendientes = sum(not t["hecha"] for t in self.tareas)
        return f"{pendientes} de {total} por hacer"

    @rx.var
    def hay_tiras(self) -> bool:
        return any(f.get("tira") for f in self.visibles)

    @rx.var
    def alta_pin(self) -> list[float]:
        """Dónde pinta el mapa la chincheta del alta: ``[lat, lon]`` o vacío si no hay coordenadas válidas."""
        if not self.alta_abierta:
            return []
        la, lo = alta.leer_numero(self.alta_lat), alta.leer_numero(self.alta_lon)
        if la is None or lo is None or not (-90 <= la <= 90 and -180 <= lo <= 180):
            return []
        return [la, lo]

    @rx.var
    def hay_fincas(self) -> bool:
        return bool(self.fincas)

    @rx.var
    def texto_en_vivo(self) -> str:
        return f"En vivo · {self.actualizado}" if self.actualizado else "Conectando…"

    # ---------------------------------------------------------------- carga
    async def _recargar(self) -> None:
        auth = await self.get_state(AuthState)
        base = rx.config.get_config().api_url
        self.puede_marcar = auth.role in ("admin", "tecnico")
        self.puede_crear = alta.puede_crear(auth.role)
        con_tira = not self._tira_hace or time.monotonic() - self._tira_hace > REFRESCO_TIRA_S
        fincas, error = await cargar_fincas(base, auth.headers, self.ver_bajas and auth.is_admin, con_tira)
        if con_tira and not error:
            self._tira_hace = time.monotonic()
        elif not con_tira:  # entre una carga del histórico y otra se conserva la tira anterior
            antes = {f["id"]: f.get("tira", []) for f in self.fincas}
            for f in fincas:
                f["tira"] = antes.get(f["id"], [])
        self.error = error
        if not error or not self.fincas:  # un fallo puntual no borra lo que ya se veía
            self.fincas = fincas
        self.cargando = False
        if not error:
            self.actualizado = datetime.now(vista.ZONA).strftime("%H:%M:%S")

    @rx.event
    async def al_entrar(self):
        """``on_load`` de la página: carga y arranca la vigilancia."""
        self.cargando = not self.fincas
        yield
        await self._recargar()
        yield ParcelasState.vigilar

    @rx.event(background=True)
    async def vigilar(self):
        """Refresca los datos mientras la pestaña tenga esta página abierta."""
        async with self:
            if self._vigilando:
                return
            self._vigilando = True
        try:
            while True:
                await asyncio.sleep(REFRESCO_S)
                async with self:
                    if self.router.url.path.rstrip("/") != "/parcelas":
                        return
                    await self._recargar()
        finally:
            async with self:
                self._vigilando = False

    # ---------------------------------------------------------------- controles
    @rx.event
    def poner_filtro(self, valor: str):
        self.filtro = valor if valor in FILTROS else "todas"

    @rx.event
    def poner_cultivo(self, valor: str):
        self.cultivo = "" if valor in ("", "todos") else valor

    @rx.event
    def poner_busqueda(self, valor: str):
        self.busqueda = valor

    @rx.event
    async def cambiar_bajas(self, valor: bool):
        self.ver_bajas = bool(valor)
        await self._recargar()

    @rx.event
    def poner_capa(self, valor: str):
        self.capa = valor if valor in CAPAS else "estado"

    @rx.event
    def poner_fondo(self, valor: str):
        self.fondo = valor if valor in FONDOS else "mapa"

    @rx.event
    def cambiar_3d(self):
        self.tresd = not self.tresd

    @rx.event
    def seleccionar(self, finca_id: int):
        self.seleccionada = int(finca_id or 0)

    @rx.event
    def resaltar(self, finca_id: int):
        """Ratón o foco sobre una ficha de la lista: se resalta en el mapa sin mover la cámara."""
        self.resaltada = int(finca_id or 0)

    @rx.event
    def ver_en_mapa(self, finca_id: int):
        """Botón de una tarjeta o resultado del buscador: la destaca en el mapa.

        En el móvil, además, baja la hoja inferior para que se vea el mapa.
        """
        self.seleccionada = int(finca_id or 0)
        self.vista = "mapa"
        self.hoja = "asomada"
        self.paleta = False
        self.busca_movil = False

    @rx.event
    async def marcar_tarea(self, alerta_id: int, hecha: bool):
        """Tachar (o destachar) una tarea de «Hoy toca»: marca su alerta como leída en la API."""
        if not self.puede_marcar:
            return
        self.marcando = int(alerta_id)
        yield
        auth = await self.get_state(AuthState)
        base = rx.config.get_config().api_url
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
                r = await client.patch(f"{base}/api/alerts/{int(alerta_id)}", json={"acknowledged": bool(hecha)}, headers=auth.headers)
            ok = r.status_code == 200
        except httpx.HTTPError:
            ok = False
        if ok:
            for f in self.fincas:
                for t in f.get("tareas", []):
                    if t["alerta_id"] == int(alerta_id):
                        t["hecha"] = bool(hecha)
            self.fincas = list(self.fincas)
            self.error = ""
        else:
            self.error = "No se ha podido marcar la tarea. Vuelve a intentarlo."
        self.marcando = 0

    @rx.event
    def poner_vista(self, valor: str):
        self.vista = valor if valor in VISTAS else "mapa"

    # ---------------------------------------------------------------- partes plegables de la UI
    @rx.event
    def abrir_paleta(self):
        self.paleta = True

    @rx.event
    def cerrar_paleta(self):
        """Al salir del buscador se cierra el desplegable; en el móvil, el buscador vacío se recoge."""
        self.paleta = False
        if not self.busqueda:
            self.busca_movil = False

    @rx.event
    def abrir_busqueda_movil(self):
        self.busca_movil = True

    @rx.event
    def alternar_tira(self):
        self.tira_plegada = not self.tira_plegada

    @rx.event
    def abrir_cajon(self):
        self.cajon_hoy = True

    @rx.event
    def cerrar_cajon(self):
        self.cajon_hoy = False

    @rx.event
    def alternar_capas(self):
        self.capas_abiertas = not self.capas_abiertas

    @rx.event
    def poner_hoja(self, valor: str):
        self.hoja = valor if valor in HOJAS else "asomada"

    @rx.event
    def alternar_hoja(self):
        """El asa de la hoja: asomada → media → completa → asomada (el arrastre llegará después)."""
        self.hoja = HOJAS[(HOJAS.index(self.hoja) + 1) % len(HOJAS)] if self.hoja in HOJAS else "media"

    # ---------------------------------------------------------------- añadir parcela (C7)
    def _limpiar_alta(self) -> None:
        self.alta_nombre = self.alta_municipio = self.alta_cultivo = self.alta_lat = self.alta_lon = ""
        self.alta_errores = {}
        self.alta_error = ""
        self.alta_enviando = False
        self.alta_colocando = False
        self.alta_gen += 1  # los campos «no controlados» se vacían con una clave nueva

    @rx.event
    async def abrir_alta(self):
        """«Añadir parcela»: abre el panel, activa el modo colocar y deja el foco en el primer campo."""
        auth = await self.get_state(AuthState)
        self.puede_crear = alta.puede_crear(auth.role)
        if not self.puede_crear or self.alta_abierta:
            return
        self._limpiar_alta()
        self.alta_abierta = True
        self.alta_colocando = True
        self.cajon_hoy = False
        self.capas_abiertas = False
        yield rx.call_script(_ENFOCAR.format(ids="'alta-nombre'"))

    @rx.event
    def cerrar_alta(self):
        """Cancelar o Escape: se cierra el panel, se quita la chincheta y el foco vuelve al botón."""
        if not self.alta_abierta:
            return
        self.alta_abierta = False
        self.alta_colocando = False
        self._limpiar_alta()
        return rx.call_script(_ENFOCAR.format(ids="'parc-anadir'"))

    @rx.event
    def alternar_colocar(self):
        """«Situar en el mapa»: vuelve a esperar un clic (o lo cancela si ya estaba esperándolo)."""
        if self.alta_abierta:
            self.alta_colocando = not self.alta_colocando

    @rx.event
    def poner_alta_campo(self, campo: str, valor: str):
        """Guarda lo escrito al salir de un campo (el envío lee los campos del formulario, no depende de esto)."""
        if campo in ("nombre", "municipio", "cultivo"):
            setattr(self, f"alta_{campo}", valor)
            if campo in self.alta_errores and valor.strip():
                self.alta_errores = {k: v for k, v in self.alta_errores.items() if k != campo}

    @rx.event
    def poner_alta_coord(self, campo: str, valor: str):
        """Latitud o longitud escritas a mano (al salir del campo): la chincheta del mapa se mueve a ese sitio."""
        if campo == "lat":
            self.alta_lat = valor.strip()
        elif campo == "lon":
            self.alta_lon = valor.strip()
        if self.alta_errores.get("coords"):
            self.alta_errores = {k: v for k, v in self.alta_errores.items() if k != "coords"}

    @rx.event
    def colocar_en_mapa(self, lat: float, lon: float):
        """Clic del mapa en modo colocar: rellena las coordenadas (6 decimales) y sale del modo."""
        if not self.alta_abierta or not self.alta_colocando:
            return
        self.alta_lat, self.alta_lon = alta.formatear_coordenada(lat), alta.formatear_coordenada(lon)
        self.alta_gen += 1
        self.alta_colocando = False
        self.alta_errores = {k: v for k, v in self.alta_errores.items() if k != "coords"}
        # El foco pasa al primer campo que aún falte; si no falta ninguno, al botón de crear.
        faltan = [i for i, v in (("alta-nombre", self.alta_nombre), ("alta-municipio", self.alta_municipio), ("alta-cultivo", self.alta_cultivo)) if not v.strip()]
        return rx.call_script(_ENFOCAR.format(ids=", ".join(f"'{i}'" for i in [*faltan, "alta-crear"])))

    @rx.event
    async def crear_parcela(self, form_data: dict):
        """Envía el formulario: valida, ``POST /api/parcels`` y, si sale bien, cierra y vuela a la finca nueva."""
        if self.alta_enviando:
            return
        auth = await self.get_state(AuthState)
        self.puede_crear = alta.puede_crear(auth.role)
        if not self.puede_crear:
            self.alta_error = alta.MSG_LECTOR
            return
        # Lo que hay en el formulario manda (el estado solo se actualiza al salir de cada campo).
        self.alta_nombre = str(form_data.get("nombre", self.alta_nombre))
        self.alta_municipio = str(form_data.get("municipio", self.alta_municipio))
        self.alta_cultivo = str(form_data.get("cultivo", self.alta_cultivo))
        self.alta_lat = str(form_data.get("lat", self.alta_lat)).strip()
        self.alta_lon = str(form_data.get("lon", self.alta_lon)).strip()
        v = alta.validar(self.alta_nombre, self.alta_municipio, self.alta_cultivo, self.alta_lat, self.alta_lon, self.cultivos)
        self.alta_errores = v.errores
        if not v.ok:
            self.alta_error = alta.MSG_REVISA
            primero = next(i for c, i in (("nombre", "alta-nombre"), ("municipio", "alta-municipio"), ("cultivo", "alta-cultivo"), ("coords", "alta-lat")) if c in v.errores)
            yield rx.call_script(_ENFOCAR.format(ids=f"'{primero}'"))
            return
        self.alta_error = ""
        self.alta_enviando = True
        yield
        res = await alta.enviar(auth.token, v.datos)
        self.alta_enviando = False
        if res.caducada:
            yield AuthState.sesion_caducada
            return
        if not res.ok:
            self.alta_error = res.error
            self.alta_errores = res.errores
            yield rx.call_script(_ENFOCAR.format(ids="'alta-nombre'" if "nombre" in res.errores else "'alta-crear'"))
            return
        nueva = res.parcela
        self.alta_abierta = False
        self._limpiar_alta()
        # La finca nueva tiene que verse: sin filtros que la escondan y elegida para que la cámara vuele a ella.
        self.filtro, self.cultivo = "todas", ""
        self.seleccionada = int(nueva["id"])
        self.vista, self.hoja, self.paleta, self.busca_movil = "mapa", "asomada", False, False  # como ver_en_mapa
        await self._recargar()
        self.aviso = f"Parcela «{nueva['name']}» creada. Añade sensores para empezar a recibir lecturas."
        self._aviso_n += 1
        yield rx.call_script(_ENFOCAR.format(ids="'parc-anadir'"))
        yield ParcelasState.apagar_aviso(self._aviso_n)

    @rx.event(background=True)
    async def apagar_aviso(self, n: int):
        """El aviso de éxito se quita solo a los pocos segundos (si no ha salido otro mientras tanto)."""
        await asyncio.sleep(AVISO_S)
        async with self:
            if self._aviso_n == n:
                self.aviso = ""

    @rx.event
    def cerrar_aviso(self):
        self.aviso = ""
