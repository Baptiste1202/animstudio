"""Step 5: references, prompt and background generation of scene start images (mock)."""

import time

import pytest
from fastapi.testclient import TestClient

from animstudio.core.catalog import load_styles
from animstudio.core.schemas import Bible, Character, Location, Project, Scene
from animstudio.main import create_app
from animstudio.pipeline.scene_images import SceneAssets, build_prompt, pick_end_references, pick_references


def _assets(root, n_board=2):
    lena = Character(slug="lena", name="Léna", outfit="flour-dusted apron")
    king = Character(slug="macron", name="Macron")
    return SceneAssets(characters={"lena": (lena, ["l1", "l2", "l3"]), "macron": (king, ["m1", "m2"])},
                       place_images={"boulangerie": ["p1", "p2", "p3"]},
                       board=[f"s{i}" for i in range(n_board)], style=load_styles(root)[0])


def _project_scene():
    p = Project(slug="t", title="T", bible=Bible(locations=[Location(name="Boulangerie", description="small bakery",
                                                                     place="boulangerie")]))
    return p, Scene(project_id=p.id, order=1, characters=["lena", "macron"], location="boulangerie",
                    image_prompt="Léna faces the king across the counter")


def test_style_examples_only_for_scenes_without_characters(root):
    p, sc = _project_scene()
    assets = _assets(root, n_board=3)
    assert pick_references(p, sc, assets, 14).keys == ["l1", "l2", "l3", "m1", "m2", "p1", "p2"]   # no style example
    sc.characters = []                                          # nobody drawn: the board shows the style
    assert pick_references(p, sc, assets, 14).keys == ["p1", "p2", "s0", "s1"]
    sc.characters = ["lena"]                                    # alone: more views of her
    assert pick_references(p, sc, assets, 14).keys[:3] == ["l1", "l2", "l3"]


def test_references_order_and_trimming(root):
    p, sc = _project_scene()
    assert pick_references(p, sc, _assets(root), 14).keys == ["l1", "l2", "l3", "m1", "m2", "p1", "p2"]
    assert pick_references(p, sc, _assets(root), 5).keys == ["l1", "l2", "m1", "m2", "p1"]  # place trimmed first
    assert pick_references(p, sc, _assets(root), 3).keys == ["l1", "m1", "p1"]          # faces first, then the place


def test_characters_share_every_slot(root):
    """Several characters (no LoRA then): each one gets an equal share of the model's slots."""
    p, sc = _project_scene()
    assets = _assets(root)
    assets.characters = {"lena": (assets.characters["lena"][0], [f"l{i}" for i in range(1, 9)]),
                         "macron": (assets.characters["macron"][0], [f"m{i}" for i in range(1, 9)])}
    keys = pick_references(p, sc, assets, 10).keys
    assert keys.count("p1") == 1 and sum(k[0] == "l" for k in keys) == 4 and sum(k[0] == "m" for k in keys) == 4
    sc.characters = ["lena", "macron", "lena2"]
    assets.characters["lena2"] = (Character(slug="lena2", name="Zoé"), [f"z{i}" for i in range(1, 9)])
    keys = pick_references(p, sc, assets, 10).keys
    assert [sum(k[0] == c for k in keys) for c in "lmz"] == [3, 3, 3] and "p1" in keys


def test_small_limit_keeps_a_finished_frame(root):
    """Qwen takes 3 references: a lone character must still get a finished frame of the film (it sets
    the art style and the proportions), not only their face."""
    p, sc = _project_scene()
    sc.characters = ["lena"]
    assets = _assets(root)
    assets.characters["lena"] = (assets.characters["lena"][0], ["l1", "frame1", "frame2", "l2"])
    assets.frames = {"frame1", "frame2"}
    assert pick_references(p, sc, assets, 3).keys == ["l1", "frame1", "p1"]
    sc.characters = ["lena", "macron"]                          # two characters: both faces, and the place
    assert pick_references(p, sc, assets, 3).keys == ["l1", "m1", "p1"]      # (else each shot invents a room)


