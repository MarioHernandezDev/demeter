"""Estado del asistente «Añadir parcela» (``/parcelas/nueva``), fase 1 del gemelo digital.

Pasos: ``ubicar`` → ``contorno`` → ``datos`` → ``listo``. El dibujo vive en el componente React
(:mod:`demeter.components.editor_contorno`), que avisa aquí de cada cambio; este estado guarda el
contorno, el formulario y crea la parcela con ``POST /api/parcels``. Las fases siguientes
(bancales y gemelo 3D) se enganchan después de ``datos``.

Las reglas que no dependen de Reflex (qué paso se puede abrir, el cuerpo de la petición) son
funciones sueltas para poder probarlas sin servidor.
"""

from __future__ import annotations

import reflex as rx

from demeter.state import api
from demeter.state.auth import AuthState

PASOS = ("ubicar", "contorno", "datos", "listo")
TITULOS = {"ubicar": "Ubicar", "contorno": "Contorno", "datos": "Datos", "listo": "Listo"}
ZOOM_DIBUJO = 15.5  # por debajo no se distinguen los árboles: mejor acercarse antes de dibujar
CULTIVOS = ("aguacate", "mango", "chirimoya", "olivo", "almendro", "cítricos", "hortalizas")
ROLES_EDITORES = ("admin", "tecnico")


def cultivo_final(cultivo: str, otro: str) -> str:
    """El cultivo que se guarda: el chip elegido o, con «otro», lo que se haya escrito."""
    return (otro if cultivo == "otro" else cultivo).strip()


def cuerpo(nombre: str, lugar: str, cultivo: str, boundary: dict) -> dict:
    """Cuerpo de ``POST /api/parcels``: el servidor calcula el centro y los m² del contorno."""
    return {"name": nombre.strip(), "location": lugar.strip(), "crop": cultivo.strip(), "boundary": boundary}


def faltan(nombre: str, lugar: str, cultivo: str) -> str:
    """Qué falta en el formulario (vacío si está completo), en una frase."""
    huecos = [t for t, v in (("el nombre", nombre), ("el municipio o paraje", lugar), ("el cultivo", cultivo)) if not v.strip()]
    if not huecos:
        return ""
    return "Falta " + (huecos[0] if len(huecos) == 1 else ", ".join(huecos[:-1]) + " y " + huecos[-1])


def formato_area(m2: float) -> str:
    """``9 600 m²`` o ``1,82 ha`` (como en el editor)."""
    if m2 >= 10_000:
        return f"{m2 / 10_000:.2f}".replace(".", ",").rstrip("0").rstrip(",") + " ha"
    return f"{round(m2):,}".replace(",", ".") + " m²"


