"""Style video LoRA (belongs to the style, not editable from the app), stacked LoRAs in the LTX graph, and the
plates redrawn in another style."""
import io

import yaml
from PIL import Image

from animstudio.core.catalog import load_styles, save_styles
from animstudio.providers import comfy_graphs as cg


def test_style_lora_is_kept_when_the_app_saves_the_styles(root):
    raw = yaml.safe_load((root / "styles.yaml").read_text(encoding="utf-8"))
    for s in raw["styles"]:
        if s["id"] == "peinture_arcane":
            s["video_lora"] = "arcane_style.safetensors:0.8"
    (root / "styles.yaml").write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    styles = load_styles(root)
    edited = [s.model_copy(update={"video_lora": "", "name": s.name + " !"}) for s in styles]   # what the UI sends
    save_styles(root, edited)
    after = {s.id: s for s in load_styles(root)}
    assert after["peinture_arcane"].video_lora == "arcane_style.safetensors:0.8"
    assert after["peinture_arcane"].name.endswith(" !") and after["realiste_1789"].video_lora == ""


def _graph(full: bool) -> dict:
    g = cg.ltx25_i2v("a.jpg", "p", 3.0, 704, 1280, 1, "out")
    return cg.ltx25_full(g) if full else g


def test_loras_stack_on_every_transformer():
    for full in (False, True):
        g = _graph(full)
        cg.ltx25_lora(g, "style.safetensors", 0.8)
        cg.ltx25_lora(g, "lena.safetensors", 1.0)
        assert g["70"]["inputs"]["model"] == ["1", 0] and g["71"]["inputs"]["model"] == ["70", 0]
        assert ["71", 0] in [g[k]["inputs"]["model"] for k in ("25", "35")]
        assert ["70", 0] not in [g[k]["inputs"]["model"] for k in ("25", "35")]
        if full:
            assert g["75"]["inputs"]["model"] == ["60", 0] and g["76"]["inputs"]["model"] == ["75", 0]
            assert g["61"]["inputs"]["model"] == ["76", 0]


def _png(w=64, h=36) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "tan").save(buf, "PNG")
    return buf.getvalue()


def test_plate_redrawn_in_another_style(client):
    client.post("/api/places", json={"name": "Boulangerie"})
    client.post("/api/places/boulangerie/images", files=[("files", ("a.png", _png(), "image/png"))])
    client.put("/api/places/boulangerie/views",
               json=[{"id": "four", "name": "Côté four", "description": "the oven", "plates": {"realiste_1789": "img_01.png"}}])
    p = client.post("/api/places/boulangerie/views/four/plate", json={"style_id": "peinture_arcane"}).json()
    view = p["views"][0]
    assert view["plates"] == {"realiste_1789": "img_01.png", "peinture_arcane": "img_02.png"} and len(p["images"]) == 2
    assert client.post("/api/places/boulangerie/views/nope/plate", json={"style_id": "peinture_arcane"}).status_code == 400


def test_main_image_chosen_in_another_style(client):
    slug = client.post("/api/characters", json={"name": "Peint"}).json()["slug"]
    files = [("files", (f"{n}.png", _png(), "image/png")) for n in "ab"]
    c = client.post(f"/api/characters/{slug}/images?role=final&style=realiste_1789", files=files).json()
    names = c["style_images"]["realiste_1789"]
    assert len(names) == 2 and c["reference_images"] == []          # kept aside for that style's episodes
    c = client.put(f"/api/characters/{slug}/images/{names[1]}/first").json()
    assert c["style_images"]["realiste_1789"] == [names[1], names[0]]


def test_modern_object_in_image_prompt_is_refused_except_selfie():
    from animstudio.pipeline.story import staging_problems
    phone = staging_problems("static", "he swipes", "Close-up of his hand, fingers as if holding a smartphone", "", [])
    assert any("smartphone" in p for p in phone)
    assert not staging_problems("static", "she winks", "Léna takes a selfie, arm outstretched, phone out of frame", "", ["Léna"])
    assert not staging_problems("static", "he walks", "He walks off-screen toward the oven", "", [])


def test_shots_ltx_cannot_play_yet_are_sent_back():
    from animstudio.pipeline.story import staging_problems
    # episode 7, scene 11: Lecornu named while off the image -> a second Mélenchon was drawn
    twin = staging_problems("static", "he shouts", "Medium close-up of Jean-Luc Mélenchon turning toward Lecornu",
                            "", ["Jean-Luc Mélenchon"], ["Sébastien Lecornu", "Léna"])
    assert any("Sébastien Lecornu" in p for p in twin)
    # scene 20: leaving back to the camera -> the face is invented when he turns
    back = staging_problems("static", "he walks out", "Medium shot of Sébastien Lecornu walking toward the exit, "
                            "back to the camera", "", ["Sébastien Lecornu"])
    assert any("de dos" in p for p in back)
    # scene 7: the trumpet alone, whose is it?
    insert = staging_problems("static", "it shakes", "Extreme close-up of the dented copper speaking trumpet", "", [])
    assert any("insert" in p for p in insert)
    fine = staging_problems("static", "he shouts", "Medium close-up of Jean-Luc Mélenchon looking off-screen to the "
                            "left, eyes wide", "", ["Jean-Luc Mélenchon"], ["Sébastien Lecornu", "Léna"])
    assert fine == []