def test_finished_frames_lead_and_set_the_style(root):
    p, sc = _project_scene()
    sc.characters = ["macron", "lena"]
    assets = _assets(root)
    assets.characters["lena"] = (assets.characters["lena"][0], ["l1", "frame", "l2"])
    assets.frames = {"frame"}
    refs = pick_references(p, sc, assets, 14)
    assert refs.keys[:2] == ["l1", "frame"]                     # Léna (finished frame) before Macron (sheets)
    prompt = build_prompt(p, sc, assets, refs)
    assert "Image 2 is a finished frame of this film: it sets the art style" in prompt
    assert "never as a caricature" in prompt


def test_prompt_names_each_reference(root):
    p, sc = _project_scene()
    assets = _assets(root)
    prompt = build_prompt(p, sc, assets, pick_references(p, sc, assets, 14))
    assert "images 1, 2 and 3 show Léna; images 4 and 5 show Macron" in prompt
    assert "Images 6 and 7 show the place" in prompt and "not as a fixed backdrop" in prompt
    assert "examples of the art style" not in prompt
    assert prompt.index("Art style: every reference image") < prompt.index("Léna faces the king") and "Setting: small bakery." in prompt
    assert "Léna wears: flour-dusted apron." in prompt and prompt.startswith("Vertical 9:16 frame")


@pytest.fixture
def live(context):
    with TestClient(create_app(context)) as c:      # one event loop: background tasks keep running
        yield c


def _wait(client, pid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        p = client.get(f"/api/projects/{pid}").json()
        if not any(s["image_status"] == "running" for s in p["scenes"]):
            return p
        time.sleep(0.1)
    raise AssertionError("still running")


def test_generate_versions_and_current(live, context):
    live.post("/api/characters", json={"name": "Léna"})
    live.post("/api/characters/lena/images", files=[("files", ("a.png", b"\x89PNG", "image/png"))])
    pid = live.post("/api/projects", json={"title": "Film", "script": "Léna pétrit la pâte toute la nuit."}).json()["id"]
    live.post(f"/api/projects/{pid}/cast", json={"slug": "lena"})
    s1 = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=4, characters=["lena"],
                                       image_prompt="close-up of Léna kneading dough"))
    context.repo.save_scene(Scene(project_id=pid, order=1, duration_s=6, image_prompt="empty street"))

    opts = live.get(f"/api/projects/{pid}/images/options").json()
    assert opts["default_model"] == "flux3_klein_draft" and opts["final_model"] == "flux3_klein_local" and {q["id"] for q in opts["qualities"]} == {"hd", "2k"}
    prev = live.get(f"/api/projects/{pid}/images/preview/{s1.id}").json()
    assert prev["references"][0]["label"] == "Léna" and "kneading" in prev["prompt"]
    assert prev["max_refs"] == 10 and prev["characters"] == ["Léna"] and prev["characters_without_reference"] == []
    assert prev["named_not_ticked"] == []
    s1.characters = []                                   # Léna unticked, but the prompt still names her
    context.repo.save_scene(s1)
    assert live.get(f"/api/projects/{pid}/images/preview/{s1.id}").json()["named_not_ticked"] == ["Léna"]
    s1.characters = ["lena"]
    context.repo.save_scene(s1)

    r = live.post(f"/api/projects/{pid}/images/generate", json={}).json()
    assert r["started"] == 2
    p = _wait(live, pid)
    hook, street = p["scenes"]
    assert hook["image_status"] == "ready" and hook["image_path"].endswith("image_v1.png")
    assert street["image_status"] == "failed" and "aucune image de référence" in street["image_error"]
    assert live.get(f"/media/{hook['image_path']}").status_code == 200

    assert live.post(f"/api/projects/{pid}/images/generate", json={"scene_ids": [s1.id]}).status_code == 200
    hook = _wait(live, pid)["scenes"][0]
    assert hook["image_path"].endswith("image_v2.png") and len(hook["versions"]) == 2
    hook = live.put(f"/api/projects/{pid}/images/scenes/{s1.id}/current", json={"version": 1}).json()["scenes"][0]
    assert hook["image_path"].endswith("image_v1.png")
    assert live.put(f"/api/projects/{pid}/images/scenes/{s1.id}/current", json={"version": 9}).status_code == 400
    street_id = p["scenes"][1]["id"]
    street = live.put(f"/api/projects/{pid}/images/scenes/{street_id}/copy",
                      json={"source_scene_id": s1.id}).json()["scenes"][1]
    assert street["image_status"] == "ready" and street["image_path"].endswith(f"{street_id}/image_v1.png")
    assert street["versions"][0]["note"] == "copiée de la scène 1" and street["versions"][0]["cost_usd"] == 0
    assert live.get(f"/media/{street['image_path']}").content == live.get(f"/media/{hook['image_path']}").content
    assert live.put(f"/api/projects/{pid}/images/scenes/{s1.id}/copy",
                    json={"source_scene_id": s1.id}).status_code == 400
    r = live.post(f"/api/projects/{pid}/images/scenes/{s1.id}/to-board").json()
    assert r["name"] in [b["name"] for b in next(s for s in live.get("/api/styles").json() if s["id"] == r["style"])["board"]]
    up = live.post(f"/api/projects/{pid}/images/scenes/{street_id}/upload",
                   files={"file": ("mine.jpg", b"\xff\xd8mine", "image/jpeg")}).json()["scenes"][1]
    assert up["image_path"].endswith("image_v2.jpg") and up["versions"][-1]["note"] == "importée (mine.jpg)"
    assert live.get(f"/media/{up['image_path']}").content == b"\xff\xd8mine"
    assert live.post(f"/api/projects/{pid}/images/scenes/{street_id}/upload",
                     files={"file": ("x.gif", b"GIF", "image/gif")}).status_code == 400
    costs = live.get(f"/api/costs?project_id={pid}").json()["entries"]
    assert [e["step"] for e in costs] == ["image:scene", "image:scene"]


