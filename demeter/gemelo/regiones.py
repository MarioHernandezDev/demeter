"""Muros + contorno → bancales con su cota: el «gemelo» de una finca abancalada (fase 4).

Es la versión de servidor del ``rebuild()`` de la demo (``demo/gemelo/index.html``), sobre una
rejilla UTM (EPSG:25830) de ``res`` metros:

1. **Rasterizar** el contorno (máscara) y los muros (barreras). Cada muro se alarga 1,5 m por cada
   extremo para que enganche con el borde o con otro muro y, si aun así queda suelto, se prolonga
   en línea recta hasta el borde del terreno o hasta otro muro (máx. 100 m).
2. **Bancales** = trozos del terreno separados por muros (vecindad a 4). Los de menos de 3 m² se
   tratan como parte del muro.
3. **Cota** de cada bancal = altura media del relieve real dentro de él (MDT02 si lo hay, si no el
   MDT de 5 m), referida al bancal más bajo. Así el desnivel total sale del terreno y no de una
   altura de muro fija. Se puede fijar a mano con un punto dentro del bancal.
4. **Altura de cada muro** = diferencia de cota entre los bancales que separa (mediana a lo largo).
5. **Polígono** de cada bancal: borde de sus celdas, simplificado (Ramer-Douglas-Peucker).
6. **Superficie 3D**: plataformas planas, muros verticales (la celda de muro toma la cota del
   bancal más alto que toca) y, fuera de la finca, el relieve real con la misma referencia.

Todo en metros UTM; :mod:`.servicio` traduce a ``[lon, lat]``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage as ndi

MARGEN_M = 10.0  # alrededor del contorno: se ve el relieve de alrededor en 3D
EXTENSION_EXTREMO_M = 1.5
EXTENSION_MAX_M = 100.0
MIN_BANCAL_M2 = 3.0
CUATRO = ndi.generate_binary_structure(2, 1)


def resolucion(lado_m: float) -> float:
    """Metros por celda: fina para fincas pequeñas (muros precisos), más gruesa si es grande."""
    return 0.5 if lado_m <= 300 else 1.0


@dataclass
class Rejilla:
    """Rejilla de nodos: el nodo (fila r, columna c) está en ``(x0 + c·res, y1 − r·res)``."""

    x0: float
    y1: float
    res: float
    nx: int
    ny: int

    def a_px(self, pts) -> list[tuple[float, float]]:
        return [((x - self.x0) / self.res, (self.y1 - y) / self.res) for x, y in pts]

    def a_utm(self, c: float, r: float) -> tuple[float, float]:
        return self.x0 + c * self.res, self.y1 - r * self.res

    @property
    def x1(self) -> float:
        return self.x0 + (self.nx - 1) * self.res

    @property
    def y0(self) -> float:
        return self.y1 - (self.ny - 1) * self.res


def rejilla_para(poly_utm, margen_m: float = MARGEN_M, res: float | None = None) -> Rejilla:
    xs, ys = [p[0] for p in poly_utm], [p[1] for p in poly_utm]
    x0, x1 = min(xs) - margen_m, max(xs) + margen_m
    y0, y1 = min(ys) - margen_m, max(ys) + margen_m
    res = res or resolucion(max(x1 - x0, y1 - y0))
    nx, ny = int(math.ceil((x1 - x0) / res)) + 1, int(math.ceil((y1 - y0) / res)) + 1
    return Rejilla(x0=x0, y1=y1, res=res, nx=nx, ny=ny)


# ------------------------------------------------------------------------------------ rasterizar
def mascara(rej: Rejilla, poly_utm) -> np.ndarray:
    im = Image.new("1", (rej.nx, rej.ny), 0)
    ImageDraw.Draw(im).polygon(rej.a_px(poly_utm), fill=1, outline=1)
    return np.asarray(im, dtype=bool)


def _alargar(p: np.ndarray, metros: float) -> np.ndarray:
    """Añade ``metros`` en línea recta por cada extremo de la polilínea."""
    if len(p) < 2:
        return p
    a = p[0] - p[1]
    b = p[-1] - p[-2]
    a = a / (np.hypot(*a) or 1)
    b = b / (np.hypot(*b) or 1)
    return np.vstack([p[0] + a * metros, p, p[-1] + b * metros])


def barreras(rej: Rejilla, muros_utm: list, mask: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """``(barrera bool, dueño int32)``: celdas de muro y qué muro (índice) las ocupa (−1 = ninguno)."""
    im = Image.new("I", (rej.nx, rej.ny), 0)
    dib = ImageDraw.Draw(im)
    curvas = []
    for w, pts in enumerate(muros_utm):
        p = np.asarray(pts, float)
        if len(p) < 2:
            curvas.append(None)
            continue
        p = _alargar(p, EXTENSION_EXTREMO_M)
        curvas.append(p)
        dib.line(rej.a_px(p), fill=w + 1, width=1)
    duenio = np.asarray(im, dtype=np.int32) - 1
    barrera = duenio >= 0

    # extremos sueltos: seguir recto hasta el borde del terreno o hasta otro muro
    paso = rej.res * 0.5
    for w, p in enumerate(curvas):
        if p is None or len(p) < 3:
            continue
        for q in (p, p[::-1]):
            e = q[-1]
            k = len(q) - 2
            while k > 0 and np.hypot(*(e - q[k])) < 4:
                k -= 1
            d = e - q[k]
            d = d / (np.hypot(*d) or 1)
            camino, ok = [], False
            t = paso
            while t <= EXTENSION_MAX_M:
                x, y = e + d * t
                c, r = int(round((x - rej.x0) / rej.res)), int(round((rej.y1 - y) / rej.res))
                if not (0 <= c < rej.nx and 0 <= r < rej.ny) or not mask[r, c]:
                    ok = True
                    break
                vecinos = duenio[max(0, r - 1): r + 2, max(0, c - 1): c + 2]
                if ((vecinos >= 0) & (vecinos != w)).any():
                    camino.append((r, c))
                    ok = True
                    break
                camino.append((r, c))
                t += paso
            if ok:
                for r, c in camino:
                    duenio[r, c] = w
                    barrera[r, c] = True
    return barrera, duenio


# ------------------------------------------------------------------------------------ polígonos
def _anillo(region: np.ndarray) -> list[tuple[float, float]]:
    """Borde exterior de una región (celdas True) como lista de esquinas (columna, fila), sentido horario."""
    r, c = np.nonzero(region)
    if r.size == 0:
        return []
    pad = np.pad(region, 1)
    rr, cc = r + 1, c + 1
    aristas: dict[tuple[int, int], list[tuple[int, int]]] = {}

    def add(a, b):
        aristas.setdefault(a, []).append(b)

    # esquina (fila, col) en coordenadas de esquina: la celda (r, c) va de (r, c) a (r+1, c+1)
    for y, x in zip(r[~pad[rr - 1, cc]], c[~pad[rr - 1, cc]]):
        add((y, x), (y, x + 1))  # arriba, hacia la derecha
    for y, x in zip(r[~pad[rr, cc + 1]], c[~pad[rr, cc + 1]]):
        add((y, x + 1), (y + 1, x + 1))  # derecha, hacia abajo
    for y, x in zip(r[~pad[rr + 1, cc]], c[~pad[rr + 1, cc]]):
        add((y + 1, x + 1), (y + 1, x))  # abajo, hacia la izquierda
    for y, x in zip(r[~pad[rr, cc - 1]], c[~pad[rr, cc - 1]]):
        add((y + 1, x), (y, x))  # izquierda, hacia arriba

    lazos = []
    while aristas:
        inicio = next(iter(aristas))
        lazo = [inicio]
        actual = inicio
        while True:
            salidas = aristas.get(actual)
            if not salidas:
                break
            sig = salidas.pop()
            if not salidas:
                del aristas[actual]
            if sig == inicio:
                break
            lazo.append(sig)
            actual = sig
        lazos.append(lazo)
    mayor = max(lazos, key=len)
    return [(float(x), float(y)) for y, x in mayor]


def _rdp(p: np.ndarray, eps: float) -> np.ndarray:
    if len(p) < 3:
        return p
    a, b = p[0], p[-1]
    ab = b - a
    n = np.hypot(*ab)
    if n == 0:
        d = np.hypot(*(p - a).T)
    else:
        d = np.abs(ab[0] * (p[:, 1] - a[1]) - ab[1] * (p[:, 0] - a[0])) / n
    k = int(np.argmax(d))
    if d[k] > eps:
        return np.vstack([_rdp(p[: k + 1], eps)[:-1], _rdp(p[k:], eps)])
    return np.array([a, b])


def poligono_utm(rej: Rejilla, region: np.ndarray, eps_m: float | None = None) -> list[list[float]]:
    """Anillo cerrado en UTM del borde de la región, simplificado."""
    esquinas = _anillo(region)
    if len(esquinas) < 3:
        return []
    # esquina (col, fila) → UTM: la celda c va de c−0,5 a c+0,5 en nodos
    pts = np.array([rej.a_utm(cx - 0.5, ry - 0.5) for cx, ry in esquinas])
    # RDP sobre un anillo: se parte por el punto más alejado del primero
    lejos = int(np.argmax(np.hypot(*(pts - pts[0]).T)))
    eps = eps_m if eps_m is not None else rej.res * 0.75
    a = _rdp(np.vstack([pts[: lejos + 1]]), eps)
    b = _rdp(np.vstack([pts[lejos:], pts[:1]]), eps)
    anillo = np.vstack([a[:-1], b])
    if len(anillo) < 4:
        return []
    return [[round(float(x), 2), round(float(y), 2)] for x, y in anillo]


def punto_interior(rej: Rejilla, region: np.ndarray) -> tuple[float, float]:
    """Un punto que cae seguro dentro de la región: el más alejado de su borde."""
    dist = ndi.distance_transform_edt(region)
    r, c = np.unravel_index(int(np.argmax(dist)), dist.shape)
    return rej.a_utm(c, r)


# ------------------------------------------------------------------------------------ gemelo
@dataclass
class Bancal:
    indice: int
    celdas: int
    area_m2: float
    media_m: float
    cota_m: float
    manual: bool
    anillo_utm: list = field(default_factory=list)
    punto_utm: tuple = (0.0, 0.0)


@dataclass
class Gemelo:
    rejilla: Rejilla
    etiquetas: np.ndarray  # (ny, nx) int32: índice de bancal, −1 = muro o fuera
    z: np.ndarray  # (ny, nx) float32: superficie del gemelo (m sobre el bancal más bajo)
    mascara: np.ndarray
    bancales: list[Bancal]
    alturas_muros: list[float]  # por muro, en el mismo orden

    @property
    def desnivel_m(self) -> float:
        cotas = [b.cota_m for b in self.bancales]
        return round(max(cotas) - min(cotas), 2) if cotas else 0.0


def relieve_en(rej: Rejilla, dem) -> np.ndarray:
    """Alturas del MDT ``(z, xll, yll, cs)`` en los nodos de la rejilla (bilineal)."""
    z, xll, yll, cs = dem
    top = yll + z.shape[0] * cs
    cols = rej.x0 + np.arange(rej.nx) * rej.res
    filas = rej.y1 - np.arange(rej.ny) * rej.res
    cc, rr = np.broadcast_arrays((cols[None, :] - xll) / cs - 0.5, (top - filas[:, None]) / cs - 0.5)
    return ndi.map_coordinates(np.asarray(z, np.float32), [rr, cc], order=1, mode="nearest").astype(np.float32)


def construir(poly_utm, muros_utm: list, dem, alturas: list | None = None, res: float | None = None) -> Gemelo:
    """El gemelo de la finca. ``alturas``: ``[(x, y, cota_m), ...]`` fijadas a mano (UTM)."""
    rej = rejilla_para(poly_utm, res=res)
    mask = mascara(rej, poly_utm)
    barrera, duenio = barreras(rej, muros_utm, mask)
    libre = mask & ~barrera
    etiquetas, n = ndi.label(libre, structure=CUATRO)
    etiquetas = etiquetas.astype(np.int32) - 1  # −1 = muro o fuera

    # trozos diminutos → parte del muro
    if n:
        tam = np.bincount(etiquetas[etiquetas >= 0].ravel(), minlength=n)
        pequenos = tam < math.ceil(MIN_BANCAL_M2 / rej.res**2)
        if pequenos.any():
            quitar = (etiquetas >= 0) & pequenos[np.clip(etiquetas, 0, None)]
            barrera |= quitar
            etiquetas[quitar] = -1
            nuevo = np.full(n, -1, np.int32)
            nuevo[~pequenos] = np.arange(int((~pequenos).sum()))
            etiquetas = np.where(etiquetas >= 0, nuevo[np.clip(etiquetas, 0, None)], -1).astype(np.int32)
            n = int((~pequenos).sum())

    raw = relieve_en(rej, dem)
    bancales: list[Bancal] = []
    if n:
        idx = etiquetas.ravel()
        dentro = idx >= 0
        cuenta = np.bincount(idx[dentro], minlength=n)
        suma = np.bincount(idx[dentro], weights=raw.ravel()[dentro], minlength=n)
        medias = suma / np.maximum(cuenta, 1)
        ref = float(medias.min())
        for i in range(n):
            bancales.append(Bancal(indice=i, celdas=int(cuenta[i]), area_m2=round(float(cuenta[i]) * rej.res**2, 1),
                                   media_m=float(medias[i]), cota_m=round(float(medias[i] - ref), 2), manual=False))
    else:
        ref = float(raw[mask].min()) if mask.any() else 0.0

    # alturas a mano: el punto dice qué bancal
    for x, y, cota in alturas or []:
        c, r = int(round((x - rej.x0) / rej.res)), int(round((rej.y1 - y) / rej.res))
        if 0 <= r < rej.ny and 0 <= c < rej.nx and etiquetas[r, c] >= 0:
            b = bancales[int(etiquetas[r, c])]
            b.cota_m = round(float(cota), 2)
            b.manual = True

    for b in bancales:
        region = etiquetas == b.indice
        b.anillo_utm = poligono_utm(rej, region)
        b.punto_utm = punto_interior(rej, region)

    # superficie: plataformas, muros verticales, relieve real fuera
    cotas = np.array([b.cota_m for b in bancales] + [0.0], np.float32)  # el último, para −1
    z = np.where(etiquetas >= 0, cotas[etiquetas], raw - ref).astype(np.float32)
    muro = barrera & mask
    if bancales and muro.any():
        alto = np.where(etiquetas >= 0, cotas[etiquetas], -np.inf).astype(np.float32)
        vecino_alto = ndi.maximum_filter(alto, size=3, mode="nearest")
        ok = muro & np.isfinite(vecino_alto)
        z[ok] = vecino_alto[ok]

    # altura de cada muro: diferencia entre las cotas a ambos lados
    alturas_muros = []
    if bancales:
        alto = np.where(etiquetas >= 0, cotas[etiquetas], np.nan).astype(np.float32)
        maximo = ndi.maximum_filter(np.nan_to_num(alto, nan=-1e9), size=3)
        minimo = ndi.minimum_filter(np.nan_to_num(alto, nan=1e9), size=3)
        salto = np.where((maximo > -1e8) & (minimo < 1e8), maximo - minimo, np.nan)
    for w in range(len(muros_utm)):
        if not bancales:
            alturas_muros.append(0.0)
            continue
        v = salto[(duenio == w) & mask]
        v = v[np.isfinite(v)]
        alturas_muros.append(round(float(np.median(v)), 2) if v.size else 0.0)

    return Gemelo(rejilla=rej, etiquetas=etiquetas, z=z, mascara=mask, bancales=bancales, alturas_muros=alturas_muros)
