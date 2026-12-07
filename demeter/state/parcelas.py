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
import contextlib
import time
from datetime import datetime, timedelta, timezone

import httpx
import reflex as rx

from demeter.despliegue import pagina

from demeter.state import api
from demeter.state import parcelas_vista as vista
from demeter.state.auth import AuthState

REFRESCO_S = 10  # cada cuánto se vuelven a pedir los datos con la página abierta
REFRESCO_TIRA_S = 300  # la tira de 24 h pide el histórico de cada sensor: basta cada 5 min
MAX_TAREAS = 5  # tareas (grupos de alertas) que enseña «Hoy toca»; el resto, en /alertas
LECTURAS_TIRA = 1000  # máximo que da la API por sensor (~16 h a una lectura por minuto): solo corta la gráfica del sensor, no la franja
TIMEOUT_S = 8

CAPAS = ("estado", "humedad", "depositos", "riego", "sin_senal")
FONDOS = ("mapa", "satelite")
FILTROS = ("todas", "avisos", "margen")
VISTAS = ("mapa", "lista")  # heredado del selector Mapa/Lista del móvil; la hoja inferior lo sustituye
HOJAS = ("asomada", "media", "completa")  # alturas de la hoja inferior del móvil, de menos a más


@contextlib.asynccontextmanager
async def _cliente():
    """El cliente HTTP compartido de ``state/api.py`` (sin cerrarlo al salir).

    Crear un ``httpx.AsyncClient`` en cada refresco carga los certificados SSL de golpe (0,3-0,4 s en Windows) y
    bloquea todo el servidor: Reflex avisaba con «is blocking the event loop» cada pocos segundos.
    """
    yield api._cliente()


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


async def _historico(
    client: httpx.AsyncClient, base: str, headers: dict, sensores: list[str], rango: str
) -> dict[str, list[dict]]:
    """Los tramos agregados (``/history``) del rango de cada sensor, todos a la vez."""
    resps = await asyncio.gather(*(_get(client, f"{base}/api/sensors/{sid}/history", headers, range=rango) for sid in sensores))
    return {sid: (r.json()["points"] if r is not None and r.status_code == 200 else []) for sid, r in zip(sensores, resps)}


