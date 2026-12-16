"""Cuentas y sesiones en Redis.

Claves:
  user:{uid}            hash  {id, email, pw, guest, created}
  email:{email}         str   uid  (SET NX garantiza unicidad)
  user:{uid}:projects   zset  pid -> created
  user:{uid}:fcm        set   tokens FCM del usuario
  session:{family}      str   "{uid}:{jti}"  — refresh vigente de esa sesión (rotación)

Rotación de refresh tokens: cada uso emite un refresh nuevo y el anterior deja de valer. Si llega uno ya
usado (robado y reutilizado), se revoca la sesión entera: el atacante y la víctima tienen que volver a
autenticarse, y la víctima se entera.
"""
import re
import secrets
import time
import uuid

from . import security, state
from .config import settings

r = state.r
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class AuthError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def _u(uid: str) -> str:
    return f"user:{uid}"


def get_user(uid: str) -> dict | None:
    return r.hgetall(_u(uid)) or None


def public(user: dict) -> dict:
    return {"id": user["id"], "email": user.get("email") or None, "guest": user.get("guest") == "1"}


def normalize_email(email: str) -> str:
    email = email.strip().lower()
    if not EMAIL_RE.match(email) or len(email) > 254:
        raise AuthError(422, "Email no válido")
    return email


def _check_password(pw: str) -> None:
    if len(pw) < 8:
        raise AuthError(422, "La contraseña debe tener al menos 8 caracteres")
    if len(pw) > 256:
        raise AuthError(422, "Contraseña demasiado larga")


def create_guest() -> dict:
    uid = uuid.uuid4().hex
    r.hset(_u(uid), mapping={"id": uid, "email": "", "pw": "", "guest": "1", "created": time.time()})
    return get_user(uid)


def register(email: str, password: str, current: dict | None) -> dict:
    """Crea una cuenta. Si quien llama es un invitado, su cuenta se convierte (conserva sus episodios)."""
    email = normalize_email(email)
    _check_password(password)
    if current and current.get("guest") != "1":
        raise AuthError(409, "Ya has iniciado sesión con una cuenta")
    uid = current["id"] if current else uuid.uuid4().hex
    if not r.set(f"email:{email}", uid, nx=True):
        raise AuthError(409, "Ese email ya está registrado")
    if not current:
        r.hset(_u(uid), mapping={"id": uid, "created": time.time()})
    r.hset(_u(uid), mapping={"email": email, "pw": security.hash_password(password), "guest": "0"})
    return get_user(uid)


def _rate_limit(bucket: str, limit: int, window: int) -> None:
    k = f"rl:{bucket}"
    n = r.incr(k)
    if n == 1:
        r.expire(k, window)
    if n > limit:
        raise AuthError(429, "Demasiados intentos. Espera unos minutos.")


def login(email: str, password: str, current: dict | None, client_ip: str = "") -> dict:
    """Si quien llama es un invitado, sus episodios pasan a la cuenta en la que inicia sesión."""
    email = normalize_email(email)
    _rate_limit(f"login:{email}", 10, 900)
    if client_ip:
        _rate_limit(f"login-ip:{client_ip}", 50, 900)
    uid = r.get(f"email:{email}")
    user = get_user(uid) if uid else None
    if not security.verify_password(password, (user or {}).get("pw") or security.DUMMY_HASH) or not user:
        raise AuthError(401, "Email o contraseña incorrectos")
    if current and current.get("guest") == "1" and current["id"] != uid:
        move_projects(current["id"], uid)
    return user


def move_projects(src: str, dst: str) -> None:
    for pid, score in r.zrange(f"user:{src}:projects", 0, -1, withscores=True):
        r.zadd(f"user:{dst}:projects", {pid: score})
        state.update(pid, owner=dst)
    r.delete(f"user:{src}:projects")


# ───────────── Sesiones ─────────────
def issue_tokens(uid: str, family: str | None = None) -> dict:
    family = family or secrets.token_urlsafe(16)
    jti = secrets.token_urlsafe(16)
    r.set(f"session:{family}", f"{uid}:{jti}", ex=settings.refresh_ttl)
    return {
        "access_token": security.encode_token({"sub": uid}, "access", settings.access_ttl),
        "refresh_token": security.encode_token({"sub": uid, "fam": family, "jti": jti}, "refresh", settings.refresh_ttl),
        "token_type": "bearer",
        "expires_in": settings.access_ttl,
    }


def refresh(refresh_token: str) -> tuple[dict, dict]:
    try:
        c = security.decode_token(refresh_token, "refresh")
    except security.TokenError as e:
        raise AuthError(401, f"Refresh token no válido: {e}") from None
    key = f"session:{c['fam']}"
    current = r.get(key)
    if current != f"{c['sub']}:{c['jti']}":
        r.delete(key)                       # reutilización de un refresh ya rotado: se revoca la sesión
        raise AuthError(401, "Sesión revocada")
    user = get_user(c["sub"])
    if not user:
        r.delete(key)
        raise AuthError(401, "Usuario inexistente")
    return issue_tokens(c["sub"], c["fam"]), user


def logout(refresh_token: str) -> None:
    try:
        c = security.decode_token(refresh_token, "refresh")
    except security.TokenError:
        return
    if r.get(f"session:{c['fam']}") == f"{c['sub']}:{c['jti']}":
        r.delete(f"session:{c['fam']}")


def user_from_access(token: str) -> dict:
    try:
        c = security.decode_token(token, "access")
    except security.TokenError as e:
        raise AuthError(401, f"Token no válido: {e}") from None
    user = get_user(c["sub"])
    if not user:
        raise AuthError(401, "Usuario inexistente")
    return user


# ───────────── Proyectos y dispositivos ─────────────
def add_project(uid: str, pid: str) -> None:
    r.zadd(f"user:{uid}:projects", {pid: time.time()})


def remove_project(uid: str, pid: str) -> None:
    r.zrem(f"user:{uid}:projects", pid)


def project_ids(uid: str, limit: int = 200) -> list[str]:
    return r.zrevrange(f"user:{uid}:projects", 0, limit - 1)


def add_fcm_token(uid: str, token: str) -> None:
    r.sadd(f"user:{uid}:fcm", token)


def fcm_tokens(uid: str) -> set[str]:
    return set(r.smembers(f"user:{uid}:fcm"))


def remove_fcm_token(uid: str, token: str) -> None:
    r.srem(f"user:{uid}:fcm", token)
