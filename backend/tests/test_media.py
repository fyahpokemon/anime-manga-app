from pathlib import Path

from app.pipeline import languages, music, subtitles


def test_languages_normalize():
    assert languages.normalize(["EN", "es", "en", "xx", "ja-JP"]) == ["en", "es", "ja"]
    assert languages.normalize([]) == ["es"]
    assert len(languages.normalize(list(languages.LANGUAGES))) == languages.MAX_LANGUAGES
    assert languages.iso3("ja") == "jpn"


def test_srt_and_vtt(tmp_path: Path):
    cues = [subtitles.Cue(0.35, 2.1, "Hola"),
            subtitles.Cue(3661.5, 3663.0, "Una frase bastante larga que no cabe en una sola línea de subtítulo")]
    srt = subtitles.write_srt(cues, tmp_path / "a.srt").read_text(encoding="utf-8")
    assert "1\n00:00:00,350 --> 00:00:02,100\nHola\n" in srt
    assert "01:01:01,500 --> 01:01:03,000" in srt
    long_block = srt.split("\n\n")[1].splitlines()
    assert len(long_block) == 4 and all(len(l) <= 42 for l in long_block[2:])   # partido en dos líneas
    vtt = subtitles.write_vtt(cues, tmp_path / "a.vtt").read_text(encoding="utf-8")
    assert vtt.startswith("WEBVTT\n\n00:00:00.350 --> 00:00:02.100")


def test_scenes_merge_short_and_keep_total():
    moods = ["tense", "tense", "calm", "sad", "sad", "sad", "happy"]
    durs = [4, 4, 2, 5, 5, 5, 1]
    sc = music.scenes(moods, durs)
    assert abs(sum(d for _, d in sc) - sum(durs)) < 1e-9
    assert all(d >= music.MIN_SCENE for _, d in sc)
    assert sc[0][0] == "tense" and sc[-1][0] == "sad"


def test_panel_mood():
    assert music.panel_mood([{"emotion": "angry"}, {"emotion": "angry"}, {"emotion": "sad"}]) == "tense"
    assert music.panel_mood([], previous="sad") == "sad"
