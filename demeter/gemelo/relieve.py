"""Ayudas de etiquetado con el relieve fino (MDT02):

  * capa_escalones(): imagen RGBA para superponer en el mapa con los escalones del terreno
    (dónde está de verdad cada muro) sobre un sombreado suave.
  * ajustar_muros(): "imán" que pega cada muro dibujado o detectado al escalón real más cercano.

Escalón = desnivel a ±1,5 m a través de la ladera, menos la inclinación general de la ladera (mediana en 10 m).
"""
from __future__ import annotations

import io

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from demeter.gemelo import deteccion as cv
from demeter.gemelo import mdt_fino

R = 0.5            # m/píxel de trabajo


def ll_to_utm(lat, lon, zone=30):
    """lat, lon (grados) → E, N en ETRS89 / UTM (GRS80). Vectorizado."""
    a, f, k0 = 6378137.0, 1 / 298.257222101, 0.9996
    e2 = f * (2 - f); ep2 = e2 / (1 - e2)
    lat = np.radians(np.asarray(lat, np.float64)); lon = np.radians(np.asarray(lon, np.float64))
    lon0 = np.radians(zone * 6 - 183)
    N = a / np.sqrt(1 - e2 * np.sin(lat) ** 2); T = np.tan(lat) ** 2; C = ep2 * np.cos(lat) ** 2
    A = np.cos(lat) * (lon - lon0)
    M = a * ((1 - e2 / 4 - 3 * e2 ** 2 / 64 - 5 * e2 ** 3 / 256) * lat - (3 * e2 / 8 + 3 * e2 ** 2 / 32 + 45 * e2 ** 3 / 1024) * np.sin(2 * lat)
             + (15 * e2 ** 2 / 256 + 45 * e2 ** 3 / 1024) * np.sin(4 * lat) - (35 * e2 ** 3 / 3072) * np.sin(6 * lat))
    E = k0 * N * (A + (1 - T + C) * A ** 3 / 6 + (5 - 18 * T + T ** 2 + 72 * C - 58 * ep2) * A ** 5 / 120) + 500000
    Nn = k0 * (M + N * np.tan(lat) * (A ** 2 / 2 + (5 - T + 9 * C + 4 * C ** 2) * A ** 4 / 24
                                       + (61 - 58 * T + T ** 2 + 600 * C - 330 * ep2) * A ** 6 / 720))
    return E, Nn


def campo(x0, y0, x1, y1):
    """Rejilla UTM a 0,5 m con: z, escalón (m), dirección ladera arriba (ux, uy en píxeles). None si no hay MDT02."""
    dem = mdt_fino.cargar(x0, y0, x1, y1, margen=30)
    if dem is None:
        return None
    zf, xll, yll, cs = dem
    W, H = int(np.ceil((x1 - x0) / R)), int(np.ceil((y1 - y0) / R))
    cols = x0 + (np.arange(W) + .5) * R; rows = y1 - (np.arange(H) + .5) * R
    top = yll + zf.shape[0] * cs
    CC, RR = np.broadcast_arrays((cols[None, :] - xll) / cs - .5, (top - rows[:, None]) / cs - .5)
    Z = ndi.map_coordinates(zf, [RR, CC], order=1, mode="nearest")
    Zd = ndi.gaussian_filter(Z, 10 / R)
    gy, gx = np.gradient(Zd); gn = np.hypot(gx, gy) + 1e-9
    ux, uy = gx / gn, gy / gn
    zs = ndi.gaussian_filter(Z, 1 / R)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    d = 1.5 / R
    salto = np.abs(ndi.map_coordinates(zs, [yy + uy * d, xx + ux * d], order=1, mode="nearest")
                   - ndi.map_coordinates(zs, [yy - uy * d, xx - ux * d], order=1, mode="nearest"))
    fondo = ndi.gaussian_filter(salto, 5 / R)                 # inclinación general de la ladera
    esc = np.maximum(0, salto - fondo)
    # arista SUPERIOR del muro: donde la plataforma pasa de llana a caer (convexidad ladera arriba)
    zxx = ndi.gaussian_filter(Z, 1 / R, order=(0, 2)); zyy = ndi.gaussian_filter(Z, 1 / R, order=(2, 0))
    zxy = ndi.gaussian_filter(Z, 1 / R, order=(1, 1))
    zuu = (ux * ux * zxx + 2 * ux * uy * zxy + uy * uy * zyy) / R ** 2
    cerca = ndi.maximum_filter(esc, size=int(3 / R)) >= .3       # solo cerca de un escalón real (≥ 0,3 m)
    tope = np.where(cerca, np.maximum(0, -zuu), 0)
    return {"x0": x0, "y1": y1, "W": W, "H": H, "Z": Z, "esc": esc, "tope": tope, "ux": ux, "uy": uy}


