"""SFX desde una biblioteca local (assets/sfx/*.wav). Selección por emoción; ampliable con el LLM."""
from pathlib import Path

from ..config import settings

EMOTION_TO_FILE = {"surprised": "gasp", "angry": "impact", "sad": "sigh", "happy": "chime"}


def pick(dialogues: list[dict]) -> Path | None:
    base = Path(settings.sfx_dir)
    for d in dialogues:
        name = EMOTION_TO_FILE.get(d.get("emotion", ""))
        if not name and "!!" in d.get("text", ""):
            name = "impact"
        if name and (base / f"{name}.wav").exists():
            return base / f"{name}.wav"
    return None
