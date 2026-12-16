"""Profundidad monocular (Depth Anything V2) y recorte opcional de personajes (rembg, isnet-anime).

Licencias: Depth-Anything-V2-Small es Apache-2.0; los tamaños mayores son CC-BY-NC.
"""
import functools

import cv2
import numpy as np

from ...config import settings


@functools.lru_cache(maxsize=1)
def _depth_pipe():
    import torch
    from transformers import pipeline
    return pipeline("depth-estimation", model=settings.premium_depth_model,
                    device=0 if torch.cuda.is_available() else -1)


def estimate(bgr: np.ndarray) -> np.ndarray:
    """Mapa float32 HxW en [0,1]; 1 = cerca. (Los modelos dan disparidad relativa.)"""
    from PIL import Image
    h, w = bgr.shape[:2]
    out = _depth_pipe()(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))
    d = cv2.resize(np.asarray(out["depth"], dtype=np.float32), (w, h), interpolation=cv2.INTER_CUBIC)
    lo, hi = np.percentile(d, [2, 98])
    d = np.clip((d - lo) / (hi - lo + 1e-6), 0, 1).astype(np.float32)
    return 1 - d if settings.premium_depth_invert else d


@functools.lru_cache(maxsize=1)
def _rembg_session():
    from rembg import new_session
    return new_session("isnet-anime")


def subject_mask(bgr: np.ndarray) -> np.ndarray | None:
    """Máscara suave del personaje principal, o None si rembg no está o el resultado no es creíble."""
    try:
        from rembg import remove
    except ImportError:
        return None
    from PIL import Image
    m = remove(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)), session=_rembg_session(), only_mask=True)
    a = np.asarray(m, dtype=np.float32) / 255.0
    coverage = float((a > 0.5).mean())
    return a if 0.03 <= coverage <= 0.85 else None