def test_extras_in_close_up_are_sent_back():
    from animstudio.pipeline.story import staging_problems
    shocked = staging_problems("static", "they gasp", "Close-up insert of three Parisian customers in 1789 attire, "
                               "mouths open", "", [])
    assert any("figurants" in p for p in shocked)
    assert not any("figurants" in p for p in staging_problems("static", "she smiles", "Medium shot of Léna behind "
                                                              "the counter, customers blurred far behind", "", ["Léna"]))


def test_a_face_that_drifted_at_the_end_of_the_previous_shot_is_found(context, monkeypatch):
    from types import SimpleNamespace
    from animstudio.api import animations
    from animstudio.pipeline import clip_check
    import animstudio.api.scene_images as si
    c = context
    for k in ("drawn.png", "frame.png"):
        c.storage.path(k).parent.mkdir(parents=True, exist_ok=True)
        c.storage.path(k).write_bytes(b"x")
    monkeypatch.setattr(si, "_assets", lambda c, p: SimpleNamespace(characters={"lena": (None, ["ref"])}))
    monkeypatch.setattr("cv2.imread", lambda path: path)
    scores = {}
    monkeypatch.setattr(clip_check, "identity", lambda storage, img, keys: scores[img.rsplit("/", 1)[-1]])
    prev = SimpleNamespace(end_image_path=None, image_path="drawn.png", use_last_image=False, order=22)
    scene = SimpleNamespace(characters=["lena"], order=23)
    scores.update({"drawn.png": 0.89, "frame.png": 0.70})            # episode 7, scenes 23 -> 24
    assert animations._drifted(c, None, scene, prev, "frame.png") == [("lena", 0.89, 0.70)]
    scores.update({"frame.png": 0.84})                                # small drift: the chain stays
    assert animations._drifted(c, None, scene, prev, "frame.png") == []
    chained = SimpleNamespace(end_image_path=None, image_path="drawn.png", use_last_image=True, order=22)
    scores.update({"frame.png": 0.70})                                # nothing drawn to go back to
    assert animations._drifted(c, None, scene, chained, "frame.png") == []


def test_a_drifted_face_is_redrawn_on_the_last_frame_until_it_looks_like_the_character(context, monkeypatch):
    """Le Boulet, scene 2 (17 Dec 2026): the chain is kept, the face redrawn on the last frame; the best redraw
    stays, the frame's other content too."""
    import asyncio
    from types import SimpleNamespace
    from animstudio.api import animations
    from animstudio.core.schemas import Scene, Version
    from animstudio.pipeline import clip_check
    import animstudio.api.scene_images as si
    from PIL import Image
    c = context
    pid = "prj_t"
    frame = f"projects/{pid}/scenes/b/image_v1.png"
    c.storage.path(frame).parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (704, 1280), (10, 10, 10)).save(c.storage.path(frame))
    scene = Scene(project_id=pid, order=1, use_last_image=True, characters=["lena"], image_path=frame,
                  versions=[Version(n=1, kind="image", path=frame, provider="dernière image", note="fin de la vidéo de la scène 1")])
    monkeypatch.setattr(c.repo, "get_project", lambda p, **kw: SimpleNamespace(id=pid, style="realiste_1789", scenes=[]))
    monkeypatch.setattr(animations, "_previous", lambda p, s: SimpleNamespace(order=0))
    monkeypatch.setattr(animations, "_drifted", lambda *a: [("lena", 0.89, 0.70)])
    monkeypatch.setattr(si, "_assets", lambda c, p: SimpleNamespace(characters={"lena": (SimpleNamespace(name="Léna"), ["ref"])}))
    saved = {}
    monkeypatch.setattr(c.repo, "get_scene", lambda sid: scene)
    monkeypatch.setattr(c.repo, "save_scene", lambda s: saved.update(scene=s))
    tries = iter([0.75, 0.82, 0.99])
    monkeypatch.setattr("cv2.imread", lambda path: path)
    monkeypatch.setattr(clip_check, "identity", lambda storage, img, keys: next(tries))
    names = asyncio.run(animations.restore_faces(c, pid, scene))
    assert names == ["Léna"] and next(tries) == 0.99          # 0.75 still too low, 0.82 enough: two redraws
    assert saved["scene"].versions[0].note == "fin de la vidéo de la scène 1 · visage redessiné : Léna"
    redrawn = Image.open(c.storage.path(frame))
    assert redrawn.size == (704, 1280) and redrawn.getpixel((5, 5)) != (10, 10, 10)   # redrawn, at the frame's size


    # the author forces it (Le Boulet scenes 17 and 18): redrawn whatever the measure, the best redraw kept even
    # when it scores lower than the frame (0.80 on the frame, 0.55 then 0.75: two redraws, the second kept)
    Image.new("RGB", (704, 1280), (10, 10, 10)).save(c.storage.path(frame))
    scene.versions[0].note = "fin de la vidéo de la scène 1"
    monkeypatch.setattr(animations, "_drifted", lambda *a: [])
    tries = iter([0.80, 0.55, 0.75, 0.99])
    assert asyncio.run(animations.restore_faces(c, pid, scene)) == []          # nothing drifted, nothing forced
    assert asyncio.run(animations.restore_faces(c, pid, scene, force=["lena"])) == ["Léna"]
    assert next(tries) == 0.99
    assert Image.open(c.storage.path(frame)).getpixel((5, 5)) != (10, 10, 10)
