"""Step 6: video prompts (native audio or not) and background animation of scenes (mock)."""

import pytest

from animstudio.core.catalog import load_styles
from animstudio.core.schemas import Character, DialogueLine, Project, Scene, Voice
from animstudio.pipeline.animation import video_prompt
from tests.conftest import needs_ffmpeg
from tests.test_scene_images import live  # noqa: F401  (fixture)


def _scene(**kw):
    base = dict(project_id="p", order=2, animation_prompt="Trump storms in, arms wide", camera="static medium shot",
                characters=["trump"],
                sfx="door slam", dialogues=[DialogueLine(character="trump", line="Very small bakery.", emotion="smug")])
    return Scene(**{**base, **kw})


def test_native_audio_prompt_has_lines_language_and_sounds(cfg, root):
    project = Project(slug="t", title="T")
    chars = {"trump": Character(slug="trump", name="Trump", voice=Voice(language="en-US", notes="raspy, slow"))}
    style = load_styles(root)[0]
    prompt, audio = video_prompt(project, _scene(voice_method="native"), chars, style,
                                 cfg.provider("video", "seedance15_pro"))
    assert audio
    assert 'Trump says in English with an American accent (smug, raspy, slow), lips in sync: "Very small bakery."' in prompt
    assert "Sound effects: door slam." in prompt and "No background music." in prompt
    assert prompt.endswith("No subtitles, no captions, no on-screen text.")
    two = _scene(voice_method="native", characters=["lena"], dialogues=[
        DialogueLine(character="trump", line="Ninety days.", emotion="smug"),
        DialogueLine(character="lena", line="Quoi ?", emotion="surprised")])
    chars["lena"] = Character(slug="lena", name="Léna")
    prompt, _ = video_prompt(project, two, chars, style, cfg.provider("video", "seedance15_pro"))
    assert 'First, off-screen, the voice of Trump (not visible) says in English' in prompt
    assert 'Then, Léna says in French (surprised), lips in sync: "Quoi ?"' in prompt
    duo = _scene(voice_method="native", characters=["trump", "lena"])
    prompt, _ = video_prompt(project, duo, chars, style, cfg.provider("video", "seedance15_pro"))
    assert "Léna does not speak: mouth closed, no lip movement." in prompt
    prompt, _ = video_prompt(project, two, chars, style, cfg.provider("video", "wan22_selfhosted"))
    assert "Trump is talking" not in prompt and "Then, Léna is talking (surprised)" in prompt
    calm = _scene(voice_method="native", dialogues=[], sfx="", ambience="oven crackle, street murmur")
    prompt, audio = video_prompt(project, calm, chars, style, cfg.provider("video", "seedance15_pro"))
    assert audio and "Background ambience all along, quieter than the voices: oven crackle, street murmur." in prompt
    prompt, audio = video_prompt(project, _scene(), chars, style, cfg.provider("video", "wan22_selfhosted"))
    assert not audio and "Trump is talking (smug)" in prompt and "Very small" not in prompt and "Sound" not in prompt
    silent = _scene(dialogues=[], sfx="")
    assert video_prompt(project, silent, chars, style, cfg.provider("video", "seedance15_pro"))[1] is False


def _wait_videos(client, pid, timeout=20):
    import time
    end = time.time() + timeout
    while time.time() < end:
        p = client.get(f"/api/projects/{pid}").json()
        if not any(s["video_status"] == "running" for s in p["scenes"]):
            return p
        time.sleep(0.1)
    raise AssertionError("still running")


