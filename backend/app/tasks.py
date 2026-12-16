"""Tareas Celery. Dos fases separadas por la revisión del usuario:

  analyze_project : segmentación -> detección de globos -> OCR -> personajes/diálogos (barato)
  render_project  : inpainting -> traducción -> TTS por idioma -> animación -> SFX + música -> MP4 multipista

El inpainting va DESPUÉS del OCR (borrar el texto antes de leerlo no tiene sentido) y después de la
revisión humana, para no gastar GPU si el usuario abandona o corrige el guion.
"""
import logging
import tempfile
from pathlib import Path

from .celery_app import celery
from .config import settings
from . import push, state
from .storage import page_key, result_key, script_key, storage, thumb_key

log = logging.getLogger(__name__)


@celery.task(name="analyze_project")
def analyze_project(pid: str) -> None:
    try:
        _analyze(pid)
    except Exception as e:  # noqa: BLE001
        log.exception("analyze failed")
        state.update(pid, phase="failed", failed_from="analyze")
        state.publish(pid, status="failed", error=str(e)[:300])
        push.notify_project(pid, "failed", str(e))


@celery.task(name="render_project")
def render_project(pid: str) -> None:
    try:
        _render(pid)
    except Exception as e:  # noqa: BLE001
        log.exception("render failed")
        state.update(pid, phase="failed", failed_from="render")
        state.publish(pid, status="failed", error=str(e)[:300])
        push.notify_project(pid, "failed", str(e))


def _analyze(pid: str) -> None:
    import cv2
    from .pipeline import bubbles, llm, ocr, segment

    rtl = settings.reading_direction == "rtl"
    source_lang = (state.get(pid) or {}).get("source_lang") or settings.source_lang
    reader = ocr.get_ocr(source_lang)
    panels, flat, counter = [], [], 0

    with tempfile.TemporaryDirectory() as td:
        pages = storage.download_pages(pid, Path(td))
        _save_thumb(pid, pages[0] if pages else None, Path(td))
        for pi, path in enumerate(pages):
            state.publish(pid, "ocr", int(100 * pi / max(len(pages), 1)))
            img = cv2.imread(str(path))
            if img is None:
                continue
            page_rtl = rtl and not segment.is_webtoon(img)
            boxes = segment.detect_panels(img, page_rtl)
            per_panel: list[list[tuple]] = [[] for _ in boxes]
            for bb in bubbles.detect_bubbles(img):
                per_panel[segment.assign_to_panel(bb, boxes)].append(bb)

            for k, box in enumerate(boxes):
                dialogues = []
                for bb in segment.sort_reading_order(per_panel[k], page_rtl):
                    x, y, w, h = bb
                    text = reader.read(img[max(0, y - 4):y + h + 4, max(0, x - 4):x + w + 4]).strip()
                    if not text:
                        continue
                    d = {"id": f"d{counter}", "bbox": list(bb), "text": text, "speaker": None, "emotion": "neutral"}
                    counter += 1
                    dialogues.append(d)
                    flat.append(d)
                panels.append({"id": f"p{pi}_{k}", "page": pi, "bbox": list(box), "dialogues": dialogues})

    characters = llm.assign_speakers(flat)
    storage.put_json(script_key(pid), {"source_lang": source_lang,
                                       "characters": characters, "panels": panels})
    state.update(pid, phase="awaiting_review")
    state.publish(pid, "review", 0)
    push.notify_project(pid, "script_ready")


def _save_thumb(pid: str, page: Path | None, td: Path) -> None:
    """Miniatura para la biblioteca (la usa GET /v1/projects en dispositivos que no subieron el capítulo)."""
    import cv2
    img = cv2.imread(str(page)) if page else None
    if img is None:
        return
    h, w = img.shape[:2]
    small = cv2.resize(img, (240, max(1, int(h * 240 / w))), interpolation=cv2.INTER_AREA)
    out = td / "thumb.jpg"
    cv2.imwrite(str(out), small, [cv2.IMWRITE_JPEG_QUALITY, 80])
    storage.put_file(out, thumb_key(pid))
    state.update(pid, has_thumb=1)


