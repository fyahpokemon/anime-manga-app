"""Audio por viñeta (voces + SFX), muxing con el clip y concatenación final con FFmpeg."""
from pathlib import Path

import numpy as np
import soundfile as sf

from .tts import SR
from .util import run_ffmpeg


def build_panel_audio(wavs: list[Path], out: Path, lead=0.35, gap=0.35, tail=0.6, min_dur=2.5):
    z = lambda s: np.zeros(int(s * SR), dtype="float32")  # noqa: E731
    parts = [z(lead)]
    for w in wavs:
        data, sr = sf.read(w, dtype="float32")
        if sr != SR:
            raise ValueError(f"{w.name}: se esperaban {SR} Hz y hay {sr}")
        parts += [data.mean(axis=1) if data.ndim > 1 else data, z(gap)]
    audio = np.concatenate(parts + [z(tail)])
    if len(audio) < min_dur * SR:
        audio = np.concatenate([audio, z(min_dur - len(audio) / SR)])
    sf.write(out, audio, SR)
    return out, len(audio) / SR


def mix_sfx(voice: Path, sfx: Path, out: Path) -> Path:
    run_ffmpeg(["ffmpeg", "-y", "-i", voice, "-i", sfx, "-filter_complex",
                f"[1:a]volume=0.5,aresample={SR}[s];[0:a][s]amix=inputs=2:duration=first:normalize=0",
                out])  # normalize=0 requiere FFmpeg >= 4.4
    return out


def mux(clip: Path, audio: Path, out: Path) -> Path:
    run_ffmpeg(["ffmpeg", "-y", "-i", clip, "-i", audio, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                "-c:a", "aac", "-b:a", "160k", "-ar", "44100", "-ac", "2", "-shortest", out])
    return out


def concat(segments: list[Path], out: Path) -> Path:
    lst = out.with_suffix(".txt")
    lst.write_text("".join(f"file '{s}'\n" for s in segments))
    run_ffmpeg(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                "-movflags", "+faststart", out])
    return out
