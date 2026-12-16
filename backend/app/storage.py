"""Almacenamiento abstracto: disco local (dev) o S3/R2 con URLs prefirmadas."""
import json
import mimetypes
import os
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote

from .config import settings


def page_key(pid: str, idx: int) -> str:
    return f"projects/{pid}/pages/{idx:05d}.jpg"


def script_key(pid: str) -> str:
    return f"projects/{pid}/script.json"


def result_key(pid: str) -> str:
    return f"projects/{pid}/result/episode.mp4"


def thumb_key(pid: str) -> str:
    return f"projects/{pid}/thumb.jpg"


class _Base:
    def put_json(self, key: str, obj) -> None:
        fd, name = tempfile.mkstemp(suffix=".json")
        tmp = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(obj, f, ensure_ascii=False, indent=2)
            self.put_file(tmp, key)
        finally:
            tmp.unlink(missing_ok=True)

    def get_json(self, key: str):
        fd, name = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        tmp = Path(name)
        try:
            self.get_file(key, tmp)
            return json.loads(tmp.read_text(encoding="utf-8"))
        finally:
            tmp.unlink(missing_ok=True)

    def count(self, prefix: str) -> int:
        return len(self.list(prefix))

    def download_pages(self, pid: str, dest: Path) -> list[Path]:
        out = []
        for key in self.list(f"projects/{pid}/pages/"):
            p = dest / Path(key).name
            self.get_file(key, p)
            out.append(p)
        return out


class LocalStorage(_Base):
    def __init__(self):
        self.root = Path(settings.data_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, key: str) -> Path:
        p = (self.root / key).resolve()
        if self.root not in p.parents:
            raise ValueError("clave inválida")
        return p

    # Igual que S3: URL con caducidad y firma HMAC. Sin firma, cualquiera podía subir o leer cualquier archivo.
    def _signed(self, route: str, method: str, key: str) -> str:
        from .security import sign_url
        exp, sig = sign_url(method, key, settings.presign_ttl)
        # Sin PUBLIC_URL la URL es relativa: la app la completa con la dirección del servidor que tenga configurada,
        # así funciona igual desde el emulador (10.0.2.2), por la wifi de casa (192.168.x.x) o con un dominio.
        return f"{settings.public_url.rstrip('/')}/v1/{route}/{quote(key)}?exp={exp}&sig={sig}"

    def presign_put(self, key: str) -> str:
        return self._signed("uploads", "PUT", key)

    def presign_get(self, key: str) -> str:
        return self._signed("files", "GET", key)

    def exists(self, key: str) -> bool:
        return self.path(key).is_file()

    def put_file(self, local, key: str) -> None:
        # Escritura atómica (como un PUT en S3): copia a un temporal y renombra. Antes, dos escrituras
        # simultáneas de la misma clave se intercalaban y un lector podía ver un JSON a medias.
        p = self.path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=p.parent, prefix=f".{p.name}.", suffix=".part")
        os.close(fd)
        try:
            shutil.copyfile(local, tmp)
            os.replace(tmp, p)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def get_file(self, key: str, local) -> None:
        shutil.copyfile(self.path(key), local)

    def list(self, prefix: str) -> list[str]:
        d = self.path(prefix)
        if not d.exists():
            return []
        return sorted(str(p.relative_to(self.root)) for p in d.rglob("*")
                      if p.is_file() and not p.name.endswith(".part"))

    def delete_prefix(self, prefix: str) -> None:
        shutil.rmtree(self.path(prefix), ignore_errors=True)


class S3Storage(_Base):
    def __init__(self):
        import boto3
        self.c = boto3.client("s3", endpoint_url=settings.s3_endpoint_url, region_name=settings.s3_region)
        self.b = settings.s3_bucket

    def presign_put(self, key: str) -> str:
        # El cliente Android envía Content-Type: image/jpeg; debe coincidir con lo firmado.
        return self.c.generate_presigned_url(
            "put_object", Params={"Bucket": self.b, "Key": key, "ContentType": "image/jpeg"},
            ExpiresIn=settings.presign_ttl)

    def presign_get(self, key: str) -> str:
        return self.c.generate_presigned_url("get_object", Params={"Bucket": self.b, "Key": key},
                                             ExpiresIn=settings.presign_ttl)

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError
        try:
            self.c.head_object(Bucket=self.b, Key=key)
            return True
        except ClientError:
            return False

    def put_file(self, local, key: str) -> None:
        ctype = mimetypes.guess_type(str(local))[0] or "application/octet-stream"
        self.c.upload_file(str(local), self.b, key, ExtraArgs={"ContentType": ctype})

    def get_file(self, key: str, local) -> None:
        self.c.download_file(self.b, key, str(local))

    def list(self, prefix: str) -> list[str]:
        keys = []
        for page in self.c.get_paginator("list_objects_v2").paginate(Bucket=self.b, Prefix=prefix):
            keys += [o["Key"] for o in page.get("Contents", [])]
        return sorted(keys)

    def delete_prefix(self, prefix: str) -> None:
        keys = self.list(prefix)
        for chunk in [keys[i:i + 1000] for i in range(0, len(keys), 1000)]:
            self.c.delete_objects(Bucket=self.b, Delete={"Objects": [{"Key": k} for k in chunk]})


storage: _Base = LocalStorage() if settings.storage_backend == "local" else S3Storage()
