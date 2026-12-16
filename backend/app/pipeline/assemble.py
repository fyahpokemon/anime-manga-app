"""Montaje del episodio.

El vídeo se anima una sola vez; el audio se construye por idioma con la misma línea de tiempo:
la duración de cada viñeta es la del idioma más largo y el resto se rellena con silencio.
El MP4 final lleva: 1 pista de vídeo + 1 de audio por idioma + 1 de subtítulos (mov_text) por idioma,
todas etiquetadas con su idioma para que el reproductor las ofrezca en su selector.
"""
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import soundfile as sf

from . import languages
from .subtitles import Cue
from .tts import SR
from .util import run_ffmpeg

LEAD, GAP, TAIL, MIN_DUR = 0.35, 0.35, 0.6, 2.5


def load_mono(path: Path) -> np.ndarray:
    data, sr = sf.read(path, dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)
    if sr != SR:
        raise ValueError(f"{path.name}: se esperaban {SR} Hz y hay {sr}")
    return data


_SFX_CACHE: dict[str, np.ndarray] = {}


def load_sfx(path: Path, tmp: Path) -> np.ndarray:
    """Efecto convertido a mono 24 kHz (cualquier formato/frecuencia de origen)."""
    key = str(path)
    if key not in _SFX_CACHE:
        out = tmp / f"sfx_{abs(hash(key))}.wav"
        run_ffmpeg(["ffmpeg", "-y", "-i", path, "-ac", "1", "-ar", SR, out])
        _SFX_CACHE[key] = load_mono(out)
    return _SFX_CACHE[key]


@dataclass
class PanelAudio:
    """Audio de una viñeta en un idioma: muestras y, por línea, su desplazamiento y duración."""
    samples: np.ndarray
    lines: list[tuple[float, float, str]] = field(default_factory=list)   # (inicio relativo, duración, texto)


def panel_audio(clips: list[tuple[np.ndarray, str]]) -> PanelAudio:
    z = lambda s: np.zeros(int(s * SR), dtype="float32")  # noqa: E731
    parts, lines, t = [z(LEAD)], [], LEAD
    for audio, text in clips:
        lines.append((t, len(audio) / SR, text))
        parts += [audio, z(GAP)]
        t += len(audio) / SR + GAP
    parts.append(z(TAIL))
    return PanelAudio(np.concatenate(parts), lines)


def panel_duration(per_lang: list[PanelAudio]) -> float:
    return max([MIN_DUR] + [len(p.samples) / SR for p in per_lang])


def fit(x: np.ndarray, dur: float) -> np.ndarray:
    n = int(round(dur * SR))
    return np.pad(x, (0, max(0, n - len(x))))[:n]


def add_sfx(track: np.ndarray, sfx: np.ndarray, at: float = 0.2, gain: float = 0.5) -> np.ndarray:
    i = int(at * SR)
    end = min(len(track), i + len(sfx))
    if end > i:
        track[i:end] += sfx[: end - i] * gain
    return track


def cues_for(panel_start: float, pa: PanelAudio) -> list[Cue]:
    return [Cue(panel_start + s, panel_start + s + d + 0.15, text) for s, d, text in pa.lines if text.strip()]


def write_track(samples: np.ndarray, out: Path) -> Path:
    peak = np.abs(samples).max() if len(samples) else 0
    if peak > 0.98:                                    # evita saturar al sumar voz + efectos + música
        samples = samples * (0.98 / peak)
    sf.write(out, samples.astype(np.float32), SR)
    return out


def concat_video(clips: list[Path], out: Path) -> Path:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{c}'\n" for c in clips))
    run_ffmpeg(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-an", out])
    return out


def mux_episode(video: Path, audio: dict[str, Path], subs: dict[str, Path], out: Path) -> Path:
    """audio/subs: {código de idioma: archivo}, en orden; el primer idioma es el predeterminado."""
    cmd: list = ["ffmpeg", "-y", "-i", video]
    for p in audio.values():
        cmd += ["-i", p]
    for p in subs.values():
        cmd += ["-i", p]
    cmd += ["-map", "0:v"]
    cmd += [x for i in range(len(audio)) for x in ("-map", f"{i + 1}:a")]
    cmd += [x for i in range(len(subs)) for x in ("-map", f"{len(audio) + i + 1}:s")]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", "-c:s", "mov_text"]
    for i, lang in enumerate(audio):
        cmd += [f"-metadata:s:a:{i}", f"language={languages.iso3(lang)}",
                f"-metadata:s:a:{i}", f"handler_name={languages.name(lang)}",
                f"-disposition:a:{i}", "default" if i == 0 else "0"]
    for i, lang in enumerate(subs):
        cmd += [f"-metadata:s:s:{i}", f"language={languages.iso3(lang)}",
                f"-metadata:s:s:{i}", f"handler_name={languages.name(lang)}",
                f"-disposition:s:{i}", "0"]                      # subtítulos desactivados por defecto
    cmd += ["-movflags", "+faststart", out]
    run_ffmpeg(cmd)
    return out
