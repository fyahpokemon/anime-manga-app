"""Limpieza de texto en globos. OpenCV (rápido, CPU) o LaMa (mejor calidad, GPU)."""
import functools

import cv2
import numpy as np

from ..config import settings


def _text_mask(gray: np.ndarray, bbox) -> np.ndarray:
    x, y, w, h = bbox
    roi = gray[y:y + h, x:x + w]
    inner = np.zeros(roi.shape, np.uint8)
    cv2.ellipse(inner, (w // 2, h // 2), (int(w * 0.46), int(h * 0.46)), 0, 0, 360, 255, -1)  # evita el borde
    dark = ((roi < 140) & (inner > 0)).astype(np.uint8) * 255
    return cv2.dilate(dark, np.ones((3, 3), np.uint8), iterations=2)


@functools.lru_cache(maxsize=1)
def _lama():
    from simple_lama_inpainting import SimpleLama
    return SimpleLama()


def clean_page(img: np.ndarray, bboxes: list) -> np.ndarray:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    mask = np.zeros(gray.shape, np.uint8)
    for x, y, w, h in bboxes:
        mask[y:y + h, x:x + w] |= _text_mask(gray, (x, y, w, h))
    if settings.inpaint_engine == "lama":
        from PIL import Image
        out = _lama()(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), Image.fromarray(mask))
        return cv2.cvtColor(np.array(out), cv2.COLOR_RGB2BGR)
    return cv2.inpaint(img, mask, 3, cv2.INPAINT_TELEA)
