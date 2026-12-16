"""Descomposición en capas RGBA con relleno de las zonas que quedan ocultas (disoclusiones).

Capas ACUMULATIVAS: alpha_i = "todo lo que está al menos tan cerca como el umbral i"; la capa 0 es
opaca (fondo completo). La imagen de la capa i tiene inpaintado lo que cubren las capas más cercanas,
de modo que al desplazarlas no aparecen "fantasmas" ni agujeros.
"""
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Layer:
    bgr: np.ndarray       # HxWx3 uint8
    alpha: np.ndarray     # HxW float32 [0,1]
    depth: float          # profundidad media de la banda: 0 lejos .. 1 cerca


_QUANTILES = {2: [0.6], 3: [0.45, 0.8], 4: [0.35, 0.6, 0.85]}


def _fill(bgr: np.ndarray, hide: np.ndarray, grow: int) -> np.ndarray:
    """Inpaint a 1/4 de resolución (suficiente: es contenido que solo se ve en bordes y por pocos px)."""
    h, w = hide.shape
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * grow + 1, 2 * grow + 1))
    m = cv2.dilate(hide.astype(np.uint8) * 255, k)
    sw, sh = max(1, w // 4), max(1, h // 4)
    small = cv2.resize(bgr, (sw, sh), interpolation=cv2.INTER_AREA)
    ms = cv2.resize(m, (sw, sh), interpolation=cv2.INTER_NEAREST)
    up = cv2.resize(cv2.inpaint(small, ms, 3, cv2.INPAINT_TELEA), (w, h), interpolation=cv2.INTER_CUBIC)
    out = bgr.copy()
    out[m > 0] = up[m > 0]
    return out


def build_layers(bgr: np.ndarray, depth: np.ndarray, subject: np.ndarray | None = None, n: int = 3) -> list[Layer]:
    n = max(2, min(n, 4))
    h, w = depth.shape
    thr = np.quantile(depth, _QUANTILES[n])
    masks = [np.ones((h, w), np.float32)]
    masks += [np.clip((depth - t) / 0.12 + 0.5, 0, 1).astype(np.float32) for t in thr]
    if subject is not None:                                  # el personaje siempre va en la capa más cercana
        masks[-1] = np.maximum(masks[-1], subject)
    for i in range(len(masks) - 2, 0, -1):                   # acumulativas: cada capa contiene a la siguiente
        masks[i] = np.maximum(masks[i], masks[i + 1])
    masks = [m if i == 0 else cv2.GaussianBlur(m, (0, 0), 1.5) for i, m in enumerate(masks)]

    grow = max(6, int(0.02 * w))
    layers: list[Layer] = []
    for i, m in enumerate(masks):
        last = i == len(masks) - 1
        img = bgr if last else _fill(bgr, masks[i + 1] > 0.05, grow)
        band = (m > 0.5) if last else ((m > 0.5) & (masks[i + 1] <= 0.5))
        if i > 0 and band.mean() < 0.005:                    # capa vacía: se descarta
            continue
        d = float(depth[band].mean()) if band.any() else i / (len(masks) - 1)
        layers.append(Layer(img, m, d))
    return layers


def save_debug(depth: np.ndarray, layers: list[Layer], d: Path) -> None:
    d.mkdir(parents=True, exist_ok=True)
    cv2.imwrite(str(d / "depth.png"), (depth * 255).astype(np.uint8))
    for i, L in enumerate(layers):
        cv2.imwrite(str(d / f"layer{i}_d{L.depth:.2f}.png"), np.dstack([L.bgr, (L.alpha * 255).astype(np.uint8)]))