def test_running_scenes_reset_on_restart(context):
    pid = context.repo.save_project(Project(slug="x", title="X")).id
    context.repo.save_scene(Scene(project_id=pid, order=0, image_status="running"))
    assert context.repo.reset_running() == 1
    assert context.repo.list_scenes(pid)[0].image_error.startswith("interrompu")


def test_hidden_paid_model_is_refused(live, context):
    pid = live.post("/api/projects", json={"title": "Petit budget"}).json()["id"]
    live.patch(f"/api/projects/{pid}", json={"budget_usd": 0.01})
    context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=4, image_prompt="x"))
    assert live.post(f"/api/projects/{pid}/images/generate", json={}).status_code == 200   # local model: free
    _wait(live, pid)
    paid = {"provider_id": "nano_banana_pro_edit", "confirmed": True}
    assert live.post(f"/api/projects/{pid}/images/generate", json=paid).status_code == 503


def test_end_image_references_start_frame_and_named_characters(root):
    p, sc = _project_scene()
    sc.characters, sc.image_path = ["lena"], "start.png"
    sc.end_image_prompt = "close on the window: through the glass we see Macron, smug"
    end, refs = pick_end_references(p, sc, _assets(root), 10)
    assert end.characters == ["macron"] and refs.keys[0] == "start.png" and refs.roles[0] == "start"
    assert "m1" in refs.keys and len(refs.keys) <= 10
    prompt = build_prompt(p, end, _assets(root), refs)
    assert "Image 1 shows the first frame of this same shot; draw its last frame" in prompt
    assert "through the glass we see Macron" in prompt and "Léna faces" not in prompt
    p.bible.locations.append(Location(name="Rue", description="dark street", place="rue"))
    assets = _assets(root)
    assets.place_images["rue"] = ["r1"]
    sc.end_location = "Rue"
    end, refs = pick_end_references(p, sc, assets, 10)
    assert "r1" in refs.keys and "p1" not in refs.keys
    assert "Setting: dark street." in build_prompt(p, end, assets, refs)


def _wait_end(client, pid, timeout=10):
    end = time.time() + timeout
    while time.time() < end:
        p = client.get(f"/api/projects/{pid}").json()
        if not any(s["end_image_status"] == "running" for s in p["scenes"]):
            return p
        time.sleep(0.1)
    raise AssertionError("still running")


