"""Fixtures de test: Redis en memoria (sin servidor) para probar la lógica de cuentas y sesiones.

Si `redis` / `pydantic_settings` no están instalados (CI mínimo), se sustituyen por stubs; con el entorno
completo (requirements.txt) se usa la librería real pero igualmente se inyecta el Redis falso.
"""
import fnmatch
import sys
import time
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class FakeRedis:
    def __init__(self):
        self.d, self.exp = {}, {}

    def _alive(self, k):
        if k in self.exp and self.exp[k] < time.time():
            self.d.pop(k, None); self.exp.pop(k, None)
        return k in self.d

    def flushall(self):
        self.d.clear(); self.exp.clear()

    # strings
    def get(self, k):
        return self.d[k] if self._alive(k) else None

    def set(self, k, v, nx=False, ex=None):
        if nx and self._alive(k):
            return None
        self.d[k] = str(v)
        if ex:
            self.exp[k] = time.time() + ex
        else:
            self.exp.pop(k, None)
        return True

    def incr(self, k):
        self.d[k] = str(int(self.get(k) or 0) + 1)
        return int(self.d[k])

    def expire(self, k, s):
        if self._alive(k):
            self.exp[k] = time.time() + s

    def delete(self, *ks):
        n = 0
        for k in ks:
            if self._alive(k):
                del self.d[k]; self.exp.pop(k, None); n += 1
        return n

    def keys(self, pattern="*"):
        return [k for k in list(self.d) if self._alive(k) and fnmatch.fnmatch(k, pattern)]

    # hashes
    def hset(self, k, key=None, value=None, mapping=None):
        h = self.d.setdefault(k, {}) if self._alive(k) else self.d.setdefault(k, {})
        for kk, vv in (mapping or {key: value}).items():
            h[kk] = str(vv)

    def hgetall(self, k):
        return dict(self.d[k]) if self._alive(k) else {}

    # sets
    def sadd(self, k, *v):
        self.d.setdefault(k, set()).update(v)

    def smembers(self, k):
        return set(self.d.get(k, set()))

    def srem(self, k, *v):
        self.d.get(k, set()).difference_update(v)

    # sorted sets
    def zadd(self, k, mapping):
        self.d.setdefault(k, {}).update({m: float(s) for m, s in mapping.items()})

    def _z(self, k):
        return sorted(self.d.get(k, {}).items(), key=lambda kv: kv[1])

    def zrange(self, k, a, b, withscores=False):
        items = self._z(k)[a:None if b == -1 else b + 1]
        return items if withscores else [m for m, _ in items]

    def zrevrange(self, k, a, b):
        items = list(reversed(self._z(k)))[a:None if b == -1 else b + 1]
        return [m for m, _ in items]

    def zrem(self, k, *v):
        for m in v:
            self.d.get(k, {}).pop(m, None)

    def publish(self, *_):
        return 0


FAKE = FakeRedis()

try:
    import redis  # noqa: F401
except ImportError:
    redis = types.ModuleType("redis")
    sys.modules["redis"] = redis
redis_mod = sys.modules["redis"]
redis_mod.Redis = type("Redis", (), {"from_url": staticmethod(lambda *a, **k: FAKE)})

try:
    import pydantic_settings  # noqa: F401
except ImportError:
    ps = types.ModuleType("pydantic_settings")

    class BaseSettings:
        def __init__(self):
            for k, v in type(self).__dict__.items():
                if not k.startswith("_") and not callable(v):
                    setattr(self, k, v)
    ps.BaseSettings = BaseSettings
    ps.SettingsConfigDict = lambda **k: {}
    sys.modules["pydantic_settings"] = ps

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def clean_redis():
    FAKE.flushall()
    yield FAKE
