"""OCR de los globos de diálogo.

Motores:
- tesseract : CPU, ligero, muchos idiomas (texto horizontal y japonés vertical). Por defecto en un PC.
- manga_ocr : el mejor para japonés en bruto (necesita torch; opcional en la imagen Docker).
- easyocr   : coreano/chino con GPU.
- auto      : manga_ocr para japonés si está instalado; si no, tesseract.

El idioma del texto lo indica el usuario al importar (source_lang del proyecto).
"""
import functools
import logging
import re

import cv2
from PIL import Image

from ..config import settings

log = logging.getLogger(__name__)

TESS_LANGS = {"es": "spa", "en": "eng", "fr": "fra", "de": "deu", "it": "ita", "pt": "por",
              "ko": "kor", "zh": "chi_sim+chi_tra", "ja": "jpn"}


def clean_text(text: str) -> str:
    """Quita el ruido típico del OCR en globos (saltos, guiones de corte, símbolos sueltos)."""
    text = re.sub(r"-\s*\n\s*", "", text)                    # palabra partida al final de línea
    text = " ".join(text.split())
    if sum(ch.isalnum() for ch in text) < 2:                  # un globo vacío o un dibujo leído como texto
        return ""
    return text


class _Tesseract:
    def __init__(self, lang: str):
        import pytesseract  # noqa: F401  (falla aquí, no a mitad del análisis, si no está instalado)
        self.lang = lang

    def read(self, bgr) -> str:
        import pytesseract
        g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
        h, w = g.shape
        g = cv2.resize(g, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)   # el texto de manga es pequeño
        _, g = cv2.threshold(g, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
        g = cv2.copyMakeBorder(g, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
        if self.lang == "ja" and h > w * 1.2:
            langs, psm = "jpn_vert", 5                                      # columnas verticales
        else:
            langs, psm = TESS_LANGS.get(self.lang, "eng"), 6
        text = pytesseract.image_to_string(g, lang=langs, config=f"--psm {psm}")
        if self.lang in ("ja", "zh"):
            text = text.replace(" ", "")                                    # tesseract mete espacios entre kanji
        return clean_text(text)


class _MangaOcr:
    def __init__(self):
        from manga_ocr import MangaOcr
        self.m = MangaOcr()

    def read(self, bgr) -> str:
        return clean_text(self.m(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))))


class _EasyOcr:
    def __init__(self):
        import easyocr
        self.r = easyocr.Reader(settings.easyocr_langs.split(","), gpu=True)

    def read(self, bgr) -> str:
        return clean_text(" ".join(self.r.readtext(bgr, detail=0, paragraph=True)))


@functools.lru_cache(maxsize=8)
def get_ocr(lang: str | None = None):
    lang = lang or settings.source_lang
    engine = settings.ocr_engine
    if engine == "auto":
        if lang == "ja":
            try:
                return _MangaOcr()
            except ImportError:
                log.info("manga-ocr no instalado: uso tesseract para japonés")
        return _Tesseract(lang)
    if engine == "tesseract":
        return _Tesseract(lang)
    if engine == "easyocr":
        return _EasyOcr()
    return _MangaOcr()