def test_end_image_generate_upload_and_remove(live, context):
    live.post("/api/characters", json={"name": "Léna"})
    live.post("/api/characters/lena/images", files=[("files", ("a.png", b"\x89PNG", "image/png"))])
    pid = live.post("/api/projects", json={"title": "Fin"}).json()["id"]
    live.post(f"/api/projects/{pid}/cast", json={"slug": "lena"})
    s = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=4, characters=["lena"],
                                      image_prompt="crowd at the gates"))
    base = f"/api/projects/{pid}/images"
    assert live.post(f"{base}/generate", json={"target": "end", "scene_ids": [s.id]}).status_code == 400   # no prompt
    assert live.post(f"{base}/generate", json={"target": "end"}).status_code == 400                        # no scenes
    live.patch(f"/api/projects/{pid}/scenes/{s.id}", json={"end_image_prompt": "zoom on a window, Léna inside"})
    prev = live.get(f"{base}/preview/{s.id}?target=end").json()
    assert "zoom on a window" in prev["prompt"]
    r = live.post(f"{base}/generate", json={"target": "end", "scene_ids": [s.id]}).json()
    assert r["started"] == 1
    sc = _wait_end(live, pid)["scenes"][0]
    assert sc["end_image_status"] == "ready" and sc["end_image_path"].endswith("end_image_v1.png")
    assert sc["image_path"] is None and sc["versions"][-1]["kind"] == "end_image"
    sc = live.post(f"{base}/scenes/{s.id}/upload?target=end",
                   files={"file": ("mine.jpg", b"\xff\xd8end", "image/jpeg")}).json()["scenes"][0]
    assert sc["end_image_path"].endswith("end_image_v2.jpg") and sc["image_path"] is None
    sc = live.put(f"{base}/scenes/{s.id}/current", json={"version": 1, "target": "end"}).json()["scenes"][0]
    assert sc["end_image_path"].endswith("end_image_v1.png")
    sc = live.delete(f"{base}/scenes/{s.id}/end").json()["scenes"][0]
    assert sc["end_image_path"] is None and len([v for v in sc["versions"] if v["kind"] == "end_image"]) == 2


def test_batch_also_draws_requested_end_images_after_their_start(live, context):
    live.post("/api/characters", json={"name": "Léna"})
    live.post("/api/characters/lena/images", files=[("files", ("a.png", bytes([137]) + b"PNG", "image/png"))])
    pid = live.post("/api/projects", json={"title": "Lot"}).json()["id"]
    live.post(f"/api/projects/{pid}/cast", json={"slug": "lena"})
    a = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=4, characters=["lena"],
                                      image_prompt="crowd", end_image_prompt="window, Léna inside"))
    context.repo.save_scene(Scene(project_id=pid, order=1, duration_s=4, characters=["lena"], image_prompt="street"))
    r = live.post(f"/api/projects/{pid}/images/generate", json={}).json()
    assert r["started"] == 3 and r["end_images"] == 1
    p = _wait_end(live, pid)
    p = _wait(live, pid)
    first = p["scenes"][0]
    assert first["image_path"] and first["end_image_path"].endswith("end_image_v1.png")
    end_prompt = next(v["prompt"] for v in first["versions"] if v["kind"] == "end_image")
    assert "Image 1 shows the first frame of this same shot" in end_prompt and a.id


