import base64
import json
import time

import pytest

from app import security, state, users
from app.config import settings


# ───────────── JWT ─────────────
def test_token_roundtrip():
    t = security.encode_token({"sub": "u1"}, "access", 60)
    assert security.decode_token(t, "access")["sub"] == "u1"


def test_token_wrong_type_rejected():
    t = security.encode_token({"sub": "u1"}, "refresh", 60)
    with pytest.raises(security.TokenError):
        security.decode_token(t, "access")          # un refresh no sirve como access


def test_token_tampered_payload_rejected():
    h, p, s = security.encode_token({"sub": "u1"}, "access", 60).split(".")
    body = json.loads(base64.urlsafe_b64decode(p + "=="))
    body["sub"] = "admin"
    p2 = base64.urlsafe_b64encode(json.dumps(body).encode()).rstrip(b"=").decode()
    with pytest.raises(security.TokenError):
        security.decode_token(f"{h}.{p2}.{s}", "access")


def test_alg_none_rejected():
    h = base64.urlsafe_b64encode(b'{"alg":"none","typ":"JWT"}').rstrip(b"=").decode()
    p = base64.urlsafe_b64encode(json.dumps({"sub": "u1", "typ": "access", "exp": time.time() + 60}).encode()).rstrip(b"=").decode()
    with pytest.raises(security.TokenError):
        security.decode_token(f"{h}.{p}.", "access")


def test_expired_token_rejected():
    t = security.encode_token({"sub": "u1"}, "access", -1)
    with pytest.raises(security.TokenError):
        security.decode_token(t, "access")


@pytest.mark.parametrize("garbage", ["", "a.b", "a.b.c.d", "x.y.z"])
def test_garbage_tokens_rejected(garbage):
    with pytest.raises(security.TokenError):
        security.decode_token(garbage, "access")


# ───────────── Contraseñas ─────────────
def test_password_hash_and_verify():
    h = security.hash_password("correcta-123")
    assert h.startswith("scrypt$") and "correcta" not in h
    assert security.verify_password("correcta-123", h)
    assert not security.verify_password("incorrecta", h)
    assert not security.verify_password("x", "basura")


def test_password_salted():
    assert security.hash_password("igual-igual") != security.hash_password("igual-igual")


# ───────────── URLs firmadas ─────────────
def test_signed_url():
    exp, sig = security.sign_url("GET", "projects/p1/result/episode.mp4", 60)
    assert security.verify_url("GET", "projects/p1/result/episode.mp4", exp, sig)
    assert not security.verify_url("PUT", "projects/p1/result/episode.mp4", exp, sig)   # otro método
    assert not security.verify_url("GET", "projects/p2/result/episode.mp4", exp, sig)   # otra clave
    assert not security.verify_url("GET", "projects/p1/result/episode.mp4", exp + 1, sig)  # exp alterado
    exp2, sig2 = security.sign_url("GET", "k", -1)
    assert not security.verify_url("GET", "k", exp2, sig2)                               # caducada


def test_url_signature_is_not_a_token():
    """Claves derivadas por propósito: una firma de URL no puede validar un JWT y viceversa."""
    assert security._key("url") != security._key("jwt")


# ───────────── Cuentas ─────────────
def test_guest_upgrade_keeps_id_and_projects():
    g = users.create_guest()
    users.add_project(g["id"], "p1")
    u = users.register("Ana@Example.com ", "contraseña-1", g)
    assert u["id"] == g["id"] and u["guest"] == "0" and u["email"] == "ana@example.com"
    assert users.project_ids(u["id"]) == ["p1"]


def test_register_duplicate_email():
    users.register("a@b.co", "12345678", None)
    with pytest.raises(users.AuthError) as e:
        users.register("A@B.co", "12345678", None)
    assert e.value.status == 409


def test_registered_user_cannot_register_again():
    u = users.register("a@b.co", "12345678", None)
    with pytest.raises(users.AuthError) as e:
        users.register("otro@b.co", "12345678", u)
    assert e.value.status == 409


@pytest.mark.parametrize("email,pw", [("no-es-email", "12345678"), ("a@b.co", "corta")])
def test_register_validation(email, pw):
    with pytest.raises(users.AuthError) as e:
        users.register(email, pw, None)
    assert e.value.status == 422


