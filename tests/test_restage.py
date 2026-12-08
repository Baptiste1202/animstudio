"""Motion fitted to the drawn start image, image previews, images sent to the local vision model."""

import json

import httpx
from PIL import Image

from animstudio.api.story import needs_restaging
from animstudio.core.schemas import Scene
from animstudio.llm.ollama import OllamaClient
from animstudio.pipeline.director import ImageStagingOut


def _png(context, key, size=(1072, 1920)):
    path = context.storage.path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, (200, 120, 60)).save(path)
    return key


def test_restage_fits_motion_to_the_current_image(client, context):
    pid = client.post("/api/projects", json={"title": "Film"}).json()["id"]
    img = _png(context, f"projects/{pid}/scenes/a/image_v1.png")
    sc = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=4, image_path=img,
                                       animation_prompt="Léna taps the baguette on the counter"))
    assert needs_restaging(sc)
    p = client.post(f"/api/projects/{pid}/story/restage/{sc.id}").json()
    s = p["scenes"][0]
    assert s["animation_image"] == img and "no background music" in s["animation_prompt"]
    assert any(v["kind"] == "animation_prompt" and "baguette" in v["prompt"] for v in s["versions"])
    assert not needs_restaging(context.repo.get_scene(sc.id))

    sc = context.repo.get_scene(sc.id)                  # a new image: the motion is stale again
    sc.image_path = _png(context, f"projects/{pid}/scenes/a/image_v2.png")
    context.repo.save_scene(sc)
    assert needs_restaging(context.repo.get_scene(sc.id))
    # ...until the author rewrites it with the new image in front of them
    client.patch(f"/api/projects/{pid}/scenes/{sc.id}", json={"animation_prompt": "Léna waves, no background music"})
    assert not needs_restaging(context.repo.get_scene(sc.id))


def test_custom_prompt_and_chained_scenes_are_not_restaged():
    assert not needs_restaging(Scene(project_id="p", order=0, image_path="x.png", video_prompt_override="mine"))
    assert not needs_restaging(Scene(project_id="p", order=2, image_path="x.png", use_last_image=True))
    assert not needs_restaging(Scene(project_id="p", order=0))


def test_media_preview_is_a_small_jpeg(client, context):
    key = _png(context, "projects/p/scenes/s/image_v1.png")
    full = client.get(f"/media/{key}")
    small = client.get(f"/media/{key}?w=300")
    assert small.headers["content-type"] == "image/jpeg" and len(small.content) < len(full.content)
    assert small.headers["cache-control"] == "no-cache"
    from io import BytesIO
    assert Image.open(BytesIO(small.content)).width == 320
    assert client.get(f"/media/{key}?w=300").content == small.content       # served from the cache


def test_ollama_sends_images_to_the_vision_model(cfg, context):
    sent = {}

    def handler(request: httpx.Request) -> httpx.Response:
        sent.update(json.loads(request.content))
        answer = ImageStagingOut(seen="x", fits_story=True, remarks=[], animation_prompt="waves, no background music",
                                 camera="static")
        return httpx.Response(200, json={"message": {"content": answer.model_dump_json()}, "done_reason": "stop"})

    llm = OllamaClient(cfg, context.costs, transport=httpx.MockTransport(handler))
    llm.structured(output_model=ImageStagingOut, system="s", purpose="t",
                   user=[{"type": "image", "source": {"type": "base64", "data": "QUJD"}}, {"type": "text", "text": "hi"}])
    assert sent["messages"][1]["images"] == ["QUJD"] and sent["messages"][1]["content"] == "hi"
