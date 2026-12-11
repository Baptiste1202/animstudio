"""The production command's parts that need no GPU: the lines, the work folder, the app's panel."""

import json

from tests.conftest import needs_ffmpeg

from animstudio.core.schemas import DialogueLine, Scene, Voice, VoiceSample, voice_sample
from animstudio.production import voices
from animstudio.production.run import work_dir


def _project(client, context, lines):
    pid = client.post("/api/projects", json={"title": "Le Bug"}).json()["id"]
    context.repo.replace_scenes(pid, [Scene(project_id=pid, order=i, dialogues=[DialogueLine(character=c, line=t)])
                                      for i, (c, t) in enumerate(lines)])
    return context.repo.get_project(pid)


def test_a_changed_line_loses_its_takes_and_its_choice(client, context, tmp_path):
    p = _project(client, context, [("lena", "Bonjour"), ("lena", "Au revoir")])
    work = tmp_path / "ep"
    assert [x["id"] for x in voices.write_lines(work, p)] == ["s01_0", "s02_0"]
    for line_id in ("s01_0", "s02_0"):
        (work / "voix" / f"{line_id}_1_qwen.wav").write_bytes(b"")
    (work / "voix" / "choix.json").write_text(json.dumps({"s01_0": "s01_0_1_qwen.wav", "s02_0": "s02_0_1_qwen.wav"}))
    p.scenes[1].dialogues[0].line = "À demain"
    voices.write_lines(work, p)
    assert (work / "voix" / "s01_0_1_qwen.wav").exists() and not (work / "voix" / "s02_0_1_qwen.wav").exists()
    assert json.loads((work / "voix" / "choix.json").read_text()) == {"s01_0": "s01_0_1_qwen.wav"}


def test_the_sample_follows_the_emotion_of_the_line():
    v = Voice(samples=[VoiceSample(audio="a.wav", text="a"), VoiceSample(audio="b.wav", text="b", emotions=["angry"])])
    assert voice_sample(v, "angry").audio == "b.wav" and voice_sample(v, "happy").audio == "a.wav"
    assert voice_sample(Voice(), "angry") is None


def test_the_work_folder_is_found_again(client, context):
    p = _project(client, context, [("lena", "Bonjour")])
    p.episode = 6
    work = work_dir(context, p)
    assert work.name == "episode-6-le-bug" and work_dir(context, p) == work


def test_the_panel_shows_nothing_yet_and_refuses_in_simulation(client, context):
    p = _project(client, context, [("lena", "Bonjour")])
    r = client.get(f"/api/projects/{p.id}/production").json()
    assert r["status"] is None and r["work"] is None and "film" in r["steps"]
    assert client.post(f"/api/projects/{p.id}/production", json={}).status_code == 400


@needs_ffmpeg
def test_a_voice_sample_is_added_and_removed_from_the_app(client, tmp_path):
    import subprocess
    wav = tmp_path / "extrait.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=d=1", str(wav)], check=True)
    slug = client.post("/api/characters", json={"name": "Sébastien Lecornu"}).json()["slug"]
    r = client.post(f"/api/characters/{slug}/voice-samples", files={"file": ("extrait.mp3", wav.read_bytes())},
                    data={"text": "Bonjour à tous", "emotions": "angry, excited", "source": "test"})
    assert r.status_code == 200, r.text
    s = r.json()["voice"]["samples"][0]
    assert s["audio"].endswith(".wav") and s["emotions"] == ["angry", "excited"] and s["text"] == "Bonjour à tous"
    assert client.delete(f"/api/characters/{slug}/voice-samples/0").json()["voice"]["samples"] == []


def test_a_replaced_script_is_kept_and_can_come_back(client):
    pid = client.post("/api/projects", json={"title": "Le Bug", "script": "Le bon scénario"}).json()["id"]
    p = client.patch(f"/api/projects/{pid}", json={"script": "Un autre"}).json()
    assert p["script"] == "Un autre" and [v["text"] for v in p["script_history"]] == ["Le bon scénario"]
    p = client.patch(f"/api/projects/{pid}", json={"script": "Le bon scénario"}).json()
    assert p["script"] == "Le bon scénario" and [v["text"] for v in p["script_history"]] == ["Le bon scénario", "Un autre"]


def test_voice_tries_are_refused_in_simulation_and_listed(client):
    slug = client.post("/api/characters", json={"name": "Essai Voix"}).json()["slug"]
    assert client.get(f"/api/characters/{slug}/voice-tries").json() == []
    r = client.post(f"/api/characters/{slug}/voice-tries", json={"text": "Bonjour", "emotion": "happy"})
    assert r.status_code >= 400 and "simulation" in r.text


def test_a_candidate_voice_is_kept_only_when_adopted(client, context):
    import json as _json
    slug = client.post("/api/characters", json={"name": "Candidate Voix"}).json()["slug"]
    folder = context.storage.path(f"library/characters/{slug}/voice/essais")
    folder.mkdir(parents=True)
    (folder / "inventee_1.wav").write_bytes(b"RIFF....WAVE")
    key = f"library/characters/{slug}/voice/essais/inventee_1.wav"
    (folder / "inventee_1.json").write_text(_json.dumps({"audio": key, "text": "Salut", "emotion": "", "sample": "",
        "label": "Voix inventée : warm", "adopt": {"audio": key, "text": "Salut", "source": "inventée"}, "at": "2026-12-11T18:00:00"}))
    assert client.get(f"/api/characters/{slug}").json()["voice"]["samples"] == []       # listened to, not kept yet
    c = client.post(f"/api/characters/{slug}/voice-tries/inventee_1/adopt").json()
    assert [s["text"] for s in c["voice"]["samples"]] == ["Salut"] and not c["voice"]["samples"][0]["emotions"]
    assert [t["kept"] for t in client.get(f"/api/characters/{slug}/voice-tries").json()] == [True]   # shown as kept
    assert client.delete(f"/api/characters/{slug}/voice-tries/inventee_1").json() == []
