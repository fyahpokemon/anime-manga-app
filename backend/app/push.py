"""Notificaciones push (FCM) a todos los dispositivos del dueño del episodio.

Mensajes de solo datos: la app construye la notificación. Un fallo de push NUNCA debe propagarse
(se llama justo después de marcar el episodio como completado).
"""
import logging
from datetime import timedelta
from functools import lru_cache

from . import state, users
from .config import settings

log = logging.getLogger(__name__)


@lru_cache(maxsize=1)
def _enabled() -> bool:
    if not settings.firebase_credentials:
        return False
    import firebase_admin
    from firebase_admin import credentials
    if not firebase_admin._apps:
        firebase_admin.initialize_app(credentials.Certificate(settings.firebase_credentials))
    return True


def notify_project(pid: str, kind: str, error: str | None = None) -> None:
    """kind: script_ready | episode_ready | failed"""
    try:
        owner = (state.get(pid) or {}).get("owner")
        tokens = users.fcm_tokens(owner) if owner else set()
        if not tokens:
            return
        if not _enabled():
            log.info("[push desactivado] %s -> %s", kind, pid)
            return
        from firebase_admin import messaging
        data = {"type": kind, "project_id": pid}
        if error:
            data["error"] = error[:200]
        for token in tokens:
            try:
                messaging.send(messaging.Message(
                    data=data, token=token,
                    android=messaging.AndroidConfig(priority="high", ttl=timedelta(hours=24))))
            except messaging.UnregisteredError:
                users.remove_fcm_token(owner, token)      # app desinstalada o token rotado
    except Exception:  # noqa: BLE001
        log.exception("FCM falló (%s, %s)", kind, pid)
