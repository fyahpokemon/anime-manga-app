"""Contratos JSON idénticos a los modelos del cliente Android (snake_case)."""
from pydantic import BaseModel, Field


class VoiceProfile(BaseModel):
    gender: str = "neutral"
    tone: str = "calm"
    pitch: float = 0.5


class Character(BaseModel):
    id: str
    name: str
    sample_text: str = ""
    voice: VoiceProfile = Field(default_factory=VoiceProfile)


class ScriptResponse(BaseModel):
    status: str = "processing"          # processing | awaiting_review | failed
    characters: list[Character] = []
    dialogues: list[dict] = []          # [{id, text, speaker}] para corregir el OCR
    error: str | None = None


class CreateProjectRequest(BaseModel):
    page_count: int = Field(ge=1, le=400)
    content_type: str = "image/jpeg"
    title: str = Field(default="", max_length=120)
    source_language: str = ""           # idioma del texto del manga (ISO 639-1); vacío = el del servidor
    fcm_token: str | None = None        # compatibilidad: ahora el token se registra por usuario (/v1/devices)


class ProjectSummary(BaseModel):
    id: str
    title: str
    phase: str
    progress: int
    error: str | None = None
    created_at: float
    thumb_url: str | None = None


# ───────────── Autenticación ─────────────
class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class RefreshRequest(BaseModel):
    refresh_token: str


class UserOut(BaseModel):
    id: str
    email: str | None = None
    guest: bool


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user: UserOut


class CreateProjectResponse(BaseModel):
    project_id: str
    upload_urls: list[str]


class StartRequest(BaseModel):
    language: str = "es"                # compatibilidad: un solo idioma
    languages: list[str] = []           # idiomas de doblaje y subtítulos; el primero es el predeterminado
    music: bool = True                  # banda sonora de fondo
    animation_level: str = "basic"      # basic | premium
    voices: dict[str, VoiceProfile] = {}


class ProgressEvent(BaseModel):
    stage: str = "queued"
    phase: str = "uploading"            # uploading | analyzing | awaiting_review | rendering | completed | failed
    progress: int = 0
    eta: int | None = None
    status: str = "running"             # running | completed | failed
    preview_url: str | None = None
    error: str | None = None


class ResultResponse(BaseModel):
    url: str
    languages: list[str] = []           # pistas de audio del MP4, en orden
    subtitle_languages: list[str] = []  # pistas de subtítulos del MP4


class DeviceRequest(BaseModel):
    token: str
    project_id: str | None = None
