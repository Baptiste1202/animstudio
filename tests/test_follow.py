"""Prompts following the author's changes: a changed summary or line marks the prompts, the director rewrites
them, an image whose prompt changed is drawn again."""

from PIL import Image

from animstudio.core.schemas import DialogueLine, Scene


def _scene(client, context, **kw):
    pid = client.post("/api/projects", json={"title": "Film"}).json()["id"]
    sc = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=4, summary="Léna pétrit",
                                       image_prompt="Léna kneading dough, medium shot",
                                       animation_prompt="Léna kneads, no background music", camera="static",
                                       dialogues=[DialogueLine(character="lena", line="Bonjour", emotion="happy")], **kw))
    return pid, sc


def test_a_changed_summary_or_line_marks_the_prompts(client, context):
    pid, sc = _scene(client, context)
    url = f"/api/projects/{pid}/scenes/{sc.id}"
    s = client.patch(url, json={"duration_s": 5}).json()["scenes"][0]
    assert not s["stale_prompts"]                                  # the duration is not the story
    s = client.patch(url, json={"summary": "Léna jette la pâte"}).json()["scenes"][0]
    assert s["stale_prompts"] and "Léna pétrit" in s["prompts_written_for"]
    lines = [{"character": "lena", "line": "Ça suffit !", "emotion": "angry"}]
    s = client.patch(url, json={"dialogues": lines}).json()["scenes"][0]
    assert s["stale_prompts"] and "Bonjour" in s["prompts_written_for"]      # still the version the prompts tell
    back = {"summary": "Léna pétrit", "dialogues": [{"character": "lena", "line": "Bonjour", "emotion": "happy"}]}
    assert not client.patch(url, json=back).json()["scenes"][0]["stale_prompts"]    # changed back
    client.patch(url, json={"summary": "Léna jette la pâte"})
    s = client.patch(url, json={"animation_prompt": "Léna throws the dough, no background music"}).json()["scenes"][0]
    assert not s["stale_prompts"]                                  # the author wrote the prompt for it


def test_following_rewrites_the_prompts_and_redraws_the_image(client, context):
    img = "projects/x/scenes/a/image_v1.png"
    context.storage.path(img).parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64)).save(context.storage.path(img))
    pid, sc = _scene(client, context, image_path=img, animation_image=img)
    client.patch(f"/api/projects/{pid}/scenes/{sc.id}", json={"summary": "Léna jette la pâte"})
    p = client.post(f"/api/projects/{pid}/story/follow", json={}).json()
    s = p["scenes"][0]
    assert not s["stale_prompts"] and "jette" in s["image_prompt"]          # the simulated director's rewrite
    assert s["image_path"] is None and "redessiner" in s["staging_note"]     # drawn again, the old one kept


def test_every_scene_can_be_checked_at_once(client, context):
    pid, sc = _scene(client, context)
    p = client.post(f"/api/projects/{pid}/story/follow", json={"every_scene": True}).json()
    assert p["scenes"][0]["staging_note"]                          # read by the director although unchanged
    p = client.post(f"/api/projects/{pid}/story/follow", json={}).json()   # nothing changed: nothing done
    assert p["scenes"][0]["staging_note"] == context.repo.get_scene(sc.id).staging_note
