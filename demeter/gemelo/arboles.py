"""Detección de árboles en la ortofoto PNOA (fase 7b de ``docs/plan-editor-finca.md``).

Para no tener que poner los árboles de uno en uno: en la foto aérea, cada copa es una mancha redondeada,
**más verde** que el suelo y **más oscura** que lo que la rodea (la copa y su sombra). Se buscan así:

1. **Verdor**: exceso de verde normalizado, ``(2G − R − B) / (R + G + B)``, suavizado.
2. **Manchas oscuras** del tamaño de una copa: laplaciano de gaussiana sobre la luminosidad a varias
   escalas (radios de ``RADIO_MIN_M`` a ``RADIO_MAX_M``), normalizado por escala; se queda la mayor.
3. **Puntuación** = mancha oscura × verdor (las sombras de muros o caminos no son verdes y no cuentan).
4. **Un árbol por máximo local**: máximos separados al menos ``SEPARACION_MIN_M``, por encima de un umbral
   relativo a lo más fuerte de la finca, y solo dentro del contorno.

Sin entrenar, como el primer detector de muros: rápido (menos de un segundo en una finca de 2 ha con la
ortofoto ya en caché) y pensado para revisar después (cada árbol trae su confianza).
"""

from __future__ import annotations

import numpy as np
from scipy import ndimage as ndi

PX = 0.25  # m/píxel de la ortofoto
RADIO_MIN_M = 1.2
RADIO_MAX_M = 3.5
SEPARACION_MIN_M = 3.0  # un aguacate o un mango adulto tiene 4–6 m de copa
UMBRAL_RELATIVO = 0.25  # fracción del percentil 99 de la puntuación dentro de la finca
VERDOR_MIN = 0.02  # una copa tiene que ser al menos un poco más verde que gris


def puntuacion(img: np.ndarray, px: float = PX) -> np.ndarray:
    """Puntuación de «copa de árbol» por píxel (≥ 0)."""
    img = np.asarray(img, np.float32)
    r, g, b = img[..., 0], img[..., 1], img[..., 2]
    suma = r + g + b + 1e-3
    verdor = ndi.gaussian_filter((2 * g - r - b) / suma, 0.5 / px)
    lum = 0.3 * r + 0.59 * g + 0.11 * b
    manchas = np.zeros_like(lum)
    radios = np.geomspace(RADIO_MIN_M, RADIO_MAX_M, 5)
    for radio in radios:
        s = (radio / px) / np.sqrt(2)  # sigma del LoG que responde a una mancha de ese radio
        manchas = np.maximum(manchas, s * s * ndi.gaussian_laplace(lum, s))  # > 0 en manchas oscuras
    # suavizado a la escala de una copa: la textura de las hojas no debe dar varios picos por árbol
    return ndi.gaussian_filter(np.maximum(0, manchas) * np.clip(verdor - VERDOR_MIN, 0, None), 0.6 / px)


def detectar(img: np.ndarray, mascara: np.ndarray | None = None, px: float = PX,
             separacion_m: float = SEPARACION_MIN_M) -> list[tuple[int, int, float]]:
    """``[(fila, columna, confianza 0–1), ...]`` de las copas encontradas (dentro de ``mascara``).

    ``separacion_m``: distancia mínima entre dos árboles (p. ej. algo menos que el marco de plantación)."""
    p = puntuacion(img, px)
    if mascara is not None:
        p = np.where(mascara, p, 0)
    dentro = p[mascara] if mascara is not None else p.ravel()
    if dentro.size == 0:
        return []
    ref = float(np.percentile(dentro, 99))
    if ref <= 0:
        return []
    tam = max(3, int(round(separacion_m / px)) | 1)
    picos = (p == ndi.maximum_filter(p, size=tam, mode="constant")) & (p > UMBRAL_RELATIVO * ref)
    filas, cols = np.nonzero(picos)
    conf = np.clip(p[filas, cols] / ref, 0, 1)
    orden = np.argsort(-conf)
    return [(int(filas[i]), int(cols[i]), round(float(conf[i]), 3)) for i in orden]