def capa_escalones(s, w, n, e, px_max=1400):
    """PNG RGBA alineado con lat/lng (s, w, n, e) para L.imageOverlay. None si no hay MDT02."""
    lat = np.array([s, s, n, n]); lon = np.array([w, e, w, e])
    E, N = ll_to_utm(lat, lon)
    x0, x1, y0, y1 = E.min() - 5, E.max() + 5, N.min() - 5, N.max() + 5
    C = campo(x0, y0, x1, y1)
    if C is None:
        return None
    ancho_m = x1 - x0; alto_m = y1 - y0
    Wp = int(min(px_max, ancho_m / R)); Hp = int(Wp * alto_m / ancho_m)
    la = np.linspace(n, s, Hp)[:, None]; lo = np.linspace(w, e, Wp)[None, :]
    LA, LO = np.broadcast_arrays(la, lo)
    EE, NN = ll_to_utm(LA, LO)
    cc = (EE - C["x0"]) / R - .5; rr = (C["y1"] - NN) / R - .5
    esc = ndi.map_coordinates(C["esc"], [rr, cc], order=1, mode="nearest")
    Z = ndi.map_coordinates(C["Z"], [rr, cc], order=1, mode="nearest")
    # sombreado suave (luz del noroeste)
    gy, gx = np.gradient(Z, 1.0)
    hs = np.clip(.5 + (-gx + gy) * .6, 0, 1)
    rgba = np.zeros((Hp, Wp, 4), np.uint8)
    rgba[..., 0:3] = (hs * 255)[..., None]
    rgba[..., 3] = 70
    # escalones: cian, opacidad según el desnivel (0,3 m → débil, ≥1,2 m → fuerte)
    a = np.clip((esc - .3) / .9, 0, 1)
    m = a > 0
    rgba[m, 0] = (hs[m] * 255 * (1 - a[m])).astype(np.uint8)
    rgba[m, 1] = (230 * a[m] + hs[m] * 255 * (1 - a[m])).astype(np.uint8)
    rgba[m, 2] = (255 * a[m] + hs[m] * 255 * (1 - a[m])).astype(np.uint8)
    rgba[m, 3] = (70 + 185 * a[m]).astype(np.uint8)
    buf = io.BytesIO(); Image.fromarray(rgba, "RGBA").save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _densificar(pts, paso=1.0):
    P = np.asarray(pts, np.float64)
    if len(P) < 2:
        return P
    seg = np.hypot(*np.diff(P, axis=0).T); L = np.concatenate([[0], np.cumsum(seg)])
    t = np.arange(0, L[-1] + 1e-9, paso)
    return np.c_[np.interp(t, L, P[:, 0]), np.interp(t, L, P[:, 1])]


def ajustar_muros(muros, bbox, radio_m=3.0, umbral=None):
    """Pega cada muro a la arista superior del escalón real más cercano (hasta `radio_m`)."""
    x0, y0, x1, y1 = bbox
    C = campo(x0 - radio_m - 5, y0 - radio_m - 5, x1 + radio_m + 5, y1 + radio_m + 5)
    if C is None:
        return None
    esc = ndi.gaussian_filter(C["tope"], .7)
    vals = esc[esc > 0]
    umbral_m = umbral if umbral is not None else (float(np.percentile(vals, 60)) if vals.size else 1e9)
    pen = umbral_m * .03                                 # penalización por metro de desplazamiento
    out, movs, sin = [], [], 0
    for m in muros:
        P = _densificar(m["pts"], 1.0)
        if len(P) < 3:
            out.append({"pts": [list(map(float, p)) for p in P], "movido_m": 0.0}); continue
        # normal del propio muro (no de la ladera): así funciona también en curvas cerradas
        T = np.gradient(ndi.gaussian_filter1d(P, 3, axis=0), axis=0)
        T /= np.hypot(T[:, 0], T[:, 1])[:, None] + 1e-9
        Nrm = np.c_[-T[:, 1], T[:, 0]]
        offs = np.arange(-radio_m, radio_m + 1e-9, .25)
        mejor = np.zeros(len(P)); valido = np.zeros(len(P), bool)
        for i, (p, nv) in enumerate(zip(P, Nrm)):
            q = p[None, :] + offs[:, None] * nv[None, :]
            cc = (q[:, 0] - C["x0"]) / R - .5; rr = (C["y1"] - q[:, 1]) / R - .5
            v = ndi.map_coordinates(esc, [rr, cc], order=1, mode="constant", cval=0)
            v = v - pen * np.abs(offs)                   # a igualdad, preferir lo más cercano
            k = int(np.argmax(v))
            if v[k] + pen * abs(offs[k]) >= umbral_m:
                mejor[i] = offs[k]; valido[i] = True
        if valido.mean() < .3:                           # casi sin escalón cerca: no se toca
            out.append({"pts": [list(map(float, p)) for p in P], "movido_m": 0.0}); sin += 1; continue
        # rellenar puntos sin escalón y suavizar el desplazamiento (evita zigzag)
        idx = np.arange(len(P))
        mejor = np.interp(idx, idx[valido], mejor[valido])
        mejor = ndi.median_filter(mejor, size=7, mode="nearest")
        mejor = ndi.gaussian_filter1d(mejor, 2, mode="nearest")
        Q = P + mejor[:, None] * Nrm
        Q = cv._rdp(Q, .25) if len(Q) > 2 else Q
        out.append({"pts": [list(map(float, p)) for p in Q], "movido_m": float(np.mean(np.abs(mejor)))})
        movs.append(float(np.mean(np.abs(mejor))))
    return {"muros": out, "movido_medio_m": float(np.mean(movs)) if movs else 0.0, "sin_escalon": sin}