def test_login_ok_and_wrong_password():
    users.register("a@b.co", "12345678", None)
    assert users.login("a@b.co", "12345678", None)["email"] == "a@b.co"
    with pytest.raises(users.AuthError) as e:
        users.login("a@b.co", "mala-clave", None)
    assert e.value.status == 401
    with pytest.raises(users.AuthError) as e:
        users.login("nadie@b.co", "12345678", None)    # mismo error: no revela si el email existe
    assert e.value.status == 401 and e.value.detail == "Email o contraseña incorrectos"


def test_login_rate_limited():
    users.register("a@b.co", "12345678", None)
    for _ in range(10):
        with pytest.raises(users.AuthError):
            users.login("a@b.co", "mala", None)
    with pytest.raises(users.AuthError) as e:
        users.login("a@b.co", "12345678", None)        # bloqueado aunque ahora acierte
    assert e.value.status == 429


def test_login_from_guest_moves_projects_and_ownership():
    acc = users.register("a@b.co", "12345678", None)
    g = users.create_guest()
    state.create("p9", 3, owner=g["id"])
    users.add_project(g["id"], "p9")
    users.login("a@b.co", "12345678", g)
    assert users.project_ids(acc["id"]) == ["p9"]
    assert users.project_ids(g["id"]) == []
    assert state.get("p9")["owner"] == acc["id"]


# ───────────── Sesiones ─────────────
def test_access_token_resolves_user():
    g = users.create_guest()
    t = users.issue_tokens(g["id"])
    assert users.user_from_access(t["access_token"])["id"] == g["id"]
    with pytest.raises(users.AuthError):
        users.user_from_access(t["refresh_token"])      # el refresh no abre la API


def test_refresh_rotation_and_reuse_detection():
    g = users.create_guest()
    t1 = users.issue_tokens(g["id"])
    t2, _ = users.refresh(t1["refresh_token"])
    t3, _ = users.refresh(t2["refresh_token"])            # la cadena legítima sigue funcionando
    with pytest.raises(users.AuthError):
        users.refresh(t1["refresh_token"])                # reutilizar uno viejo (robado) ...
    with pytest.raises(users.AuthError):
        users.refresh(t3["refresh_token"])                # ... revoca también el vigente


def test_sessions_are_independent():
    g = users.create_guest()
    a, b = users.issue_tokens(g["id"]), users.issue_tokens(g["id"])   # dos dispositivos
    users.logout(a["refresh_token"])
    with pytest.raises(users.AuthError):
        users.refresh(a["refresh_token"])
    users.refresh(b["refresh_token"])                     # el otro dispositivo no se ve afectado


def test_refresh_ttl_matches_session(clean_redis):
    g = users.create_guest()
    users.issue_tokens(g["id"])
    (k,) = clean_redis.keys("session:*")
    assert abs(clean_redis.exp[k] - time.time() - settings.refresh_ttl) < 5


# ───────────── Almacenamiento local: URL generada <-> verificación del endpoint ─────────────
def test_local_presigned_urls_verify(tmp_path, monkeypatch):
    from urllib.parse import parse_qs, unquote, urlparse
    from app import storage
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    st = storage.LocalStorage()
    key = storage.page_key("abc", 3)
    for method, url in (("PUT", st.presign_put(key)), ("GET", st.presign_get(key))):
        u = urlparse(url)
        q = parse_qs(u.query)
        route_key = unquote(u.path.split("/", 3)[3])            # lo que FastAPI entrega como {key:path}
        assert route_key == key
        assert security.verify_url(method, route_key, int(q["exp"][0]), q["sig"][0])
        assert not security.verify_url(method, storage.page_key("otro", 3), int(q["exp"][0]), q["sig"][0])


def test_json_roundtrip_no_tmp_collisions(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from app import storage
    monkeypatch.setattr(settings, "data_dir", str(tmp_path))
    st = storage.LocalStorage()

    def rw(i):
        st.put_json("projects/p/script.json", {"i": i, "pad": "x" * 50_000})
        return st.get_json("projects/p/script.json")["pad"] == "x" * 50_000

    with ThreadPoolExecutor(8) as ex:                            # antes: temporales con el mismo nombre se pisaban
        assert all(ex.map(rw, range(40)))
