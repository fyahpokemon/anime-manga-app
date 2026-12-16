"""Prueba de humo del pipeline de vídeo sin Celery/Redis/GPU: página sintética -> MP4 final.

    python scripts/smoke_pipeline.py /tmp/smoke

Valida segmentación + orden RTL, detección de globos, inpainting, TTS silencioso, SFX, Ken Burns,
parallax (con profundidad sintética) y el concat final. Semilla de los tests de integración.
"""
import json, subprocess, sys
from pathlib import Path
import cv2, numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.pipeline import animate, assemble, bubbles, inpaint, segment, sfx, tts
from app.pipeline.premium import depth as D

W = Path(sys.argv[1]); W.mkdir(exist_ok=True)

# Página: 2 filas, 3 viñetas con borde negro y un globo con "texto" en cada una
page = np.full((1600, 1100, 3), 255, np.uint8)
panels_gt = [(40, 40, 500, 700), (560, 40, 500, 700), (40, 780, 1020, 780)]
rng = np.random.default_rng(0)
for x, y, w, h in panels_gt:
    roi = page[y:y+h, x:x+w]
    roi[:] = (200 + rng.integers(0, 30, 3)).astype(np.uint8)
    cv2.circle(roi, (w//2, h//2 + 80), min(w, h)//4, (60, 60, 60), -1)            # "personaje"
    cv2.rectangle(page, (x, y), (x+w, y+h), (0, 0, 0), 6)
    bx, by = x + 40, y + 40
    cv2.ellipse(page, (bx+110, by+70), (110, 70), 0, 0, 360, (255, 255, 255), -1)  # globo
    cv2.ellipse(page, (bx+110, by+70), (110, 70), 0, 0, 360, (0, 0, 0), 3)
    for i in range(3):
        cv2.putText(page, "HOLA!!", (bx+45, by+55+i*22), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 0, 0), 2)

boxes = segment.detect_panels(page, rtl=True)
print("viñetas:", boxes)
bbs = bubbles.detect_bubbles(page)
print("globos:", len(bbs))
assert len(boxes) == 3, "segmentación"
assert boxes[0][0] > boxes[1][0], "orden RTL: primero la de la derecha"
assert len(bbs) >= 3, "detección de globos"

clean = inpaint.clean_page(page, [list(b) for b in bbs])
cv2.imwrite(str(W / "page.png"), page); cv2.imwrite(str(W / "clean.png"), clean)

# Profundidad sintética para el modo premium (sin modelos en el sandbox)
D.estimate = lambda b: cv2.GaussianBlur((255 - cv2.cvtColor(b, cv2.COLOR_BGR2GRAY)).astype(np.float32) / 255, (0, 0), 5)
D.subject_mask = lambda b: None

# SFX de prueba para validar amix
sfx_dir = Path(W / "sfx"); sfx_dir.mkdir(exist_ok=True)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=f=880:d=0.4", "-ar", "24000",
                str(sfx_dir / "impact.wav")], check=True)
sfx.settings.sfx_dir = str(sfx_dir)

segs = []
for k, (x, y, w, h) in enumerate(boxes):
    crop = clean[y:y+h, x:x+w]
    dlg = [{"id": f"d{k}", "text": "¡¡Hola!! Esto es una prueba", "emotion": "angry" if k == 0 else "neutral"}]
    wavs = [tts.synthesize(d["text"], {"gender": "female", "tone": "calm", "pitch": 0.8 if k == 1 else 0.5}, "es",
                           W / f"{d['id']}.wav") for d in dlg]
    voice, dur = assemble.build_panel_audio(wavs, W / f"p{k}_v.wav")
    s = sfx.pick(dlg)
    audio = assemble.mix_sfx(voice, s, W / f"p{k}_a.wav") if s else voice
    clip = animate.make_clip(crop, dur, W / f"p{k}.mp4", idx=k, premium=(k != 1), emotion=dlg[0]["emotion"])
    segs.append(assemble.mux(clip, audio, W / f"p{k}_seg.mp4"))
    print(f"viñeta {k}: dur={dur:.2f}s premium={k != 1} sfx={bool(s)}")

final = assemble.concat(segs, W / "episode.mp4")
probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(final)],
                                  capture_output=True, text=True, check=True).stdout)
for st in probe["streams"]:
    print(st["codec_type"], st["codec_name"], st.get("width"), st.get("height"), st.get("r_frame_rate"),
          st.get("sample_rate"), round(float(st.get("duration", 0)), 2))
print("duración total:", round(float(probe["format"]["duration"]), 2), "s")
expected = sum(float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(s)],
                                    capture_output=True, text=True).stdout) for s in segs)
print("suma de segmentos:", round(expected, 2), "s")
