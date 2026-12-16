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


def translate(dialogues: list[dict], target: str) -> dict[str, str]:
    """{id: texto traducido} al idioma `target`. Sin clave de API o si falla, devuelve el texto original."""
    original = {d["id"]: d["text"] for d in dialogues}
    lines = [{"id": d["id"], "text": d["text"]} for d in dialogues if d["text"].strip()]
    if not settings.anthropic_api_key or not lines:
        return original
    out = dict(original)
    try:
        for i in range(0, len(lines), 150):                 # lotes: capítulos largos no caben en una respuesta
            res = ask_json(
                f"Traduce estos diálogos de manga al idioma con código ISO '{target}' como guion de doblaje: "
                "natural, oral, frases cortas, conserva nombres propios y onomatopeyas adaptadas. "
                'Responde SOLO JSON: {"lines":[{"id":"d0","text":"..."}]}\n\n'
                + json.dumps(lines[i:i + 150], ensure_ascii=False), max_tokens=8000)
            out.update({l["id"]: l["text"] for l in res["lines"] if l.get("id") in original})
    except Exception:  # noqa: BLE001
        pass
    return out
