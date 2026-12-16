import json
import os
import time
import uuid

import aiofiles
import redis.asyncio as aredis
from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from . import security, state, users
from .config import settings
from .schemas import (CreateProjectRequest, CreateProjectResponse, Credentials, DeviceRequest, ProgressEvent,
                      ProjectSummary, RefreshRequest, ResultResponse, ScriptResponse, StartRequest, TokenResponse,
                      UserOut)
from .storage import page_key, result_key, script_key, storage, thumb_key
from .pipeline import languages
from .tasks import analyze_project, render_project

app = FastAPI(title="Manga → Anime API")
bearer = HTTPBearer(auto_error=False)
UNAUTHORIZED = {"WWW-Authenticate": "Bearer"}


@app.exception_handler(users.AuthError)
async def _auth_error(_: Request, e: users.AuthError):
    return JSONResponse({"detail": e.detail}, status_code=e.status, headers=UNAUTHORIZED if e.status == 401 else None)


# ───────────────────────── Dependencias de autenticación ─────────────────────────
def optional_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer)) -> dict | None:
    return users.user_from_access(cred.credentials) if cred else None


def current_user(user: dict | None = Depends(optional_user)) -> dict:
    if not user:
        raise HTTPException(401, "No autenticado", headers=UNAUTHORIZED)
    return user


def _require(pid: str, user: dict) -> dict:
    """Proyecto del usuario o 404 (también si existe pero es de otro: no se revela su existencia)."""
    s = state.get(pid)
    if not s or s.get("owner") != user["id"]:
        raise HTTPException(404, "Proyecto no encontrado")
    return s


def _tokens(tokens: dict, user: dict) -> TokenResponse:
    return TokenResponse(**tokens, user=UserOut(**users.public(user)))


def _ip(request: Request) -> str:
    return request.client.host if request.client else ""


@app.get("/v1/health")
def health():
    """Comprobación de conexión desde la app (sin autenticación)."""
    return {"ok": True, "service": "manga-to-anime", "version": "0.6",
            "tts": settings.tts_provider, "ocr": settings.ocr_engine,
            "languages": list(languages.LANGUAGES)}


# ───────────────────────── Autenticación ─────────────────────────
@app.post("/v1/auth/guest", response_model=TokenResponse)
def auth_guest(request: Request):
    """Cuenta anónima automática: la app funciona sin pedir datos y puede registrarse después."""
    users._rate_limit(f"guest-ip:{_ip(request) or '-'}", 30, 3600)
    user = users.create_guest()
    return _tokens(users.issue_tokens(user["id"]), user)


@app.post("/v1/auth/register", response_model=TokenResponse)
def auth_register(body: Credentials, current: dict | None = Depends(optional_user)):
    user = users.register(body.email, body.password, current)
    return _tokens(users.issue_tokens(user["id"]), user)


@app.post("/v1/auth/login", response_model=TokenResponse)
def auth_login(body: Credentials, request: Request, current: dict | None = Depends(optional_user)):
    user = users.login(body.email, body.password, current, _ip(request))
    return _tokens(users.issue_tokens(user["id"]), user)


@app.post("/v1/auth/refresh", response_model=TokenResponse)
def auth_refresh(body: RefreshRequest):
    tokens, user = users.refresh(body.refresh_token)
    return _tokens(tokens, user)


@app.post("/v1/auth/logout", status_code=204)
def auth_logout(body: RefreshRequest):
    users.logout(body.refresh_token)
    return Response(status_code=204)


@app.get("/v1/auth/me", response_model=UserOut)
def auth_me(user: dict = Depends(current_user)):
    return UserOut(**users.public(user))


# ───────────────────────── Proyectos ─────────────────────────
def maybe_trigger_analysis(pid: str) -> None:
    """Lanza el análisis cuando ya están todas las páginas subidas (una sola vez)."""
    s = state.get(pid)
    if not s or s.get("phase") != "uploading":
        return
    if storage.count(f"projects/{pid}/pages/") >= int(s["page_count"]) and state.claim_once(pid, "analyze"):
        state.update(pid, phase="analyzing")
        state.publish(pid, "ocr", 0)
        analyze_project.delay(pid)


@app.get("/v1/projects", response_model=list[ProjectSummary])
def list_projects(user: dict = Depends(current_user)):
    """Episodios del usuario (para sincronizar la biblioteca en un dispositivo nuevo o tras iniciar sesión)."""
    out = []
    for pid in users.project_ids(user["id"]):
        s = state.get(pid)
        if not s:                                    # estado caducado (project_ttl): se limpia el índice
            users.remove_project(user["id"], pid)
            continue
        out.append(ProjectSummary(
            id=pid, title=s.get("title") or "Capítulo", phase=s.get("phase", "uploading"),
            progress=int(s.get("progress", 0)), error=s.get("error") or None, created_at=float(s.get("created", 0)),
            thumb_url=storage.presign_get(thumb_key(pid)) if s.get("has_thumb") else None))
    return out


