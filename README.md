# Manga → Anime

App Android que convierte un capítulo de manga/manhwa (CBZ, PDF o imágenes) en un episodio animado,
procesado por un servidor con IA:

- **Doblaje en varios idiomas** (hasta 5 por episodio: español, inglés, japonés, francés, alemán, italiano,
  portugués, coreano, chino). Cada idioma es una pista de audio del mismo vídeo.
- **Subtítulos** en cada idioma elegido, activables en el reproductor.
- **Banda sonora** por escena según el ambiente, que baja sola cuando hablan los personajes, y efectos de sonido.

- `android/` — cliente (Kotlin, Jetpack Compose). Ver `android/README.md`.
- `backend/` — servidor (FastAPI + Celery + pipeline de IA). Ver `backend/README.md`.

## Empezar
1. Arranca el servidor en tu ordenador: ver **[SERVIDOR-EN-TU-PC.md](SERVIDOR-EN-TU-PC.md)**.
2. Instala la APK y, en la app, **Cuenta → Servidor**, escribe la dirección que te dio el script.

## APK
Cada push compila una APK de depuración en GitHub Actions. La última de `main` está siempre en
**Releases → apk-latest** (`manga-to-anime.apk`). La dirección del servidor se configura en la app (por defecto `http://10.0.2.2:8000`, el ordenador
anfitrión visto desde el emulador de Android).
