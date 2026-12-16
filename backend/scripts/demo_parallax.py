"""Itera el efecto sin montar todo el pipeline.

    python -m scripts.demo_parallax panel.jpg out.mp4 --dur 4 --kind orbit --debug dbg/
"""
import argparse
from pathlib import Path

import cv2

from app.pipeline.premium.parallax import render_parallax_clip

ap = argparse.ArgumentParser()
ap.add_argument("image")
ap.add_argument("out")
ap.add_argument("--dur", type=float, default=4.0)
ap.add_argument("--kind", choices=["push_in", "pan_right", "pan_left", "orbit"])
ap.add_argument("--debug", help="carpeta donde volcar depth.png y las capas RGBA")
a = ap.parse_args()

img = cv2.imread(a.image)
render_parallax_clip(img, a.dur, Path(a.out), kind=a.kind, debug_dir=Path(a.debug) if a.debug else None)
print("OK ->", a.out)