def _render(pid: str) -> None:
    import json

    import cv2
    import numpy as np

    from .pipeline import animate, assemble, inpaint, languages, llm, music, sfx, subtitles, tts
    from .pipeline.tts import SR

    st = state.get(pid) or {}
    opts = json.loads(st.get("options", "{}"))
    langs = languages.normalize(opts.get("languages") or [opts.get("language", "es")])
    premium = opts.get("animation_level") == "premium"
    with_music = opts.get("music", True)
    script = storage.get_json(script_key(pid))
    source_lang = script.get("source_lang", settings.source_lang)
    voices = {c["id"]: c["voice"] for c in script["characters"]}
    panels = script["panels"]
    all_d = [d for p in panels for d in p["dialogues"]]

    # 1) Guion por idioma (el idioma original no se traduce)
    state.publish(pid, "translate", 1)
    text: dict[str, dict[str, str]] = {}
    for lang in langs:
        text[lang] = {d["id"]: d["text"] for d in all_d} if lang == source_lang else llm.translate(all_d, lang)

    total = max(len(panels), 1)
    done = 0
    by_page: dict[int, list[dict]] = {}
    for p in panels:
        by_page.setdefault(p["page"], []).append(p)

    def prog(stage: str) -> None:
        state.publish(pid, stage, min(90, 3 + int(87 * done / total)))

    with tempfile.TemporaryDirectory() as td:
        wd = Path(td)
        pages = storage.download_pages(pid, wd)
        clips: list[Path] = []
        voice_parts: dict[str, list[np.ndarray]] = {lang: [] for lang in langs}
        cues: dict[str, list[subtitles.Cue]] = {lang: [] for lang in langs}
        sfx_parts: list[np.ndarray] = []
        moods: list[str] = []
        durations: list[float] = []
        t0 = 0.0
        preview_done = False

        for pi in sorted(by_page):
            prog("inpaint")
            img = cv2.imread(str(pages[pi]))
            bboxes = [d["bbox"] for p in by_page[pi] for d in p["dialogues"]]
            clean = inpaint.clean_page(img, bboxes) if bboxes else img

            for pn in by_page[pi]:
                x, y, w, h = pn["bbox"]
                crop = clean[y:y + h, x:x + w]
                if not preview_done:
                    pv = wd / "preview.jpg"
                    cv2.imwrite(str(pv), crop)
                    storage.put_file(pv, f"projects/{pid}/preview.jpg")
                    state.publish(pid, "inpaint", preview_url=storage.presign_get(f"projects/{pid}/preview.jpg"))
                    preview_done = True

                # 2) Voces: una tanda por idioma, misma línea de tiempo
                prog("tts")
                per_lang: dict[str, assemble.PanelAudio] = {}
                for lang in langs:
                    lines = []
                    for d in pn["dialogues"]:
                        line = text[lang].get(d["id"], d["text"])
                        if not line.strip():                    # línea vaciada en la revisión: no se dobla
                            continue
                        voice = voices.get(d.get("speaker"), {"gender": "neutral", "tone": "calm", "pitch": 0.5})
                        wav = tts.synthesize(line, voice, lang, wd / f"{d['id']}_{lang}.wav")
                        lines.append((assemble.load_mono(wav), line))
                    per_lang[lang] = assemble.panel_audio(lines)
                dur = assemble.panel_duration(list(per_lang.values()))
                for lang, pa in per_lang.items():
                    voice_parts[lang].append(assemble.fit(pa.samples, dur))
                    cues[lang] += assemble.cues_for(t0, pa)

                # 3) Efectos (comunes a todos los idiomas)
                track = np.zeros(int(round(dur * SR)), np.float32)
                sfx_path = sfx.pick(pn["dialogues"])
                if sfx_path:
                    assemble.add_sfx(track, assemble.load_sfx(sfx_path, wd))
                sfx_parts.append(track)

                # 4) Animación (una sola vez, con la duración del idioma más largo)
                prog("animate")
                emotion = pn["dialogues"][0].get("emotion", "neutral") if pn["dialogues"] else "neutral"
                clips.append(animate.make_clip(crop, dur, wd / f"{pn['id']}.mp4", idx=len(clips),
                                               premium=premium, emotion=emotion))
                moods.append(music.panel_mood(pn["dialogues"], moods[-1] if moods else "calm"))
                durations.append(dur)
                t0 += dur
                done += 1

        # 5) Banda sonora con ducking + mezcla por idioma
        state.publish(pid, "music", 92)
        sfx_track = np.concatenate(sfx_parts) if sfx_parts else np.zeros(0, np.float32)
        bed = music.build_bed(music.scenes(moods, durations), SR, wd) if with_music else None
        audio_files: dict[str, Path] = {}
        sub_files: dict[str, Path] = {}
        for lang in langs:
            voice = np.concatenate(voice_parts[lang]) if voice_parts[lang] else np.zeros(0, np.float32)
            mix = voice + sfx_track[: len(voice)]
            if bed is not None and len(bed):
                mix = mix + assemble.fit(music.duck(voice, assemble.fit(bed, len(voice) / SR), SR), len(voice) / SR)
            audio_files[lang] = assemble.write_track(mix, wd / f"audio_{lang}.wav")
            if cues[lang]:
                sub_files[lang] = subtitles.write_srt(cues[lang], wd / f"subs_{lang}.srt")
                storage.put_file(subtitles.write_vtt(cues[lang], wd / f"subs_{lang}.vtt"),
                                 f"projects/{pid}/result/subs_{lang}.vtt")

        # 6) Montaje final: vídeo + N audios + N subtítulos
        state.publish(pid, "render", 95)
        video = assemble.concat_video(clips, wd / "video.mp4")
        final = assemble.mux_episode(video, audio_files, sub_files, wd / "episode.mp4")
        storage.put_file(final, result_key(pid))

    state.update(pid, phase="completed", languages=",".join(langs), subtitle_languages=",".join(sub_files))
    state.publish(pid, "render", 100, status="completed")
    notify_done(pid)


def notify_done(pid: str) -> None:
    push.notify_project(pid, "episode_ready")
