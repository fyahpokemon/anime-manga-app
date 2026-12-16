"""Render del parallax: cada capa se traslada/escala según su profundidad y se compone de atrás a delante.

La viñeta se muestra como una "ventana" sobre un fondo desenfocado estático (mismo look que el modo básico).
Los fotogramas se envían a FFmpeg por stdin (rawvideo) con los mismos parámetros de codificación que
animate.py, así el concat final puede hacerse con `-c copy`.

Limitación: viñetas muy altas (webtoon) -> NotImplementedError -> animate.py usa el paneo básico.
TODO: parallax con ventana desplazable para viñetas altas.
"""
import subprocess
import tempfile
from pathlib import Path

import cv2
import numpy as np

from ...config import settings
from . import camera, depth as depth_mod, layers as layers_mod

S0 = 1.06   # escala base: margen para que ningún borde quede expuesto (AMP*2 = 4.4 % < 6 %)


def _background(panel: np.ndarray, W: int, H: int) -> np.ndarray:
    ph, pw = panel.shape[:2]
    cover = max(W / pw, H / ph)
    bg = cv2.resize(panel, (int(pw * cover) + 1, int(ph * cover) + 1))
    y0, x0 = (bg.shape[0] - H) // 2, (bg.shape[1] - W) // 2
    bg = cv2.GaussianBlur(bg[y0:y0 + H, x0:x0 + W], (71, 71), 0)
    return (bg * 0.4).astype(np.uint8)


def render_parallax_clip(panel: np.ndarray, dur: float, out: Path, idx: int = 0,
                         emotion: str = "neutral", kind: str | None = None,
                         debug_dir: Path | None = None) -> Path:
    W, H, fps = settings.video_w, settings.video_h, settings.fps
    ph, pw = panel.shape[:2]
    if ph / pw > 1.4:
        raise NotImplementedError("viñeta alta: parallax no soportado todavía")

    fit = min(W * 0.94 / pw, H * 0.94 / ph)
    fw, fh = int(pw * fit), int(ph * fit)
    img = cv2.resize(panel, (fw, fh), interpolation=cv2.INTER_AREA if fit < 1 else cv2.INTER_CUBIC)

    depth = depth_mod.estimate(img)
    subject = depth_mod.subject_mask(img) if settings.premium_subject_seg else None
    layers = layers_mod.build_layers(img, depth, subject, settings.premium_layers)
    if debug_dir:
        layers_mod.save_debug(depth, layers, debug_dir)

    bg = _background(panel, W, H)
    x0, y0 = (W - fw) // 2, (H - fh) // 2
    frames = max(int(dur * fps), 1)
    kind = kind or camera.choose(idx, emotion)
    mult = [0.15 + 0.85 * L.depth for L in layers]       # las capas cercanas se mueven más

    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24",
           "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(fps), str(out)]
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=err)
        try:
            for f in range(frames):
                dx, dy, z = camera.sample(kind, f / max(frames - 1, 1))
                acc = None
                for L, m in zip(layers, mult):
                    s = S0 * (1 + z * m)
                    tx, ty = -dx * fw * m, -dy * fh * m
                    M = np.float32([[s, 0, (1 - s) * fw / 2 + tx], [0, s, (1 - s) * fh / 2 + ty]])
                    col = cv2.warpAffine(L.bgr, M, (fw, fh), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
                    if acc is None:                       # capa 0: opaca
                        acc = col.astype(np.float32)
                    else:
                        a = cv2.warpAffine(L.alpha, M, (fw, fh), flags=cv2.INTER_LINEAR,
                                           borderMode=cv2.BORDER_CONSTANT, borderValue=0)[..., None]
                        acc = acc * (1 - a) + col * a
                frame = bg.copy()
                frame[y0:y0 + fh, x0:x0 + fw] = np.clip(acc, 0, 255).astype(np.uint8)
                proc.stdin.write(frame.tobytes())
            proc.stdin.close()
            rc = proc.wait()
        except BaseException:
            proc.kill()
            raise
        if rc != 0:
            err.seek(0)
            raise RuntimeError(f"ffmpeg falló: {err.read().decode(errors='ignore')[-400:]}")
    return out
