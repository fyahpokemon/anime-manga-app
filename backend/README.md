# Manga → Anime backend (FastAPI + Celery)

    cp .env.example .env && docker compose up --build

Modo dev: STORAGE_BACKEND=local, TTS_PROVIDER=silent (sin GPU ni claves; el vídeo sale mudo pero valida toda la tubería).
Para OCR/TTS/LaMa reales instala requirements-gpu.txt en el worker y coloca wavs de referencia en assets/voices
(female_calm.wav, male.wav, neutral.wav) y SFX en assets/sfx (gasp.wav, impact.wav, sigh.wav, chime.wav).

Flujo: POST /v1/projects -> PUT páginas (URLs prefirmadas) -> el análisis arranca solo al completarse la subida
-> GET /script (status awaiting_review) -> PATCH /script -> POST /start -> WS /events -> GET /result.

## Premium (parallax por capas)
pipeline/premium/: depth.py (Depth Anything V2 + rembg), layers.py (capas acumulativas con relleno),
camera.py (trayectorias), parallax.py (render por stdin a FFmpeg).
Iterar el efecto: python -m scripts.demo_parallax panel.jpg out.mp4 --dur 4 --kind orbit --debug dbg/
Si se ve "al revés": PREMIUM_DEPTH_INVERT=true. Sin GPU/modelos o viñeta alta: cae a Ken Burns.

## Push (FCM)
Define FIREBASE_CREDENTIALS. Mensajes de solo datos: script_ready | episode_ready | failed.

## Cambios v3
- `POST /v1/projects/{id}/retry`: relanza la fase que falló (análisis o render) sin volver a subir páginas.
- `POST /v1/projects/{id}/upload-urls`: URLs prefirmadas nuevas para reanudar subidas tras caducar.
- `GET /script` devuelve `status: failed` + `error` (antes un 500 que el cliente reintentaba sin fin).
- `POST /start` es idempotente; `ProgressEvent` incluye `phase`.
- Las líneas que el usuario deja vacías en la revisión no se doblan.
- Fix: la detección de globos no encontraba ninguno en páginas reales (RETR_EXTERNAL → RETR_CCOMP).
- Fix: un fallo de inicialización de Firebase podía marcar como fallido un episodio ya terminado.
- `python scripts/smoke_pipeline.py /tmp/smoke`: prueba de humo del pipeline de vídeo completo.

## Cambios v4: cuentas y seguridad
- Cuentas: `POST /v1/auth/guest | register | login | refresh | logout`, `GET /v1/auth/me`.
  Invitado automático; registrarse convierte al invitado (conserva episodios); iniciar sesión como invitado mueve sus
  episodios a la cuenta. Access JWT de 15 min + refresh rotatorio de 90 días con detección de reutilización
  (si se usa un refresh ya rotado se revoca la sesión entera).
- Contraseñas con scrypt; mismo error y mismo tiempo de respuesta exista o no el email; límite de 10 intentos de
  login por email cada 15 min (y 50 por IP).
- Cada proyecto tiene dueño: todos los endpoints y el WebSocket lo comprueban (un proyecto ajeno da 404).
- `GET /v1/projects`: episodios de la cuenta con miniatura (sincroniza la biblioteca entre dispositivos).
- Push a todos los dispositivos del usuario (`/v1/devices` asocia el token FCM a la cuenta).
- Modo local: URLs de subida y descarga firmadas con HMAC y caducidad (antes no tenían firma).
- Fix: escrituras no atómicas en el almacenamiento local (lecturas de JSON a medias con peticiones simultáneas).
- **Obligatorio en producción:** `JWT_SECRET` (igual en todas las réplicas).

Tests: `python -m pytest tests` (no necesitan Redis ni FastAPI: usan un Redis en memoria).

## Cambios v5: doblaje multiidioma, subtítulos y banda sonora
- `POST /start` acepta `languages` (hasta 5, el primero es el principal) y `music`. `GET /v1/languages` lista los idiomas.
- El vídeo se anima una sola vez; el MP4 final lleva una pista de audio y una de subtítulos (`mov_text`) por idioma,
  etiquetadas con su idioma. Los subtítulos también se guardan como WebVTT (`result/subs_<idioma>.vtt`).
- Cada viñeta dura lo que el idioma más largo, así todas las pistas quedan sincronizadas con la imagen.
- Banda sonora por escenas según el ánimo de los diálogos, con ducking bajo las voces. Usa `assets/music/` si hay
  pistas propias (`calm*`, `happy*`, `sad*`, `tense*`); si no, genera un acompañamiento sintético.
- Traducción con Claude por lotes; sin `ANTHROPIC_API_KEY`, todos los idiomas usan el texto original.
