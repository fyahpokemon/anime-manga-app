"""Subtítulos: una lista de cues (inicio, fin, texto) por idioma -> SRT (para mov_text en el MP4) o WebVTT."""
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Cue:
    start: float
    end: float
    text: str


def _ts(t: float, sep: str) -> str:
    ms = int(round(max(t, 0) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d}{sep}{ms:03d}"


def _wrap(text: str, width: int = 42) -> str:
    """Máximo dos líneas legibles: corta por palabras cerca de la mitad si el texto es largo."""
    text = " ".join(text.split())
    if len(text) <= width:
        return text
    words, best, line = text.split(), None, ""
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        score = abs(len(a) - len(b))
        if best is None or score < best[0]:
            best = (score, a, b)
    return f"{best[1]}\n{best[2]}" if best else text


def write_srt(cues: list[Cue], out: Path) -> Path:
    blocks = [f"{i}\n{_ts(c.start, ',')} --> {_ts(c.end, ',')}\n{_wrap(c.text)}\n"
              for i, c in enumerate(cues, 1)]
    out.write_text("\n".join(blocks), encoding="utf-8")
    return out


def write_vtt(cues: list[Cue], out: Path) -> Path:
    blocks = [f"{_ts(c.start, '.')} --> {_ts(c.end, '.')}\n{_wrap(c.text)}\n" for c in cues]
    out.write_text("WEBVTT\n\n" + "\n".join(blocks), encoding="utf-8")
    return out
