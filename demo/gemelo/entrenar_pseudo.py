"""Entrena el detector de ORTOFOTO con las pseudoetiquetas del relieve (dataset_pseudo/, ver pseudo.py).

Problema: la ortofoto PNOA y el LiDAR no coinciden al metro en ladera (en tus parcelas hay desfases de
hasta 4–5 m). Si se usan las etiquetas del relieve tal cual, el muro "cae" al lado del muro de la foto.
Solución (bucle de autoentrenamiento):
  0. Modelo inicial con las etiquetas sin mover.
  1. Para cada tesela, se busca el desplazamiento (±6 m) que mejor encaja sus muros del relieve con la
     probabilidad que da el modelo, y se mueven las etiquetas ahí.
  2. Se reentrena con las etiquetas movidas. Se repite.
Comprobación honesta: tus 5 parcelas de dataset/ NUNCA se usan para entrenar. Sirven para
  * medir el registro (¿encuentra el mismo desfase que tus muros dibujados sobre la foto?), y
  * medir el detector final contra tus muros (F1), comparado con el detector actual.

Uso:
    python demo/gemelo/entrenar_pseudo.py              # entrena y guarda modelo_pseudo.joblib (candidato)
    python demo/gemelo/entrenar_pseudo.py --activar    # además lo deja activo si mejora al actual
"""
from __future__ import annotations

import argparse
import json
import random
import shutil
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage as ndi

sys.path.insert(0, str(Path(__file__).parent))
import bancales_cv as cv  # noqa: E402
import dataset_io as ds  # noqa: E402
import evaluar as ev  # noqa: E402
import modelo as md  # noqa: E402
import pseudo as ps  # noqa: E402
import relieve as rl  # noqa: E402

AQUI = Path(__file__).parent
SALIDA = AQUI / "modelo_pseudo.joblib"
RADIO = 6.0
ESPACIO_POST = {
    "umbral_prob": [0.3, 0.4, 0.5, 0.6, 0.7],
    "blur_m": [2.0, 3.0, 5.0],
    "nms_m": [1.5, 2.5, 3.5, 5.0],
    "min_len_m": [6.0, 10.0, 15.0],
    "sep_min_m": [0.0, 2.5, 3.5],
    "align_min": [0.75, 0.85],
    "ext_conf_min": [0.0, 0.5, 0.7],
}


def feats(ej):
    m = ej["meta"]
    F = cv.caracteristicas(*m["bbox"], poly=m["poly"], img=ej["img"], dem=ej["dem"], dem_fino=None)
    return F, md.caracteristicas_pixel(F).astype(np.float16)


def etiquetas(muros, ignorar, bb, shape, dx, dy):
    mov = [{"pts": (np.asarray(w["pts"]) + [dx, dy]).tolist()} for w in muros]
    lin = ds.pintar_muros(mov, bb, shape, 1)
    d = ndi.distance_transform_edt(~lin) * cv.PX if lin.any() else np.full(shape, 1e9)
    y = np.full(shape, -1, np.int8)
    y[d >= 3.0] = 0
    y[d <= 1.0] = 1
    ign = ndi.shift(ignorar.astype(np.uint8), (-dy / cv.PX, dx / cv.PX), order=0, cval=1) > 0
    y[ign & (y == 0)] = -1
    b = int(4 / cv.PX); y[:b] = y[-b:] = -1; y[:, :b] = y[:, -b:] = -1
    return y


def registrar(prob, muros, bb, radio=RADIO):
    """Desplazamiento (dx, dy) en m que mejor encaja los muros con la probabilidad del modelo."""
    if not muros:
        return 0.0, 0.0, 0.0
    x0, _, _, y1 = bb
    S = ndi.gaussian_filter(prob, .5 / cv.PX)
    S = (S - S.mean()) / (S.std() + 1e-6)
    pts = np.concatenate([rl._densificar(w["pts"], .5) for w in muros])
    best = (-1e9, 0.0, 0.0)
    for dx in np.arange(-radio, radio + .01, .5):
        for dy in np.arange(-radio, radio + .01, .5):
            q = pts + [dx, dy]
            v = ndi.map_coordinates(S, [(y1 - q[:, 1]) / cv.PX - .5, (q[:, 0] - x0) / cv.PX - .5], order=1, cval=0)
            v = float(v.mean()) - .02 * np.hypot(dx, dy)            # a igualdad, el menor desplazamiento
            if v > best[0]:
                best = (v, float(dx), float(dy))
    return best[1], best[2], best[0]


