"""Tareas Celery. Dos fases separadas por la revisión del usuario:

  analyze_project : segmentación -> detección de globos -> OCR -> personajes/diálogos (barato)
  render_project  : inpainting -> (traducción) -> TTS -> animación -> SFX -> montaje FFmpeg (caro)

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
    reader = ocr.get_ocr()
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
    storage.put_json(script_key(pid), {"source_lang": settings.source_lang,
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
    import cv2
    from .pipeline import animate, assemble, inpaint, llm, sfx, tts

    st = state.get(pid) or {}
    import json
    opts = json.loads(st.get("options", "{}"))
    language, premium = opts.get("language", "es"), opts.get("animation_level") == "premium"
    script = storage.get_json(script_key(pid))
    voices = {c["id"]: c["voice"] for c in script["characters"]}
    panels = script["panels"]
    all_d = [d for p in panels for d in p["dialogues"]]

    # Traducción (si el idioma de doblaje difiere del original)
    for d in all_d:
        d["tts_text"] = d["text"]
    if all_d and language != script.get("source_lang", settings.source_lang):
        state.publish(pid, "tts", 1)
        llm.translate_lines(all_d, language)

    total = max(len(panels), 1)
    done = 0
    by_page: dict[int, list[dict]] = {}
    for p in panels:
        by_page.setdefault(p["page"], []).append(p)

    def prog(stage: str) -> None:
        state.publish(pid, stage, min(94, 2 + int(92 * done / total)))

    with tempfile.TemporaryDirectory() as td:
        wd = Path(td)
        pages = storage.download_pages(pid, wd)
        segments: list[Path] = []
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

                prog("tts")
                wavs = []
                for d in pn["dialogues"]:
                    if not d["tts_text"].strip():          # línea vaciada en la revisión: no se dobla
                        continue
                    voice = voices.get(d.get("speaker"), {"gender": "neutral", "tone": "calm", "pitch": 0.5})
                    wavs.append(tts.synthesize(d["tts_text"], voice, language, wd / f"{d['id']}.wav"))

                voice_wav, dur = assemble.build_panel_audio(wavs, wd / f"{pn['id']}_v.wav")
                sfx_path = sfx.pick(pn["dialogues"])
                audio = assemble.mix_sfx(voice_wav, sfx_path, wd / f"{pn['id']}_a.wav") if sfx_path else voice_wav

                prog("animate")
                emotion = pn["dialogues"][0].get("emotion", "neutral") if pn["dialogues"] else "neutral"
                clip = animate.make_clip(crop, dur, wd / f"{pn['id']}.mp4", idx=len(segments),
                                         premium=premium, emotion=emotion)
                segments.append(assemble.mux(clip, audio, wd / f"{pn['id']}_seg.mp4"))
                done += 1

        state.publish(pid, "render", 95)
        final = assemble.concat(segments, wd / "episode.mp4")
        storage.put_file(final, result_key(pid))

    state.update(pid, phase="completed")
    state.publish(pid, "render", 100, status="completed")
    notify_done(pid)


def notify_done(pid: str) -> None:
    push.notify_project(pid, "episode_ready")
