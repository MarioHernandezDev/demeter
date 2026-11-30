"""Pseudoetiquetas desde el relieve (MDT02): miles de metros de muros sin dibujar a mano.

Idea: donde hay MDT02, el escalón físico dice dónde está cada muro. Se usa para enseñar al detector de
ORTOFOTO (que es el que sirve en toda España, sin MDT02). Las etiquetas a mano de `dataset/` quedan solo
para medir.

Pasos por tesela de 120 × 120 m:
  1. Detección con «fuente = relieve» y después imán a la arista superior (misma convención que al
     etiquetar a mano: el muro va en el borde superior del talud).
  2. Zona de duda: escalones reales que la detección no convirtió en muro → se IGNORAN al entrenar
     (ni positivo ni negativo), para no enseñar al modelo que un muro real "no es muro".
  3. Se guarda en `dataset_pseudo/<id>/` con el mismo formato que `dataset/` + `ignorar.png`.

Selección de teselas: barrido de las hojas MDT02 por densidad de escalones (más teselas con bancales,
algunas llanas o de invernadero como negativos), lejos (> 500 m) de las parcelas etiquetadas a mano.
Reparto geográfico: celdas de 1 km → 80 % entrenamiento / 20 % validación (las vecinas no se mezclan).

Uso:
    python demo/gemelo/pseudo.py --n 80
    python demo/gemelo/pseudo.py --n 80 --hilos 4      # descargas de ortofoto en paralelo
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).parent))
import bancales_cv as cv  # noqa: E402
import dataset_io as ds  # noqa: E402
import mdt_fino  # noqa: E402
import relieve as rl  # noqa: E402

CARPETA = Path(__file__).parent / "dataset_pseudo"
LADO = 120.0          # m
MIN_LEN_M = 8.0       # muros más cortos no se usan como etiqueta
H_MIN = 0.45          # altura mínima del escalón (m) para ser positivo
PLANO_MAX = 0.7       # plataformas allanadas (bancal)
PLANO_NATURAL = 1.0   # por encima: ladera natural → negativo


def split_geo(x, y) -> str:
    celda = f"{int(x // 1000)}_{int(y // 1000)}"
    return "val" if int(hashlib.sha1(celda.encode()).hexdigest(), 16) % 5 == 0 else "train"


def candidatas():
    """[(x0, y0, puntuación)] de teselas cubiertas por MDT02, en tierra firme."""
    out = []
    for p in mdt_fino.hojas():
        c = mdt_fino._cabecera(p)
        if c["epsg"] not in (None, 25830):
            continue
        Z = mdt_fino._datos(p)
        cs = c["sx"]
        b = int(LADO / cs)
        # escalón aproximado a 2 m: curvatura fuerte respecto a la ladera suavizada
        Zf = np.where(np.isnan(Z), np.nanmedian(Z), Z)
        lap = np.abs(ndi.gaussian_laplace(Zf, 1.0))
        esc = (lap > .35).astype(np.float32)
        H, W = Z.shape
        for r in range(0, H - b, b):
            for k in range(0, W - b, b):
                blk = Z[r:r + b, k:k + b]
                if np.isnan(blk).any() or np.nanmin(blk) < 3:         # mar / sin dato
                    continue
                x0 = c["x0"] + k * cs; y1 = c["y1"] - r * cs
                out.append((x0, y1 - LADO, float(esc[r:r + b, k:k + b].mean())))
    return out


def elegir(n, semilla=0):
    rng = np.random.default_rng(semilla)
    cand = candidatas()
    humanos = []
    for mp in ds.DATASET.glob("*/meta.json"):
        bx = json.loads(mp.read_text(encoding="utf-8"))["bbox"]
        humanos.append(((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2))
    H = np.array(humanos) if humanos else np.zeros((0, 2))
    cand = [c for c in cand if not len(H) or np.min(np.hypot(H[:, 0] - c[0] - LADO / 2, H[:, 1] - c[1] - LADO / 2)) > 500]
    s = np.array([c[2] for c in cand])
    q80, q50 = np.percentile(s, 80), np.percentile(s, 50)
    grupos = [[c for c in cand if c[2] >= q80], [c for c in cand if q50 <= c[2] < q80], [c for c in cand if c[2] < q50]]
    cuota = [int(n * .65), int(n * .2)]; cuota.append(n - sum(cuota))
    elegidas = []
    for g, k in zip(grupos, cuota):
        idx = rng.choice(len(g), min(k, len(g)), replace=False)
        elegidas += [g[i] for i in idx]
    print(f"{len(cand)} teselas candidatas con MDT02; elegidas {len(elegidas)} "
          f"(bancales {cuota[0]}, intermedias {cuota[1]}, llanas {cuota[2]})")
    return elegidas


def dem5_desde_mdt02(x0, y0, x1, y1):
    """Relieve a 5 m (como el WCS del IGN que usa la app) a partir del MDT02, sin pedir nada por red."""
    z, xll, yll, cs = mdt_fino.cargar(x0, y0, x1, y1, margen=60)
    f = 5.0 / cs
    z5 = ndi.zoom(ndi.gaussian_filter(z, f / 2), 1 / f, order=1)
    return z5.astype(np.float32), xll, yll + z.shape[0] * cs - z5.shape[0] * 5.0, 5.0


def medir_muro(C, pts):
    """(altura del escalón en m, «plano»). plano = pendiente de las plataformas a 3 m arriba / 4 m abajo
    dividida por la pendiente general: < 0,7 en bancales (terreno allanado), > 1 en monte natural."""
    if "s_loc" not in C:
        gy, gx = np.gradient(ndi.gaussian_filter(C["Z"], 2)); C["s_loc"] = np.hypot(gx, gy) / rl.R
        gy, gx = np.gradient(ndi.gaussian_filter(C["Z"], 20)); C["s_gen"] = np.hypot(gx, gy) / rl.R
        C["E"] = ndi.maximum_filter(C["esc"], size=7)
    P = rl._densificar(pts, .5)
    if len(P) < 6:
        return 0.0, 9.0
    cc = (P[:, 0] - C["x0"]) / rl.R - .5; rr = (C["y1"] - P[:, 1]) / rl.R - .5
    ux = ndi.map_coordinates(C["ux"], [rr, cc], order=1); uy = ndi.map_coordinates(C["uy"], [rr, cc], order=1)
    h = float(np.median(ndi.map_coordinates(C["E"], [rr, cc], order=1)))
    arr = ndi.map_coordinates(C["s_loc"], [rr + uy * 3 / rl.R, cc + ux * 3 / rl.R], order=1)
    aba = ndi.map_coordinates(C["s_loc"], [rr - uy * 4 / rl.R, cc - ux * 4 / rl.R], order=1)
    g = ndi.map_coordinates(C["s_gen"], [rr, cc], order=1) + 1e-3
    return h, float(np.median(np.minimum(arr, aba) / g))


def generar(x0, y0, img=None):
    x1, y1 = x0 + LADO, y0 + LADO
    eid = f"p{int(x0)}_{int(y0)}"
    carpeta = CARPETA / eid
    if (carpeta / "meta.json").exists():
        return eid, "ya estaba"
    img = cv.ortho(x0, y0, x1, y1) if img is None else img
    dem = dem5_desde_mdt02(x0, y0, x1, y1)
    poly = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    P = cv.params_actuales({"usar_modelo": False, "fuente": "relieve"})
    det, F = cv.detectar(x0, y0, x1, y1, poly=poly, img=img, dem=dem, params=P, debug=True)
    det = [m for m in det if len(m["pts"]) >= 2 and
           np.hypot(*np.diff(np.asarray(m["pts"]), axis=0).T).sum() >= MIN_LEN_M]
    aj = rl.ajustar_muros(det, [x0, y0, x1, y1]) if det else {"muros": []}
    C = rl.campo(x0 - 10, y0 - 10, x1 + 10, y1 + 10)
    muros, dudosos, naturales = [], [], []
    for m, d in zip(aj["muros"], det):
        h, plano = medir_muro(C, m["pts"])
        w = {"pts": m["pts"], "conf": float(d.get("conf", 1)), "altura_m": round(h, 2), "plano": round(plano, 2)}
        if h >= H_MIN and plano <= PLANO_MAX:
            muros.append(w)                       # bancal claro: positivo
        elif plano > PLANO_NATURAL:
            naturales.append(w)                   # ondulación natural del monte: negativo
        else:
            dudosos.append(w)                     # no se sabe: se ignora

    shape = img.shape[:2]
    bb = (x0, y0, x1, y1)
    lin = ds.pintar_muros(muros, bb, shape, 1)
    d_lab = ndi.distance_transform_edt(~lin) * cv.PX if lin.any() else np.full(shape, 1e9)
    esc = F["fino"]["esc"]
    real = ndi.maximum_filter(esc >= .3, size=int(2 / cv.PX))          # escalón real (≥ 0,3 m) ± 1 m
    ignorar = real & (d_lab > 3.0)                                       # escalón sin muro asignado: duda
    if naturales:                                                        # …salvo el monte: eso NO es muro
        nat = ndi.binary_dilation(ds.pintar_muros(naturales, bb, shape, 1), iterations=int(2 / cv.PX))
        ignorar &= ~(nat & (d_lab > 3.0))
    if dudosos:
        ignorar |= ndi.binary_dilation(ds.pintar_muros(dudosos, bb, shape, 1), iterations=int(2 / cv.PX)) & (d_lab > 1.5)
    # bordes de la tesela: la detección se corta ahí, mejor no enseñar nada
    b = int(4 / cv.PX); ignorar[:b] = ignorar[-b:] = True; ignorar[:, :b] = ignorar[:, -b:] = True

    carpeta.mkdir(parents=True, exist_ok=True)
    Image.fromarray((img * 255).astype(np.uint8)).save(carpeta / "ortho.png")
    np.savez_compressed(carpeta / "mdt.npz", z=dem[0], xll=dem[1], yll=dem[2], cs=dem[3])
    Image.fromarray(np.full(shape, 255, np.uint8)).save(carpeta / "parcela.png")
    Image.fromarray((ignorar * 255).astype(np.uint8)).save(carpeta / "ignorar.png")
    (carpeta / "muros.geojson").write_text(json.dumps(ds._geojson(muros)), encoding="utf-8")
    largo = sum(float(np.hypot(*np.diff(np.asarray(m["pts"]), axis=0).T).sum()) for m in muros)
    meta = {"id": eid, "bbox": [x0, y0, x1, y1], "poly": poly, "px_m": cv.PX, "n_muros": len(muros),
            "metros_muro": round(largo, 1), "n_dudosos": len(dudosos), "n_naturales": len(naturales), "ignorado_pct": round(float(ignorar.mean() * 100), 1),
            "split": split_geo(x0 + LADO / 2, y0 + LADO / 2), "origen": "pseudo-relieve MDT02",
            "fuente": "Ortofoto PNOA y MDT02 cedidos por © Instituto Geográfico Nacional (CC BY 4.0)"}
    (carpeta / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    # vista rápida para revisar a ojo: ortofoto + muros (naranja) + zona ignorada (gris)
    from PIL import ImageDraw
    v = Image.fromarray((img * 255).astype(np.uint8)).convert("RGB")
    gris = Image.new("RGB", v.size, (128, 128, 128))
    v = Image.composite(gris, v, Image.fromarray((ignorar * 110).astype(np.uint8)))
    dr = ImageDraw.Draw(v)
    for m in naturales:
        dr.line(ds.utm_a_px(m["pts"], bb), fill=(255, 40, 40), width=2)
    for m in muros:
        dr.line(ds.utm_a_px(m["pts"], bb), fill=(255, 140, 0), width=3)
    v.save(carpeta / "vista.jpg", quality=80)
    return eid, f"{len(muros)} muros ({len(dudosos)} dudosos, {len(naturales)} de monte), {largo:.0f} m, ignorado {meta['ignorado_pct']} %, {meta['split']}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=80)
    ap.add_argument("--hilos", type=int, default=4)
    ap.add_argument("--semilla", type=int, default=0)
    a = ap.parse_args()
    CARPETA.mkdir(exist_ok=True)
    tes = elegir(a.n, a.semilla)
    t0 = time.time()

    def bajar(t):                                       # solo la red va en paralelo
        x0, y0, _ = t
        if (CARPETA / f"p{int(x0)}_{int(y0)}" / "meta.json").exists():
            return t, None
        try:
            return t, cv.ortho(x0, y0, x0 + LADO, y0 + LADO)
        except Exception as e:  # noqa: BLE001
            return t, e

    hechas = 0
    with ThreadPoolExecutor(a.hilos) as ex:
        for i, (t, img) in enumerate(ex.map(bajar, tes)):
            if isinstance(img, Exception):
                print(f"[{i + 1}/{len(tes)}] ortofoto falló: {img}"); continue
            try:
                eid, msg = generar(t[0], t[1], img)
                hechas += 1
                print(f"[{i + 1}/{len(tes)}] {eid}: {msg}  ({time.time() - t0:.0f} s)", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"[{i + 1}/{len(tes)}] error: {e}", flush=True)
    tot = [json.loads(p.read_text(encoding="utf-8")) for p in CARPETA.glob("*/meta.json")]
    print(f"\nListo: {len(tot)} teselas, {sum(m['metros_muro'] for m in tot):.0f} m de muro "
          f"(train {sum(m['split'] == 'train' for m in tot)}, val {sum(m['split'] == 'val' for m in tot)})")


if __name__ == "__main__":
    main()