@needs_ffmpeg
def test_animate_scenes(live, context):
    from PIL import Image

    pid = live.post("/api/projects", json={"title": "Film"}).json()["id"]
    img = context.storage.path(f"projects/{pid}/scenes/a/image_v1.png")
    img.parent.mkdir(parents=True)
    Image.new("RGB", (1080, 1920), (90, 60, 30)).save(img)
    key = context.storage.key_of(img)
    s1 = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=3, image_path=key,
                                       video_provider="ltx25_selfhosted", voice_method="native",
                                       animation_prompt="she looks up", dialogues=[]))
    context.repo.save_scene(Scene(project_id=pid, order=1, duration_s=6, image_path=key, animation_prompt="walks"))
    context.repo.save_scene(Scene(project_id=pid, order=2, duration_s=6, animation_prompt="no image yet"))

    opts = live.get(f"/api/projects/{pid}/videos/options").json()
    assert {m["id"] for m in opts["models"]} == {"wan22_selfhosted", "ltx25_selfhosted"}   # paid ones hidden
    assert opts["estimates"][s1.id]["480p"] == 0                                  # local ComfyUI: free
    prev = live.get(f"/api/projects/{pid}/videos/preview/{s1.id}").json()
    assert prev["prompt"].startswith("she looks up") and prev["clips"] == [3.0]
    assert prev["last_image_supported"]                             # LTX-2.5: first and last frame

    r = live.post(f"/api/projects/{pid}/videos/generate", json={"resolution": "480p"}).json()
    assert r["started"] == 2                                        # the scene without an image is skipped
    p = _wait_videos(live, pid)
    a, b, c = p["scenes"]
    assert a["video_status"] == b["video_status"] == "ready" and c["video_status"] == "draft"
    assert b["video_path"].endswith("video_v1.mp4") and b["versions"][-1]["note"] == "480p"
    assert live.post(f"/api/projects/{pid}/videos/generate", json={"scene_ids": [c["id"]]}).status_code == 400
    assert live.post(f"/api/projects/{pid}/videos/generate", json={"resolution": "1080p"}).status_code == 400
    p = live.put(f"/api/projects/{pid}/videos/scenes/{b['id']}/current", json={"version": 1}).json()
    assert p["scenes"][1]["video_path"].endswith("video_v1.mp4")

    # A scene made with a retired paid model: still listed (greyed) for it, but never generated again
    old_pid = live.post("/api/projects", json={"title": "Ancien"}).json()["id"]
    old = context.repo.save_scene(Scene(project_id=old_pid, order=0, is_hook=True, duration_s=4, image_path=key,
                                        animation_prompt="old", video_provider="seedance15_pro", voice_method="native"))
    models = live.get(f"/api/projects/{old_pid}/videos/options").json()["models"]
    seedance = next(m for m in models if m["id"] == "seedance15_pro")
    assert not seedance["available"] and "retiré" in seedance["reason"]
    assert live.post(f"/api/projects/{old_pid}/videos/generate", json={"scene_ids": [old.id]}).status_code == 503
    assert live.patch(f"/api/projects/{pid}/scenes/{b['id']}", json={"video_provider": "nope"}).status_code == 400
    live.patch(f"/api/projects/{pid}/scenes/{b['id']}", json={"video_prompt_override": "  my own prompt  "})
    prev = live.get(f"/api/projects/{pid}/videos/preview/{b['id']}").json()
    assert prev["prompt"] == "my own prompt" and prev["custom"] and prev["auto_prompt"].startswith("walks")
    live.patch(f"/api/projects/{pid}/scenes/{b['id']}", json={"video_prompt_override": ""})
    assert not live.get(f"/api/projects/{pid}/videos/preview/{b['id']}").json()["custom"]
    assert live.patch(f"/api/projects/{pid}/scenes/{b['id']}", json={"video_validated": True}).json()["scenes"][1]["video_validated"]

    # step 7: zip of the validated clips, in film order, with an SRT and editing notes
    import io
    import zipfile
    live.patch(f"/api/projects/{pid}/scenes/{b['id']}", json={"dialogues": [
        {"character": "lena", "line": "Bonjour !", "emotion": "happy"}, {"character": "lena", "line": "Ça va ?", "emotion": "happy"}]})
    s = live.get(f"/api/projects/{pid}/export/summary").json()
    assert [f["name"] for f in s["files"]] == ["02_scene.mp4"] and s["missing"] == [1, 3]
    assert len(live.get(f"/api/projects/{pid}/export/summary?include_unvalidated=true").json()["files"]) == 2
    assert s["film"] == []
    context.storage.write_bytes(f"projects/{pid}/film/episode_sous_titres.mp4", b"x" * 10)
    film = live.get(f"/api/projects/{pid}/export/summary").json()["film"]
    assert [(f["label"], f["name"], f["url"]) for f in film] == [
        ("avec sous-titres", "film_sous_titres.mp4", f"/media/projects/{pid}/film/episode_sous_titres.mp4")]
    assert live.get(film[0]["url"]).content == b"x" * 10
    r = live.get(f"/api/projects/{pid}/export/clips.zip")
    assert r.status_code == 200 and "film_clips_valides.zip" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert sorted(z.namelist()) == ["clips/02_scene.mp4", "montage.txt", "sous-titres.srt"]
    srt = z.read("sous-titres.srt").decode()
    assert "00:00:00,000 --> 00:00:02,950\nlena : Bonjour !" in srt and "00:00:03,000 --> 00:00:05,950" in srt
    assert "Scènes absentes (pas de vidéo validée) : 1, 3" in z.read("montage.txt").decode()
    assert not list(context.storage.path("tmp/export").glob("*.zip"))


