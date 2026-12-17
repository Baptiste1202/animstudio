"""Scenario agent: checks on the agent's answers and the step 1-4 endpoints (mock client)."""

from animstudio.core.catalog import load_mode, load_styles
from animstudio.core.schemas import Bible, CastMember, Character, Location, Project
from animstudio.pipeline import story
from tests.conftest import needs_ffmpeg


def _ctx(root, cast_slugs=("lena", "macron"), speed=1.2, **settings):
    mode = load_mode(root, "dessin_anime")
    mode.video = {**mode.video, "speed": speed}      # independent of the mode file's current setting
    style = load_styles(root)[0]
    # 50 s on screen: 60 s of scenes once the edit plays them x1.2 (mode.video.speed)
    p = Project(slug="t", title="Test", script="Léna vend du pain, le roi arrive.", target_duration_s=50)
    p.settings = p.settings.model_copy(update=settings)
    p.bible = Bible(locations=[Location(name="Boulangerie", description="bakery")])
    cast = [(CastMember(character_id=s, slug=s, character_version=1), Character(slug=s, name=s.title()))
            for s in cast_slugs]
    return story.StoryContext(project=p, mode=mode, style=style, cast=cast)


def _scene(**kw):
    base = dict(summary="s", script_excerpt="", location="Boulangerie", characters=["lena"], duration_s=8,
                image_prompt="img", animation_prompt="anim", camera="static", dialogues=[], sfx="",
                continues_previous=False, ambience="", end_image_prompt="", view="", outfits=[])
    return story.SceneOut(**{**base, **kw})


def test_no_wide_shot_on_a_line(root):
    check = story.check_breakdown(_ctx(root))
    line = [story.DialogueOut(character="lena", line="Bonjour", emotion="happy")]
    scenes = [_scene(duration_s=4), *[_scene() for _ in range(6)], _scene(characters=["macron"])]
    scenes[2] = _scene(dialogues=line, camera="wide shot, slow pan")
    scenes[3] = _scene(dialogues=line, image_prompt="Full-body shot of Léna behind the counter")
    scenes[4] = _scene(camera="wide establishing shot of the bakery")          # no line: allowed
    problems = check(story.BreakdownOut(scenes=scenes, caption="c", hashtags=[]))
    assert [p[:8] for p in problems] == ["scène 3 ", "scène 4 "] and "« wide shot »" in problems[0]


def test_soften_slows_the_camera_and_wakes_the_listeners():
    assert story.soften("Medium shot, fast push-in") == "Medium shot, slow push-in"
    assert story.soften("The camera quickly zooms in, then a whip pan") == "The camera slowly zooms in, then a slow pan"
    assert story.soften("Macron remains still and listens.") == \
        "Macron remains attentive, nodding and blinking naturally and listens."
    assert story.soften("Léna stands motionless") == "Léna stands attentive, nodding and blinking naturally"
    assert story.soften("Léna speaks fast, the camera stays static") == "Léna speaks fast, the camera stays static"


def test_staging_no_jerky_zoom_no_statue_no_jump(root):
    check = story.check_breakdown(_ctx(root))
    scenes = [_scene(duration_s=4), *[_scene() for _ in range(6)], _scene(characters=["macron"])]
    scenes[1] = _scene(camera="Medium shot, fast push-in", animation_prompt="Lena talks, Macron remains still")
    scenes[2] = _scene(characters=["lena", "macron"], image_prompt="Medium shot of Lena and Macron at the counter",
                       end_image_prompt="Close-up of Lena's face, Macron beside her")     # jump to a close-up
    scenes[3] = _scene(characters=["lena", "macron"], image_prompt="Medium shot of Lena and Macron",
                       end_image_prompt="Medium shot of Macron alone")                      # Lena vanishes
    scenes[4] = _scene(characters=["lena", "macron"], image_prompt="Close-up of Lena, Macron behind",
                       end_image_prompt="Close-up of Lena and Macron")                       # same framing: fine
    b = story.BreakdownOut(scenes=scenes, caption="c", hashtags=[])
    problems = check(b)
    assert [p[:8] for p in problems] == ["scène 3 ", "scène 4 "]
    assert "gros plan" in problems[0] and "Lena disparait" in problems[1]
    assert b.scenes[1].camera == "Medium shot, slow push-in" and "remains still" not in b.scenes[1].animation_prompt
    # A chained shot starts on the previous end image
    chained = [_scene(duration_s=4, characters=["lena", "macron"], end_image_prompt="Medium shot, Lena and Macron"),
               _scene(characters=["lena", "macron"], continues_previous=True, image_prompt="",
                      end_image_prompt="Close-up of Macron"), *[_scene() for _ in range(6)]]
    problems = check(story.BreakdownOut(scenes=chained, caption="c", hashtags=[]))
    assert len(problems) == 2 and all(p.startswith("scène 2 ") for p in problems)


