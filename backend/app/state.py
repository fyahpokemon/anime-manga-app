"""Estado de proyectos en Redis (hash) + eventos en pub/sub para el WebSocket."""
import json
import time

import redis

from .config import settings

r = redis.Redis.from_url(settings.redis_url, decode_responses=True)


def _k(pid: str) -> str:
    return f"project:{pid}"


def channel(pid: str) -> str:
    return f"events:{pid}"


def create(pid: str, page_count: int, owner: str, title: str = "", source_lang: str = "") -> None:
    r.hset(_k(pid), mapping={"page_count": page_count, "phase": "uploading", "stage": "queued",
                             "progress": 0, "status": "running", "created": time.time(),
                             "owner": owner, "title": title[:120], "source_lang": source_lang or settings.source_lang})
    r.expire(_k(pid), settings.project_ttl)


def get(pid: str) -> dict | None:
    return r.hgetall(_k(pid)) or None


def update(pid: str, **fields) -> None:
    fields = {k: v for k, v in fields.items() if v is not None}
    if fields:
        r.hset(_k(pid), mapping=fields)


def claim_once(pid: str, name: str) -> bool:
    """Idempotencia: devuelve True solo la primera vez (evita lanzar dos veces una tarea)."""
    return bool(r.set(f"{_k(pid)}:claim:{name}", 1, nx=True, ex=7 * 86400))


def reset_claim(pid: str, name: str) -> None:
    r.delete(f"{_k(pid)}:claim:{name}")


def event(pid: str) -> dict:
    s = get(pid) or {}
    progress = int(s.get("progress", 0))
    eta = None
    if s.get("render_started") and 5 <= progress < 100:
        elapsed = time.time() - float(s["render_started"])
        eta = int(elapsed * (100 - progress) / progress)
    return {"stage": s.get("stage", "queued"), "phase": s.get("phase", "uploading"), "progress": progress, "eta": eta,
            "status": s.get("status", "running"), "preview_url": s.get("preview_url") or None,
            "error": s.get("error") or None}


def publish(pid: str, stage: str | None = None, progress: int | None = None, *,
            status: str | None = None, error: str | None = None, preview_url: str | None = None) -> None:
    update(pid, stage=stage, progress=progress, status=status, error=error, preview_url=preview_url)
    r.publish(channel(pid), json.dumps(event(pid)))