@needs_ffmpeg
def test_chained_scene_starts_on_previous_last_frame(live, context):
    from PIL import Image

    pid = live.post("/api/projects", json={"title": "Plan"}).json()["id"]
    img = context.storage.path(f"projects/{pid}/scenes/a/image_v1.png")
    img.parent.mkdir(parents=True)
    Image.new("RGB", (1080, 1920), (90, 60, 30)).save(img)
    key = context.storage.key_of(img)
    context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=3, image_path=key, animation_prompt="a"))
    s2 = context.repo.save_scene(Scene(project_id=pid, order=1, duration_s=4, use_last_image=True, animation_prompt="b"))
    context.repo.save_scene(Scene(project_id=pid, order=2, duration_s=4, use_last_image=True, animation_prompt="c"))
    lone = context.repo.save_scene(Scene(project_id=pid, order=3, duration_s=4, animation_prompt="no image"))
    r = live.post(f"/api/projects/{pid}/images/generate", json={"provider_id": "qwen_edit_selfhosted"})
    assert [s["id"] for s in r.json()["project"]["scenes"] if s["image_status"] == "running"] == [lone.id]
    p = live.get(f"/api/projects/{pid}").json()
    import time
    while any(s["image_status"] == "running" for s in p["scenes"]):
        time.sleep(0.1)
        p = live.get(f"/api/projects/{pid}").json()

    r = live.post(f"/api/projects/{pid}/videos/generate", json={"resolution": "480p"}).json()
    assert r["started"] == 3                      # chained scenes wait for their predecessor; no image: skipped
    p = _wait_videos(live, pid)
    a, b, c, d = p["scenes"]
    assert all(s["video_status"] == "ready" for s in (a, b, c)), [s["video_error"] for s in p["scenes"]]
    assert b["image_path"].endswith(f"{s2.id}/image_v1.png") and b["versions"][0]["provider"] == "dernière image"
    assert "scène 1" in b["versions"][0]["note"] and c["image_path"]
    # the author takes the last frame as it is (no drift check): animating again keeps it, it is already fresh
    r = live.post(f"/api/projects/{pid}/videos/scenes/{s2.id}/last-frame")
    assert r.status_code == 200, r.text
    b = next(s for s in r.json()["scenes"] if s["id"] == s2.id)
    assert b["image_path"].endswith("image_v2.png") and b["versions"][-1]["note"] == "fin de la vidéo de la scène 1"
    live.post(f"/api/projects/{pid}/videos/generate", json={"resolution": "480p", "scene_ids": [s2.id]})
    p = _wait_videos(live, pid)
    assert next(s for s in p["scenes"] if s["id"] == s2.id)["image_path"].endswith("image_v2.png")
    assert live.post(f"/api/projects/{pid}/videos/scenes/{lone.id}/last-frame").status_code == 400


