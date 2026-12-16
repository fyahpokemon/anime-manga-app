"""Banda sonora: una pista de fondo por escena, elegida por el estado de ánimo del diálogo.

- Escena = viñetas consecutivas con el mismo ánimo (se fusionan las muy cortas para que la música no salte).
- Si hay pistas propias en assets/music/<ánimo>*.{mp3,wav,ogg,flac,m4a} se usan (en bucle); si no, se genera un
  acompañamiento ambiental sencillo por síntesis para que el pipeline funcione sin archivos con licencia.
- La mezcla final baja la música automáticamente cuando hablan los personajes (ducking).
"""
from collections import Counter
from pathlib import Path

import numpy as np

from ..config import settings
from .util import run_ffmpeg

MOODS = ("calm", "happy", "sad", "tense")
EMOTION_TO_MOOD = {"neutral": "calm", "whisper": "calm", "happy": "happy", "sad": "sad",
                   "angry": "tense", "surprised": "tense"}
AUDIO_EXT = (".mp3", ".wav", ".ogg", ".flac", ".m4a")
MIN_SCENE = 6.0          # s: una escena más corta se une a la anterior
FADE = 1.5               # s de fundido al entrar y salir de cada escena
BED_LEVEL = 0.16         # volumen de la música sin voces (~ -16 dB)
DUCK_LEVEL = 0.05        # volumen de la música bajo las voces (~ -26 dB)


def panel_mood(dialogues: list[dict], previous: str = "calm") -> str:
    emotions = [EMOTION_TO_MOOD.get(d.get("emotion", "neutral"), "calm") for d in dialogues]
    return Counter(emotions).most_common(1)[0][0] if emotions else previous


def scenes(moods: list[str], durations: list[float]) -> list[tuple[str, float]]:
    """Agrupa viñetas en escenas [(ánimo, duración)], fusionando las cortas con la anterior."""
    out: list[list] = []
    for m, d in zip(moods, durations):
        if out and (out[-1][0] == m or out[-1][1] < MIN_SCENE):
            out[-1][1] += d
            if out[-1][1] - d < MIN_SCENE:          # la escena previa era corta: adopta el ánimo nuevo
                out[-1][0] = m
        else:
            out.append([m, d])
    if len(out) > 1 and out[-1][1] < MIN_SCENE:      # cola corta: se une a la anterior
        out[-2][1] += out.pop()[1]
    return [(m, d) for m, d in out]


# Acordes (Hz) por ánimo para la música sintética
_CHORDS = {
    "calm": [(130.81, 196.00, 261.63, 329.63), (110.00, 164.81, 220.00, 261.63)],    # C, Am
    "happy": [(146.83, 220.00, 293.66, 369.99), (196.00, 246.94, 293.66, 392.00)],   # D, G
    "sad": [(110.00, 164.81, 220.00, 261.63), (87.31, 130.81, 174.61, 220.00)],      # Am, F
    "tense": [(73.42, 110.00, 155.56, 207.65), (77.78, 116.54, 155.56, 233.08)],     # disonantes
}


def _synth(mood: str, dur: float, sr: int, seed: int) -> np.ndarray:
    n = int(dur * sr)
    t = np.arange(n, dtype=np.float32) / sr
    rng = np.random.default_rng(seed)
    chords = _CHORDS[mood]
    bar = 4.0                                                    # cambio de acorde cada 4 s
    out = np.zeros(n, dtype=np.float32)
    for ci, chord in enumerate(chords):
        # cada acorde suena en sus compases, con envolvente suave (sin clics al alternar)
        phase = (t / bar) % len(chords)
        env = np.clip(1 - np.abs(phase - ci - 0.5) * 2 + 0.35, 0, 1).astype(np.float32)
        if ci == 0:
            env = np.maximum(env, np.clip(1 - np.abs(phase - len(chords) - 0.5) * 2 + 0.35, 0, 1))
        for f in chord:
            det = 1 + rng.uniform(-0.002, 0.002)
            out += env * (np.sin(2 * np.pi * f * det * t) + 0.3 * np.sin(4 * np.pi * f * det * t)).astype(np.float32)
    lfo = 0.75 + 0.25 * np.sin(2 * np.pi * 0.1 * t)
    if mood == "tense":
        lfo *= 0.6 + 0.4 * (np.sin(2 * np.pi * 2.0 * t) > 0)      # pulso inquietante
    out *= lfo.astype(np.float32)
    return out / (np.abs(out).max() + 1e-6)


def _library_track(mood: str, idx: int) -> Path | None:
    d = Path(settings.music_dir)
    if not d.is_dir():
        return None
    files = sorted(p for p in d.iterdir() if p.suffix.lower() in AUDIO_EXT and p.stem.lower().startswith(mood))
    return files[idx % len(files)] if files else None


def _from_file(path: Path, dur: float, sr: int, tmp: Path) -> np.ndarray:
    import soundfile as sf
    out = tmp / f"music_{abs(hash((str(path), dur)))}.wav"
    run_ffmpeg(["ffmpeg", "-y", "-stream_loop", "-1", "-i", path, "-t", f"{dur:.3f}", "-ac", "1", "-ar", sr, out])
    data, _ = sf.read(out, dtype="float32")
    out.unlink(missing_ok=True)
    data = data[: int(dur * sr)]
    return data / (np.abs(data).max() + 1e-6)


def build_bed(scene_list: list[tuple[str, float]], sr: int, tmp: Path) -> np.ndarray:
    """Pista de música completa del episodio (mono, normalizada a 1, sin aplicar volumen)."""
    parts = []
    for i, (mood, dur) in enumerate(scene_list):
        track = _library_track(mood, i)
        x = _from_file(track, dur, sr, tmp) if track else _synth(mood, dur, sr, seed=i)
        x = np.pad(x, (0, max(0, int(dur * sr) - len(x))))[: int(dur * sr)]
        f = min(int(FADE * sr), len(x) // 2)
        if f > 0:
            ramp = np.linspace(0, 1, f, dtype=np.float32)
            x[:f] *= ramp
            x[-f:] *= ramp[::-1]
        parts.append(x.astype(np.float32))
    return np.concatenate(parts) if parts else np.zeros(0, np.float32)


def duck(voice: np.ndarray, bed: np.ndarray, sr: int) -> np.ndarray:
    """Ganancia de la música según la voz: baja mientras se habla y sube despacio después."""
    n = min(len(voice), len(bed))
    hop = max(1, sr // 100)                                       # envolvente a 10 ms
    frames = np.abs(voice[: n - n % hop]).reshape(-1, hop).max(axis=1) if n >= hop else np.zeros(1)
    speaking = (frames > 0.02).astype(np.float32)
    # ataque rápido (50 ms) y liberación lenta (600 ms)
    g = np.empty_like(speaking)
    level = 0.0
    for i, s in enumerate(speaking):
        level += (s - level) * (0.2 if s > level else 0.017)
        g[i] = level
    gain = BED_LEVEL - (BED_LEVEL - DUCK_LEVEL) * np.repeat(g, hop)
    gain = np.pad(gain, (0, max(0, n - len(gain))), mode="edge")[:n]
    return bed[:n] * gain.astype(np.float32)
