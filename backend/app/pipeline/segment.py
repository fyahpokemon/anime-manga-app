"""Segmentación de viñetas y orden de lectura (heurísticas con OpenCV)."""
import cv2
import numpy as np

Box = tuple[int, int, int, int]  # x, y, w, h


def is_webtoon(img) -> bool:
    h, w = img.shape[:2]
    return h / w > 2.5


def detect_panels(img, rtl: bool = True) -> list[Box]:
    h, w = img.shape[:2]
    boxes = _split_webtoon(img) if is_webtoon(img) else _contour_panels(img)
    if not boxes:
        boxes = [(0, 0, w, h)]
    return sort_reading_order(boxes, rtl and not is_webtoon(img))


def _contour_panels(img) -> list[Box]:
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    # Fondo (gutters) claro: lo no-blanco es contenido de viñeta
    _, ink = cv2.threshold(gray, 235, 255, cv2.THRESH_BINARY_INV)
    ink = cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    ink = cv2.dilate(ink, np.ones((5, 5), np.uint8))
    cnts, _ = cv2.findContours(ink, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    boxes = [cv2.boundingRect(c) for c in cnts]
    boxes = [b for b in boxes if b[2] * b[3] > 0.03 * w * h and b[2] > 0.15 * w and b[3] > 0.08 * h]
    if len(boxes) == 1 and boxes[0][2] * boxes[0][3] > 0.9 * w * h:
        return []            # página sin gutters detectables -> 1 viñeta
    return boxes


def _split_webtoon(img) -> list[Box]:
    """Corta tiras verticales por franjas en blanco/negro y agrupa en escenas de altura mínima."""
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    blank = (gray.std(axis=1) < 6) & ((gray.mean(axis=1) > 235) | (gray.mean(axis=1) < 20))
    runs, start = [], None
    for y in range(h):
        if not blank[y] and start is None:
            start = y
        elif blank[y] and start is not None:
            if y - start > 8:
                runs.append([start, y])
            start = None
    if start is not None:
        runs.append([start, h])
    # Unir segmentos separados por gutters cortos y acumular hasta altura mínima
    min_h, merged = int(w * 0.6), []
    for y0, y1 in runs:
        if merged and (merged[-1][1] - merged[-1][0] < min_h):
            merged[-1][1] = y1
        else:
            merged.append([y0, y1])
    return [(0, a, w, b - a) for a, b in merged if b - a > 40]


def sort_reading_order(boxes: list[Box], rtl: bool = True) -> list[Box]:
    """Filas de arriba a abajo; dentro de cada fila, derecha->izquierda (manga) o izq->der."""
    rows: list[dict] = []
    for b in sorted(boxes, key=lambda b: b[1]):
        cy = b[1] + b[3] / 2
        for row in rows:
            if row["y0"] <= cy <= row["y1"]:
                row["items"].append(b)
                row["y1"] = max(row["y1"], b[1] + b[3])
                break
        else:
            rows.append({"y0": b[1], "y1": b[1] + b[3], "items": [b]})
    out: list[Box] = []
    for row in sorted(rows, key=lambda r: r["y0"]):
        out += sorted(row["items"], key=lambda b: b[0], reverse=rtl)
    return out


def assign_to_panel(bubble: Box, panels: list[Box]) -> int:
    cx, cy = bubble[0] + bubble[2] / 2, bubble[1] + bubble[3] / 2
    best, best_d = 0, float("inf")
    for i, (x, y, w, h) in enumerate(panels):
        if x <= cx <= x + w and y <= cy <= y + h:
            return i
        d = (cx - (x + w / 2)) ** 2 + (cy - (y + h / 2)) ** 2
        if d < best_d:
            best, best_d = i, d
    return best