@needs_ffmpeg
def test_voice_reference_and_unify(live, context):
    from PIL import Image

    live.post("/api/characters", json={"name": "Macron"})
    pid = live.post("/api/projects", json={"title": "Voix"}).json()["id"]
    live.post(f"/api/projects/{pid}/cast", json={"slug": "macron"})
    img = context.storage.path(f"projects/{pid}/scenes/a/image_v1.png")
    img.parent.mkdir(parents=True)
    Image.new("RGB", (1080, 1920), (90, 60, 30)).save(img)
    key = context.storage.key_of(img)
    line = [DialogueLine(character="macron", line="Un excellent exercice.", emotion="happy")]
    a = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=4, image_path=key,
                                      characters=["macron"], dialogues=line, animation_prompt="a",
                                      video_provider="ltx25_selfhosted", voice_method="native"))
    b = context.repo.save_scene(Scene(project_id=pid, order=1, duration_s=4, image_path=key, characters=["macron"],
                                      dialogues=line, animation_prompt="b",
                                      video_provider="ltx25_selfhosted", voice_method="native"))
    live.post(f"/api/projects/{pid}/videos/generate", json={"resolution": "480p"})
    _wait_videos(live, pid)
    base = f"/api/projects/{pid}/voices/scenes"
    assert live.post(f"{base}/{b.id}/unify").status_code == 400               # no reference yet
    r = live.post(f"{base}/{a.id}/reference", json={}).json()
    assert r["character"] == "macron" and r["note"] == "Voix, scène 1"
    assert live.get("/api/characters/macron").json()["voice"]["reference_audio"] == r["reference_audio"]
    assert live.post(f"{base}/{b.id}/unify").status_code == 200
    s = _wait_videos(live, pid)["scenes"][1]
    assert s["video_status"] == "ready" and s["video_path"].endswith("video_v2.mp4"), s["video_error"]
    assert "voix unifiée (réf. Voix, scène 1)" in s["versions"][-1]["note"]


def test_ltx_prompt_is_plain_prose(cfg, root):
    from animstudio.core.config import ProviderConfig
    project = Project(slug="t", title="T")
    chars = {"lena": Character(slug="lena", name="Léna", voice=Voice(notes="warm (Parisian) accent")),
             "macron": Character(slug="macron", name="Macron")}
    style = next(s for s in load_styles(root) if s.id == "peinture_arcane")
    scene = _scene(voice_method="native", characters=["lena", "macron"], sfx="door creak", ambience="night street",
                   animation_prompt="She looks up. Natural movements, no background music. No subtitles.",
                   dialogues=[DialogueLine(character="lena", line='« En 1789… » (lundi)', emotion="happy")])
    pcfg = ProviderConfig(kind="ltx25_comfyui", label="LTX", params={})
    prompt, audio = video_prompt(project, scene, chars, style, pcfg)
    assert audio
    for banned in ('"', "«", "(", "subtitle", "caption", "music", "rim light", "expressive"):
        assert banned not in prompt.lower(), banned
    assert "Léna speaks cheerfully in French, lips moving with the words: En 1789… lundi." in prompt
    assert "Macron keeps quiet, mouth closed." in prompt and "natural, relaxed expressions" in prompt
    assert "Single continuous shot, no cuts." in prompt
    assert prompt.endswith("soft and even on the faces.")


def test_ltx_end_image_is_a_guide_cropped_after_each_stage():
    from animstudio.providers import comfy_graphs as cg
    g = cg.ltx25_end_image(cg.ltx25_i2v("a.jpg", "p", 4, 480, 832, 1, "x"), "b.jpg")
    assert g["13"]["inputs"]["image"] == "b.jpg"
    assert g["16"]["inputs"]["frame_idx"] == -1 and g["23"]["inputs"]["video_latent"] == ["16", 2]
    assert g["25"]["inputs"]["positive"] == ["16", 0] and g["31"]["inputs"]["samples"] == ["17", 2]
    assert g["18"]["inputs"]["positive"] == ["17", 0] and g["33"]["inputs"]["video_latent"] == ["18", 2]
    assert g["35"]["inputs"]["negative"] == ["18", 1] and g["40"]["inputs"]["samples"] == ["19", 2]


