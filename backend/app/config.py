from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    redis_url: str = "redis://localhost:6379/0"

    # Autenticación. JWT_SECRET es obligatorio en producción y debe ser igual en todas las réplicas.
    jwt_secret: str = ""
    access_ttl: int = 15 * 60                       # 15 min
    refresh_ttl: int = 90 * 86400                   # 90 días (rotatorio)
    project_ttl: int = 30 * 86400                   # retención del estado de cada episodio
    public_url: str = ""                           # vacío = URLs relativas (la app usa la dirección que tenga configurada)

    # Almacenamiento: "local" (dev) o "s3" (S3 / Cloudflare R2 / MinIO)
    storage_backend: str = "local"
    data_dir: str = "./data"
    s3_bucket: str = ""
    s3_endpoint_url: str | None = None
    s3_region: str = "auto"
    presign_ttl: int = 3600

    # Pipeline
    reading_direction: str = "rtl"                 # rtl (manga) | ltr (manhwa/webtoon)
    source_lang: str = "ja"                        # idioma del texto del manga si la app no lo indica
    ocr_engine: str = "auto"                       # auto | tesseract | manga_ocr | easyocr
    easyocr_langs: str = "ko,en"
    inpaint_engine: str = "opencv"                 # opencv | lama
    tts_provider: str = "silent"                   # silent | piper | espeak | elevenlabs | xtts
    piper_dir: str = "./data/piper"                # modelos de voz de Piper (se descargan solos)
    piper_voices: str = ""                         # JSON opcional {"es": {"female": "es_ES-..."}}
    elevenlabs_api_key: str = ""
    elevenlabs_voices: str = "{}"                  # JSON {"female_calm": "voice_id", "male": "voice_id"}
    anthropic_api_key: str = ""
    llm_model: str = "claude-sonnet-5-5"

    firebase_credentials: str = ""                 # ruta al JSON de la cuenta de servicio de Firebase

    # Animación premium (parallax por capas)
    premium_depth_model: str = "depth-anything/Depth-Anything-V2-Small-hf"
    premium_depth_invert: bool = False             # pon True si ves el efecto "al revés"
    premium_layers: int = 3                        # 2..4
    premium_subject_seg: bool = True               # rembg (isnet-anime) para recortar personajes

    video_w: int = 1280
    video_h: int = 720
    fps: int = 24
    sfx_dir: str = "./assets/sfx"
    music_dir: str = "./assets/music"               # pistas propias: calm*.mp3, happy*.mp3, sad*.mp3, tense*.mp3
    voices_dir: str = "./assets/voices"            # wavs de referencia: female_calm.wav, male.wav...


settings = Settings()
