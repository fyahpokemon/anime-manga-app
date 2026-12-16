"""Primitivas criptográficas (solo biblioteca estándar).

- JWT HS256 mínimo: cabecera fija, verificación en tiempo constante, `exp` obligatorio y `typ`
  (access / refresh) para que un token de un tipo nunca sirva como el otro.
- Contraseñas con scrypt (memory-hard) y sal aleatoria por usuario.
- Firma HMAC de URLs para el almacenamiento local (imita a las URLs prefirmadas de S3).

Cada uso deriva su propia clave a partir de JWT_SECRET, así una firma de URL nunca valida como token.
"""
import base64
import hashlib
import hmac
import json
import logging
import secrets
import time

from .config import settings

log = logging.getLogger(__name__)

if not settings.jwt_secret:
    # Desarrollo: secreto efímero. En producción JWT_SECRET es obligatorio (y compartido entre réplicas).
    log.warning("JWT_SECRET vacío: usando un secreto aleatorio (las sesiones no sobreviven a un reinicio)")
_MASTER = (settings.jwt_secret or secrets.token_urlsafe(48)).encode()


def _key(purpose: str) -> bytes:
    return hmac.new(_MASTER, purpose.encode(), hashlib.sha256).digest()


def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


class TokenError(Exception):
    pass


_HEADER = _b64e(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())


def encode_token(claims: dict, typ: str, ttl: int) -> str:
    now = int(time.time())
    body = {**claims, "typ": typ, "iat": now, "exp": now + ttl}
    payload = _b64e(json.dumps(body, separators=(",", ":")).encode())
    sig = hmac.new(_key("jwt"), f"{_HEADER}.{payload}".encode(), hashlib.sha256).digest()
    return f"{_HEADER}.{payload}.{_b64e(sig)}"


def decode_token(token: str, typ: str) -> dict:
    try:
        header, payload, sig = token.split(".")
    except ValueError:
        raise TokenError("formato inválido") from None
    if header != _HEADER:                                    # rechaza alg=none y cualquier otra cabecera
        raise TokenError("cabecera no admitida")
    expected = hmac.new(_key("jwt"), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    try:
        ok = hmac.compare_digest(expected, _b64d(sig))
    except (ValueError, TypeError):
        ok = False
    if not ok:
        raise TokenError("firma inválida")
    try:
        claims = json.loads(_b64d(payload))
    except ValueError:
        raise TokenError("payload inválido") from None
    if claims.get("typ") != typ:
        raise TokenError("tipo de token incorrecto")
    if int(claims.get("exp", 0)) < time.time():
        raise TokenError("token caducado")
    return claims


# ───────────── Contraseñas ─────────────
_N, _R, _P = 2 ** 14, 8, 1          # ~16 MB de memoria por hash: caro para fuerza bruta, rápido para un login


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return f"scrypt${_N}${_R}${_P}${_b64e(salt)}${_b64e(h)}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, n, r, p, salt, h = stored.split("$")
        if algo != "scrypt":
            return False
        got = hashlib.scrypt(pw.encode(), salt=_b64d(salt), n=int(n), r=int(r), p=int(p), dklen=32)
        return hmac.compare_digest(got, _b64d(h))
    except (ValueError, TypeError):
        return False


# Hash de relleno: si el email no existe se verifica igualmente contra él, para que el tiempo de respuesta
# no revele qué emails están registrados.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


# ───────────── URLs firmadas (almacenamiento local) ─────────────
def sign_url(method: str, key: str, ttl: int) -> tuple[int, str]:
    exp = int(time.time()) + ttl
    sig = hmac.new(_key("url"), f"{method}:{key}:{exp}".encode(), hashlib.sha256).digest()
    return exp, _b64e(sig)


def verify_url(method: str, key: str, exp: int, sig: str) -> bool:
    if exp < time.time():
        return False
    expected = hmac.new(_key("url"), f"{method}:{key}:{exp}".encode(), hashlib.sha256).digest()
    try:
        return hmac.compare_digest(expected, _b64d(sig))
    except (ValueError, TypeError):
        return False