def test_ltx_video_lora_on_every_transformer():
    from animstudio.providers import comfy_graphs as cg
    g = cg.ltx25_lora(cg.ltx25_i2v("a.jpg", "p", 4, 480, 832, 1, "x"), "lena.safetensors", 0.8)
    assert g["25"]["inputs"]["model"] == g["35"]["inputs"]["model"] == ["70", 0]
    assert g["70"]["inputs"] == {"model": ["1", 0], "lora_name": "lena.safetensors", "strength_model": 0.8}
    full = cg.ltx25_lora(cg.ltx25_full(cg.ltx25_i2v("a.jpg", "p", 4, 480, 832, 1, "x")), "lena.safetensors")
    # full recipe: dev model (stage 1, behind its guidance nodes) and distilled model (stage 2)
    assert full["61"]["inputs"]["model"] == ["75", 0] and full["75"]["inputs"]["model"] == ["60", 0]
    assert full["25"]["inputs"]["model"] == ["62", 0] and full["35"]["inputs"]["model"] == ["70", 0]


def test_music_mode_lines_are_sung_over_the_song(cfg, root):
    """Music mode: the song's moment is the soundtrack: the line is sung over it, no voice described, no sound
    asked for; a chorus off screen or a line with no lip movement is heard in the song, sung by nobody on screen."""
    from animstudio.core.config import ProviderConfig
    project = Project(slug="t", title="T", mode="musique")
    chars = {"lena": Character(slug="lena", name="Léna", voice=Voice(notes="warm Parisian accent")),
             "macron": Character(slug="macron", name="Macron")}
    style = load_styles(root)[0]
    pcfg = ProviderConfig(kind="ltx25_comfyui", label="LTX", params={})
    scene = _scene(voice_method="native", characters=["lena", "macron"], sfx="door creak", ambience="night street",
                   dialogues=[DialogueLine(character="lena", line="Jamais de la vie !", emotion="angry"),
                              DialogueLine(character="choeur", line="Le prix du pain", emotion="angry")])
    prompt, _ = video_prompt(project, scene, chars, style, pcfg)
    assert "Léna sings angrily in French over the music, lips moving with the sung words: Jamais de la vie !" in prompt
    assert "Le prix du pain" not in prompt and "has a voice" not in prompt and "door creak" not in prompt
    assert "Macron keeps quiet, mouth closed." in prompt and "with natural expressions." in prompt
    off = scene.model_copy(update={"lips_off": True})
    prompt, _ = video_prompt(project, off, chars, style, pcfg)
    assert "sings" not in prompt and "Léna and Macron keep quiet, mouth closed, lips still" in prompt


def test_an_imposed_soundtrack_replaces_the_generated_one_before_the_end_image():
    from animstudio.providers import comfy_graphs as cg
    g = cg.ltx25_end_image(cg.ltx25_imposed_audio(cg.ltx25_i2v("a.jpg", "p", 4, 480, 832, 1, "x"), "s.wav"), "b.jpg")
    assert "22" not in g and g["50"]["inputs"]["audio"] == "s.wav"
    assert g["23"]["inputs"]["audio_latent"] == g["33"]["inputs"]["audio_latent"] == ["53", 0]
    assert g["23"]["inputs"]["video_latent"] == ["16", 2]