def test_breakdown_check_catches_rule_breaks(root):
    ctx = _ctx(root)
    check = story.check_breakdown(ctx)
    good = story.BreakdownOut(scenes=[_scene(duration_s=4), *[_scene() for _ in range(6)],
                                      _scene(characters=["macron"])], caption="c", hashtags=[])
    assert check(good) == []
    bad = story.BreakdownOut(scenes=[
        _scene(duration_s=6),                                                     # hook too long
        _scene(characters=["inconnu"], location="Lune"),                          # not cast, not in bible
        _scene(characters=["lena", "macron"], dialogues=[
            story.DialogueOut(character="trump", line="Hi", emotion="happy"),
            story.DialogueOut(character="lena", line="Bonjour", emotion="happy"),
            story.DialogueOut(character="macron", line="un deux trois quatre cinq six sept huit neuf dix "
                                                      "onze douze treize quatorze quinze seize dix-sept dix-huit "
                                                      "dix-neuf vingt vingt-et-un", emotion="angry")]),
    ], caption="c", hashtags=[])
    problems = " | ".join(check(bad))
    for expected in ("au moins 60 s", "scène 1 : 6 s", "hors casting", "absent de la bible",
                     "3 personnages parlent", "parlent sans être au casting", "mots pour 8 s", "réplique de 21 mots"):
        assert expected in problems, expected
    # A newcomer seen arriving in the previous end image may enter a chained shot
    door = [_scene(duration_s=4, end_image_prompt="pull back, Macron appears in the doorway"),
            _scene(characters=["lena", "macron"], continues_previous=True, image_prompt=""),
            *[_scene() for _ in range(5)], _scene(characters=["macron"])]
    assert check(story.BreakdownOut(scenes=door, caption="", hashtags=[])) == []


def test_every_cast_member_must_appear(root):
    ctx = _ctx(root)
    scenes = [_scene(duration_s=4)] + [_scene() for _ in range(7)]
    problems = story.check_breakdown(ctx)(story.BreakdownOut(scenes=scenes, caption="", hashtags=[]))
    assert problems == ["personnages du casting absents du film : ['macron']"]


def test_hook_line_tolerates_one_extra_word(root):
    ctx = _ctx(root)   # hook of 4 s at most: 10 words, 11 tolerated

    def hooks(line):
        return story.HooksOut(variants=[
            story.HookOut(title="t", opening_image="o", action="a", line=line, speaker="lena",
                          characters=["lena"], why="w") for _ in range(ctx.mode.hook.variants)])
    eleven = "un deux trois quatre cinq six sept huit neuf dix onze"
    assert story.check_hooks(ctx)(hooks(eleven)) == []
    assert "réplique de 12 mots, 10 au plus" in " ".join(story.check_hooks(ctx)(hooks(eleven + " douze")))


def test_no_dialogue_setting(root):
    ctx = _ctx(root, dialogue_density="aucun")
    hooks = story._mock_hooks(ctx)
    assert all(v.line is None for v in hooks.variants) and story.check_hooks(ctx)(hooks) == []
    assert story.check_breakdown(ctx)(story._mock_breakdown(ctx)) == []
    assert "pas de dialogue" in " ".join(story.check_breakdown(ctx)(story.BreakdownOut(
        scenes=[_scene(duration_s=4, dialogues=[story.DialogueOut(character="lena", line="Ah", emotion="x")])]
        + [_scene(characters=["lena", "macron"]) for _ in range(7)], caption="", hashtags=[])))


def test_brief_lists_cast_roles_answers_and_bible(root):
    ctx = _ctx(root)
    ctx.cast[1][0].role = "le roi tyrannique"
    from animstudio.core.schemas import Analysis, Question
    ctx.project.analysis = Analysis(questions=[Question(id="q1", question="La fin ?", answer="Il glisse")])
    text = story.brief(ctx)
    assert "[macron] Macron Rôle dans ce film : le roi tyrannique." in text
    assert "La fin ? → Il glisse" in text and "Lieu « Boulangerie »" in text
    assert "[macron]" in story.breakdown_task(ctx)


