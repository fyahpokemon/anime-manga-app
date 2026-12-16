"""TTS intercambiable.

- piper      : voces neuronales locales en CPU (español, inglés, francés, alemán, italiano, portugués, chino).
               Japonés y coreano, que Piper no tiene, usan espeak-ng (más robótico). Para un PC sin GPU.
- elevenlabs : API, la mejor calidad en todos los idiomas.
- xtts       : clonación local con GPU (licencia CPML, no comercial).
- silent     : silencio con la duración del texto (tests y CI).

OJO licencias: cada voz de Piper tiene la suya (ver su MODEL_CARD); revísalas antes de un uso comercial.
"""
import functools
import json
import logging
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np
import soundfile as sf

from ..config import settings
from .util import run_ffmpeg

SR = 24000
log = logging.getLogger(__name__)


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


def _to_sr(src: Path, out: Path) -> Path:
    from .util import run_ffmpeg as ff
    ff(["ffmpeg", "-y", "-loglevel", "error", "-i", src, "-ac", "1", "-ar", SR, out])
    return out


class EspeakTTS:
    """espeak-ng: sin descargas, todos los idiomas, sonido sintético. Respaldo de Piper."""
    VOICES = {"zh": "cmn"}

    def synth(self, text, voice, language, out: Path) -> Path:
        variant = {"female": "+f3", "male": "+m3"}.get(voice.get("gender"), "")
        speed = {"energetic": 185, "deep": 150, "soft": 155}.get(voice.get("tone"), 165)
        with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
            subprocess.run(["espeak-ng", "-v", self.VOICES.get(language, language) + variant, "-s", str(speed),
                            "-w", tmp.name, text], check=True, capture_output=True)
            return _to_sr(Path(tmp.name), out)


def _piper():
    """El paquete se llama piper_tts desde la 1.9 ('piper' queda como alias que desaparecerá en la 2.0)."""
    try:
        import piper_tts as mod
        from piper_tts import download_voices
    except ImportError:
        import piper as mod
        from piper import download_voices
    return mod, download_voices


class PiperTTS:
    """Piper: voz por idioma y género. Los modelos (~60 MB) se descargan la primera vez a PIPER_DIR."""
    # Candidatas por (idioma, género); se usa la primera que se pueda descargar. PIPER_VOICES las sobrescribe.
    VOICES = {
        "es": {"female": ["es_MX-claude-high", "es_ES-sharvard-medium"], "male": ["es_ES-davefx-medium", "es_MX-ald-medium"]},
        "en": {"female": ["en_US-lessac-medium", "en_US-amy-medium"], "male": ["en_US-ryan-medium", "en_GB-alan-medium"]},
        "fr": {"female": ["fr_FR-siwis-medium"], "male": ["fr_FR-tom-medium", "fr_FR-gilles-low"]},
        "de": {"female": ["de_DE-kerstin-low", "de_DE-eva_k-x_low"], "male": ["de_DE-thorsten-medium"]},
        "it": {"female": ["it_IT-paola-medium"], "male": ["it_IT-riccardo-x_low"]},
        "pt": {"female": ["pt_BR-faber-medium"], "male": ["pt_BR-faber-medium"]},
        "zh": {"female": ["zh_CN-huayan-medium"], "male": ["zh_CN-huayan-medium"]},
    }
    LENGTH = {"energetic": 0.9, "calm": 1.0, "deep": 1.08, "soft": 1.05}

    def __init__(self):
        self.mod, self.downloader = _piper()
        self.dir = Path(settings.piper_dir)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.voices = {k: dict(v) for k, v in self.VOICES.items()}
        if settings.piper_voices:
            for lang, by_gender in json.loads(settings.piper_voices).items():
                self.voices.setdefault(lang, {}).update({g: [v] if isinstance(v, str) else v for g, v in by_gender.items()})
        self.loaded: dict[str, object] = {}
        self.failed: set[str] = set()
        self.fallback = EspeakTTS()

    def _load(self, name: str):
        if name in self.loaded:
            return self.loaded[name]
        if name in self.failed:
            return None
        try:
            model = self.dir / f"{name}.onnx"
            if not model.exists():
                name_now = self.downloader.download_voice(name, self.dir)
                model = self.dir / f"{name_now}.onnx"
            self.loaded[name] = self.mod.PiperVoice.load(model)
            return self.loaded[name]
        except Exception as e:  # noqa: BLE001  (voz inexistente, sin red...): se prueba la siguiente
            log.warning("Voz Piper %s no disponible: %s", name, e)
            self.failed.add(name)
            return None

    def _voice_for(self, language: str, gender: str):
        by_gender = self.voices.get(language, {})
        order = [gender, "female", "male"] if gender in ("female", "male") else ["female", "male"]
        for g in order:
            for name in by_gender.get(g, []):
                v = self._load(name)
                if v is not None:
                    return v
        return None

    def synth(self, text, voice, language, out: Path) -> Path:
        pv = self._voice_for(language, voice.get("gender", "neutral"))
        if pv is None:
            return self.fallback.synth(text, voice, language, out)
        cfg = self.mod.SynthesisConfig(length_scale=self.LENGTH.get(voice.get("tone"), 1.0))
        with tempfile.NamedTemporaryFile(suffix=".wav") as tmp:
            with wave.open(tmp.name, "wb") as wf:
                pv.synthesize_wav(text, wf, syn_config=cfg)
            return _to_sr(Path(tmp.name), out)


def _make_tts():
    provider = settings.tts_provider
    try:
        if provider == "piper":
            return PiperTTS()
        if provider == "espeak":
            return EspeakTTS()
        if provider == "xtts":
            return XttsTTS()
        if provider == "elevenlabs":
            return ElevenLabsTTS()
    except ImportError as e:
        log.error("TTS '%s' no disponible (%s): se usa silencio", provider, e)
    return SilentTTS()


@functools.lru_cache(maxsize=1)
def get_tts():
    return _make_tts()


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