@needs_ffmpeg
def test_music_mode_cuts_the_songs_moment_as_long_as_the_video(context):
    import subprocess
    from animstudio.api.animations import _song_moment
    project = Project(slug="t", title="T", mode="musique", music_chosen="proposition_1.flac")
    song = context.storage.path(f"projects/{project.id}/musique/proposition_1.flac")
    song.parent.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=12", str(song)], check=True)
    scene = _scene(project_id=project.id, start_s=4.0, duration_s=3.08)
    context.storage.path(f"projects/{project.id}/scenes/{scene.id}").mkdir(parents=True)
    key, clip_s, pre = _song_moment(context, project, scene, 2)
    # half a second of the song before the shot (Le Boulet scene 5, 17 Dec 2026: the lips set before the shot)
    assert key.endswith("/chanson_v2.wav") and pre == 0.5 and clip_s >= 3.58 and (clip_s * 24 - 1) % 8 == 0
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                          str(context.storage.path(key))], capture_output=True, text=True).stdout
    assert abs(float(out) - clip_s) < 0.03
    assert _song_moment(context, project, scene.model_copy(update={"start_s": 0.2}), 3)[2] == 0.2   # song's start
    assert _song_moment(context, project.model_copy(update={"mode": "dessin_anime"}), scene, 2) is None


@needs_ffmpeg
def test_the_pre_roll_is_cut_off_and_the_song_laid_back_from_the_shots_start(tmp_path):
    import subprocess
    from animstudio.api.animations import _with_sound
    from animstudio.core import media
    video, song = tmp_path / "v.mp4", tmp_path / "song.wav"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=duration=3:size=64x112:rate=24",
                    "-pix_fmt", "yuv420p", str(video)], check=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=10", str(song)], check=True)
    _with_sound(video, song, 4.0, 2.5, 0.5)
    probe = lambda kind: float(subprocess.run(["ffprobe", "-v", "error", "-select_streams", kind, "-show_entries",
                                               "stream=duration", "-of", "csv=p=0", str(video)],
                                              capture_output=True, text=True).stdout.strip())
    assert abs(probe("v:0") - 2.5) < 0.1 and abs(probe("a:0") - 2.5) < 0.1
    # a chained shot starts where its pre-roll's song is: a frame before the end of the previous clip
    assert media.frame_at(video, 2.0, tmp_path / "f.png").is_file()
    assert media.frame_at(video, 9.0, tmp_path / "g.png").is_file()          # past the end: the last frame


def test_the_app_asks_for_the_video_lora_of_a_character_alone(context, monkeypatch):
    from animstudio.api import animations
    from animstudio.core.schemas import Project
    from animstudio.production import episode

    monkeypatch.setattr(episode, "video_lora", lambda c, slug: {"lea": ("lea.safetensors", 1.0)}.get(slug))
    project = context.repo.save_project(Project(title="Clip", slug="clip", style="realiste_film"))
    alone = Scene(project_id=project.id, order=0, duration_s=3, characters=["lea"], video_provider="ltx25_selfhosted",
                  animation_prompt="she sings")
    both = alone.model_copy(update={"characters": ["lea", "baptiste"]})
    assert animations._request(context, project, alone, "720p", {}).loras == [("lea.safetensors", 1.0)]
    assert animations._request(context, project, both, "720p", {}).loras == []


def test_no_background_music_does_not_take_the_motion_away(cfg, root):
    """Clip of 18 Dec 2026, shot 11: the explosion was in the sentence that ended with "no background music"."""
    from animstudio.pipeline.animation import _lips_still, _without
    words = ("subtitle", "caption", "text")
    assert _without("Baptiste jumps into a trench, a huge blast erupting behind him, no background music", words) \
        == "Baptiste jumps into a trench, a huge blast erupting behind him"
    assert _without("She smiles. No music, no subtitles. He nods.", words) == "She smiles. He nods"
    assert _without("The texture of the cloth ripples. A caption appears.", words) == "The texture of the cloth ripples"
    assert _without("She smiles. Soft music plays.", words + ("music",)) == "She smiles"
    assert _without("A stamp slams down, the red '49.3' text vibrates, no background music", words) == "A stamp slams down"
    assert _without("The red 49.3 text vibrates, no background music", words) == "The red 49.3 text vibrates"   # never empty
    assert _lips_still("He leans his upper body forward, his mouth moving expressively as he sings. Léa breathes") \
        == "He leans his upper body forward. Léa breathes"
    assert _lips_still("He runs while speaking, but the lasso flies toward him") == "He runs, but the lasso flies toward him"
