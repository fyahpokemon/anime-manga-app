FROM python:3.11-slim

# ffmpeg (vídeo), tesseract + idiomas (OCR en CPU), espeak-ng (voces de respaldo: japonés, coreano)
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg libgl1 espeak-ng curl \
        tesseract-ocr tesseract-ocr-spa tesseract-ocr-eng tesseract-ocr-jpn tesseract-ocr-jpn-vert \
        tesseract-ocr-kor tesseract-ocr-chi-sim tesseract-ocr-chi-tra tesseract-ocr-fra tesseract-ocr-deu \
        tesseract-ocr-ita tesseract-ocr-por \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /srv
COPY requirements.txt requirements-cpu.txt ./
RUN pip install --no-cache-dir -r requirements.txt -r requirements-cpu.txt

# Opcional: manga-ocr (mejor OCR para japonés en bruto). Añade ~1 GB: docker compose build --build-arg MANGA_OCR=1
ARG MANGA_OCR=0
RUN if [ "$MANGA_OCR" = "1" ]; then \
        pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && \
        pip install --no-cache-dir manga-ocr; \
    fi

COPY app app
COPY assets assets
COPY scripts scripts
# Servidor con GPU: usa una imagen base CUDA e instala además requirements-gpu.txt
