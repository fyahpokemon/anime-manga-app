"""Animación de viñetas.

basic   : Ken Burns (zoom in/out) o paneo vertical en viñetas altas, con FFmpeg. Barato y estable.
premium : parallax 2.5D por capas (ver pipeline/premium/). Hook futuro: image-to-video (SVD / Wan).
"""
import logging
from pathlib import Path

import cv2
import numpy as np

from ..config import settings
from .util import run_ffmpeg

log = logging.getLogger(__name__)
SCALE = 2  # el lienzo se genera al doble para que zoompan no tiemble


def premium_clip(panel_bgr, dur: float, out: Path, idx: int = 0, emotion: str = "neutral") -> Path:
    from .premium.parallax import render_parallax_clip   # import perezoso: la API no necesita torch
    return render_parallax_clip(panel_bgr, dur, out, idx, emotion)


def _canvas(panel):
    W, H = settings.video_w * SCALE, settings.video_h * SCALE
    ph, pw = panel.shape[:2]
    if ph / pw > 1.4:                                    # viñeta alta -> paneo vertical
        return cv2.resize(panel, (W, int(ph * W / pw)), interpolation=cv2.INTER_CUBIC), "pan"
    cover = max(W / pw, H / ph)                          # fondo: la misma viñeta, ampliada y desenfocada
    bg = cv2.resize(panel, (int(pw * cover) + 1, int(ph * cover) + 1))
    y0, x0 = (bg.shape[0] - H) // 2, (bg.shape[1] - W) // 2
    bg = cv2.GaussianBlur(bg[y0:y0 + H, x0:x0 + W], (71, 71), 0)
    bg = (bg * 0.4).astype(np.uint8)
    fit = min(W * 0.94 / pw, H * 0.94 / ph)
    fg = cv2.resize(panel, (int(pw * fit), int(ph * fit)), interpolation=cv2.INTER_CUBIC)
    y, x = (H - fg.shape[0]) // 2, (W - fg.shape[1]) // 2
    bg[y:y + fg.shape[0], x:x + fg.shape[1]] = fg
    return bg, "zoom"


def make_clip(panel_bgr, dur: float, out: Path, idx: int = 0, premium: bool = False,
              emotion: str = "neutral") -> Path:
    if premium:
        try:
            return premium_clip(panel_bgr, dur, out, idx, emotion)
        except Exception as e:  # noqa: BLE001  (sin GPU, OOM, dependencias ausentes, viñeta alta…)
            log.warning("Premium falló (%s): uso Ken Burns", e)
    canvas, mode = _canvas(panel_bgr)
    img = out.with_suffix(".jpg")
    cv2.imwrite(str(img), canvas, [cv2.IMWRITE_JPEG_QUALITY, 92])
    W, H, fps = settings.video_w, settings.video_h, settings.fps
    frames = max(int(dur * fps), 1)
    enc = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", fps]
    if mode == "pan":
        vf = f"crop=iw:iw*{H}/{W}:0:(ih-iw*{H}/{W})*t/{dur:.3f},scale={W}:{H}"
        run_ffmpeg(["ffmpeg", "-y", "-loop", "1", "-framerate", fps, "-t", f"{dur:.3f}", "-i", img,
                    "-vf", vf, *enc, out])
    else:
        inc = 0.15 / frames
        z = (f"min(zoom+{inc:.6f},1.15)" if idx % 2 == 0
             else f"if(eq(on,0),1.15,max(zoom-{inc:.6f},1.0))")
        vf = (f"zoompan=z='{z}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W}x{H}:fps={fps}")
        run_ffmpeg(["ffmpeg", "-y", "-i", img, "-vf", vf, "-frames:v", frames, *enc, out])
    return out