def test_story_steps_end_to_end(client):
    for name in ("Léna", "Macron"):
        client.post("/api/characters", json={"name": name})
    pid = client.post("/api/projects", json={"title": "La boulangère", "script": "Court."}).json()["id"]
    assert client.post(f"/api/projects/{pid}/story/analyze", json={}).status_code == 400   # nothing to read
    client.patch(f"/api/projects/{pid}", json={"script": "Léna, boulangère, tient tête au roi qui veut son pain."})
    client.post(f"/api/projects/{pid}/cast", json={"slug": "lena"})
    p = client.post(f"/api/projects/{pid}/cast", json={"slug": "macron", "role": "le roi"}).json()
    assert [m["role"] for m in p["cast"]] == ["", "le roi"]
    p = client.patch(f"/api/projects/{pid}/cast/lena", json={"role": "héroïne"}).json()
    assert p["cast"][0]["role"] == "héroïne"

    est = client.get(f"/api/projects/{pid}/story/estimates").json()
    assert est["estimate_usd"]["breakdown"] == 0                  # local LLM (Ollama): free

    r = client.post(f"/api/projects/{pid}/story/analyze", json={}).json()
    a = r["project"]["analysis"]
    assert r["mock"] and r["cost_usd"] == 0 and r["project"]["current_step"] == 2
    assert {c["cast_slug"] for c in a["characters"]} == {"lena", "macron"} and a["questions"][0]["id"] == "q1"
    p = client.patch(f"/api/projects/{pid}", json={"answers": {"q1": " Un gag "}}).json()
    assert p["analysis"]["questions"][0]["answer"] == "Un gag"

    p = client.post(f"/api/projects/{pid}/story/bible", json={}).json()["project"]
    assert p["bible"]["locations"] and p["current_step"] == 3
    p = client.patch(f"/api/projects/{pid}", json={"bible": {**p["bible"], "mood": "Aube froide"}}).json()
    assert p["bible"]["mood"] == "Aube froide"

    p = client.post(f"/api/projects/{pid}/story/hooks", json={}).json()["project"]
    assert len(p["hook"]["variants"]) == 3
    assert client.put(f"/api/projects/{pid}/story/hooks/chosen", json={"variant_id": "zz"}).status_code == 400
    assert client.put(f"/api/projects/{pid}/story/hooks/chosen", json={"variant_id": "h2"}).json()["hook"]["chosen"] == "h2"
    # back to the scenario's own opening (no variant): the breakdown no longer needs one
    assert client.put(f"/api/projects/{pid}/story/hooks/chosen", json={"variant_id": ""}).json()["hook"]["chosen"] is None

    p = client.post(f"/api/projects/{pid}/story/breakdown", json={}).json()["project"]
    scenes = p["scenes"]
    assert scenes[0]["is_hook"] and sum(s["duration_s"] for s in scenes) >= 15             # the mode aims at 15-25 s (retention analysis, 17 Dec 2026)
    assert {"lena", "macron"} <= {c for s in scenes for c in s["characters"]}
    assert scenes[0]["video_provider"] == "ltx25_selfhosted" and scenes[0]["voice_method"] == "native"
    assert p["caption"] and p["hashtags"]
    assert client.post(f"/api/projects/{pid}/story/breakdown", json={}).status_code == 409    # would replace
    again = client.post(f"/api/projects/{pid}/story/breakdown", json={"replace": True}).json()["project"]
    assert len(again["scenes"]) == len(scenes) and again["scenes"][0]["id"] != scenes[0]["id"]
    sid = again["scenes"][1]["id"]
    p = client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"location": "Intérieur", "validated": True}).json()
    assert p["scenes"][1]["location"] == "Intérieur" and p["scenes"][1]["validated"]


def test_missing_axis_is_filled_not_rejected(root):
    from animstudio.core.schemas import Place, PlaceView

    ctx = _ctx(root)
    ctx.project.bible.locations[0].place = "boulangerie"
    ctx.places = [Place(slug="boulangerie", name="Boulangerie", views=[
        PlaceView(id=v, name=v, plates={ctx.project.style: "p.png"}) for v in ("four", "porte", "comptoir")])]
    scenes = [_scene(duration_s=4, view="porte"), _scene(), *[_scene() for _ in range(5)],
              _scene(view="cave", characters=["macron"])]
    out = story.BreakdownOut(scenes=scenes, caption="", hashtags=[])
    problems = story.check_breakdown(ctx)(out)
    assert [s.view for s in out.scenes[:3]] == ["porte", "porte", "porte"]     # previous axis in the same place
    assert problems == ["scène 8 : axe « cave » inconnu pour Boulangerie (four, porte, comptoir)"]


def test_chained_shots_rules(root):
    ctx = _ctx(root)
    check = story.check_breakdown(ctx)
    scenes = [_scene(duration_s=4), _scene(), _scene(continues_previous=True, image_prompt=""),
              _scene(continues_previous=True, image_prompt=""), *[_scene() for _ in range(3)],
              _scene(characters=["macron"])]
    assert check(story.BreakdownOut(scenes=scenes, caption="", hashtags=[])) == []
    bad = [_scene(duration_s=4, continues_previous=True), _scene(), _scene(continues_previous=True),
           _scene(continues_previous=True), _scene(continues_previous=True),
           _scene(characters=["lena", "macron"], continues_previous=True), _scene(location="Rue", continues_previous=True),
           _scene(image_prompt="")]
    problems = " | ".join(check(story.BreakdownOut(scenes=bad, caption="", hashtags=[])))
    for expected in ("accroche ne peut pas", "plus de 2 scènes enchaînées", "scène 6 enchaînée : ['macron'] ni dans la scène 5",
                     "lieu différent", "scène 8 : prompt d'image vide"):
        assert expected in problems, expected


