"""Prueba de extremo a extremo contra un servidor en marcha (docker compose), como lo usaría la app.

    python scripts/e2e.py http://localhost:8000

Recorrido: cuenta de invitado -> proyecto (texto en español) -> subir página -> OCR -> guion -> generar en 3 idiomas
con música -> descargar el MP4 -> comprobar pistas de audio/subtítulos por idioma y que las voces no son silencio.
Comprueba también que otra cuenta no puede ver el proyecto.
"""
import json
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

import cv2
import numpy as np

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else "http://localhost:8000"
LANGS = ["es", "en", "fr"]


def call(method, path, body=None, token=None, raw=None, ctype="application/json"):
    url = path if path.startswith("http") else BASE + path
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    req = urllib.request.Request(url, data=data, method=method)
    if data is not None:
        req.add_header("Content-Type", ctype)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            payload = r.read()
            return r.status, (json.loads(payload) if r.headers.get_content_type() == "application/json" else payload)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def wait(what, fn, timeout):
    t0 = time.time()
    while time.time() - t0 < timeout:
        res = fn()
        if res:
            return res
        time.sleep(3)
    raise SystemExit(f"TIMEOUT esperando {what}")


def page_image() -> bytes:
    """Página con dos viñetas y un globo por viñeta, con texto en español legible."""
    page = np.full((1400, 1000, 3), 255, np.uint8)
    for (x, y, w, h), text in [((30, 30, 940, 640), "HOLA AMIGO"), ((30, 720, 940, 650), "VAMOS A CASA")]:
        page[y:y + h, x:x + w] = (205, 210, 215)
        cv2.circle(page, (x + w // 2, y + h // 2 + 120), 140, (70, 70, 70), -1)
        cv2.rectangle(page, (x, y), (x + w, y + h), (0, 0, 0), 6)
        cx, cy = x + 300, y + 170
        cv2.ellipse(page, (cx, cy), (230, 110), 0, 0, 360, (255, 255, 255), -1)
        cv2.ellipse(page, (cx, cy), (230, 110), 0, 0, 360, (0, 0, 0), 3)
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_DUPLEX, 1.3, 2)
        cv2.putText(page, text, (cx - tw // 2, cy + th // 2), cv2.FONT_HERSHEY_DUPLEX, 1.3, (0, 0, 0), 2, cv2.LINE_AA)
    ok, jpg = cv2.imencode(".jpg", page, [cv2.IMWRITE_JPEG_QUALITY, 92])
    return jpg.tobytes()


def main():
    st, h = call("GET", "/v1/health")
    assert st == 200 and h["ok"], h
    print("health:", h)

    st, g = call("POST", "/v1/auth/guest")
    assert st == 200, g
    tok = g["access_token"]

    st, p = call("POST", "/v1/projects", {"page_count": 1, "title": "E2E", "source_language": "es"}, tok)
    assert st == 200, p
    pid = p["project_id"]
    url = p["upload_urls"][0]
    assert url.startswith("/v1/uploads/"), f"sin PUBLIC_URL la URL debe ser relativa: {url}"

    st, _ = call("PUT", url, raw=page_image(), ctype="image/jpeg")
    assert st == 200, st

    def script_ready():
        _, r = call("GET", f"/v1/projects/{pid}/script", token=tok)
        return r if isinstance(r, dict) and r.get("status") in ("awaiting_review", "failed") else None

    script = wait("el guion", script_ready, 600)
    assert script["status"] == "awaiting_review", script
    texts = [d["text"] for d in script["dialogues"]]
    print("OCR:", texts)
    joined = " ".join(texts).upper()
    assert "HOLA" in joined and "CASA" in joined, f"el OCR no leyó el texto: {texts}"

    # Otra cuenta no puede ver ni tocar el proyecto
    _, g2 = call("POST", "/v1/auth/guest")
    assert call("GET", f"/v1/projects/{pid}", token=g2["access_token"])[0] == 404
    assert call("GET", f"/v1/projects/{pid}")[0] == 401

    st, _ = call("POST", f"/v1/projects/{pid}/start",
                 {"languages": LANGS, "music": True, "animation_level": "basic", "voices": {}}, tok)
    assert st == 202, st

    def done():
        s, ev = call("GET", f"/v1/projects/{pid}", token=tok)
        if ev.get("status") == "failed":
            raise SystemExit(f"render fallido: {ev}")
        print(f"  {ev.get('stage')} {ev.get('progress')}%")
        return ev if ev.get("status") == "completed" else None

    wait("el render", done, 1200)
    st, res = call("GET", f"/v1/projects/{pid}/result", token=tok)
    assert st == 200 and res["languages"] == LANGS and res["subtitle_languages"] == LANGS, res
    st, mp4 = call("GET", res["url"])
    assert st == 200 and len(mp4) > 10_000

    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "episode.mp4"
        f.write_bytes(mp4)
        probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(f)],
                                          capture_output=True, text=True, check=True).stdout)
        langs = {t: [s.get("tags", {}).get("language") for s in probe["streams"] if s["codec_type"] == t]
                 for t in ("audio", "subtitle")}
        print("pistas:", langs)
        assert langs["audio"] == ["spa", "eng", "fra"] and langs["subtitle"] == ["spa", "eng", "fra"], langs
        for i, lang in enumerate(LANGS):                       # las voces deben sonar (Piper), no ser silencio
            out = subprocess.run(["ffmpeg", "-i", str(f), "-map", f"0:a:{i}", "-af", "volumedetect", "-f", "null", "-"],
                                 capture_output=True, text=True).stderr
            mean = float(out.split("mean_volume:")[1].split("dB")[0])
            print(f"  audio {lang}: volumen medio {mean} dB")
            assert mean > -45, f"la pista {lang} parece silencio ({mean} dB)"
        subs = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-map", "0:s:0", "-f", "srt", "-"],
                              capture_output=True, text=True).stdout
        print("subtítulos es:\n" + subs[:200])
        assert "HOLA" in subs.upper()
        Path(sys.argv[2] if len(sys.argv) > 2 else "e2e-episode.mp4").write_bytes(mp4)
    print("E2E OK")


if __name__ == "__main__":
    main()