def entrenar(T, rng, n_pos=3000, n_neg=9000):
    from sklearn.ensemble import HistGradientBoostingClassifier
    Xs, ys = [], []
    for t in T:
        X, y = np.load(t["xpath"], mmap_mode="r"), t["y"]
        Xa, ya = md.muestrear(X, y, n_pos, n_neg, rng)
        Xs.append(np.asarray(Xa, np.float32)); ys.append(ya)
    mod = HistGradientBoostingClassifier(max_iter=300, learning_rate=.08, max_leaf_nodes=63,
                                         l2_regularization=1.0, class_weight="balanced", random_state=0)
    mod.fit(np.concatenate(Xs), np.concatenate(ys))
    return mod


def prob_de(mod, X, mask):
    return md.predecir(mod, np.asarray(X, np.float32), mask)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rondas", type=int, default=3)
    ap.add_argument("--pruebas", type=int, default=30)
    ap.add_argument("--activar", action="store_true")
    a = ap.parse_args()
    t0 = time.time(); rng = np.random.default_rng(0); random.seed(0)

    # --- teselas con pseudoetiquetas (caché de características en disco, float16)
    T = []
    for mp in sorted(ps.CARPETA.glob("*/meta.json")):
        c = mp.parent
        ej = ds.cargar_ejemplo(c)
        if not ej["muros"]:
            continue
        xpath = c / "X.npy"
        F = None
        if not xpath.exists():
            F, X = feats(ej); np.save(xpath, X)
        ign = np.asarray(Image.open(c / "ignorar.png")) > 0
        T.append({"ej": ej, "xpath": xpath, "ign": ign, "split": ej["meta"]["split"], "dx": 0.0, "dy": 0.0,
                  "bb": tuple(ej["meta"]["bbox"]), "shape": ign.shape})
    print(f"{len(T)} teselas con muros ({sum(t['split'] == 'train' for t in T)} train, "
          f"{sum(t['split'] == 'val' for t in T)} val)  [{time.time() - t0:.0f} s]", flush=True)

    # --- tus parcelas (solo para medir): muros del relieve + desfase "verdadero" (tus muros vs relieve)
    H = []
    for mp in sorted(ds.DATASET.glob("*/meta.json")):
        ej = ds.cargar_ejemplo(mp.parent); m = ej["meta"]; bb = tuple(m["bbox"])
        F, X = feats(ej)
        rel = cv.detectar(*bb, poly=m["poly"], img=ej["img"], dem=ej["dem"], params={"usar_modelo": False, "fuente": "relieve"})
        rel = rl.ajustar_muros(rel, list(bb))["muros"] if rel else []
        # desfase de referencia: el que lleva los muros del relieve a TUS muros (dibujados sobre la foto)
        tuyo = ds.pintar_muros(ej["muros"], bb, ej["parcela"].shape, 1)
        ref = registrar(ndi.gaussian_filter(tuyo.astype(np.float32), 2), rel, bb)
        H.append({"ej": ej, "F": F, "X": X, "rel": rel, "ref": ref[:2], "bb": bb})
    print(f"{len(H)} parcelas tuyas para medir  [{time.time() - t0:.0f} s]", flush=True)

    tr = [t for t in T if t["split"] == "train"]
    va = [t for t in T if t["split"] == "val"]
    mod = None
    for ronda in range(a.rondas + 1):
        for t in T:
            t["y"] = etiquetas(t["ej"]["muros"], t["ign"], t["bb"], t["shape"], t["dx"], t["dy"])
        mod = entrenar(tr, rng)
        # registro: tesela a tesela, contra la probabilidad del modelo
        err = []
        for h in H:
            p = prob_de(mod, h["X"], h["F"]["mask"])
            dx, dy, _ = registrar(p, h["rel"], h["bb"])
            err.append(np.hypot(dx - h["ref"][0], dy - h["ref"][1]))
        print(f"Ronda {ronda}: error del registro en tus parcelas {np.round(err, 1).tolist()} m "
              f"(mediana {np.median(err):.1f})  [{time.time() - t0:.0f} s]", flush=True)
        if ronda == a.rondas:
            break
        movs = []
        for t in T:
            X = np.load(t["xpath"], mmap_mode="r")
            p = prob_de(mod, X, np.ones(t["shape"], bool))
            t["dx"], t["dy"], _ = registrar(p, t["ej"]["muros"], t["bb"])
            movs.append(np.hypot(t["dx"], t["dy"]))
        print(f"   desfase estimado de las teselas: mediana {np.median(movs):.1f} m, p90 {np.percentile(movs, 90):.1f} m", flush=True)

    # --- post-proceso: se elige con las teselas de VALIDACIÓN (etiquetas registradas)
    for t in va:
        X = np.load(t["xpath"], mmap_mode="r")
        t["F"] = feats(t["ej"])[0]
        t["prob"] = prob_de(mod, X, t["F"]["mask"])
        t["ej_mov"] = dict(t["ej"], muros=[{"pts": (np.asarray(w["pts"]) + [t["dx"], t["dy"]]).tolist()}
                                           for w in t["ej"]["muros"]])

    def puntuar(post, conj):
        P = cv.params_actuales({"usar_modelo": False, **post})
        return float(np.mean([ev.evaluar_ejemplo(t["ej_mov"], cv.decidir(dict(t["F"], prob=t["prob"]), P))["f1"] for t in conj]))

    mejor_post = {k: v[len(v) // 2] for k, v in ESPACIO_POST.items()}
    mejor = puntuar(mejor_post, va)
    for i in range(a.pruebas):
        post = {k: random.choice(v) for k, v in ESPACIO_POST.items()}
        f = puntuar(post, va)
        if f > mejor:
            mejor, mejor_post = f, post
    for k, opts in ESPACIO_POST.items():
        for v in opts:
            post = dict(mejor_post, **{k: v}); f = puntuar(post, va)
            if f > mejor + 1e-4:
                mejor, mejor_post = f, post
    print(f"Post-proceso elegido en validación: F1 {mejor:.3f}  {json.dumps(mejor_post)}", flush=True)

    # --- prueba final en TUS parcelas: modelo nuevo vs detector actual, contra tus muros
    filas = []
    for h in H:
        ej = h["ej"]; bb = h["bb"]
        base = ev.evaluar_ejemplo(ej, cv.detectar(*bb, poly=ej["meta"]["poly"], img=ej["img"], dem=ej["dem"], params={"usar_modelo": False}))
        p = prob_de(mod, h["X"], h["F"]["mask"])
        P = cv.params_actuales({"usar_modelo": False, **mejor_post})
        nuevo = ev.evaluar_ejemplo(ej, cv.decidir(dict(h["F"], prob=p), P))
        filas.append((ej["meta"]["id"], ej["meta"].get("split"), base, nuevo))
        print(f"  {ej['meta']['id'][-6:]} ({ej['meta'].get('split')}): actual F1 {base['f1']:.2f} "
              f"(P {base['precision']:.2f} E {base['exhaustividad']:.2f}) → nuevo F1 {nuevo['f1']:.2f} "
              f"(P {nuevo['precision']:.2f} E {nuevo['exhaustividad']:.2f})")
    fb = float(np.mean([f[2]["f1"] for f in filas])); fn = float(np.mean([f[3]["f1"] for f in filas]))
    print(f"MEDIA en tus 5 parcelas: actual {fb:.3f} → nuevo {fn:.3f}")

    import joblib
    info = {"post": mejor_post, "f1_val_pseudo": round(mejor, 3), "f1_tus_parcelas_actual": round(fb, 3),
            "f1_tus_parcelas_nuevo": round(fn, 3), "n_teselas": len(T), "rondas": a.rondas,
            "fecha": time.strftime("%Y-%m-%d %H:%M"),
            "por_parcela": [{"id": i, "split": s, "actual": round(b["f1"], 3), "nuevo": round(n["f1"], 3)} for i, s, b, n in filas]}
    joblib.dump({"modelo": mod, "post": mejor_post, "nombres": md.NOMBRES, "sin_relieve": True, "info": info}, SALIDA, compress=3)
    SALIDA.with_suffix(".json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Guardado {SALIDA.name}  ({time.time() - t0:.0f} s)")
    if a.activar and fn > fb:
        shutil.copy(SALIDA, md.MODELO_PATH); print("Activado como modelo_rf.joblib (lo usa ✨ Detectar con ortofoto).")


if __name__ == "__main__":
    main()
