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
