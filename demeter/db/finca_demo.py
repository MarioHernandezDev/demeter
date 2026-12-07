"""«Finca Los Cerros»: una finca de demostración completa, para recrearla en cualquier servidor de Demeter.

Aguacate en Salobreña, 9.600 m² con dos sectores de riego, 222 árboles, una balsa de 40.000 L con su sensor de nivel,
cinco sensores (dos de humedad del suelo, temperatura, humedad ambiente y nivel de la balsa), una tubería principal con
seis mangueras de goteo siguiendo las filas, el gemelo 3D y 30 días de lecturas con sentido. Es lo que se hizo a mano en
el editor de fincas, guardado como datos (``fincas_demo/los_cerros.json``) para no tener que repetirlo.

    python -m demeter.db.finca_demo                                   # contra http://localhost:8000
    python -m demeter.db.finca_demo --api https://demeter.ejemplo.org  # contra otro servidor (p. ej. el desplegado)

**Habla con la API**, como lo haría el editor y la app del móvil, no con la base de datos: por eso vale igual contra tu
portátil, contra Docker o contra el servidor del instituto, y pasa por las mismas comprobaciones (geometría dentro de la
parcela, permisos, rangos). Pide un usuario **técnico o administrador** (por defecto ``admin``; la contraseña, en
``DEMETER_ADMIN_PASSWORD`` o la pregunta) y la clave de ingesta para el histórico (``DEMETER_INGEST_KEY``).

- **Entra en el grupo «Demo»** (el del seed, con el administrador, el técnico y el lector): así la ven las tres cuentas
  y no solo quien la crea. Lo busca con ``GET /api/groups`` y pasa su ``group_id`` al crear la finca. Si la cuenta no
  está en ningún grupo con ese nombre, la finca queda personal y lo dice. Un lector del grupo no puede crearla (403).
- **No duplica:** si ya hay una finca activa con ese nombre, no toca nada.
- **Si falla a medias**, deja la finca de baja (con un administrador) para poder repetirlo.
- **Un servidor, una vez.** ``reset_demo`` borra la base de datos y con ella esta finca: hay que volver a lanzarlo.
- El histórico va por ``POST /sensors/{id}/data/batch`` (no abre alertas) y se parece al del simulador: mismos modelos.
- El gemelo 3D (los bancales) necesita el relieve del IGN: sin internet se salta ese paso y se genera después, al abrir
  «Editar gemelo» en el panel de la finca.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import sys
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from simulator.historico import PASO, ajustar, redondear_al_minuto, tiempo_de_cada_dia
from simulator.modelos import HumedadSuelo, crear_modelo

DIR_DATOS = Path(__file__).parent / "fincas_demo"
DATOS = DIR_DATOS / "los_cerros.json"
FINCAS = {"parcela_por_defecto": DIR_DATOS / "parcela_por_defecto.json", "los_cerros": DATOS}
LOTE = 1000  # lecturas por llamada del histórico (el máximo de la API)
TIMEOUT_S = 120  # el gemelo 3D la primera vez tarda lo que tarde el IGN


class ErrorFinca(Exception):
    """Algo ha ido mal y se dice en cristiano."""


def cargar_datos(ruta: Path = DATOS) -> dict:
    return json.loads(Path(ruta).read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------------------
# Cómo se habla con el servidor (se cambia en las pruebas)
# ---------------------------------------------------------------------------------------


class HttpApi:
    """Llamadas a la API con solo la librería estándar (como ``simulator/cliente.py``)."""

    def __init__(self, base: str, timeout: float = TIMEOUT_S):
        self.base = base.rstrip("/")
        self.timeout = timeout

    def pedir(self, metodo: str, ruta: str, cuerpo=None, cabeceras: dict | None = None) -> tuple[int, object]:
        datos = None if cuerpo is None else json.dumps(cuerpo).encode()
        peticion = urllib.request.Request(
            self.base + ruta, data=datos, method=metodo,
            headers={"Content-Type": "application/json", **(cabeceras or {})},
        )
        try:
            with urllib.request.urlopen(peticion, timeout=self.timeout) as r:
                return r.status, _json(r.read())
        except urllib.error.HTTPError as e:
            return e.code, _json(e.read())
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            raise ErrorFinca(f"No se puede conectar con {self.base} ({getattr(e, 'reason', e)})") from e


class ApiLocal:
    """La misma API, pero dentro de este proceso y sin servidor (``TestClient``): así ``reset_demo`` deja la
    «Parcela por defecto» hecha al desplegar, sin tener la app arrancada ni un comando aparte."""

    def __init__(self):
        from fastapi.testclient import TestClient

        from demeter.api.app import api

        self._cliente = TestClient(api)

    def pedir(self, metodo: str, ruta: str, cuerpo=None, cabeceras: dict | None = None) -> tuple[int, object]:
        r = self._cliente.request(metodo, ruta, json=cuerpo, headers=cabeceras or {})
        return r.status_code, _json(r.content)


def _json(crudo: bytes):
    try:
        return json.loads(crudo)
    except ValueError:
        return None


# ---------------------------------------------------------------------------------------
# El histórico: los mismos modelos que el simulador
# ---------------------------------------------------------------------------------------


def lecturas(codigo: str, tipo: str, dias: int, semilla: int, fin: datetime | None = None) -> Iterator[tuple[datetime, float]]:
    """Una lectura por minuto durante ``dias`` días que terminan en ``fin`` (por defecto, ahora), de más antigua a más reciente.

    Igual que ``simulator.historico``: el modelo del tipo de sensor, con el tiempo de cada día (temperatura y nubosidad
    cambian de un día a otro) y la lluvia que moja el suelo. Con la misma semilla sale siempre lo mismo."""
    modelo = crear_modelo(codigo, tipo, semilla)
    ultimo = redondear_al_minuto(fin or datetime.now(timezone.utc))
    total = dias * 24 * 60
    instante = ultimo - (total - 1) * PASO
    tiempo = tiempo_de_cada_dia(dias + 2, semilla)
    dia_cero = instante.date()
    anterior = -1
    for _ in range(total):
        numero = (instante.date() - dia_cero).days
        dia = tiempo[numero]
        if numero != anterior:
            anterior = numero
            if dia.lluvia and isinstance(modelo, HumedadSuelo):
                modelo.humedad = min(modelo.humedad + 6.0, 56.0)  # llueve: el suelo se moja un poco
        yield instante, ajustar(tipo, modelo.avanzar(instante, PASO), dia)
        instante += PASO


def _lotes(iterable, n: int):
    lote = []
    for x in iterable:
        lote.append(x)
        if len(lote) == n:
            yield lote
            lote = []
    if lote:
        yield lote


# ---------------------------------------------------------------------------------------
# Crear la finca
# ---------------------------------------------------------------------------------------


# El grupo del seed (``demeter.db.seed.GRUPO_DEMO``). Se repite aquí a propósito: este módulo solo habla con la API
# y no importa la base de datos; una prueba comprueba que los dos nombres siguen coincidiendo.
GRUPO_DEMO = "Demo"


@dataclass
class Resumen:
    ya_existia: bool = False
    id_finca: int | None = None
    grupo: str | None = None  # el grupo en el que se ha creado la finca; ``None`` si es personal
    arboles: int = 0
    tuberias: int = 0
    zonas: int = 0
    sensores: dict[str, str] = field(default_factory=dict)  # código -> tipo
    deposito: str = ""
    lecturas: int = 0
    avisos: list[str] = field(default_factory=list)


def _ok(paso: str, estado: int, cuerpo, validos=(200, 201, 204)):
    if estado not in validos:
        detalle = cuerpo.get("detail") if isinstance(cuerpo, dict) else cuerpo
        raise ErrorFinca(f"{paso}: el servidor responde {estado} ({detalle})")
    return cuerpo


def movimientos_de_ejemplo(hoy: date | None = None) -> list[dict]:
    """Ingresos y gastos de ejemplo de los últimos ~3 meses, con fechas relativas a ``hoy`` (así Economía nunca sale vacía
    ni caducada). El agua sube algo este mes respecto al anterior, para que se vea la recomendación."""
    hoy = hoy or datetime.now(timezone.utc).date()
    mes = hoy.replace(day=1)

    def mov(meses_atras: int, dia: int, kind: str, categoria: str, importe: float, texto: str) -> dict:
        ref = mes
        for _ in range(meses_atras):
            ref = (ref - timedelta(days=1)).replace(day=1)
        fecha = min(ref.replace(day=dia), hoy)
        return {"kind": kind, "category": categoria, "amount": importe, "occurred_on": fecha.isoformat(), "description": texto}

    return [
        mov(2, 5, "expense", "agua", 410.0, "Recibo de agua de riego"),
        mov(2, 12, "expense", "abono", 680.0, "Abono orgánico para aguacate"),
        mov(2, 20, "expense", "mano_obra", 520.0, "Poda y limpieza de calles"),
        mov(2, 27, "income", "venta", 1850.0, "Venta de aguacate a la cooperativa"),
        mov(1, 4, "expense", "agua", 430.0, "Recibo de agua de riego"),
        mov(1, 11, "expense", "maquinaria", 240.0, "Revisión del sistema de goteo"),
        mov(1, 18, "expense", "mano_obra", 480.0, "Jornales de recolección"),
        mov(1, 26, "income", "venta", 2400.0, "Venta de aguacate a la cooperativa"),
        mov(0, 2, "expense", "agua", 560.0, "Recibo de agua de riego"),
        mov(0, 3, "expense", "abono", 310.0, "Abono de cobertera"),
        mov(0, 5, "income", "venta", 900.0, "Venta directa en el mercado local"),
    ]


def crear_finca(
    api,
    datos: dict,
    usuario: str,
    contrasena: str,
    clave_ingesta: str,
    dias: int = 30,
    con_historico: bool = True,
    con_terreno: bool = True,
    avisar=lambda texto: None,
) -> Resumen:
    """Crea la finca de ``datos`` (ver ``los_cerros.json``) a través de ``api``. ``api.pedir(metodo, ruta, cuerpo, cabeceras)``."""
    r = Resumen()
    estado, cuerpo = api.pedir("POST", "/api/auth/login", {"username": usuario, "password": contrasena})
    if estado in (401, 403, 429):
        raise ErrorFinca(f"No se puede entrar como «{usuario}»: {cuerpo.get('detail') if isinstance(cuerpo, dict) else estado}")
    sesion = {"Authorization": f"Bearer {_ok('Entrar', estado, cuerpo)['access_token']}"}

    def llamar(paso, metodo, ruta, cuerpo=None, validos=(200, 201, 204), cabeceras=None):
        e, c = api.pedir(metodo, ruta, cuerpo, cabeceras or sesion)
        return _ok(paso, e, c, validos)

    # ¿ya está? Una finca activa con ese nombre: no se toca nada.
    existentes = llamar("Mirar las fincas", "GET", "/api/parcels")
    previa = next((p for p in existentes if p.get("is_active", True)
                   and p["name"].strip().lower() == datos["nombre"].strip().lower()), None)
    if previa:
        r.ya_existia, r.id_finca = True, previa["id"]
        return r

    # ¿En qué grupo va? En «Demo» si la cuenta es miembro (entre varios con ese nombre, prefiere uno donde pueda crear
    # fincas). Se pasa el ``group_id`` aunque sea lector: así es la API la que dice que no (403) y no se crea una
    # finca personal que nadie más vería. Sin grupo «Demo», queda personal y se avisa.
    grupos = llamar("Mirar los grupos", "GET", "/api/groups")
    candidatos = [g for g in grupos if g["name"].strip().lower() == GRUPO_DEMO.lower()]
    demo = next((g for g in candidatos if g.get("puede_crear_fincas")), candidatos[0] if candidatos else None)
    if demo is None:
        r.avisos.append(f"No eres miembro de ningún grupo «{GRUPO_DEMO}»: la finca queda personal y solo la verás tú. "
                        "Para compartirla, mete a las cuentas de la demo en un grupo y créala desde ahí")

    creada = None
    try:
        avisar("Creando la finca…")
        cuerpo_finca = {"name": datos["nombre"], "location": datos["municipio"], "crop": datos["cultivo"],
                        "boundary": datos["contorno"]}
        if demo is not None:
            cuerpo_finca["group_id"] = demo["id"]
        creada = llamar("Crear la finca", "POST", "/api/parcels", cuerpo_finca)
        r.grupo = demo["name"] if demo is not None else None
        pid = r.id_finca = creada["id"]

        if con_terreno:
            avisar("Generando el gemelo 3D (necesita el relieve del IGN)…")
            e, c = api.pedir("PUT", f"/api/parcels/{pid}/terreno", {"muros": [], "alturas": []}, sesion)
            if e not in (200, 201):  # sin internet o sin relieve: la finca funciona igual
                r.avisos.append(f"El gemelo 3D no se ha podido generar ({e}); se hace al abrir «Editar gemelo» en el panel de la finca")

        avisar("Dibujando los sectores…")
        zonas = [{"name": z["nombre"], "kind": z["tipo"], "crop": z["cultivo"], "boundary": z["contorno"]} for z in datos["zonas"]]
        r.zonas = len(llamar("Guardar los sectores", "PUT", f"/api/parcels/{pid}/zonas", {"zonas": zonas}))

        avisar("Dando de alta los sensores…")
        por_rol: dict[str, str] = {}
        for s in datos["sensores"]:
            nuevo = llamar("Dar de alta un sensor", "POST", f"/api/parcels/{pid}/sensors", {
                "type": s["tipo"], "latitude": s["lat"], "longitude": s["lon"], "description": s["descripcion"]})
            r.sensores[nuevo["id"]] = s["tipo"]
            por_rol.setdefault(s["tipo"], nuevo["id"])

        avisar("Poniendo la balsa…")
        dep = datos["deposito"]
        balsa = {"name": dep["nombre"], "capacity_l": dep["litros"], "latitude": dep["lat"], "longitude": dep["lon"]}
        if dep.get("sensor_de_nivel") in por_rol:
            balsa["level_sensor_id"] = por_rol[dep["sensor_de_nivel"]]
        r.deposito = llamar("Dar de alta la balsa", "POST", f"/api/parcels/{pid}/tanks", balsa)["name"]

        avisar("Plantando los árboles y tendiendo el riego…")
        elementos = [
            {"type": "tree", "subtype": datos["arboles"]["cultivo"], "geometry": {"type": "Point", "coordinates": p}}
            for p in datos["arboles"]["puntos"]
        ] + [
            {"type": "pipe", "subtype": t["tipo"], "geometry": {"type": "LineString", "coordinates": t["puntos"]}}
            for t in datos["tuberias"]
        ]
        llamar("Guardar árboles y tuberías", "PUT", f"/api/parcels/{pid}/elementos?tipos=tree,pipe", {"elementos": elementos})
        r.arboles = len(datos["arboles"]["puntos"])
        r.tuberias = len(datos["tuberias"])

        if datos.get("agua") and datos["agua"] != creada.get("water_source", "deposito"):
            llamar("Cambiar el origen del agua", "PATCH", f"/api/parcels/{pid}/water-source", {"water_source": datos["agua"]})

        avisar("Apuntando los ingresos y gastos de ejemplo…")
        for m in movimientos_de_ejemplo():
            llamar("Apuntar un movimiento", "POST", f"/api/parcels/{pid}/transactions", m)

        if con_historico:
            semilla = datos["historico"]["semilla"]
            clave = {"X-API-Key": clave_ingesta}
            for codigo, tipo in r.sensores.items():
                avisar(f"Cargando {dias} días de lecturas de {codigo}…")
                for lote in _lotes(lecturas(codigo, tipo, dias, semilla), LOTE):
                    cuerpo = {"readings": [{"timestamp": t.isoformat().replace("+00:00", "Z"), "value": v} for t, v in lote]}
                    e, c = api.pedir("POST", f"/api/sensors/{codigo}/data/batch", cuerpo, clave)
                    if e == 401:
                        raise ErrorFinca("La clave de ingesta no es correcta (--clave-ingesta o DEMETER_INGEST_KEY)")
                    r.lecturas += _ok(f"Histórico de {codigo}", e, c)["stored"]
    except ErrorFinca:
        if creada:  # que se pueda repetir: la baja libera el nombre
            api.pedir("PATCH", f"/api/parcels/{creada['id']}", {"is_active": False}, sesion)
        raise
    return r


def crear_parcela_por_defecto(dias: int = 7, con_terreno: bool = True, avisar=lambda texto: None) -> Resumen:
    """Crea la «Parcela por defecto» en la base de datos de este proceso, como administrador del seed.

    Es lo que hace ``reset_demo`` tras el seed: la finca sale con el resto de la app. No duplica si ya está.
    Sin internet no hay relieve del IGN: la finca se crea igual, sin gemelo 3D (queda en ``avisos``).
    """
    from demeter.api.routes import INGEST_KEY
    from demeter.db.seed import DEMO_PASSWORD

    return crear_finca(
        ApiLocal(), cargar_datos(FINCAS["parcela_por_defecto"]), "admin", DEMO_PASSWORD, INGEST_KEY,
        dias=dias, con_terreno=con_terreno, avisar=avisar,
    )


# ---------------------------------------------------------------------------------------
# Línea de órdenes
# ---------------------------------------------------------------------------------------


def _opciones(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m demeter.db.finca_demo",
        description="Crea la finca de demostración completa («Parcela por defecto») en un servidor de Demeter.",
        epilog="No duplica: si la finca ya existe, no hace nada.",
    )
    p.add_argument("--api", default=os.environ.get("DEMETER_API_URL", "http://localhost:8000"),
                   help="dirección del servidor. Por defecto: %(default)s (con Docker, http://localhost:3000)")
    p.add_argument("--finca", choices=sorted(FINCAS), default="parcela_por_defecto",
                   help="qué finca crear (mismos datos, distinto nombre). Por defecto: %(default)s")
    p.add_argument("--usuario", default="admin", help="usuario técnico o administrador. Por defecto: %(default)s")
    p.add_argument("--clave-ingesta", default=os.environ.get("DEMETER_INGEST_KEY", "demo-ingest-key"),
                   help="clave de ingesta, para el histórico. Por defecto: DEMETER_INGEST_KEY o la de la demo")
    p.add_argument("--dias", type=int, default=30, help="días de histórico. Por defecto: %(default)s")
    p.add_argument("--sin-historico", action="store_true", help="no cargar lecturas antiguas")
    p.add_argument("--sin-gemelo", action="store_true", help="no generar el gemelo 3D (no necesita internet)")
    o = p.parse_args(argv)
    if not 1 <= o.dias <= 90:
        p.error("--dias tiene que estar entre 1 y 90")
    return o


def main(argv: list[str] | None = None) -> int:
    o = _opciones(argv)
    contrasena = os.environ.get("DEMETER_ADMIN_PASSWORD") or getpass.getpass(f"Contraseña de «{o.usuario}» en {o.api}: ")
    datos = cargar_datos(FINCAS[o.finca])
    nombre = datos["nombre"]
    try:
        r = crear_finca(
            HttpApi(o.api), datos, o.usuario, contrasena, o.clave_ingesta, dias=o.dias,
            con_historico=not o.sin_historico, con_terreno=not o.sin_gemelo, avisar=lambda t: print(" ", t, flush=True),
        )
    except ErrorFinca as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    if r.ya_existia:
        print(f"«{nombre}» ya existe (parcela {r.id_finca}): no he tocado nada.")
        return 0
    donde = f", en el grupo «{r.grupo}»" if r.grupo else ", personal"
    print(f"Listo: «{nombre}» (parcela {r.id_finca}{donde}) con {r.arboles} árboles, {r.zonas} sectores, "
          f"{r.tuberias} tuberías, la balsa «{r.deposito}», {len(r.sensores)} sensores ({', '.join(r.sensores)}) "
          f"y {r.lecturas} lecturas.")
    for aviso in r.avisos:
        print("Aviso:", aviso)
    return 0


if __name__ == "__main__":
    sys.exit(main())