class ParcelaNuevaState(rx.State):
    """Asistente «Añadir parcela»."""

    paso: str = "ubicar"
    zoom: float = 0.0

    # Lo que manda el editor
    boundary: dict = {}
    area_m2: float = 0.0
    perimetro_m: int = 0
    lado_max_m: int = 0
    contorno_valido: bool = False
    motivo: str = ""

    # Formulario
    nombre: str = ""
    lugar: str = ""
    lugar_tocado: bool = False  # si el usuario ya escribió el municipio, no se pisa con el automático
    cultivo: str = ""
    cultivo_otro: str = ""

    enviando: bool = False
    error: str = ""
    error_nombre: str = ""
    creada_id: int = 0
    creada_nombre: str = ""
    creada_area: float = 0.0

    # ---------------------------------------------------------------- derivados
    @rx.var
    def indice(self) -> int:
        return PASOS.index(self.paso) if self.paso in PASOS else 0

    @rx.var
    def cerca(self) -> bool:
        return self.zoom >= ZOOM_DIBUJO

    @rx.var
    def area_txt(self) -> str:
        return formato_area(self.area_m2) if self.area_m2 else "—"

    @rx.var
    def creada_area_txt(self) -> str:
        return formato_area(self.creada_area) if self.creada_area else "—"

    @rx.var
    def falta(self) -> str:
        return faltan(self.nombre, self.lugar, cultivo_final(self.cultivo, self.cultivo_otro))

    @rx.var
    def puede_crear(self) -> bool:
        return self.contorno_valido and not self.falta and not self.enviando

    # ---------------------------------------------------------------- carga
    @rx.event
    async def al_entrar(self):
        """``on_load``: solo admin y técnico dan de alta parcelas. Tras crear una, se empieza de cero."""
        auth = await self.get_state(AuthState)
        if auth.is_authenticated and auth.role not in ROLES_EDITORES:
            return rx.redirect("/parcelas")
        if self.paso == "listo":
            self.reset()
        self.error = ""
        return None

    # ---------------------------------------------------------------- editor
    @rx.event
    def poner_contorno(self, datos: dict):
        self.boundary = datos.get("boundary") or {}
        self.area_m2 = float(datos.get("area_m2") or 0)
        self.perimetro_m = int(datos.get("perimetro_m") or 0)
        self.lado_max_m = int(datos.get("lado_max_m") or 0)
        self.contorno_valido = bool(datos.get("valido")) and bool(self.boundary)
        self.motivo = str(datos.get("motivo") or "")
        # un borrador ya cerrado (se recargó la página): directamente a revisar el contorno
        if self.paso == "ubicar" and self.contorno_valido:
            self.paso = "contorno"

    @rx.event
    def poner_vista(self, datos: dict):
        self.zoom = float(datos.get("zoom") or 0)

    @rx.event
    def poner_lugar(self, texto: str):
        if not self.lugar_tocado:
            self.lugar = str(texto)[:100]

    # ---------------------------------------------------------------- pasos
    @rx.event
    def ir(self, paso: str):
        """Cambiar de paso. No se salta hacia delante sin lo que pide cada uno."""
        if paso not in PASOS or self.paso == "listo":
            return
        if paso in ("datos", "listo") and not self.contorno_valido:
            return
        if paso == "listo":
            return  # a «listo» solo se llega creando la parcela
        self.paso = paso
        self.error = ""

    @rx.event
    def otra(self):
        """«Añadir otra» desde «listo»: todo de cero (el editor borra su dibujo al salir de «listo»)."""
        self.reset()

    # ---------------------------------------------------------------- formulario
    @rx.event
    def poner_nombre(self, valor: str):
        self.nombre = valor[:100]
        self.error_nombre = ""

    @rx.event
    def escribir_lugar(self, valor: str):
        self.lugar = valor[:100]
        self.lugar_tocado = True

    @rx.event
    def elegir_cultivo(self, valor: str):
        self.cultivo = valor

    @rx.event
    def poner_cultivo_otro(self, valor: str):
        self.cultivo_otro = valor[:60]

    @rx.event
    async def crear(self):
        if not self.puede_crear:
            return
        self.enviando = True
        self.error = self.error_nombre = ""
        yield
        token = (await self.get_state(AuthState)).token
        body = cuerpo(self.nombre, self.lugar, cultivo_final(self.cultivo, self.cultivo_otro), self.boundary)
        try:
            p = await api.send("POST", "/api/parcels", token, body)
        except api.ApiError as exc:
            self.enviando = False
            if exc.caducada:
                yield AuthState.sesion_caducada
            elif exc.status == 409:
                self.error_nombre = exc.detail or "Ya tienes una parcela con ese nombre"
            elif exc.status == 0:
                self.error = "No se puede conectar con el servidor. Tu dibujo sigue guardado: vuelve a intentarlo."
            else:
                self.error = f"No se ha podido crear la parcela ({exc.detail or exc.status})."
            return
        self.enviando = False
        self.creada_id = int(p["id"])
        self.creada_nombre = p["name"]
        self.creada_area = float(p.get("area_m2") or 0)
        self.paso = "listo"
        yield rx.toast.success(f"«{p['name']}» ya está en tus parcelas")