def test_removing_a_character_rewrites_the_scene_prompts(client, context):
    from animstudio.core.schemas import Scene

    for name in ("Léna", "Macron"):
        client.post("/api/characters", json={"name": name})
    pid = client.post("/api/projects", json={"title": "Pain"}).json()["id"]
    for slug in ("lena", "macron"):
        client.post(f"/api/projects/{pid}/cast", json={"slug": slug})
    s = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=4, characters=["lena", "macron"],
                                      image_prompt="Close-up of Léna holding an hourglass, Macron behind her",
                                      end_image_prompt="", animation_prompt="Léna raises the hourglass, no background music"))
    url = f"/api/projects/{pid}/scenes/{s.id}"
    p = client.patch(url, json={"characters": ["macron"]}).json()            # other screens: prompts left as they are
    assert "Léna" in p["scenes"][0]["image_prompt"]
    p = client.patch(url, json={"characters": ["lena", "macron"]}).json()
    p = client.patch(url, json={"characters": ["macron"], "follow_characters": True}).json()   # Découpage
    sc = p["scenes"][0]
    assert sc["characters"] == ["macron"] and "Macron" in sc["image_prompt"]
    assert not any("Léna" in sc[k] for k in ("image_prompt", "end_image_prompt", "animation_prompt"))
    assert sc["end_image_prompt"] == "" and sc["animation_prompt"].endswith("no background music")
    assert context.llm.calls[-1]["purpose"] == "scene_prompts"
    s2 = context.repo.save_scene(Scene(project_id=pid, order=1, duration_s=4, characters=["macron"],   # unticked earlier
                                       image_prompt="Léna and Macron at the counter", animation_prompt="no background music"))
    sc = client.patch(f"/api/projects/{pid}/scenes/{s2.id}", json={"summary": "x", "characters": ["macron"],
                                                                     "follow_characters": True}).json()["scenes"][1]
    assert "Léna" not in sc["image_prompt"] and "Macron" in sc["image_prompt"]


def test_staging_rules_reach_the_breakdown_and_the_director(root):
    from animstudio.core.schemas import Scene
    from animstudio.pipeline import director
    ctx = _ctx(root)
    rule = ctx.mode.staging.rules[0]
    assert rule in story.brief(ctx)
    s = Scene(project_id=ctx.project.id, order=1, characters=["lena"], image_prompt="Léna from behind")
    assert rule in director.director_request(ctx, s)
    ok = director.DirectionOut(remarks=[], image_prompt="Lena three-quarter view", camera="static",
                               animation_prompt="Lena nods, no background music")
    check = director.check_direction(ctx, s)
    assert check(ok) == []
    assert any("ne nomme pas" in p for p in check(ok.model_copy(update={"image_prompt": "someone"})))
    assert any("n'est pas dans la scène" in p for p in check(ok.model_copy(update={"image_prompt": "Lena and Macron"})))
    assert any("no background music" in p for p in check(ok.model_copy(update={"animation_prompt": "Lena nods"})))


def test_director_proposes_without_saving(client, context):
    pid = client.post("/api/projects", json={"title": "Mise en scène"}).json()["id"]
    p = client.post(f"/api/projects/{pid}/scenes", json={}).json()
    sid = p["scenes"][0]["id"]
    client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"image_prompt": "a bakery", "animation_prompt": "steam rises"})
    r = client.post(f"/api/projects/{pid}/story/direct/{sid}", json={})
    assert r.status_code == 200 and set(r.json()) == {"remarks", "image_prompt", "animation_prompt", "camera", "end_image_prompt"}
    scene = client.get(f"/api/projects/{pid}").json()["scenes"][0]
    assert scene["animation_prompt"] == "steam rises"
    other = client.post("/api/projects", json={"title": "Autre"}).json()["id"]
    assert client.post(f"/api/projects/{other}/story/direct/{sid}", json={}).status_code >= 400


def test_scenes_are_planned_longer_for_the_sped_up_edit(root):
    ctx = _ctx(root)
    assert ctx.speed == 1.2 and ctx.planned_s == 60
    assert "au moins 60 s de scènes" in story.brief(ctx) and "x1.2" in story.brief(ctx)
    plain = _ctx(root, speed=1.0)
    assert plain.planned_s == 50 and "x1" not in story.brief(plain)


def test_bracketed_identifiers_are_accepted(root):
    ctx = _ctx(root)
    hooks = story.HooksOut(variants=[story.HookOut(title="t", opening_image="o", action="a", line="Salut !",
                                                   speaker="[lena]", characters=["[lena]"], why="w")
                                     for _ in range(ctx.mode.hook.variants)])
    problems = story.check_hooks(ctx)(hooks)
    assert not [p for p in problems if "casting" in p] and hooks.variants[0].characters == ["lena"]


def test_identifiers_in_prompts_become_names():
    names = {"emmanuelle-macron-4": "Macron", "lena": "Léna"}
    assert story.unbracket("[lena] behind the counter, [emmanuelle-macron-4] in the doorway, [x]", names) == \
        "Léna behind the counter, Macron in the doorway, x"


