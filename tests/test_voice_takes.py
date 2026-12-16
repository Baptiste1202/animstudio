import json
from types import SimpleNamespace as NS

from animstudio.core.schemas import Voice, VoiceSample
from animstudio.production import voices


def _ctx(sample: str):
    voice = Voice(samples=[VoiceSample(audio=sample, text="bonjour")])
    return NS(library=NS(get=lambda slug: NS(voice=voice)), storage=NS(path=lambda key: key))


def test_takes_are_said_again_when_the_voice_changes(tmp_path, monkeypatch):
    voix = tmp_path / "voix"
    voix.mkdir()
    said = []
    monkeypatch.setattr(voices, "run_worker", lambda job, f, before=None: said.extend(job["takes"]))
    lines = [{"id": "s01_0", "scene": 1, "char": "la-cliente", "text": "Bonjour", "emotion": "neutral"}]
    voices.make_takes(_ctx("old.wav"), tmp_path, lines)
    for t in said:
        open(t["out"], "w").close()
    assert json.loads((voix / "echantillons.json").read_text()) == {"s01_0": "old.wav"}
    said.clear()
    voices.make_takes(_ctx("old.wav"), tmp_path, lines)
    assert said == []                                   # same voice: the takes are kept
    voices.make_takes(_ctx("new.wav"), tmp_path, lines)
    assert said and all(t["sample"] == "new.wav" for t in said)


def test_the_take_most_like_the_character_among_those_that_say_the_line(tmp_path, monkeypatch):
    from pathlib import Path
    voix = tmp_path / "voix"
    voix.mkdir()
    for seed in (1, 2, 3):
        (voix / f"s01_0_{seed}_qwen.wav").write_text("")
    heard = {"s01_0_1_qwen.wav": "Bonjour", "s01_0_2_qwen.wav": "Bonjour", "s01_0_3_qwen.wav": "Bonsoir"}
    like = {"s01_0_1_qwen.wav": 0.67, "s01_0_2_qwen.wav": 0.83, "s01_0_3_qwen.wav": 0.9}
    monkeypatch.setattr(voices.clip_check, "transcribe", lambda fs: [heard[f.name] for f in fs])
    monkeypatch.setattr(voices.clip_check, "same_speaker", lambda ref, fs: [like[f.name] for f in fs])
    lines = [{"id": "s01_0", "scene": 1, "char": "louise", "text": "Bonjour", "emotion": "angry"}]
    assert voices.pick_takes(tmp_path, lines, {"louise": Path("ref.wav")}) == {"s01_0": "s01_0_2_qwen.wav"}
    voices.forget_picks(tmp_path, ["s01_0"])
    assert json.loads((voix / "choix.json").read_text()) == {}


def test_a_line_no_take_says_gets_a_spelling_to_read_it_with(tmp_path):
    import json
    from animstudio.production import voices
    (tmp_path / "voix").mkdir()
    (tmp_path / "voix" / "entendu.json").write_text(json.dumps({
        "s11_0": {"said": 0.0, "heard": "force."}, "s01_0": {"said": 1.0, "heard": "Alors, convaincue ?"}}))
    lines = [{"id": "s11_0", "scene": 11, "char": "lisnard", "text": "For sure !"},
             {"id": "s01_0", "scene": 1, "char": "lisnard", "text": "Alors, convaincue ?"}]
    bad = voices.unsaid(tmp_path, lines)
    assert [(x["id"], x["heard"]) for x in bad] == [("s11_0", "force.")]

    class LLM:
        def structured(self, output_model, system, user, **kw):
            assert "For sure" in user and "force" in user
            return output_model(lines=[{"id": "s11_0", "say": "Fore shour !"}, {"id": "s99_0", "say": "x"}])
    assert voices.respell(LLM(), bad) == {"s11_0": "Fore shour !"}


def test_a_voice_the_author_has_not_heard_stops_before_the_clips():
    from types import SimpleNamespace
    from animstudio.core.schemas import Character, Voice, VoiceSample
    from animstudio.production import voices
    heard = Character(slug="lena", name="Léna", voice=Voice(samples=[VoiceSample(audio="a.wav", text="x")], heard="a.wav"))
    new = Character(slug="cliente", name="La Cliente", voice=Voice(samples=[VoiceSample(audio="b.wav", text="x")], heard="old.wav"))
    c = SimpleNamespace(library=SimpleNamespace(get={"lena": heard, "cliente": new}.get))
    lines = [{"char": "lena"}, {"char": "cliente"}, {"char": "cliente"}]
    assert voices.unheard(c, lines) == ["La Cliente"]