@app.post("/v1/projects", response_model=CreateProjectResponse)
def create_project(req: CreateProjectRequest, user: dict = Depends(current_user)):
    pid = uuid.uuid4().hex
    src = req.source_language.strip().lower()[:2]
    state.create(pid, req.page_count, owner=user["id"], title=req.title,
                 source_lang=src if src in languages.LANGUAGES else "")
    users.add_project(user["id"], pid)
    if req.fcm_token:                                # clientes antiguos que aún lo envían aquí
        users.add_fcm_token(user["id"], req.fcm_token)
    return CreateProjectResponse(
        project_id=pid,
        upload_urls=[storage.presign_put(page_key(pid, i)) for i in range(req.page_count)])


@app.post("/v1/projects/{pid}/upload-urls", response_model=CreateProjectResponse)
def refresh_upload_urls(pid: str, user: dict = Depends(current_user)):
    """URLs prefirmadas nuevas: las originales caducan y una subida reanudada horas después recibiría 403."""
    s = _require(pid, user)
    if s["phase"] != "uploading":
        raise HTTPException(409, f"Fase actual: {s['phase']}")
    n = int(s["page_count"])
    return CreateProjectResponse(project_id=pid, upload_urls=[storage.presign_put(page_key(pid, i)) for i in range(n)])


@app.post("/v1/projects/{pid}/analyze", status_code=202)
def analyze(pid: str, user: dict = Depends(current_user)):
    _require(pid, user)
    maybe_trigger_analysis(pid)
    return {"ok": True}


@app.get("/v1/projects/{pid}", response_model=ProgressEvent)
def get_project(pid: str, user: dict = Depends(current_user)):
    _require(pid, user)
    maybe_trigger_analysis(pid)
    return state.event(pid)


@app.get("/v1/projects/{pid}/script", response_model=ScriptResponse)
def get_script(pid: str, user: dict = Depends(current_user)):
    _require(pid, user)
    maybe_trigger_analysis(pid)
    s = state.get(pid)
    if s["phase"] == "failed":
        # 200 con status=failed: el cliente deja de sondear y ofrece reintentar
        return ScriptResponse(status="failed", error=s.get("error") or "El análisis falló")
    if s["phase"] in ("uploading", "analyzing"):
        return ScriptResponse(status="processing")
    script = storage.get_json(script_key(pid))
    dialogues = [{k: d[k] for k in ("id", "text", "speaker")} for p in script["panels"] for d in p["dialogues"]]
    return ScriptResponse(status="awaiting_review", characters=script["characters"], dialogues=dialogues)


@app.patch("/v1/projects/{pid}/script")
def patch_script(pid: str, body: ScriptResponse, user: dict = Depends(current_user)):
    s = _require(pid, user)
    if s["phase"] != "awaiting_review":
        raise HTTPException(409, "El guion no es editable en esta fase")
    script = storage.get_json(script_key(pid))
    chars = {c.id: c for c in body.characters}
    for c in script["characters"]:
        if c["id"] in chars:
            c["name"] = chars[c["id"]].name
            c["voice"] = chars[c["id"]].voice.model_dump()
    fixes = {d["id"]: d for d in body.dialogues if "id" in d}
    for p in script["panels"]:
        for d in p["dialogues"]:
            if d["id"] in fixes:
                d["text"] = fixes[d["id"]].get("text", d["text"])
                d["speaker"] = fixes[d["id"]].get("speaker", d["speaker"])
    storage.put_json(script_key(pid), script)
    return {"ok": True}


@app.post("/v1/projects/{pid}/start", status_code=202)
def start(pid: str, req: StartRequest, user: dict = Depends(current_user)):
    s = _require(pid, user)
    if s["phase"] in ("rendering", "completed"):
        return {"ok": True}          # idempotente: un reintento del cliente tras un timeout no debe dar error
    if s["phase"] != "awaiting_review":
        raise HTTPException(409, f"Fase actual: {s['phase']}")
    script = storage.get_json(script_key(pid))
    for c in script["characters"]:
        if c["id"] in req.voices:
            c["voice"] = req.voices[c["id"]].model_dump()
    storage.put_json(script_key(pid), script)
    state.update(pid, phase="rendering", render_started=time.time(), status="running",
                 options=json.dumps({"languages": languages.normalize(req.languages or [req.language]),
                                     "music": req.music, "animation_level": req.animation_level}))
    state.publish(pid, "queued", 0)
    if state.claim_once(pid, "render"):
        render_project.delay(pid)
    return {"ok": True}