def test_board_images_showing_characters_are_not_style_examples(live, context):
    live.post("/api/characters", json={"name": "Léna"})
    live.post("/api/characters/lena/images", files=[("files", ("a.png", bytes([137]) + b"PNG", "image/png"))])
    pid = live.post("/api/projects", json={"title": "Planche"}).json()["id"]
    live.post(f"/api/projects/{pid}/cast", json={"slug": "lena"})
    style = live.get(f"/api/projects/{pid}").json()["style"]
    for name, data in (("scene.png", b"scene"), ("decor.png", b"decor")):
        live.post(f"/api/styles/{style}/images", files=[("files", (name, data, "image/png"))])
    board = next(s for s in live.get("/api/styles").json() if s["id"] == style)["board"]
    live.put(f"/api/styles/{style}/images/{board[0]['name']}/characters", json={"characters": ["lena"]})
    s = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, characters=["lena"], image_prompt="x"))
    prev = live.get(f"/api/projects/{pid}/images/preview/{s.id}").json()
    assert not [r for r in prev["references"] if r["role"] == "style"]     # a character is drawn: no examples
    assert "model sheet" in prev["prompt"] and "Draw no other person" in prev["prompt"]
    empty = context.repo.save_scene(Scene(project_id=pid, order=1, image_prompt="empty street"))
    prev = live.get(f"/api/projects/{pid}/images/preview/{empty.id}").json()
    assert [r["url"] for r in prev["references"] if r["role"] == "style"] == [board[1]["url"]]


def test_board_image_of_one_character_alone_becomes_their_reference(live, context):
    live.post("/api/characters", json={"name": "Léna", "description": "angular face, black hair"})
    live.post("/api/characters/lena/images", files=[("files", ("a.png", b"portrait", "image/png")),
                                                    ("files", ("b.png", b"sheet", "image/png"))])
    pid = live.post("/api/projects", json={"title": "Solo"}).json()["id"]
    live.post(f"/api/projects/{pid}/cast", json={"slug": "lena"})
    style = live.get(f"/api/projects/{pid}").json()["style"]
    live.post(f"/api/styles/{style}/images", files=[("files", ("s.png", b"lena in a scene", "image/png"))])
    name = next(s for s in live.get("/api/styles").json() if s["id"] == style)["board"][0]["name"]
    live.put(f"/api/styles/{style}/images/{name}/characters", json={"characters": ["lena"]})
    s = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, characters=["lena"], image_prompt="x"))
    prev = live.get(f"/api/projects/{pid}/images/preview/{s.id}").json()
    refs = [(r["role"], r["label"], r["url"].rsplit("/", 1)[-1]) for r in prev["references"]]
    assert refs[:3] == [("character", "Léna", "ref_01.png"), ("character", "Léna", name), ("character", "Léna", "ref_02.png")]
    assert "Léna looks like this (as in the references, face first): angular face, black hair." in prev["prompt"]


def test_end_image_of_a_chained_scene_starts_from_the_previous_image(root):
    p, sc = _project_scene()
    sc.characters, sc.image_path, sc.use_last_image = ["lena"], "stale.png", True
    sc.end_image_prompt = "close-up of Léna behind the counter"
    _, refs = pick_end_references(p, sc, _assets(root), 10, start_key="previous.png")
    assert refs.keys[0] == "previous.png" and "stale.png" not in refs.keys


def _crowd(root, plate=True):
    names = ["Léna", "Macron", "Marine", "Jean-Luc", "Jordan"]
    chars = {n.lower(): (Character(slug=n.lower(), name=n), [f"{n}_1", f"{n}_2", f"{n}_3"]) for n in names}
    assets = SceneAssets(characters=chars, place_images={"boulangerie": ["p1", "p2"]}, board=["s1"],
                         style=load_styles(root)[0],
                         plates={"boulangerie": {"four": ("plate_a", "facing the oven"),
                                                 "porte": ("plate_b", "toward the door")}} if plate else {})
    p, sc = _project_scene()
    return p, sc.model_copy(update={"characters": list(chars)}), assets


def test_plate_comes_first_and_replaces_the_place_images(root):
    p, sc, assets = _crowd(root)
    refs = pick_references(p, sc, assets, max_refs=10)
    assert refs.keys[0] == "plate_a" and refs.roles[0] == "plate" and len(refs.keys) == 10
    assert "p1" not in refs.keys and refs.roles.count("character") == 9
    prompt = build_prompt(p, sc, assets, refs)
    assert "Image 1 shows the empty set of this film" in prompt and "The framing is free" in prompt
    assert "Setting:" not in prompt