def test_director_is_told_the_place_and_axis(root):
    from animstudio.core.schemas import Scene
    from animstudio.pipeline import director
    ctx = _ctx(root)
    scene = Scene(project_id=ctx.project.id, order=3, summary="s", location="Boulangerie")
    text = director.director_request(ctx, scene)
    assert "Lieu : Boulangerie (bakery)" in text and "n'en invente pas d'autre" in text


def test_the_opening_shows_a_politician_not_the_hero(root):
    ctx = _ctx(root)
    ctx.cast[0][1].tags = ["héroïne"]                   # lena
    ctx.cast[1][1].source_images = ["src_01.jpg"]       # macron, imported from photos of the real man
    assert ctx.public_figures == ["macron"] and ctx.heroes == ["lena"]
    assert "[macron]" in story.hooks_task(ctx)

    def hooks(characters, speaker):
        return story.HooksOut(variants=[story.HookOut(title="t", opening_image="o", action="a", line="Salut !",
                                                      speaker=speaker, characters=characters, why="w")
                                        for _ in range(ctx.mode.hook.variants)])
    assert story.check_hooks(ctx)(hooks(["macron", "lena"], "macron")) == []
    problems = " ".join(story.check_hooks(ctx)(hooks(["lena"], "lena")))
    assert "personnalité réelle" in problems and "pas par l'héroïne" in problems


@needs_ffmpeg
def test_music_mode_cuts_one_shot_per_moment_of_the_chosen_song(client, context, monkeypatch):
    import json
    import subprocess
    from animstudio.production import song as song_mod
    # nothing sung again in the silences (Whisper is not run: minutes on a busy processor)
    monkeypatch.setattr(song_mod.clip_check, "transcribe_words", lambda wavs: [{"text": "", "words": []} for _ in wavs])
    for name in ("Léna", "Macron"):
        client.post("/api/characters", json={"name": name})
    pid = client.post("/api/projects", json={"title": "Chanson", "mode": "musique",
                                             "script": "Léna, boulangère, tient tête au roi qui veut son pain."}).json()["id"]
    for slug in ("lena", "macron"):
        client.post(f"/api/projects/{pid}/cast", json={"slug": slug})
    p = client.post(f"/api/projects/{pid}/story/redo", json={}).json()["project"]
    assert p["analysis"] and p["bible"]["locations"] and p["hook"]["variants"] == []    # the song opens the clip
    assert "choisis d'abord la chanson" in client.post(f"/api/projects/{pid}/story/breakdown", json={}).json()["detail"]

    # a version of 12 s: Macron sings 0.4-3 s, a 4 s break, Léna sings 7-9 s, the chorus (Gang, outside the cast:
    # a voice off) 9-11.5 s, the last half second stays with its line
    root = context.storage.path(f"projects/{pid}/musique")
    root.mkdir(parents=True)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=220:duration=12",
                    str(root / "proposition_1.flac")], check=True)
    song = {"title": "t", "tags": "rock, male vocals", "bpm": 120, "sections": [
        {"kind": "couplet", "bars": 2, "lines": [{"singer": "macron", "text": "Ton pain est à moi"}], "picture": "Macron entre"},
        {"kind": "break", "bars": 2, "lines": [], "picture": "le roi renverse les miches"},
        {"kind": "refrain", "bars": 2, "lines": [{"singer": "lena", "text": "Jamais de la vie"},
                                                 {"singer": "Gang", "text": "Le prix du pain"}], "picture": "Léna tient bon"}]}
    (root / "proposition_1.json").write_text(json.dumps({"n": 1, "seconds": 12, "song": song, "lines": [
        {"i": 0, "singer": "macron", "text": "Ton pain est à moi", "start": 0.4, "end": 3.0},
        {"i": 1, "singer": "lena", "text": "Jamais de la vie", "start": 7.0, "end": 9.0},
        {"i": 2, "singer": "Gang", "text": "Le prix du pain", "start": 9.0, "end": 11.5}]}))
    client.put(f"/api/projects/{pid}/music/chosen", json={"name": "proposition_1.flac"})

    heard = client.get(f"/api/projects/{pid}/music/listen").json()
    assert [(m["start"], m["end"], m["sung"], m["kind"]) for m in heard["moments"]] == [
        (0.0, 3.0, True, "couplet"), (3.0, 7.0, False, "break"), (7.0, 9.0, True, "refrain"), (9.0, 12.0, True, "refrain")]
    assert "le roi renverse les miches" in heard["text"]

    r = client.post(f"/api/projects/{pid}/story/breakdown", json={})
    assert r.status_code == 200, r.text
    scenes = r.json()["project"]["scenes"]
    assert [s["duration_s"] for s in scenes] == [3.0, 4.0, 2.0, 3.0]
    assert [[(d["character"], d["line"]) for d in s["dialogues"]] for s in scenes] == [
        [("macron", "Ton pain est à moi")], [], [("lena", "Jamais de la vie")], [("choeur", "Le prix du pain")]]
    assert "macron" in scenes[0]["characters"] and scenes[0]["ambience"] == ""