@app.post("/v1/projects/{pid}/retry", status_code=202)
def retry(pid: str, user: dict = Depends(current_user)):
    """Relanza la fase que falló (análisis o render) sin volver a subir páginas."""
    s = _require(pid, user)
    if s["phase"] != "failed":
        raise HTTPException(409, f"Fase actual: {s['phase']}")
    if s.get("failed_from") == "render":
        state.reset_claim(pid, "render")
        state.update(pid, phase="rendering", render_started=time.time(), status="running", error="")
        state.publish(pid, "queued", 0, status="running")
        if state.claim_once(pid, "render"):
            render_project.delay(pid)
    else:
        state.reset_claim(pid, "analyze")
        state.update(pid, phase="uploading", status="running", error="")
        state.publish(pid, "queued", 0, status="running")
        maybe_trigger_analysis(pid)
    return {"ok": True}


@app.get("/v1/projects/{pid}/result", response_model=ResultResponse)
def result(pid: str, user: dict = Depends(current_user)):
    s = _require(pid, user)
    if s["phase"] != "completed":
        raise HTTPException(409, "Aún no está listo")
    split = lambda v: [x for x in (v or "").split(",") if x]  # noqa: E731
    return ResultResponse(url=storage.presign_get(result_key(pid)),
                          languages=split(s.get("languages")), subtitle_languages=split(s.get("subtitle_languages")))


@app.get("/v1/languages")
def list_languages():
    """Idiomas de doblaje disponibles (código ISO 639-1 y nombre nativo)."""
    return [{"code": c, "name": languages.name(c)} for c in languages.LANGUAGES]


@app.delete("/v1/projects/{pid}")
def delete_project(pid: str, user: dict = Depends(current_user)):
    _require(pid, user)
    storage.delete_prefix(f"projects/{pid}/")
    state.r.delete(f"project:{pid}")
    users.remove_project(user["id"], pid)
    return {"ok": True}


@app.post("/v1/devices")
def register_device(req: DeviceRequest, user: dict = Depends(current_user)):
    users.add_fcm_token(user["id"], req.token)
    return {"ok": True}


# ───────────────────────── WebSocket de progreso ─────────────────────────
@app.websocket("/v1/projects/{pid}/events")
async def events(ws: WebSocket, pid: str, token: str | None = Query(default=None)):
    # Token por cabecera Authorization (OkHttp la añade en el handshake) o, para navegadores, ?token=
    auth = ws.headers.get("authorization", "")
    raw = auth[7:] if auth.lower().startswith("bearer ") else token
    await ws.accept()
    try:
        user = users.user_from_access(raw or "")
    except users.AuthError:
        await ws.close(code=4401)
        return
    s = state.get(pid)
    if not s or s.get("owner") != user["id"]:
        await ws.close(code=4404)
        return
    ar = aredis.Redis.from_url(settings.redis_url, decode_responses=True)
    ps = ar.pubsub()
    await ps.subscribe(state.channel(pid))
    try:
        cur = state.event(pid)
        await ws.send_json(cur)
        if cur["status"] != "running":
            return
        async for msg in ps.listen():
            if msg["type"] != "message":
                continue
            await ws.send_text(msg["data"])
            if json.loads(msg["data"])["status"] != "running":
                break
    except WebSocketDisconnect:
        pass
    finally:
        await ps.aclose()
        await ar.aclose()


# ───────────────────────── Modo local (sin S3): URLs firmadas ─────────────────────────
@app.put("/v1/uploads/{key:path}")
async def local_upload(key: str, request: Request, exp: int = Query(0), sig: str = Query("")):
    if settings.storage_backend != "local":
        raise HTTPException(404)
    if not security.verify_url("PUT", key, exp, sig):
        raise HTTPException(403, "Firma no válida o caducada")
    parts = key.split("/")
    if len(parts) != 4 or parts[0] != "projects" or parts[2] != "pages":
        raise HTTPException(400, "clave inválida")
    s = state.get(parts[1])
    if not s or s.get("phase") != "uploading":
        raise HTTPException(409, "El proyecto no admite subidas")
    try:
        dest = storage.path(key)
    except ValueError:
        raise HTTPException(400, "clave inválida")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    async with aiofiles.open(tmp, "wb") as f:
        async for chunk in request.stream():
            await f.write(chunk)
    os.replace(tmp, dest)
    maybe_trigger_analysis(parts[1])
    return Response(status_code=200)


@app.get("/v1/files/{key:path}")
def local_file(key: str, exp: int = Query(0), sig: str = Query("")):
    if settings.storage_backend != "local":
        raise HTTPException(404)
    if not security.verify_url("GET", key, exp, sig):
        raise HTTPException(403, "Firma no válida o caducada")
    try:
        p = storage.path(key)
    except ValueError:
        raise HTTPException(400)
    if not p.is_file():
        raise HTTPException(404)
    return FileResponse(p)   # Starlette reciente soporta Range (necesario para seek en ExoPlayer)