def test_crowded_scene_keeps_a_place_slot(root):
    p, sc, assets = _crowd(root, plate=False)
    refs = pick_references(p, sc, assets, max_refs=6)
    assert refs.roles.count("place") == 1 and refs.roles.count("character") == 5


def test_scene_axis_picks_its_plate(root):
    p, sc, assets = _crowd(root)
    assert pick_references(p, sc, assets, 10).keys[0] == "plate_a"           # no axis: the first one
    sc.view = "porte"                                                          # reverse shot
    refs = pick_references(p, sc, assets, 10)
    assert refs.keys[0] == "plate_b" and "toward the door" in build_prompt(p, sc, assets, refs)
    sc.view = "unknown"
    assert pick_references(p, sc, assets, 10).keys[0] == "plate_a"


def test_place_views_with_plates(client):
    slug = client.post("/api/places", json={"name": "Boulangerie"}).json()["slug"]
    client.post(f"/api/places/{slug}/images", files=[("files", ("a.png", b"\x89PNG", "image/png"))])
    views = [{"id": "", "name": "Face au four", "plates": {"realiste_1789": "img_01.png"}},
             {"id": "porte", "name": "Vers la porte"}, {"id": "porte", "name": "Encore la porte"}]
    pl = client.put(f"/api/places/{slug}/views", json=views).json()
    assert [v["id"] for v in pl["views"]] == ["face-au-four", "porte", "porte-2"]
    assert pl["views"][0]["plates"] == {"realiste_1789": "img_01.png"}
    bad = [{"id": "x", "name": "x", "plates": {"anime": "absent.png"}}]
    assert client.put(f"/api/places/{slug}/views", json=bad).status_code == 404
    assert client.delete(f"/api/places/{slug}/images/img_01.png").json()["views"][0]["plates"] == {}


def test_a_speaking_character_is_drawn_mid_sentence(root):
    from animstudio.core.schemas import DialogueLine
    p, sc = _project_scene()
    assets = _assets(root)
    assert "mid-sentence" not in build_prompt(p, sc, assets, pick_references(p, sc, assets, 14))
    sc.dialogues = [DialogueLine(character="macron", line="Bonjour !"), DialogueLine(character="narrateur", line="…")]
    prompt = build_prompt(p, sc, assets, pick_references(p, sc, assets, 14))
    assert "Macron is caught mid-sentence, speaking: lips slightly parted" in prompt


def test_a_costume_for_one_shot_replaces_the_characters_own(root):
    p, sc = _project_scene()
    assets = _assets(root)
    own = assets.characters["macron"][0].outfit.strip().rstrip(".")
    sc.outfits = {"macron": "a refined bourgeois coat with an oversized white cravat"}
    prompt = build_prompt(p, sc, assets, pick_references(p, sc, assets, 14))
    assert "Macron wears: a refined bourgeois coat with an oversized white cravat." in prompt
    assert "does not wear the outfit of their reference images" in prompt
    assert not own or own not in prompt


def test_an_image_is_retouched_with_the_authors_words(live, context):
    """Le Boulet, 17 Dec 2026: « mets Marine à la place de ce monsieur … on garde tout », « l'ÉNORME boulet comme
    dans la scène 1 »: the start image changed where the author says, with the characters' references and another
    scene's image; the old one stays in the versions."""
    live.post("/api/characters", json={"name": "Léna"})
    live.post("/api/characters/lena/images", files=[("files", ("a.png", b"\x89PNG", "image/png"))])
    pid = live.post("/api/projects", json={"title": "Film", "script": "Léna pétrit la pâte toute la nuit."}).json()["id"]
    live.post(f"/api/projects/{pid}/cast", json={"slug": "lena"})
    s1 = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=4, characters=["lena"],
                                       image_prompt="close-up of Léna kneading dough"))
    s2 = context.repo.save_scene(Scene(project_id=pid, order=1, duration_s=4, characters=[], image_prompt="a man"))
    live.post(f"/api/projects/{pid}/images/generate", json={})
    _wait(live, pid)
    live.put(f"/api/projects/{pid}/images/scenes/{s2.id}/copy", json={"source_scene_id": s1.id})   # the man's image
    url = f"/api/projects/{pid}/images/scenes/{s2.id}/retouch"
    assert live.post(url, json={"instruction": " "}).status_code == 400
    assert live.post(url, json={"instruction": "x", "scene_ref": 9}).status_code == 400
    r = live.post(url, json={"instruction": "remplace l'homme par Léna, courbée comme lui", "characters": ["lena"],
                             "scene_ref": 1})
    assert r.status_code == 200
    s = _wait(live, pid)["scenes"][1]
    assert s["image_status"] == "ready" and not s["image_error"] and s["image_path"].endswith("image_v2.png")
    assert s["versions"][-1]["note"] == "retouchée : remplace l'homme par Léna, courbée comme lui"
    assert context.llm.calls[-1]["purpose"] == "retouch_image"


