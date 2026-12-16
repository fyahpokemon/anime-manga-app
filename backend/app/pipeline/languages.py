"""Idiomas de doblaje/subtítulos admitidos (ISO 639-1 en la API, ISO 639-2 en las pistas del MP4)."""

LANGUAGES = {
    #       639-2   nombre nativo
    "es": ("spa", "Español"),
    "en": ("eng", "English"),
    "ja": ("jpn", "日本語"),
    "fr": ("fra", "Français"),
    "de": ("deu", "Deutsch"),
    "it": ("ita", "Italiano"),
    "pt": ("por", "Português"),
    "ko": ("kor", "한국어"),
    "zh": ("zho", "中文"),
}
MAX_LANGUAGES = 5


def iso3(code: str) -> str:
    return LANGUAGES[code][0]


def name(code: str) -> str:
    return LANGUAGES[code][1]


def normalize(codes: list[str], fallback: str = "es") -> list[str]:
    """Quita duplicados y códigos desconocidos conservando el orden; el primero es el idioma por defecto."""
    out: list[str] = []
    for c in codes:
        c = (c or "").strip().lower()[:2]
        if c in LANGUAGES and c not in out:
            out.append(c)
    return out[:MAX_LANGUAGES] or [fallback]
