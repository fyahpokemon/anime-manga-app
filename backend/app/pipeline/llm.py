"""Claude vía API: asignar personajes/emociones y traducir diálogos (solo texto, sin imágenes)."""
import json
import re

from ..config import settings


def ask_json(prompt: str, max_tokens: int = 4096):
    import anthropic
    client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
    msg = client.messages.create(model=settings.llm_model, max_tokens=max_tokens,
                                 messages=[{"role": "user", "content": prompt}])
    text = "".join(b.text for b in msg.content if b.type == "text").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    return json.loads(text)


def _voice(gender: str) -> dict:
    return {"gender": gender, "tone": "calm", "pitch": 0.5}


def assign_speakers(dialogues: list[dict]) -> list[dict]:
    """Rellena d['speaker'] y d['emotion'] y devuelve la lista de personajes."""
    fallback = [{"id": "c1", "name": "Personaje 1", "sample_text": "", "voice": _voice("neutral")}]
    for d in dialogues:
        d["speaker"] = "c1"
    if dialogues:
        fallback[0]["sample_text"] = dialogues[0]["text"][:80]
    if not dialogues or not settings.anthropic_api_key:
        return fallback
    try:
        lines = [{"id": d["id"], "text": d["text"]} for d in dialogues[:300]]
        res = ask_json(
            "Eres editor de manga. Estas líneas están en orden de lectura. Deduce los personajes que hablan "
            "(máx. 8) y quién dice cada línea, con su emoción. Responde SOLO JSON:\n"
            '{"characters":[{"id":"c1","name":"...","gender":"male|female|neutral"}],'
            '"lines":[{"id":"d0","speaker":"c1","emotion":"neutral|angry|sad|happy|surprised|whisper"}]}\n\n'
            + json.dumps(lines, ensure_ascii=False))
        by_id = {l["id"]: l for l in res["lines"]}
        for d in dialogues:
            l = by_id.get(d["id"])
            if l:
                d["speaker"], d["emotion"] = l["speaker"], l.get("emotion", "neutral")
        chars = []
        for c in res["characters"]:
            sample = next((d["text"][:80] for d in dialogues if d["speaker"] == c["id"]), "")
            chars.append({"id": c["id"], "name": c["name"], "sample_text": sample,
                          "voice": _voice(c.get("gender", "neutral"))})
        return chars or fallback
    except Exception:  # noqa: BLE001  (si el LLM falla, seguimos con un único personaje)
        return fallback


def translate_lines(dialogues: list[dict], target: str) -> None:
    """Rellena d['tts_text'] con la traducción al idioma de doblaje (conserva el original si falla)."""
    if not settings.anthropic_api_key:
        return
    try:
        lines = [{"id": d["id"], "text": d["text"]} for d in dialogues]
        res = ask_json(f"Traduce estos diálogos de manga al idioma '{target}' con tono natural de doblaje, "
                       'frases cortas. Responde SOLO JSON: {"lines":[{"id":"d0","text":"..."}]}\n\n'
                       + json.dumps(lines, ensure_ascii=False), max_tokens=8000)
        tr = {l["id"]: l["text"] for l in res["lines"]}
        for d in dialogues:
            d["tts_text"] = tr.get(d["id"], d["text"])
    except Exception:  # noqa: BLE001
        pass
