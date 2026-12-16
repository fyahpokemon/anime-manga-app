"""Trayectorias de cámara. Salida normalizada: (dx, dy, zoom) con dx/dy como fracción del ancho/alto."""
import math

KINDS = ("push_in", "pan_right", "orbit", "pan_left")
EMOTION = {"angry": "push_in", "surprised": "push_in", "sad": "pan_left", "whisper": "pan_right"}

AMP = 0.022      # desplazamiento horizontal máx. de la capa más cercana (× ancho)
Y_AMP = 0.013
ZOOM = 0.06


def choose(idx: int, emotion: str = "neutral") -> str:
    return EMOTION.get(emotion) or KINDS[idx % len(KINDS)]


def _ease(t: float) -> float:
    return t * t * (3 - 2 * t)


def sample(kind: str, t: float) -> tuple[float, float, float]:
    e = _ease(t)
    if kind == "push_in":
        return 0.3 * AMP * (2 * e - 1), 0.0, ZOOM * e
    if kind == "pan_right":
        return AMP * (2 * e - 1), 0.0, 0.02 * e
    if kind == "pan_left":
        return -AMP * (2 * e - 1), 0.0, 0.02 * e
    return AMP * math.sin(2 * math.pi * e), Y_AMP * (math.cos(2 * math.pi * e) - 1) / 2, 0.03 * e   # orbit