def test_a_shot_in_a_costume_of_the_wardrobe_sends_its_image_after_the_photos(root):
    from animstudio.core.schemas import Outfit
    p, sc = _project_scene()
    assets = _assets(root)
    lena = assets.characters["lena"][0].model_copy(update={"wardrobe": [
        Outfit(name="Gauloise", description="green wool dress, checked cloak", images={"x": ["out_01.png"]})]})
    assets.characters["lena"] = (lena, ["l1", "l2", "l3"])
    assets.costumes = {"lena": {"gauloise": ["c1"]}}
    plain = pick_references(p, sc, assets, 14)
    assert "c1" not in plain.keys and "costume" not in plain.roles
    dressed = sc.model_copy(update={"outfits": {"lena": "gauloise"}})
    refs = pick_references(p, dressed, assets, 14)
    # 18 Dec 2026: the photos first (the costume image's face is the image model's), the costume after them
    assert refs.keys[:3] == ["l1", "l2", "l3"] and refs.keys[3] == "c1" and refs.roles[3] == "costume"
    prompt = build_prompt(p, dressed, assets, refs)
    assert "Image 4 shows the costume Léna wears in this shot" in prompt and "never the face" in prompt
    assert "images 1, 2 and 3 show Léna" in prompt and "green wool dress, checked cloak" in prompt
    # a costume written out (not one of the wardrobe) stays text
    text = sc.model_copy(update={"outfits": {"lena": "a red dress"}})
    assert "c1" not in pick_references(p, text, assets, 14).keys
    assert "Léna wears: a red dress" in build_prompt(p, text, assets, pick_references(p, text, assets, 14))


def test_a_character_alone_sends_six_photos_and_their_costume(root):
    """18 Dec 2026, Léa unrecognizable: alone in a shot, a character's face gets six photos, and the costume
    image comes on top of them, last."""
    from animstudio.core.schemas import Outfit
    p, sc = _project_scene()
    assets = _assets(root)
    lena = assets.characters["lena"][0].model_copy(update={"wardrobe": [
        Outfit(name="Gauloise", description="green wool dress", images={"x": ["out_01.png"]})]})
    assets.characters["lena"] = (lena, [f"l{i}" for i in range(1, 9)])
    assets.costumes = {"lena": {"gauloise": ["c1"]}}
    alone = sc.model_copy(update={"characters": ["lena"], "outfits": {"lena": "gauloise"}})
    refs = pick_references(p, alone, assets, 10)
    faces = [k for k, r in zip(refs.keys, refs.roles) if r == "character"]
    assert faces == ["l1", "l2", "l3", "l4", "l5", "l6"] and refs.keys.index("c1") > refs.keys.index("l6")


def test_the_references_are_sent_small():
    """18 Dec 2026: nine references at 1 MP took 13 to 20 min an image; at 0.4 MP each, the attention is far lighter."""
    from animstudio.providers import comfy_graphs
    g = comfy_graphs.flux3_edit(["a.jpg", "b.jpg"], "p", 768, 1344, 1, "t", ref_mp=0.4)
    assert g["7"]["inputs"]["resolution.megapixels"] == 0.4
    assert comfy_graphs.flux3_edit(["a.jpg"], "p", 768, 1344, 1, "t")["7"]["inputs"]["resolution.megapixels"] == 1.0