async def cargar_fincas(
    base: str, headers: dict, con_bajas: bool = False, con_tira: bool = True, rango: str = "24h"
) -> tuple[list[dict], str]:
    """Pide todo lo que necesita la pantalla y devuelve ``(fincas, error)``.

    ``error`` es un texto para el usuario, vacío si todo fue bien. Una parcela cuyo dashboard
    falla sale igualmente, con sus sensores «esperando datos». Con ``con_tira`` también pide el
    histórico de cada sensor (del ``rango``) para la franja inferior; sin él, la tira sale vacía.
    """
    async with _cliente() as client:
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
            lecturas = historico = None
            if con_tira:
                ids = [snap["sensor"]["id"] for snap in (panel or {}).get("sensors") or []]
                lecturas, historico = await asyncio.gather(
                    _lecturas_24h(client, base, headers, ids), _historico(client, base, headers, ids, rango)
                )
            return vista.finca(p, ok(det), panel, ok(rie), datetime.now(timezone.utc), lecturas, historico, rango)

        fincas = await asyncio.gather(*(una(p) for p in parcelas))
    fincas = vista.ordenar(list(fincas))
    vista.etiquetar_aviso(fincas)
    return fincas, ""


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
    cultivo_abierto: bool = False  # popover del selector de cultivo desplegado
    modo_lista: bool = False  # «Por urgencia» en filas compactas (Lista) en vez de fichas completas

    # Mapa.
    capa: str = "estado"
    fondo: str = "mapa"
    tresd: bool = False  # relieve en 3D con la cámara inclinada
    seleccionada: int = 0  # id de la finca con la ficha abierta en el mapa (0 = ninguna: sin elección no hay ficha)
    resaltada: int = 0  # id de la finca bajo el ratón o con el foco en la lista (0 = ninguna); solo resalta en el mapa
    vista: str = "mapa"  # heredado: ya no hay selector Mapa/Lista, pero se conserva por compatibilidad

    # Partes plegables de la interfaz «Atlas de campo» (solo estado de la UI, no vienen de la API).
    paleta: bool = False  # desplegable de resultados del buscador
    busca_movil: bool = False  # móvil: el buscador está desplegado en la barra de mando
    tira_plegada: bool = False  # franja inferior «Las últimas 24 horas» plegada
    cajon_hoy: bool = False  # cajón lateral «Hoy toca» abierto
    capas_abiertas: bool = False  # móvil: menú de capas abierto tras el botón flotante
    hoja: str = "asomada"  # móvil: altura de la hoja inferior (asomada | media | completa)

    marcando: int = 0  # id de la alerta que se está marcando (0 = ninguna)

    # guía de Demetreo («enséñame los avisos»): las fincas que recorre, fijadas al empezar para que un refresco que
    # reordene la lista no cambie el orden a mitad, y el paso actual (-1 = guía cerrada; len(guia_ids) = cierre)
    guia_ids: list[int] = []
    guia_paso: int = -1
    guia_hechas: list[int] = []  # fincas que se han dado por hechas en esta guía («Hecho, siguiente»)
    # Demetreo lee en voz alta cada paso de la guía (lo hace parcelas.js con la voz del navegador); se recuerda
    guia_voz: str = rx.LocalStorage("0", name="demeter_guia_voz")
    # recorrido de bienvenida (-1 = cerrado); solo sale solo la primera vez: «1» = ya se vio
    bienvenida_vista: str = rx.LocalStorage("0", name="demeter_bienvenida")
    bienvenida_paso: int = -1

    # Rango de la franja inferior (24h | 7d | 30d); se recuerda entre visitas.
    rango_tira: str = rx.LocalStorage("24h", name="demeter_rango_tira")

    _vigilando: bool = False
    _tira_hace: float = 0.0  # time.monotonic() de la última vez que se pidió el histórico

    # ---------------------------------------------------------------- vistas
    @rx.var
    def visibles(self) -> list[dict]:
        return vista.filtrar(self.fincas, self.filtro, self.cultivo, self.busqueda)

    @rx.var
    def modo_panel(self) -> str:
        return "lista" if self.modo_lista else "fichas"

    @rx.var
    def cifras(self) -> dict[str, int]:
        return vista.resumen([f for f in self.fincas if f["activa"]])

    @rx.var
    def cultivos(self) -> list[str]:
        return sorted({f["cultivo"] for f in self.fincas if f["cultivo"]})

    @rx.var
    def cultivo_opciones(self) -> list[dict]:
        return vista.opciones_cultivo(self.fincas, self.filtro, self.busqueda, self.cultivo)

    @rx.var
    def cultivo_nombre(self) -> str:
        return self.cultivo.capitalize() if self.cultivo else "Todos"

    @rx.var
    def destacada(self) -> int:
        """La finca resaltada en la lista: la elegida o, si no, la más urgente que se ve. La ficha del mapa
        NO sale de aquí: solo se abre con ``seleccionada`` (la elección del usuario)."""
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
    def tareas_sin_permiso(self) -> bool:
        """Hay tareas a la vista de fincas donde el usuario no puede editar (se pintan sin poder tacharlas)."""
        return any(not t["puede"] for t in self.tareas_vista)

    @rx.var
    def texto_mas_tareas(self) -> str:
        resto = len(self.tareas) - MAX_TAREAS
        if resto <= 0:
            return ""
        return f"Ver las {resto} restantes en Alertas →" if resto > 1 else "Ver la que falta en Alertas →"

    @rx.var
    def texto_tareas(self) -> str:
        return vista.texto_pastilla(self.tareas)

    @rx.var
    def aviso(self) -> dict:
        """Aviso único de «sin señal» (de todas las fincas activas, vean o no el filtro): ver ``vista.aviso_sin_senal``."""
        return vista.aviso_sin_senal([f for f in self.fincas if f["activa"]])

    @rx.var
    def burbuja(self) -> dict:
        """La burbuja de Demetreo que invita a la guía (de todas las fincas activas, vean o no el filtro)."""
        return vista.burbuja_guia(self.fincas)

    @rx.var
    def guia_activa(self) -> bool:
        return self.guia_paso >= 0

    @rx.var
    def guia(self) -> dict:
        """Lo que dice Demetreo en el paso actual: ver ``vista.paso_guia``."""
        return vista.paso_guia(self.fincas, self.guia_ids, max(self.guia_paso, 0), self.guia_hechas)

    @rx.var
    def guia_puntos(self) -> list[dict]:
        """Un punto por paso (fincas y cierre), con ``activo`` en el actual: el ``foreach`` necesita su tipo."""
        return self.guia["puntos"]

    @rx.var
    def guia_pasos(self) -> list[str]:
        """«Qué hacer» del paso actual, en orden (el ``foreach`` necesita su tipo)."""
        return self.guia["pasos"]

    @rx.var
    def bienvenida_activa(self) -> bool:
        return self.bienvenida_paso >= 0

    @rx.var
    def bienvenida(self) -> dict:
        """Lo que dice Demetreo en el paso actual de la bienvenida (valores neutros si está cerrada)."""
        return vista.paso_bienvenida(self.bienvenida_paso) or {
            "zona": "", "titulo": "", "texto": "", "etiqueta": "", "primero": True, "ultimo": False}

    @rx.var
    def bienvenida_zona(self) -> str:
        return self.bienvenida["zona"] if self.bienvenida_activa else ""

    @rx.var
    def hay_tiras(self) -> bool:
        """¿Alguna finca de las que se ven tiene lecturas en las últimas 24 h? Si no, la franja dice que no hay."""
        return any(f.get("tira") and not f.get("tira_vacia") for f in self.visibles)

    @rx.var
    def rango_valido(self) -> str:
        """El rango de la franja; si el LocalStorage trae basura, 24h."""
        return self.rango_tira if self.rango_tira in vista.RANGOS_TIRA else "24h"

    @rx.var
    def titulo_rango(self) -> str:
        return vista.TEXTO_RANGO_TIRA[self.rango_valido]

    @rx.var
    def rango_completo(self) -> str:
        """«las últimas 24 horas» o «los últimos 7 días»: para las etiquetas de la franja."""
        return f"{'las últimas' if self.rango_valido == '24h' else 'los últimos'} {self.titulo_rango}"

    @rx.var
    def marcas_tira(self) -> list[str]:
        return vista.MARCAS_TIRA[self.rango_valido]

    @rx.var
    def rangos_tira(self) -> list[dict]:
        """Los botones del selector de rango: id, texto corto y si es el elegido."""
        textos = {"24h": "24 h", "7d": "7 días", "30d": "30 días"}
        return [{"id": r, "texto": t, "elegido": r == self.rango_valido} for r, t in textos.items()]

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
        con_tira = not self._tira_hace or time.monotonic() - self._tira_hace > REFRESCO_TIRA_S
        fincas, error = await cargar_fincas(base, auth.headers, self.ver_bajas and auth.is_admin, con_tira, self.rango_valido)
        if con_tira and not error:
            self._tira_hace = time.monotonic()
        elif not con_tira:  # entre una carga del histórico y otra se conserva la tira anterior
            antes = {f["id"]: (f.get("tira", []), f.get("tira_vacia", True)) for f in self.fincas}
            for f in fincas:
                f["tira"], f["tira_vacia"] = antes.get(f["id"], ([], True))
        self.error = error
        if not error or not self.fincas:  # un fallo puntual no borra lo que ya se veía
            self.fincas = fincas
        self.cargando = False
        if not error:
            self.actualizado = datetime.now(vista.ZONA).strftime("%H:%M:%S")

    @rx.event
    async def al_entrar(self):
        """``on_load`` de la página: carga y arranca la vigilancia."""
        self.seleccionada = 0  # al volver a la pantalla no se abre sola la ficha de la última visita
        self.resaltada = 0
        self.guia_paso, self.guia_ids, self.guia_hechas = -1, [], []
        self.cargando = not self.fincas
        yield
        await self._recargar()
        # /parcelas?guia=3: viene del «¿Qué hago?» del aviso de alerta; la guía se abre en esa finca
        pedida = self.router.url.query_parameters.get("guia", "")
        if pedida.isdigit() and not self.error:
            self._empezar_guia(int(pedida))
        if vista.entra_bienvenida(self.bienvenida_vista, self.router.url.query_parameters, self.guia_activa):
            self.bienvenida_paso = 0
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
                    if pagina(self.router.url.path) != "/parcelas":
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
    def poner_modo(self, valor: str):
        """Fichas | Lista del panel «Por urgencia» (solo cambia cómo se pintan las mismas fincas)."""
        self.modo_lista = valor == "lista"

    @rx.event
    def ver_sin_senal(self):
        """«Ver cuáles» del aviso de sin señal: deja solo las fincas con avisos. Con el filtro ya puesto, lo quita."""
        self.filtro = "todas" if self.filtro == "avisos" else "avisos"

    @rx.event
    def poner_cultivo(self, valor: str):
        self.cultivo = "" if valor in ("", "todos") else valor

    @rx.event
    def alternar_cultivo(self):
        self.cultivo_abierto = not self.cultivo_abierto

    @rx.event
    def cerrar_cultivo(self):
        self.cultivo_abierto = False

    @rx.event
    def poner_busqueda(self, valor: str):
        self.busqueda = valor

    @rx.event
    async def cambiar_bajas(self, valor: bool):
        self.ver_bajas = bool(valor)
        await self._recargar()

    @rx.event
    async def elegir_rango(self, rango: str):
        """Cambia el rango de la franja y pide ya su histórico."""
        if rango not in vista.RANGOS_TIRA:
            return
        self.rango_tira = rango
        self._tira_hace = 0.0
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
        """Clic en un marcador o en una finca del mapa (abre su ficha) o cierre de la ficha con ``0``.

        En el móvil, al abrir una ficha la hoja baja a «asomada»: así la ficha no queda tapada por ella.
        """
        self.seleccionada = int(finca_id or 0)
        if self.seleccionada:
            self.hoja = "asomada"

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

    # ---------------------------------------------------------------- guía de Demetreo
    def _ir_guia(self, paso: int) -> None:
        """Lleva la guía al paso ``paso``: en una finca, el mapa vuela hasta ella, se resalta y abre su ficha."""
        self.guia_paso = max(0, min(paso, len(self.guia_ids)))
        if self.guia_paso < len(self.guia_ids):
            self.seleccionada = self.resaltada = self.guia_ids[self.guia_paso]
        else:  # cierre: la última finca se queda elegida, pero sin resaltar
            self.resaltada = 0

    @rx.event
    def empezar_guia(self):
        """«Enséñame los avisos»: recorre las fincas con avisos, de la más urgente a la menos."""
        self.bienvenida_paso = -1
        self._empezar_guia()

    @rx.event
    def alternar_voz(self):
        """El altavoz del bocadillo: Demetreo lee (o deja de leer) cada paso en voz alta."""
        self.guia_voz = "0" if self.guia_voz == "1" else "1"

    def _empezar_guia(self, desde_finca: int = 0) -> None:
        """Abre la guía; con ``desde_finca`` (el «¿Qué hago?» del aviso de alerta) empieza por esa finca."""
        self.guia_ids = vista.fincas_guia(self.fincas)
        self.guia_hechas = []
        # Si un filtro esconde alguna, se quitan los filtros: el mapa solo pinta las fincas que se ven.
        visibles = {f["id"] for f in self.visibles}
        if any(i not in visibles for i in self.guia_ids):
            self.filtro, self.cultivo, self.busqueda = "todas", "", ""
        self.cajon_hoy = self.paleta = self.busca_movil = self.capas_abiertas = False
        self.hoja = "asomada"  # en el móvil, que se vea el mapa
        if desde_finca in self.guia_ids:  # esa primero y luego las demás, por urgencia
            self.guia_ids = [desde_finca, *(i for i in self.guia_ids if i != desde_finca)]
        self._ir_guia(0)

    @rx.event
    def guia_siguiente(self):
        if self.guia_paso >= 0:
            self._ir_guia(self.guia_paso + 1)

    @rx.event
    def guia_anterior(self):
        if self.guia_paso > 0:
            self._ir_guia(self.guia_paso - 1)

    def _cerrar_guia(self) -> None:
        self.guia_paso, self.guia_ids, self.guia_hechas = -1, [], []
        self.resaltada = 0

    @rx.event
    async def guia_hecho(self):
        """«Hecho, siguiente»: tacha en «Hoy toca» las tareas de la finca del paso (marca sus alertas como leídas,
        igual que el check de la agenda) y pasa a la siguiente. Si la API no deja, se queda y lo dice."""
        if not (0 <= self.guia_paso < len(self.guia_ids)):
            return
        fid = self.guia_ids[self.guia_paso]
        finca = next((f for f in self.fincas if f["id"] == fid), None)
        if not finca or not finca["puede_editar"]:  # el permiso es el de la finca del paso
            return
        ids = vista.pendientes(finca) if finca else []
        if ids:
            self.marcando = ids[0]
            yield
            hechas = await self._marcar(ids, True)
            self._tras_marcar(ids, hechas, True)
            self.marcando = 0
            if len(hechas) != len(ids):
                return
        self.guia_hechas = [*self.guia_hechas, fid]
        self._ir_guia(self.guia_paso + 1)

    # ---------------------------------------------------------------- bienvenida de Demetreo
    @rx.event
    def bienvenida_siguiente(self):
        if self.bienvenida_activa:
            if self.bienvenida["ultimo"]:
                self.bienvenida_paso, self.bienvenida_vista = -1, "1"
                self._hoja_para_paso()
            else:
                self.bienvenida_paso += 1
                self._hoja_para_paso()

    @rx.event
    def bienvenida_anterior(self):
        if self.bienvenida_paso > 0:
            self.bienvenida_paso -= 1
            self._hoja_para_paso()

    def _hoja_para_paso(self):
        """Franja y «Hoy toca» viven en la hoja de fincas: se abre entera para que se vea lo que explica el paso (la tarjeta
        va encima, arriba). En los demás pasos y al cerrar vuelve a asomada para dejar el mapa a la vista."""
        self.hoja = "completa" if self.bienvenida_zona in ("franja", "hoy") else "asomada"

    @rx.event
    def ver_bienvenida(self):
        """El «?» de la barra: el recorrido otra vez desde el principio (cierra la guía de avisos si estaba abierta)."""
        self._cerrar_guia()
        self.bienvenida_paso = 0
        self._hoja_para_paso()

    @rx.event
    def cerrar_bienvenida(self):
        self.bienvenida_paso = -1
        self.bienvenida_vista = "1"
        self._hoja_para_paso()

    @rx.event
    def terminar_guia(self):
        self._cerrar_guia()

    @rx.event
    def guia_hoy_toca(self):
        """Botón del cierre: termina la guía y abre «Hoy toca» (en el móvil, la hoja entera, donde está la agenda)."""
        self._cerrar_guia()
        self.cajon_hoy = True
        self.hoja = "completa"

    async def _marcar(self, ids: list[int], hecha: bool) -> set[int]:
        """PATCH ``/api/alerts/{id}`` de cada alerta (una tras otra) y devuelve las que la API aceptó."""
        auth = await self.get_state(AuthState)
        base = rx.config.get_config().api_url
        hechas: set[int] = set()
        try:
            async with _cliente() as client:
                for i in ids:
                    r = await client.patch(f"{base}/api/alerts/{int(i)}", json={"acknowledged": bool(hecha)}, headers=auth.headers)
                    if r.status_code != 200:
                        break
                    hechas.add(int(i))
        except httpx.HTTPError:
            pass
        return hechas

    def _tras_marcar(self, pedidas: list[int], hechas: set[int], hecha: bool) -> None:
        vista.marcar_alertas(self.fincas, hechas, hecha)
        self.fincas = list(self.fincas)
        self.error = "" if len(hechas) == len(pedidas) else "No se ha podido marcar la tarea. Vuelve a intentarlo."

    @rx.event
    async def marcar_tarea(self, alerta_id: int, hecha: bool):
        """Tachar (o destachar) una alerta suelta: la marca como leída en la API."""
        tarea = next((t for f in self.fincas for t in f.get("tareas", []) if any(a["id"] == int(alerta_id) for a in t["alertas"])), None)
        if tarea is None or not tarea["puede"]:
            return
        self.marcando = int(alerta_id)
        yield
        hechas = await self._marcar([int(alerta_id)], hecha)
        self._tras_marcar([int(alerta_id)], hechas, hecha)
        self.marcando = 0

    @rx.event
    async def marcar_grupo(self, clave: str, hecha: bool):
        """Tachar (o destachar) una tarea agrupada de «Hoy toca»: marca como leídas TODAS sus alertas.

        Usa la misma llamada que ``marcar_tarea`` (PATCH de cada alerta, sin cambiar la API). Solo manda las
        que aún no están en el estado pedido.
        """
        tarea = next((t for f in self.fincas for t in f.get("tareas", []) if t["clave"] == clave), None)
        if tarea is None or not tarea["puede"]:
            return
        ids = [a["id"] for a in tarea["alertas"] if a["hecha"] != bool(hecha)]
        if not ids:
            return
        self.marcando = int(tarea["alerta_id"])
        yield
        hechas = await self._marcar(ids, hecha)
        self._tras_marcar(ids, hechas, hecha)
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