def test_on_beat_shot_asks_the_video_model_to_move_to_the_beat():
    from animstudio.core.schemas import Scene
    from animstudio.pipeline.animation import on_beat_sentence
    s = Scene(project_id="p", order=0, characters=["lena"], on_beat=True)
    assert "dances to the music" in on_beat_sentence(s, {})
    s2 = s.model_copy(update={"characters": ["lena", "bayrou"]})
    assert "lena and bayrou dance to the music" in on_beat_sentence(s2, {})


def test_a_pause_the_composer_made_gets_the_picture_of_the_solo_it_did_not_play(monkeypatch):
    import numpy as np
    from animstudio.pipeline import listen
    from animstudio.pipeline.music import Song, SongSection, SongLine
    monkeypatch.setattr(listen, "loudness", lambda audio: np.zeros(200))
    song = Song(title="t", tags="rock", bpm=120, sections=[
        SongSection(kind="couplet", bars=2, lines=[SongLine(singer="lena", text="a"), SongLine(singer="gang", text="b")]),
        SongSection(kind="refrain", bars=2, lines=[SongLine(singer="lena", text="c")]),
        SongSection(kind="solo", bars=4, picture="le boulet tournoie")])
    # the composer stops between the couplet and the refrain, and plays no solo at the end
    info = {"seconds": 20.0, "lines": [{"i": 0, "start": 0.0, "end": 2.0}, {"i": 1, "start": 2.0, "end": 4.0},
                                       {"i": 2, "start": 12.0, "end": 20.0}]}
    moments = listen.timeline(song, info, None, {"lena": "Léna"})
    bare = [m for m in moments if not m["sung"]]
    assert bare and all(m["picture"] == "le boulet tournoie" and m["kind"] == "solo" for m in bare)

    from animstudio.pipeline.story import BreakdownOut, sung, CHORUS, _mock_breakdown
    sung_moments = [m for m in moments if m["sung"]]
    assert sung_moments[1]["singer"] == "gang"


def test_a_chorus_line_stays_in_its_shot():
    from animstudio.pipeline.story import BreakdownOut, SceneOut, sung, CHORUS
    shot = dict(summary="s", script_excerpt="", location="l", view="", characters=["lena"], duration_s=1,
                continues_previous=False, image_prompt="i", end_image_prompt="", animation_prompt="a, no background music",
                camera="c", dialogues=[], outfits=[], sfx="x", ambience="y")
    b = BreakdownOut(scenes=[SceneOut(**shot), SceneOut(**shot)], caption="c", hashtags=[])
    sung([{"duration": 2.0, "sung": True, "singer": "gang", "text": "le prix du sacrifice"},
          {"duration": 3.0, "sung": False, "singer": "", "text": ""}], b, ["lena"])
    assert [(d.character, d.line) for d in b.scenes[0].dialogues] == [(CHORUS, "le prix du sacrifice")]
    assert b.scenes[1].dialogues == [] and b.scenes[0].sfx == ""


def test_the_author_cuts_the_song_by_hand(monkeypatch):
    import numpy as np
    from animstudio.pipeline import listen
    monkeypatch.setattr(listen, "loudness", lambda audio: np.zeros(200))
    base = [{"start": 0.0, "end": 3.0, "kind": "couplet", "sung": True, "singer": "lena", "text": "a",
             "lines": [{"singer": "lena", "text": "a"}], "picture": "p1", "part": ""},
            {"start": 3.0, "end": 5.0, "kind": "couplet", "sung": True, "singer": "gang", "text": "b",
             "lines": [{"singer": "gang", "text": "b"}], "picture": "p1", "part": ""},
            {"start": 5.0, "end": 12.0, "kind": "solo", "sung": False, "singer": "", "text": "", "lines": [],
             "picture": "le boulet tournoie", "part": ""}]
    # the two lines merged in one shot, the solo split in two
    moments = listen.recut(base, [0.0, 5.0, 8.5], None)
    assert [(m["start"], m["end"]) for m in moments] == [(0.0, 5.0), (5.0, 8.5), (8.5, 12.0)]
    assert [x["text"] for x in moments[0]["lines"]] == ["a", "b"] and moments[0]["sung"]
    assert not moments[1]["sung"] and moments[2]["picture"] == "le boulet tournoie"
    assert "Léna chante « a » puis gang chante « b »" in listen.describe(moments, {"lena": "Léna"})


