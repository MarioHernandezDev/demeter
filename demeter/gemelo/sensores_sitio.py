"""Dónde poner los sensores de una finca (fase 9c de ``docs/plan-editor-finca.md``).

Funciones puras en metros (UTM 25830): reciben las zonas dibujadas, los árboles, los sensores que ya hay,
los depósitos y, si lo hay, el relieve (MDT). No llaman al IGN ni a la base de datos; eso lo hace
``servicio.recomendar_sensores``, que convierte de y a longitud/latitud.

La idea, explicada al agricultor:

* **Humedad del suelo**: la finca se parte en **sectores parecidos** (misma altura de la ladera, misma
  forma del terreno y cerca unos puntos de otros) y en cada sector va un sensor en su punto más típico.
  Más m² o más desnivel → más sectores. En árboles, junto a un árbol, a 60 cm del tronco ladera abajo.
* **Temperatura**: donde primero hiela, que es lo más bajo y hondo (el aire frío baja y se queda ahí).
* **Invernadero**: temperatura, humedad y luz juntas, lo más lejos posible de las paredes.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

TIPOS_ZONA = ("cultivo", "arboles", "invernadero")
CULTIVOS_ARBOL = {"aguacate", "mango", "chirimoya", "olivo", "almendro", "cítricos", "citricos", "níspero", "nispero"}
CULTIVOS_HELADA = {"aguacate", "mango", "chirimoya", "cítricos", "citricos"}  # tropicales y subtropicales

M2_POR_SENSOR_SUELO = {"arboles": 5000.0, "cultivo": 2500.0, "invernadero": 2000.0}
PROFUNDIDAD_CM = {"arboles": 30, "cultivo": 15, "invernadero": 15}
MAX_SUELO_POR_ZONA = 8
DESNIVEL_SECTOR_M = 6.0  # cada 6 m de desnivel dentro de una zona, un sector más
MAX_SECTORES_POR_DESNIVEL = 4
BORDE_M = 4.0  # franja junto al borde que no representa la zona
MAX_PUNTOS = 2500  # puntos de la rejilla por zona
PASO_MIN_M, PASO_MAX_M = 1.0, 5.0
RADIO_TPI_M = 15.0
DIST_TRONCO_M = 0.6
RADIO_ARBOL_M = 8.0
CUBRE_AIRE_M = 40.0  # un sensor de aire a menos de esto ya cubre el sitio propuesto
DESNIVEL_SEGUNDA_T_M = 15.0
AREA_SEGUNDA_T_M2 = 30_000.0


# ---------------------------------------------------------------------------------- geometría
def dentro(px: np.ndarray, py: np.ndarray, anillo: np.ndarray) -> np.ndarray:
    """Punto en polígono (par-impar), vectorizado. ``anillo`` sin el punto de cierre."""
    x, y = anillo[:, 0], anillo[:, 1]
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    res = np.zeros(px.shape, bool)
    for a, b, c, d in zip(x, y, x2, y2):
        cruza = (b > py) != (d > py)
        with np.errstate(divide="ignore", invalid="ignore"):
            xc = a + (py - b) * (c - a) / (d - b)
        res ^= cruza & (px < xc)
    return res


def dist_borde(px: np.ndarray, py: np.ndarray, anillo: np.ndarray) -> np.ndarray:
    """Distancia (m) de cada punto al borde del polígono."""
    best = np.full(px.shape, np.inf)
    for (a, b), (c, d) in zip(anillo, np.roll(anillo, -1, axis=0)):
        vx, vy = c - a, d - b
        L2 = vx * vx + vy * vy
        t = np.clip(((px - a) * vx + (py - b) * vy) / L2, 0, 1) if L2 > 0 else np.zeros(px.shape)
        best = np.minimum(best, np.hypot(px - (a + t * vx), py - (b + t * vy)))
    return best


def area(anillo: np.ndarray) -> float:
    x, y = anillo[:, 0], anillo[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2


# ---------------------------------------------------------------------------------- relieve
@dataclass
class Relieve:
    """Rejilla de alturas: ``z[fila, col]`` de norte a sur; ``x0, y1`` esquina superior izquierda."""

    z: np.ndarray
    x0: float
    y1: float
    cs: float
    fuente: str = "MDT05"
    _gx: np.ndarray | None = field(default=None, repr=False)
    _gy: np.ndarray | None = field(default=None, repr=False)
    _media: np.ndarray | None = field(default=None, repr=False)

    def __post_init__(self):
        from scipy import ndimage as ndi

        z = np.asarray(self.z, np.float64)
        if np.isnan(z).any():
            z = np.where(np.isnan(z), np.nanmean(z), z)
        self.z = z
        gy, gx = np.gradient(z, self.cs)
        self._gx, self._gy = gx, -gy  # filas crecen hacia el sur: dz/dy (norte) = -dz/dfila
        n = max(3, int(round(2 * RADIO_TPI_M / self.cs)) | 1)
        self._media = ndi.uniform_filter(z, size=n, mode="nearest")

    def _bilineal(self, a: np.ndarray, px, py):
        c = (np.asarray(px) - self.x0) / self.cs - 0.5
        f = (self.y1 - np.asarray(py)) / self.cs - 0.5
        c = np.clip(c, 0, a.shape[1] - 1.001)
        f = np.clip(f, 0, a.shape[0] - 1.001)
        c0, f0 = np.floor(c).astype(int), np.floor(f).astype(int)
        dc, df = c - c0, f - f0
        return (a[f0, c0] * (1 - dc) * (1 - df) + a[f0, c0 + 1] * dc * (1 - df)
                + a[f0 + 1, c0] * (1 - dc) * df + a[f0 + 1, c0 + 1] * dc * df)

    def cota(self, px, py):
        return self._bilineal(self.z, px, py)

    def gradiente(self, px, py):
        """(dz/dx, dz/dy) en m/m, con y hacia el norte."""
        return self._bilineal(self._gx, px, py), self._bilineal(self._gy, px, py)

    def tpi(self, px, py):
        return self._bilineal(self.z - self._media, px, py)


# ---------------------------------------------------------------------------------- muestreo
@dataclass
class Muestra:
    """Puntos de una zona con su relieve (todo arrays de la misma longitud)."""

    x: np.ndarray
    y: np.ndarray
    z: np.ndarray
    pend: np.ndarray
    tpi: np.ndarray
    borde: np.ndarray
    paso: float


def muestrear(anillo: np.ndarray, relieve: Relieve | None) -> Muestra | None:
    """Rejilla dentro de la zona sin la franja del borde (o lo más hacia dentro si la zona es estrecha)."""
    sup = area(anillo)
    if sup <= 0:
        return None
    paso = float(np.clip(math.sqrt(sup / MAX_PUNTOS), PASO_MIN_M, PASO_MAX_M))
    x0, y0 = anillo.min(0)
    x1, y1 = anillo.max(0)
    xs = np.arange(x0 + paso / 2, x1, paso)
    ys = np.arange(y0 + paso / 2, y1, paso)
    if not len(xs) or not len(ys):
        xs, ys = np.array([(x0 + x1) / 2]), np.array([(y0 + y1) / 2])
    gx, gy = np.meshgrid(xs, ys)
    px, py = gx.ravel(), gy.ravel()
    m = dentro(px, py, anillo)
    px, py = px[m], py[m]
    if not len(px):  # zona más pequeña que la rejilla: su centro de masas
        cx, cy = anillo.mean(0)
        px, py = np.array([cx]), np.array([cy])
    d = dist_borde(px, py, anillo)
    margen = min(BORDE_M, 0.3 * float(d.max()))
    keep = d >= margen
    px, py, d = px[keep], py[keep], d[keep]
    if relieve is not None:
        z = relieve.cota(px, py)
        dx, dy = relieve.gradiente(px, py)
        pend = np.hypot(dx, dy)
        tpi = relieve.tpi(px, py)
    else:
        z = pend = tpi = np.zeros(px.shape)
    return Muestra(px, py, np.asarray(z, float), np.asarray(pend, float), np.asarray(tpi, float), d, paso)


# ---------------------------------------------------------------------------------- k-means
def kmeans(F: np.ndarray, k: int, arranques: int = 8, iters: int = 60, semilla: int = 0):
    """k-means con arranque k-means++ (determinista). Devuelve (etiquetas, centros)."""
    n = len(F)
    k = max(1, min(k, n))
    rng = np.random.default_rng(semilla)
    mejor = None
    for _ in range(arranques if k > 1 else 1):
        C = [F[rng.integers(n)]]
        for _ in range(1, k):
            d2 = np.min(((F[:, None, :] - np.array(C)[None]) ** 2).sum(-1), axis=1)
            C.append(F[rng.choice(n, p=d2 / d2.sum())] if d2.sum() > 0 else F[rng.integers(n)])
        C = np.array(C)
        for _ in range(iters):
            lab = np.argmin(((F[:, None, :] - C[None]) ** 2).sum(-1), axis=1)
            nuevo = np.array([F[lab == j].mean(0) if np.any(lab == j) else C[j] for j in range(k)])
            if np.allclose(nuevo, C):
                break
            C = nuevo
        lab = np.argmin(((F[:, None, :] - C[None]) ** 2).sum(-1), axis=1)
        inercia = float(((F - C[lab]) ** 2).sum())
        if mejor is None or inercia < mejor[0] - 1e-9:
            mejor = (inercia, lab, C)
    return mejor[1], mejor[2]


# ---------------------------------------------------------------------------------- propuestas
@dataclass
class Propuesta:
    tipo: str
    x: float
    y: float
    zona: str
    prioridad: str  # alta | media | baja
    motivo: str
    colocacion: str
    cota_m: float | None = None
    representa_m2: float | None = None
    ya_hay: str | None = None


@dataclass
class Zona:
    nombre: str
    tipo: str  # cultivo | arboles | invernadero
    anillo: np.ndarray
    cultivo: str = ""


def tipo_por_cultivo(cultivo: str | None) -> str:
    return "arboles" if (cultivo or "").strip().lower() in CULTIVOS_ARBOL else "cultivo"


def _d(v: float) -> str:
    return f"{v:.1f}".replace(".", ",")


def _m(v: float) -> str:
    return f"{v:,.0f}".replace(",", ".")


def n_sectores(zona_tipo: str, sup: float, desnivel: float) -> int:
    """Cuántos sensores de humedad del suelo: por m² y por desnivel, el mayor (1 a 8)."""
    por_area = math.ceil(sup / M2_POR_SENSOR_SUELO[zona_tipo])
    por_desnivel = 1 if zona_tipo == "invernadero" else min(MAX_SECTORES_POR_DESNIVEL, 1 + int(desnivel // DESNIVEL_SECTOR_M))
    return int(np.clip(max(por_area, por_desnivel), 1, MAX_SUELO_POR_ZONA))


def _rasgos(mu: Muestra, k: int, sup: float) -> np.ndarray:
    """Espacio donde se agrupa: posición escalada al tamaño típico de un sector, cota y TPI."""
    s = max(math.sqrt(sup / max(k, 1)), 1.0)
    return np.column_stack([(mu.x - mu.x.mean()) / s, (mu.y - mu.y.mean()) / s,
                            (mu.z - mu.z.mean()) / DESNIVEL_SECTOR_M, 0.5 * mu.tpi / 2.0])


def humedad_suelo(z: Zona, mu: Muestra, relieve: Relieve | None, arboles: np.ndarray,
                  existentes: list[tuple[str, float, float]]) -> list[Propuesta]:
    sup = area(z.anillo)
    desnivel = float(np.percentile(mu.z, 95) - np.percentile(mu.z, 5)) if len(mu.z) > 1 else 0.0
    k = min(n_sectores(z.tipo, sup, desnivel), len(mu.x))
    F = _rasgos(mu, k, sup)
    lab, C = kmeans(F, k)
    # sensores de humedad que ya hay dentro de la zona: cubren su sector
    cubiertos: dict[int, str] = {}
    if existentes:
        ex = np.array([[x, y] for _, x, y in existentes])
        en = dentro(ex[:, 0], ex[:, 1], z.anillo)
        for (codigo, x, y), ok in zip(existentes, en):
            if not ok:
                continue
            i = int(np.argmin((mu.x - x) ** 2 + (mu.y - y) ** 2))
            cubiertos.setdefault(int(lab[i]), codigo)
    salida = []
    celda = mu.paso ** 2
    for j in range(len(C)):
        idx = np.flatnonzero(lab == j)
        if not len(idx):
            continue
        d2 = ((F[idx] - C[j]) ** 2).sum(1)
        p50 = float(np.median(mu.pend[idx]))
        castigo = 4.0 * np.maximum(0.0, mu.pend[idx] - p50)  # taludes y cortes del bancal
        i = idx[int(np.argmin(d2 + castigo))]
        x, y = float(mu.x[i]), float(mu.y[i])
        rep = len(idx) * celda
        frac = 100 * len(idx) / len(mu.x)
        extra = ""
        if z.tipo == "arboles" and len(arboles):
            dd = np.hypot(arboles[:, 0] - x, arboles[:, 1] - y)
            a = int(np.argmin(dd))
            if dd[a] <= RADIO_ARBOL_M and dentro(arboles[a:a + 1, 0], arboles[a:a + 1, 1], z.anillo)[0]:
                tx, ty = arboles[a]
                if relieve is not None:
                    gx, gy = relieve.gradiente(tx, ty)
                    gx, gy = float(gx), float(gy)
                else:
                    gx = gy = 0.0
                if math.hypot(gx, gy) > 0.02:
                    ux, uy = -gx / math.hypot(gx, gy), -gy / math.hypot(gx, gy)  # ladera abajo
                    lado = "ladera abajo"
                else:
                    vx, vy = x - tx, y - ty
                    nv = math.hypot(vx, vy) or 1.0
                    ux, uy = (vx / nv, vy / nv) if math.hypot(vx, vy) > 0 else (0.0, -1.0)
                    lado = "hacia el centro del sector"
                x, y = tx + DIST_TRONCO_M * ux, ty + DIST_TRONCO_M * uy
                extra = f" Junto al árbol más típico del sector, a {DIST_TRONCO_M * 100:.0f} cm del tronco {lado} (bulbo húmedo del gotero)."
        cota = float(relieve.cota(x, y)) if relieve is not None else None
        donde = ""
        if relieve is not None and k > 1:
            orden = sorted(range(len(C)), key=lambda q: C[q][2])
            pos = orden.index(j)
            donde = (" Parte baja." if pos == 0 else " Parte alta." if pos == len(C) - 1 else " Parte media.")
        motivo = (f"Sector {j + 1} de {len(C)} de «{z.nombre}»: representa {_m(rep)} m² ({frac:.0f} %)"
                  + (f", cota {_d(cota)} m" if cota is not None else "") + "." + donde + extra)
        salida.append(Propuesta(
            "humedad_suelo", x, y, z.nombre, "alta", motivo,
            f"Enterrado a {PROFUNDIDAD_CM[z.tipo]} cm, en la zona de raíces y bajo el gotero",
            cota, round(rep), cubiertos.get(j),
        ))
    return salida


def _cubierto_aire(tipo: str, x: float, y: float, existentes: dict[str, list[tuple[str, float, float]]],
                   anillo: np.ndarray | None = None) -> str | None:
    for codigo, ex, ey in existentes.get(tipo, []):
        if anillo is not None:
            if dentro(np.array([ex]), np.array([ey]), anillo)[0]:
                return codigo
        elif math.hypot(ex - x, ey - y) <= CUBRE_AIRE_M:
            return codigo
    return None


def recomendar(zonas: list[Zona], relieve: Relieve | None = None, arboles=(), sensores=(), depositos=(),
               cultivo: str = "") -> list[Propuesta]:
    """Todas las propuestas, en metros. ``sensores``: ``(tipo, código, x, y)``; ``depositos``: ``(nombre, x, y)``
    de los que no tienen sensor de nivel."""
    arb = np.asarray(list(arboles), float).reshape(-1, 2)
    exist: dict[str, list[tuple[str, float, float]]] = {}
    for tipo, codigo, x, y in sensores:
        exist.setdefault(tipo, []).append((codigo, float(x), float(y)))
    out: list[Propuesta] = []
    fuera: list[tuple[Zona, Muestra]] = []
    for z in zonas:
        mu = muestrear(z.anillo, relieve)
        if mu is None or not len(mu.x):
            continue
        out += humedad_suelo(z, mu, relieve, arb, exist.get("humedad_suelo", []))
        if z.tipo == "invernadero":
            i = int(np.argmax(mu.borde))  # lo más lejos de las paredes
            x, y = float(mu.x[i]), float(mu.y[i])
            cota = float(mu.z[i]) if relieve is not None else None
            lejos = f"a {mu.borde[i]:.0f} m de la pared más cercana"
            for tipo, prio, para in (
                ("temperatura", "alta", "calor y heladas dentro del invernadero"),
                ("humedad_ambiente", "alta", "hongos (botritis, mildiu) con el aire húmedo"),
                ("luminosidad", "media", "cuándo blanquear o poner la malla de sombreo"),
            ):
                out.append(Propuesta(
                    tipo, x, y, z.nombre, prio, f"Estación del invernadero «{z.nombre}», {lejos}: {para}.",
                    "A 1,5–2 m del suelo, a la altura de las hojas, a la sombra y lejos de puertas y ventanas",
                    cota, None, _cubierto_aire(tipo, x, y, exist, z.anillo),
                ))
        else:
            fuera.append((z, mu))
    if fuera:
        X = np.concatenate([m.x for _, m in fuera])
        Y = np.concatenate([m.y for _, m in fuera])
        Z = np.concatenate([m.z for _, m in fuera])
        T = np.concatenate([m.tpi for _, m in fuera])
        nombres = np.concatenate([[z.nombre] * len(m.x) for z, m in fuera])
        helada = (cultivo or "").strip().lower() in CULTIVOS_HELADA or any(
            z.cultivo.strip().lower() in CULTIVOS_HELADA for z, _ in fuera)
        sup = sum(area(z.anillo) for z, _ in fuera)
        if relieve is not None and Z.max() - Z.min() > 0.5:
            frio = (Z - Z.min()) / max(Z.max() - Z.min(), 1e-6) + 0.6 * (T - T.min()) / max(T.max() - T.min(), 1e-6)
            i = int(np.argmin(frio))
            motivo = (f"El punto más bajo y hondo del cultivo (cota {_d(Z[i])} m, {Z.max() - Z[i]:.0f} m por debajo de lo "
                      "más alto): el aire frío baja y se queda ahí, así que es donde primero hiela.")
        else:
            cx, cy = X.mean(), Y.mean()
            i = int(np.argmin((X - cx) ** 2 + (Y - cy) ** 2))
            motivo = "Terreno llano: en el centro del cultivo, lejos de los bordes."
        x, y = float(X[i]), float(Y[i])
        cota = float(Z[i]) if relieve is not None else None
        col = "A 1,5 m del suelo, dentro de un protector solar ventilado, sin que le dé el riego"
        out.append(Propuesta("temperatura", x, y, str(nombres[i]), "alta" if helada else "media",
                             motivo + (" Tu cultivo sufre con las heladas." if helada else ""), col, cota, None,
                             _cubierto_aire("temperatura", x, y, exist)))
        out.append(Propuesta("humedad_ambiente", x, y, str(nombres[i]), "baja",
                             "Junto al de temperatura: con los dos se ve el riesgo de hongos y el rocío.", col, cota, None,
                             _cubierto_aire("humedad_ambiente", x, y, exist)))
        if relieve is not None and (Z.max() - Z.min() > DESNIVEL_SEGUNDA_T_M or sup > AREA_SEGUNDA_T_M2):
            j = int(np.argmax(Z + 0.6 * T))
            xj, yj = float(X[j]), float(Y[j])
            out.append(Propuesta("temperatura", xj, yj, str(nombres[j]), "media",
                                 f"Lo más alto y expuesto (cota {_d(Z[j])} m): golpes de calor y viento. Con {Z.max() - Z.min():.0f} m "
                                 "de desnivel la parte alta y la baja tienen temperaturas distintas.",
                                 col, float(Z[j]), None, _cubierto_aire("temperatura", xj, yj, {
                                     "temperatura": [e for e in exist.get("temperatura", []) if math.hypot(e[1] - x, e[2] - y) > CUBRE_AIRE_M]})))
    for nombre, x, y in depositos:
        out.append(Propuesta("nivel_deposito", float(x), float(y), nombre, "alta",
                             f"«{nombre}» no tiene sensor de nivel: sin él no se sabe cuánta agua queda.",
                             "Dentro del depósito, en la tapa, apuntando al agua (ultrasonidos) o sumergido (presión)"))
    return out
