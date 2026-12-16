"""Prueba de humo del pipeline de vídeo sin Celery/Redis/GPU: página sintética -> MP4 final.

    python scripts/smoke_pipeline.py /tmp/smoke

Valida segmentación + orden RTL, detección de globos, inpainting, TTS silencioso por idioma, SFX, música con
ducking, Ken Burns, parallax (con profundidad sintética) y el MP4 final con una pista de audio y una de
subtítulos por idioma. Semilla de los tests de integración.
"""
import json, subprocess, sys
from pathlib import Path
import cv2, numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.pipeline import animate, assemble, bubbles, inpaint, music, segment, sfx, subtitles, tts
from app.pipeline.tts import SR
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

# Profundidad sintética para el modo premium (sin modelos en CI)
D.estimate = lambda b: cv2.GaussianBlur((255 - cv2.cvtColor(b, cv2.COLOR_BGR2GRAY)).astype(np.float32) / 255, (0, 0), 5)
D.subject_mask = lambda b: None

sfx_dir = W / "sfx"; sfx_dir.mkdir(exist_ok=True)
subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=f=880:d=0.4", "-ar", "44100",
                str(sfx_dir / "impact.wav")], check=True)       # 44,1 kHz a propósito: se convierte solo
sfx.settings.sfx_dir = str(sfx_dir)

# Tres idiomas con textos de distinta longitud: la viñeta dura lo que el más largo
LINES = {"es": "¡¡Hola!! Esto es una prueba", "en": "Hi!! This is a test",
         "ja": "こんにちは！！これはテストです、とても長い台詞になります"}
LANGS = list(LINES)
voice_parts = {l: [] for l in LANGS}; cues = {l: [] for l in LANGS}
sfx_parts, clips, moods, durs, t0 = [], [], [], [], 0.0
for k, (x, y, w, h) in enumerate(boxes):
    crop = clean[y:y+h, x:x+w]
    dlg = [{"id": f"d{k}", "text": LINES["es"], "emotion": ["angry", "neutral", "sad"][k]}]
    per = {}
    for l in LANGS:
        wav = tts.synthesize(LINES[l], {"gender": "female", "tone": "calm", "pitch": 0.8 if k == 1 else 0.5}, l, W / f"d{k}_{l}.wav")
        per[l] = assemble.panel_audio([(assemble.load_mono(wav), LINES[l])])
    dur = assemble.panel_duration(list(per.values()))
    for l, pa in per.items():
        voice_parts[l].append(assemble.fit(pa.samples, dur)); cues[l] += assemble.cues_for(t0, pa)
    tr = np.zeros(int(round(dur * SR)), np.float32)
    s = sfx.pick(dlg)
    if s:
        assemble.add_sfx(tr, assemble.load_sfx(s, W))
    sfx_parts.append(tr)
    clips.append(animate.make_clip(crop, dur, W / f"p{k}.mp4", idx=k, premium=(k != 1), emotion=dlg[0]["emotion"]))
    moods.append(music.panel_mood(dlg)); durs.append(dur); t0 += dur
    print(f"viñeta {k}: dur={dur:.2f}s premium={k != 1} sfx={bool(s)} ánimo={moods[-1]}")

scn = music.scenes(moods, durs)
print("escenas musicales:", [(m, round(d, 1)) for m, d in scn])
bed = music.build_bed(scn, SR, W)
sfx_track = np.concatenate(sfx_parts)
audio, subs = {}, {}
for l in LANGS:
    voice = np.concatenate(voice_parts[l])
    mix = voice + sfx_track + assemble.fit(music.duck(voice, assemble.fit(bed, len(voice) / SR), SR), len(voice) / SR)
    audio[l] = assemble.write_track(mix, W / f"audio_{l}.wav")
    subs[l] = subtitles.write_srt(cues[l], W / f"subs_{l}.srt")
video = assemble.concat_video(clips, W / "video.mp4")
final = assemble.mux_episode(video, audio, subs, W / "episode.mp4")

probe = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(final)],
                                  capture_output=True, text=True, check=True).stdout)
kinds = {}
for st in probe["streams"]:
    lang = st.get("tags", {}).get("language")
    kinds.setdefault(st["codec_type"], []).append(lang)
    print(st["codec_type"], st["codec_name"], lang, st.get("tags", {}).get("title"),
          round(float(st.get("duration", 0) or 0), 2), "default" if st.get("disposition", {}).get("default") else "")
total = float(probe["format"]["duration"])
print("duración total:", round(total, 2), "s | suma de viñetas:", round(sum(durs), 2), "s")
assert kinds["video"] == ["und"] or len(kinds["video"]) == 1
assert kinds["audio"] == ["spa", "eng", "jpn"], kinds
assert kinds["subtitle"] == ["spa", "eng", "jpn"], kinds
assert abs(total - sum(durs)) < 0.3
print((W / "subs_ja.srt").read_text(encoding="utf-8").split("\n\n")[0])
print("OK")
