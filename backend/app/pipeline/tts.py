"""TTS intercambiable: silent (dev), XTTS v2 local (clonación) o ElevenLabs (API).

OJO licencias: XTTS v2 usa la licencia CPML (no comercial). Para producto comercial usa
ElevenLabs/Azure o un modelo con licencia permisiva.
"""
import functools
import json
from pathlib import Path

import numpy as np
import soundfile as sf

from ..config import settings
from .util import run_ffmpeg

SR = 24000


class SilentTTS:
    """Genera silencio con duración proporcional al texto: permite probar toda la tubería sin GPU."""
    def synth(self, text, voice, language, out: Path) -> Path:
        sf.write(out, np.zeros(int(max(0.8, len(text) * 0.07) * SR), dtype="float32"), SR)
        return out


class XttsTTS:
    def __init__(self):
        from TTS.api import TTS
        self.m = TTS("tts_models/multilingual/multi-dataset/xtts_v2").to("cuda")

    @staticmethod
    def _ref(voice: dict) -> Path:
        d = Path(settings.voices_dir)
        for name in (f"{voice['gender']}_{voice['tone']}", voice["gender"], "neutral"):
            if (d / f"{name}.wav").exists():
                return d / f"{name}.wav"
        raise FileNotFoundError(f"Falta un wav de referencia en {d} (p. ej. female_calm.wav)")

    def synth(self, text, voice, language, out: Path) -> Path:
        lang = {"zh": "zh-cn"}.get(language, language)
        self.m.tts_to_file(text=text, speaker_wav=str(self._ref(voice)), language=lang, file_path=str(out))
        return out


class ElevenLabsTTS:
    def __init__(self):
        self.map = json.loads(settings.elevenlabs_voices)

    def synth(self, text, voice, language, out: Path) -> Path:
        import requests
        vid = (self.map.get(f"{voice['gender']}_{voice['tone']}") or self.map.get(voice["gender"])
               or next(iter(self.map.values())))
        r = requests.post(f"https://api.elevenlabs.io/v1/text-to-speech/{vid}",
                          params={"output_format": "pcm_24000"},
                          headers={"xi-api-key": settings.elevenlabs_api_key},
                          json={"text": text, "model_id": "eleven_multilingual_v2"}, timeout=120)
        r.raise_for_status()
        pcm = np.frombuffer(r.content, dtype="<i2").astype("float32") / 32768
        sf.write(out, pcm, SR)
        return out


@functools.lru_cache(maxsize=1)
def get_tts():
    return {"xtts": XttsTTS, "elevenlabs": ElevenLabsTTS}.get(settings.tts_provider, SilentTTS)()


def _apply_pitch(path: Path, pitch: float) -> None:
    if abs(pitch - 0.5) < 0.05:
        return
    f = 2 ** ((pitch - 0.5) * 0.5)               # ±¼ de octava
    tmp = path.with_suffix(".p.wav")
    run_ffmpeg(["ffmpeg", "-y", "-i", path, "-af",
                f"asetrate={int(SR * f)},aresample={SR},atempo={1 / f:.4f}", tmp])
    tmp.replace(path)


def synthesize(text: str, voice: dict, language: str, out: Path) -> Path:
    get_tts().synth(text, voice, language, out)
    _apply_pitch(out, float(voice.get("pitch", 0.5)))
    return out
