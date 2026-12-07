"""El gemelo digital de una parcela: guardar muros y bancales, y la escena 3D (fase 4).

| Ruta                                      | Rol      | Qué hace                                                |
|-------------------------------------------|----------|---------------------------------------------------------|
| PUT  ``/api/parcels/{id}/terreno``        | tecnico  | guarda muros (+ cotas a mano) y calcula los bancales    |
| GET  ``/api/parcels/{id}/gemelo``         | lector   | lo guardado: muros y bancales                           |
| GET  ``/api/parcels/{id}/gemelo/escena``  | lector   | superficie escalonada para el visor 3D                  |
| GET  ``/api/parcels/{id}/gemelo/ortofoto``| lector   | ortofoto alineada con la escena (textura)               |

Se guarda en ``terrain_elements`` (sin tablas nuevas): un ``wall`` por muro (LineString,
``subtype`` = de dónde sale: ``auto``, ``manual`` o ``ajustado``; ``height_m`` = su altura) y un
``terrace`` por bancal (Polygon, ``subtype`` = ``manual`` si su cota se fijó a mano; ``height_m`` =
cota de la plataforma sobre el bancal más bajo). Guardar sustituye el gemelo anterior entero.

Errores como en ``/api/gemelo``: 422 sin contorno o zona demasiado grande; 502 el IGN no
responde; 503 ocupado. Parcela de baja: 409 al guardar.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, Field

from demeter.api import schemas
from demeter.api.auth import ANY, EDITOR
from demeter.api.gemelo import CACHE_IMG, _ERRORES, _http
from demeter.api.geo import polygon_area_m2
from demeter.db import repositorio as repo
from demeter.gemelo import servicio

router = APIRouter(prefix="/api/parcels", tags=["gemelo"])
TIPOS_GEMELO = ("wall", "terrace")


# ---------------------------------------------------------------------------------- esquemas
class MuroGuardar(BaseModel):
    coordinates: list[list[float]] = Field(min_length=2, description="Polilínea [[lon, lat], ...]")
    origen: Literal["auto", "manual", "ajustado"] = "manual"


class CotaFija(BaseModel):
    punto: list[float] = Field(min_length=2, max_length=2, description="[lon, lat] dentro del bancal")
    cota_m: float = Field(ge=0, le=300, description="Cota de la plataforma sobre el bancal más bajo")


class TerrenoGuardar(BaseModel):
    muros: list[MuroGuardar] = Field(max_length=500)
    alturas: list[CotaFija] = Field(default_factory=list, max_length=500)


class MuroDetectadoIn(BaseModel):
    coordinates: list[list[float]] = Field(min_length=2)
    conf: float = 1.0


class EjemploGuardar(BaseModel):
    """Cuerpo de ``POST /api/parcels/{id}/gemelo/ejemplos``: lo detectado frente a lo guardado."""

    consentimiento: bool = Field(description="La persona acepta compartir su corrección para entrenar el detector")
    modelo: str | None = None  # la versión que devolvió /api/gemelo/detectar
    muros_auto: list[MuroDetectadoIn] = Field(max_length=500)
    muros: list[MuroGuardar] = Field(max_length=500)


class EjemploGuardado(BaseModel):
    id: int
    guardado_en_disco: bool  # False si el IGN no respondió: solo quedan las cifras
    muros_anadidos: int
    muros_borrados: int
    correcciones_por_ha: float


class MuroGemelo(BaseModel):
    coordinates: list[list[float]]
    origen: str
    altura_m: float


class BancalGemelo(BaseModel):
    indice: int
    contorno: schemas.Polygon
    area_m2: float
    cota_m: float
    manual: bool
    punto: list[float] | None = Field(default=None, description="[lon, lat] dentro del bancal (para fijar su cota)")


class GemeloParcela(BaseModel):
    muros: list[MuroGemelo]
    bancales: list[BancalGemelo]
    desnivel_m: float


class BancalEscena(BaseModel):
    indice: int
    cota_m: float
    area_m2: float
    manual: bool
    punto: list[float]


class Escena(BaseModel):
    x0: float = Field(description="Nodo (0, 0) en UTM EPSG:25830: esquina noroeste")
    y1: float
    res: float = Field(description="Metros entre nodos")
    nx: int
    ny: int
    epsg: int
    z: str = Field(description="float32 little-endian en base64 (ny × nx, de norte a sur): m sobre el bancal más bajo")
    etiquetas: str = Field(description="int16 en base64: índice del bancal de cada nodo (−1 = muro o fuera)")
    dentro: str = Field(description="uint8 en base64: 1 = nodo dentro de la finca")
    zmin: float
    zmax: float
    desnivel_m: float
    bancales: list[BancalEscena]


# ---------------------------------------------------------------------------------- ayudas
def _contorno(parcel) -> dict:
    if parcel.boundary is None:
        raise HTTPException(422, "La parcela no tiene contorno dibujado: dibújalo antes de hacer su gemelo")
    return parcel.boundary.model_dump()


def _guardados(parcel_id: int) -> tuple[list[dict], list[dict]]:
    """Muros y cotas a mano guardados, listos para volver a construir el gemelo."""
    muros, alturas = [], []
    for e in repo.elements_of(parcel_id, TIPOS_GEMELO):
        if e.type == "wall":
            muros.append({"coordinates": e.geometry.coordinates, "origen": e.subtype or "manual"})
        elif e.subtype == "manual" and e.height_m is not None:
            alturas.append({"punto": servicio.punto_dentro(e.geometry.coordinates[0]), "cota_m": e.height_m})
    return muros, alturas


# ---------------------------------------------------------------------------------- rutas
@router.put("/{parcel_id}/terreno", response_model=GemeloParcela)
def guardar_terreno(parcel_id: int, body: TerrenoGuardar, user: schemas.User = EDITOR):
    """Guarda los muros revisados y los bancales que forman (sustituye al gemelo anterior).

    Las cotas salen del relieve real (MDT02 o MDT de 5 m); ``alturas`` fija la de los bancales que
    contienen esos puntos. La primera vez tarda lo que tarde el IGN en dar el relieve."""
    from demeter.api.routes import _editable_parcel

    boundary = _contorno(_editable_parcel(parcel_id, user))
    muros = [m.model_dump() for m in body.muros]
    try:
        gem = servicio.construir_gemelo(boundary, [m["coordinates"] for m in muros], [a.model_dump() for a in body.alturas])
    except _ERRORES as e:
        raise _http(e)
    r = servicio.resumen_gemelo(gem, muros)
    elementos = [
        schemas.ElementCreate(type="wall", subtype=m["origen"], height_m=max(0.0, m["altura_m"]),
                              geometry=schemas.Geometry(type="LineString", coordinates=m["coordinates"]))
        for m in r["muros"]
    ] + [
        schemas.ElementCreate(type="terrace", subtype="manual" if b["manual"] else None, height_m=max(0.0, b["cota_m"]),
                              geometry=schemas.Geometry(**b["contorno"]))
        for b in r["bancales"]
    ]
    repo.replace_elements(parcel_id, TIPOS_GEMELO, elementos)
    return r


def correcciones(n_auto: int, muros: list[MuroGuardar]) -> tuple[int, int]:
    """``(añadidos, borrados)``: los dibujados a mano y los detectados que ya no están (§5 del plan)."""
    anadidos = sum(1 for m in muros if m.origen == "manual")
    return anadidos, max(0, n_auto - (len(muros) - anadidos))


@router.post("/{parcel_id}/gemelo/ejemplos", response_model=EjemploGuardado, status_code=201)
def guardar_ejemplo(parcel_id: int, body: EjemploGuardar, user: schemas.User = EDITOR):
    """Comparte una corrección del gemelo para entrenar el detector (fase 5 del plan). Solo con consentimiento.

    Guarda los ficheros del ejemplo (ortofoto, MDT y muros, formato de ``demeter.gemelo.dataset``) y su índice
    en ``gemelo_examples``. Si el IGN no responde, se guardan igual las cifras de corrección."""
    from demeter.api.routes import _editable_parcel
    from demeter.gemelo import dataset

    if not body.consentimiento:
        raise HTTPException(422, "Hace falta tu consentimiento para guardar la corrección")
    boundary = _contorno(_editable_parcel(parcel_id, user))
    anadidos, borrados = correcciones(len(body.muros_auto), body.muros)
    area_ha = polygon_area_m2(schemas.Polygon(**boundary)) / 10_000
    carpeta = None
    try:
        bbox, poly = servicio.zona(boundary)
        r = dataset.guardar_ejemplo({
            "bbox": bbox, "poly": poly,
            "muros": [{"pts": servicio.a_utm(m.coordinates), "origen": m.origen} for m in body.muros],
            "muros_auto": [{"pts": servicio.a_utm(m.coordinates), "conf": m.conf} for m in body.muros_auto],
            "meta": {"parcel_id": parcel_id, "modelo": body.modelo, "muros_anadidos": anadidos, "muros_borrados": borrados},
        })
        carpeta = r["id"]
    except Exception:  # noqa: BLE001 — sin IGN o sin disco: las cifras de corrección se guardan igual
        pass
    eid = repo.add_gemelo_example(
        parcel_id=parcel_id, user_id=user.id, folder=carpeta, model_version=body.modelo,
        walls_auto=len(body.muros_auto), walls_final=len(body.muros), walls_added=anadidos, walls_removed=borrados,
        area_ha=round(area_ha, 4),
    )
    return EjemploGuardado(
        id=eid, guardado_en_disco=carpeta is not None, muros_anadidos=anadidos, muros_borrados=borrados,
        correcciones_por_ha=round((anadidos + borrados) / area_ha, 2) if area_ha > 0 else 0.0,
    )


@router.get("/{parcel_id}/gemelo", response_model=GemeloParcela)
def gemelo_guardado(parcel_id: int, user: schemas.User = ANY):
    """Los muros y bancales guardados (listas vacías si aún no tiene gemelo)."""
    from demeter.api.routes import _visible_parcel

    _visible_parcel(parcel_id, user)
    muros, bancales = [], []
    for e in repo.elements_of(parcel_id, TIPOS_GEMELO):
        if e.type == "wall":
            muros.append({"coordinates": e.geometry.coordinates, "origen": e.subtype or "manual", "altura_m": e.height_m or 0.0})
        else:
            poly = schemas.Polygon(coordinates=e.geometry.coordinates)
            bancales.append({"indice": len(bancales), "contorno": poly, "area_m2": polygon_area_m2(poly),
                             "cota_m": e.height_m or 0.0, "manual": e.subtype == "manual"})
    cotas = [b["cota_m"] for b in bancales]
    return {"muros": muros, "bancales": bancales, "desnivel_m": round(max(cotas) - min(cotas), 2) if cotas else 0.0}


@router.get("/{parcel_id}/gemelo/escena", response_model=Escena)
def escena(parcel_id: int, user: schemas.User = ANY):
    """La superficie 3D del gemelo guardado (o del terreno sin muros si aún no tiene)."""
    from demeter.api.routes import _visible_parcel

    parcel, _ = _visible_parcel(parcel_id, user)
    boundary = _contorno(parcel)
    try:
        muros, alturas = _guardados(parcel_id)
        gem = servicio.construir_gemelo(boundary, [m["coordinates"] for m in muros], alturas)
    except _ERRORES as e:
        raise _http(e)
    return servicio.escena(gem)


@router.get("/{parcel_id}/gemelo/ortofoto", response_class=Response, responses={200: {"content": {"image/jpeg": {}}}})
def ortofoto_escena(parcel_id: int, ancho: int = Query(2048, ge=64, le=servicio.ANCHO_ORTO_MAX), user: schemas.User = ANY):
    """Ortofoto de exactamente la caja de la escena: la textura del visor 3D."""
    from demeter.api.routes import _visible_parcel

    parcel, _ = _visible_parcel(parcel_id, user)
    boundary = _contorno(parcel)
    try:
        jpg = servicio.ortofoto_escena_jpeg(servicio.rejilla_de(boundary), ancho)
    except _ERRORES as e:
        raise _http(e)
    return Response(jpg, media_type="image/jpeg", headers=CACHE_IMG)


# ==================================================================================== elementos por tipo
# Editor de la finca por capas (fase 6, docs/plan-editor-finca.md): árboles, invernaderos y tuberías.
#
# | GET  /api/parcels/{id}/elementos?tipos=tree,greenhouse | lector  | los elementos de esos tipos       |
# | PUT  /api/parcels/{id}/elementos?tipos=tree,greenhouse | tecnico | sustituye TODOS los de esos tipos |
#
# Como el gemelo, guardar sustituye de una vez (``repo.replace_elements``): o queda la capa nueva entera o la
# anterior. Muros y bancales no van por aquí (``PUT /terreno`` los calcula).

EDITABLES = {"tree": "Point", "greenhouse": "Polygon", "pipe": "LineString", "path": "LineString"}  # tipo → geometría
MARGEN_GRADOS = 0.0002  # ~20 m: un árbol justo en la linde también vale


class ElementosGuardar(BaseModel):
    elementos: list[schemas.ElementCreate] = Field(max_length=5000)


def _tipos(tipos: str) -> tuple[str, ...]:
    lista = tuple(dict.fromkeys(t.strip() for t in tipos.split(",") if t.strip()))
    malos = [t for t in lista if t not in EDITABLES]
    if not lista or malos:
        raise HTTPException(422, f"tipos admitidos: {', '.join(EDITABLES)}" + (f" (no vale: {', '.join(malos)})" if malos else ""))
    return lista


def _puntos(geom: schemas.Geometry) -> list[list[float]]:
    c = geom.coordinates
    if geom.type == "Point":
        return [c]
    if geom.type == "LineString":
        return c
    return c[0]


def _validar(e: schemas.ElementCreate, tipos: tuple[str, ...], caja: tuple[float, float, float, float] | None) -> None:
    if e.type not in tipos:
        raise HTTPException(422, f"«{e.type}» no está entre los tipos que se guardan ({', '.join(tipos)})")
    if e.geometry.type != EDITABLES[e.type]:
        raise HTTPException(422, f"un «{e.type}» tiene que ser {EDITABLES[e.type]}, no {e.geometry.type}")
    try:
        pts = _puntos(e.geometry)
        ok = all(len(p) >= 2 and all(isinstance(v, (int, float)) for v in p[:2]) for p in pts)
    except (TypeError, IndexError):
        ok = False
    minimo = {"Point": 1, "LineString": 2, "Polygon": 4}[e.geometry.type]
    if not ok or len(pts) < minimo:
        raise HTTPException(422, f"geometría de «{e.type}» no válida")
    if caja:
        w, s, e_, n = caja
        if any(not (w <= p[0] <= e_ and s <= p[1] <= n) for p in pts):
            raise HTTPException(422, f"hay un «{e.type}» fuera de la parcela")


def _caja(parcel) -> tuple[float, float, float, float] | None:
    if parcel.boundary is None:
        return None
    ring = parcel.boundary.coordinates[0]
    lons, lats = [p[0] for p in ring], [p[1] for p in ring]
    m = MARGEN_GRADOS
    return min(lons) - m, min(lats) - m, max(lons) + m, max(lats) + m


class ZonasGuardar(BaseModel):
    zonas: list[schemas.ZonaEditor] = Field(max_length=200)


@router.get("/{parcel_id}/zonas", response_model=list[schemas.Zone])
def zonas(parcel_id: int, user: schemas.User = ANY):
    """Las zonas de cultivo de la parcela (cultivo, árboles o invernadero)."""
    from demeter.api.routes import _visible_parcel

    _visible_parcel(parcel_id, user)
    return repo.crop_zones(parcel_id)


@router.put("/{parcel_id}/zonas", response_model=list[schemas.Zone])
def guardar_zonas(parcel_id: int, body: ZonasGuardar, user: schemas.User = EDITOR):
    """Deja las zonas de cultivo como en el editor: con ``id`` se cambian, sin él se crean y las que faltan
    se quitan. Una zona con riegos apuntados no se puede quitar (409). Cada zona dentro de la parcela."""
    from demeter.api.routes import _editable_parcel

    parcel = _editable_parcel(parcel_id, user)
    caja = _caja(parcel)
    lista = []
    for z in body.zonas:
        pts = z.boundary.coordinates[0] if z.boundary.coordinates else []
        if len(pts) < 4:
            raise HTTPException(422, f"La zona «{z.name}» necesita al menos 3 puntos")
        if caja and not all(caja[0] <= p[0] <= caja[2] and caja[1] <= p[1] <= caja[3] for p in pts):
            raise HTTPException(422, f"La zona «{z.name}» se sale de la parcela")
        try:
            lista.append((z, polygon_area_m2(z.boundary)))
        except ValueError as e:
            raise HTTPException(422, f"La zona «{z.name}»: {e}")
    try:
        return repo.replace_crop_zones(parcel_id, lista)
    except repo.ZoneInUseError as e:
        raise HTTPException(409, str(e))
    except repo.NotFoundError as e:
        raise HTTPException(404, str(e))


@router.get("/{parcel_id}/elementos", response_model=list[schemas.TerrainElement])
def elementos(parcel_id: int, tipos: str = Query(",".join(EDITABLES)), user: schemas.User = ANY):
    """Los árboles, invernaderos, tuberías o caminos de la parcela (``tipos`` separados por comas)."""
    from demeter.api.routes import _visible_parcel

    _visible_parcel(parcel_id, user)
    return repo.elements_of(parcel_id, _tipos(tipos))


@router.put("/{parcel_id}/elementos", response_model=list[schemas.TerrainElement])
def guardar_elementos(parcel_id: int, body: ElementosGuardar, tipos: str = Query(...), user: schemas.User = EDITOR):
    """Sustituye todos los elementos de ``tipos`` por los del cuerpo (lista vacía = quitarlos todos).

    Cada uno debe ser de uno de esos tipos, con su geometría (árbol: Point; invernadero: Polygon;
    tubería y camino: LineString) y dentro de la parcela. 409 si está de baja."""
    from demeter.api.routes import _editable_parcel

    parcel = _editable_parcel(parcel_id, user)
    lista = _tipos(tipos)
    caja = _caja(parcel)
    for e in body.elementos:
        _validar(e, lista, caja)
    return repo.replace_elements(parcel_id, lista, body.elementos)
