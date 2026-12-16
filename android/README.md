# Manga → Anime · cliente Android

Kotlin · Jetpack Compose · Hilt · Room · WorkManager · FCM · Media3

## Abrir y ejecutar
1. Abre esta carpeta en Android Studio (Ladybug o posterior, JDK 17).
2. Arranca el backend (`docker compose up` en `backend/`). En **debug** la app apunta a `http://10.0.2.2:8000`
   (el localhost de tu PC visto desde el emulador). En un móvil físico cambia `API_BASE_URL`/`WS_BASE_URL`
   en `app/build.gradle.kts` por la IP de tu PC y añádela a `src/debug/res/xml/network_security_config.xml`.
3. **Push (opcional):** crea un proyecto de Firebase, registra `com.example.mangatoanime` y copia
   `google-services.json` a `app/`. Sin ese archivo la app compila y funciona igual: sin push, y el aviso de
   fin de render llega por `RenderWatchWorker` (sondeo con backoff).

## Cuentas
La app crea sola una **cuenta de invitado** en el primer arranque: se puede usar sin registrarse.
Desde el icono de cuenta (con un punto mientras eres invitado) se puede **crear cuenta**, que conserva los
episodios del invitado, o **iniciar sesión**, que pasa los episodios del invitado a esa cuenta. Al cerrar sesión se
borran del dispositivo los episodios y las descargas (siguen en la cuenta).

- Tokens: access de 15 min + refresh rotatorio de 90 días, cifrados con AES-GCM y clave en Android Keystore.
- `AuthInterceptor` añade el Bearer solo a nuestra API (nunca a URLs prefirmadas); `TokenAuthenticator` renueva
  ante un 401 (una sola renovación aunque fallen varias peticiones a la vez) y repite la petición.
- Si el servidor rechaza el refresh (revocado o robado), se limpia lo local y se avisa al usuario.

## Ver sin conexión
Los episodios terminados tienen un botón de descarga en la biblioteca (Media3 `DownloadManager` +
`EpisodeDownloadService` en primer plano, reanudación con WorkManager cuando vuelve la red). El reproductor usa
la descarga si existe y si no hace streaming; la clave de caché es el id del episodio, así una descarga a medias
se reanuda aunque su URL prefirmada haya caducado.

## Estructura
```
data/auth/ AuthApi, TokenStore (Keystore), AuthTokens (+ interceptor y authenticator), SessionManager
download/  EpisodeDownloads (DownloadManager + caché), EpisodeDownloadService
data/      MangaApi (Retrofit), ProjectRepository (REST + WebSocket con fallback a polling),
           LibraryRepository + db/ (Room: historial de episodios), PageExtractor (PDF/CBZ/imágenes), LocalStore
work/      UploadWorker (foreground, reanudable, renueva URLs caducadas), RenderWatchWorker, RegisterDeviceWorker
push/      MangaMessagingService (mensajes de solo datos), Notifications (canales + deep links)
ui/        library (inicio), account, importer, voices (personajes + corrección del OCR), progress, player, nav, Theme
di/        AppModule (Room, scope de app), NetworkModule (URLs por build type)
```

## Flujo
Biblioteca → Nuevo episodio → subida en WorkManager (sobrevive al cierre de la app) → «Revisar guion»
(voces por personaje y texto de cada globo) → Generar → progreso por WebSocket → reproductor.
Cada episodio queda en la biblioteca con su estado; tocarlo lleva a la pantalla que corresponde.

## Pendiente
- Recuperar contraseña (requiere enviar emails desde el backend) e inicio de sesión con Google.
- Tests (unitarios de ViewModels con fakes del repositorio + instrumentados de WorkManager).
