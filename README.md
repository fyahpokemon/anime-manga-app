# Manga → Anime

App Android que convierte un capítulo de manga/manhwa (CBZ, PDF o imágenes) en un episodio animado con
voces, efectos y música, procesado por un servidor con IA.

- `android/` — cliente (Kotlin, Jetpack Compose). Ver `android/README.md`.
- `backend/` — servidor (FastAPI + Celery + pipeline de IA). Ver `backend/README.md`.

## APK
Cada push compila una APK de depuración en GitHub Actions (pestaña **Actions** → último run → artefacto
`manga-to-anime-debug-apk`). La APK necesita un backend en marcha: en debug apunta a `http://10.0.2.2:8000`
(el ordenador anfitrión visto desde el emulador de Android).