def test_a_new_cut_keeps_the_shots_of_the_moments_it_did_not_change():
    from animstudio.api.story import unchanged
    from animstudio.core.schemas import DialogueLine, Scene
    old = [Scene(project_id="p", order=0, start_s=0.0, duration_s=3.0, dialogues=[DialogueLine(character="lena", line="a")]),
           Scene(project_id="p", order=1, start_s=3.0, duration_s=2.0, dialogues=[DialogueLine(character="choeur", line="b")]),
           Scene(project_id="p", order=2, start_s=5.0, duration_s=7.0)]
    moments = [{"start": 0.0, "duration": 3.0, "sung": True, "text": "a", "lines": [{"singer": "lena", "text": "a"}]},
               {"start": 3.0, "duration": 2.0, "sung": True, "text": "b", "lines": [{"singer": "gang", "text": "b"}]},
               {"start": 5.0, "duration": 3.5, "sung": False, "text": "", "lines": []},
               {"start": 8.5, "duration": 3.5, "sung": False, "text": "", "lines": []}]
    kept = unchanged(old, moments)
    assert {i: s.order for i, s in kept.items()} == {0: 0, 1: 1, 2: 2}     # the solo cut in two: its first half
    assert kept[2].duration_s == 3.5                                         # keeps the shot, shortened


def test_no_lip_movement_makes_the_lines_a_voice_off_but_the_dance_stays():
    from types import SimpleNamespace
    from animstudio.core.schemas import DialogueLine, Scene
    from animstudio.pipeline.animation import ltx_prompt
    s = Scene(project_id="p", order=0, characters=["marine"], on_beat=True, lips_off=True, voice_method="native",
              animation_prompt="Marine spins the iron ball", dialogues=[DialogueLine(character="marine", line="Le prix du sacrifice")])
    project = SimpleNamespace(settings=SimpleNamespace(sfx=False))
    style = SimpleNamespace(video_suffix_ltx="")
    text = ltx_prompt(project, s, {}, style, audio=True)
    assert "lips moving" not in text and "the voice of marine is heard" in text
    assert "mouth closed, lips still" in text and "dances to the music" in text


def test_lines_the_composer_sings_again_are_found_in_the_silences(monkeypatch):
    import numpy as np
    from animstudio.pipeline import listen
    from animstudio.pipeline.music import Song, SongSection, SongLine
    monkeypatch.setattr(listen, "loudness", lambda audio: np.zeros(400))
    song = Song(title="t", tags="rock", bpm=120, sections=[
        SongSection(kind="couplet", bars=2, lines=[SongLine(singer="marine", text="C'est ça, le prix du sacrifice !")]),
        SongSection(kind="pré-refrain", bars=2, lines=[SongLine(singer="marine", text="alors j'assume.")]),
        SongSection(kind="refrain", bars=2, lines=[SongLine(singer="Gang", text="C'est ça, le prix du sacrifice !")]),
        SongSection(kind="couplet", bars=2, lines=[SongLine(singer="marine", text="C'est une simple formalité"),
                                                   SongLine(singer="marine", text="administrative.")]),
        SongSection(kind="solo", bars=4, picture="le boulet tournoie")])
    info = {"seconds": 40.0, "lines": [{"i": k, "start": 3.0 * k, "end": 3.0 * k + 3} for k in range(4)]}
    # sung again after a pause: the pre-chorus and the chorus (Whisper splits "j'assume" and "C'est"), then the
    # verse with "administrative" misheard, then Whisper's usual words on the music
    words = [["alors", 18.0, 18.4], ["j", 18.4, 18.5], ["'assume", 18.5, 19.2],
             ["C", 20.0, 20.2], ["'est", 20.2, 20.4], ["ça", 20.4, 20.6], ["le", 20.6, 20.8], ["prix", 20.8, 21.0],
             ["du", 21.0, 21.2], ["sacrifice", 21.2, 22.0], ["C'est", 30.0, 30.3], ["une", 30.3, 30.5],
             ["simple", 30.5, 30.9], ["formalité,", 30.9, 31.6], ["innovative", 31.7, 32.4],
             ["Sous-titres", 36.0, 37.0], ["réalisés", 37.0, 38.0]]
    moments = listen.timeline(song, info, None, {"marine": "Marine"}, words)
    again = [m for m in moments if m.get("again")]
    assert [(m["singer"], [x["text"] for x in m["lines"]]) for m in again] == [
        ("marine", ["alors j'assume."]), ("Gang", ["C'est ça, le prix du sacrifice !"]),
        ("marine", ["C'est une simple formalité", "administrative."])]
    assert any(not m["sung"] and m["picture"] == "le boulet tournoie" for m in moments)
    assert listen.wordless(listen.timeline(song, info, None, {"marine": "Marine"}))[0][0] == 12.0


