import functools

import cv2
from PIL import Image

from ..config import settings


class _MangaOcr:
    def __init__(self):
        from manga_ocr import MangaOcr
        self.m = MangaOcr()

    def read(self, bgr) -> str:
        return self.m(Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))


class _EasyOcr:
    def __init__(self):
        import easyocr
        self.r = easyocr.Reader(settings.easyocr_langs.split(","), gpu=True)

    def read(self, bgr) -> str:
        return " ".join(self.r.readtext(bgr, detail=0, paragraph=True))


@functools.lru_cache(maxsize=1)
def get_ocr():
    """manga-ocr: japonés (vertical incluido). easyocr: coreano/inglés/chino para manhwa/manhua."""
    return _MangaOcr() if settings.ocr_engine == "manga_ocr" else _EasyOcr()
