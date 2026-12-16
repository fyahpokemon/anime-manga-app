"""Detección de globos de diálogo (heurística: regiones blancas con tinta dentro).

Es un baseline rápido y sin GPU. Para producción sustituye `detect_bubbles` por
comic-text-detector / un YOLO entrenado para globos: la interfaz (lista de bbox) es la misma.
"""
import cv2
import numpy as np

Box = tuple[int, int, int, int]


def detect_bubbles(img, min_frac: float = 0.0012, max_frac: float = 0.10) -> list[Box]:
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    _, white = cv2.threshold(gray, 215, 255, cv2.THRESH_BINARY)
    white = cv2.morphologyEx(white, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    # RETR_CCOMP y no RETR_EXTERNAL: los globos están dentro del hueco de la región blanca de los márgenes
    # (margen blanco > borde negro de la viñeta > globo blanco) y RETR_EXTERNAL los descartaba todos.
    # En CCOMP, los contornos sin padre son los bordes exteriores de cada región blanca, esté donde esté.
    cnts, hier = cv2.findContours(white, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hier is None:
        return []

    found: list[Box] = []
    for c, hrow in zip(cnts, hier[0]):
        if hrow[3] != -1:                                    # es un hueco, no una región
            continue
        area = cv2.contourArea(c)
        if not (min_frac * w * h <= area <= max_frac * w * h):
            continue
        x, y, bw, bh = cv2.boundingRect(c)
        if not (0.2 < bw / bh < 5):
            continue
        hull_area = cv2.contourArea(cv2.convexHull(c))
        if hull_area == 0 or area / hull_area < 0.85:       # globos = formas convexas
            continue
        mask = np.zeros((h, w), np.uint8)
        cv2.drawContours(mask, [c], -1, 255, -1)            # rellena huecos (el texto)
        roi_mask = mask[y:y + bh, x:x + bw] > 0
        ink = (gray[y:y + bh, x:x + bw] < 120) & roi_mask
        ratio = ink.sum() / max(roi_mask.sum(), 1)
        if 0.02 <= ratio <= 0.40:
            found.append((x, y, bw, bh))
    return found