def test_a_new_cut_loses_nothing_already_made():
    from animstudio.api.story import carry_over, unchanged
    from animstudio.core.schemas import DialogueLine, Scene, Version
    img = lambda n: [Version(n=1, kind="image", path=f"projects/p/scenes/{n}/image_v1.png")]
    old = [Scene(project_id="p", order=0, start_s=0.0, duration_s=2.5, dialogues=[DialogueLine(character="m", line="a")],
                 image_path="projects/p/scenes/s0/image_v1.png", versions=img("s0")),
           Scene(project_id="p", order=1, start_s=2.5, duration_s=4.0, summary="le boulet brille", versions=img("s1"))]
    moments = [{"start": 0.0, "duration": 3.5, "sung": True, "text": "a", "lines": [{"singer": "m", "text": "a"}]},
               {"start": 3.5, "duration": 3.0, "sung": True, "text": "b", "lines": [{"singer": "g", "text": "b"}]}]
    kept = unchanged(old, moments)
    assert list(kept) == [0] and kept[0].duration_s == 3.5 and kept[0].image_path   # longer, image kept
    new = [kept[0], Scene(project_id="p", order=1, start_s=3.5, duration_s=3.0)]
    carry_over(old, new, kept)
    assert [v.path for v in new[1].versions] == ["projects/p/scenes/s1/image_v1.png"]
    assert "le boulet brille" in new[1].staging_note and new[1].image_path is None


def test_the_agent_that_follows_the_story_draws_the_action_underway():
    """Le Boulet scene 8 (17 Dec 2026): prompts rewritten, the image still only held the ball."""
    from animstudio.pipeline import director, story
    assert story.ACTION_POSE in director.FOLLOW_SYSTEM
    assert "tournoyer le boulet" in story.ACTION_POSE


def test_every_agent_that_writes_a_motion_asks_for_explicit_movements():
    """Le Boulet scene 3 (17 Dec 2026): « Marine is singing » gave a still shot; the author wants detailed motion
    prompts with explicit movements, from every agent that writes one."""
    from animstudio.pipeline import director, story
    from animstudio.core.schemas import Scene
    assert "jamais un état vague" in story.MOTION_DETAIL
    assert "{MOTION_DETAIL}" not in story.breakdown_task.__code__.co_consts.__str__()   # formatted, not literal
    assert "une action simple par personnage" not in story.breakdown_task.__code__.co_consts.__str__()
    assert "une animation vague" in director.IMAGE_STAGING_SYSTEM


def test_a_character_keeps_one_costume_through_an_era():
    """17 Dec 2026, a clip through six eras: the shots of one direction of the author wear its first costume."""
    from animstudio.pipeline.story import OutfitOut, same_costumes
    sailor, gaul = "matelot à la proue", "gaulois qui taille un menhir"
    scenes = [_scene(characters=["bap", "lea"], outfits=[OutfitOut(character="[bap]", outfit="navy pea coat"),
                                                          OutfitOut(character="lea", outfit="striped sailor top")]),
              _scene(characters=["bap"], outfits=[OutfitOut(character="bap", outfit="a blue coat")]),
              _scene(characters=["lea"], outfits=[]),
              _scene(characters=["bap"], outfits=[OutfitOut(character="bap", outfit="Gaulish tunic"),
                                                   OutfitOut(character="lea", outfit="not on screen")])]
    moments = [{"direction": sailor}, {"direction": sailor}, {"direction": sailor}, {"direction": gaul}]
    worn = same_costumes(scenes, moments, ["bap", "lea"])
    assert worn == [{"bap": "navy pea coat", "lea": "striped sailor top"}, {"bap": "navy pea coat"},
                    {"lea": "striped sailor top"}, {"bap": "Gaulish tunic"}]
    assert same_costumes(scenes[:2], None, ["bap", "lea"])[1] == {"bap": "a blue coat"}


def test_a_film_outside_the_series_gets_no_series_bible(client):
    from animstudio.api import story as story_api
    pid = client.post("/api/projects", json={"title": "Clip perso"}).json()["id"]
    app = client.app.state.ctx
    assert story_api._context(app, app.repo.get_project(pid)).series.universe       # in the series by default
    p = client.patch(f"/api/projects/{pid}", json={"settings": {"in_series": False}}).json()
    assert p["settings"]["in_series"] is False
    c = story_api._context(app, app.repo.get_project(pid))
    assert not c.series.universe and "## La série" not in story.brief(c)


def test_the_music_breakdown_asks_for_the_loop_only_when_the_project_loops(root):
    moments = [{"start": 0.0, "end": 4.0, "duration": 4.0, "sung": False, "singer": "", "text": "", "kind": "intro",
                "picture": "", "part": "", "energy": "", "lines": []}]
    looping = story.music_breakdown_task(_ctx(root, loop=True), moments, "x")
    once = story.music_breakdown_task(_ctx(root, loop=False), moments, "x")
    assert "tourne en boucle" in looping and "tourne en boucle" not in once and "outfits" in once


def test_the_breakdown_sees_the_wardrobe(root):
    from animstudio.core.schemas import Outfit
    c = _ctx(root)
    m, ch = c.cast[0]
    c.cast[0] = (m, ch.model_copy(update={"wardrobe": [Outfit(name="poilu", description="horizon-blue greatcoat")]}))
    assert "Garde-robe" in story.brief(c) and "« poilu » (horizon-blue greatcoat)" in story.brief(c)
