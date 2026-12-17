"""Library of places and voice language."""

from animstudio.core.schemas import Character, Place, Voice
from animstudio.pipeline.story import brief
from tests.test_story import _ctx


def test_places_crud_and_images(client):
    p = client.post("/api/places", json={"name": "Boulangerie de Léna", "notes": "on peut ajouter un comptoir"}).json()
    assert p["slug"] == "boulangerie-de-lena" and p["images"] == []
    files = [("files", ("a.jpg", b"\xff\xd8jpg", "image/jpeg")), ("files", ("b.png", b"\x89PNG", "image/png"))]
    p = client.post("/api/places/boulangerie-de-lena/images", files=files).json()
    assert p["images"] == ["img_01.jpg", "img_02.png"]
    assert client.get(p["image_urls"][1]).content == b"\x89PNG"
    assert client.post("/api/places/boulangerie-de-lena/images",
                       files=[("files", ("x.gif", b"GIF", "image/gif"))]).status_code == 400
    p = client.delete("/api/places/boulangerie-de-lena/images/img_01.jpg").json()
    assert p["images"] == ["img_02.png"]
    p = client.put("/api/places/boulangerie-de-lena", json={"description": "small 18th-century bakery", "slug": "x"}).json()
    assert p["description"] == "small 18th-century bakery" and p["slug"] == "boulangerie-de-lena"
    assert [x["name"] for x in client.get("/api/places").json()] == ["Boulangerie de Léna"]
    assert client.delete("/api/places/boulangerie-de-lena").status_code == 200
    assert client.get("/api/places").json() == [] and client.delete("/api/places/nope").status_code == 404


def test_bible_reuses_library_places(client):
    client.post("/api/places", json={"name": "Galerie des Glaces", "description": "hall of mirrors"})
    pid = client.post("/api/projects", json={"title": "T", "script": "Le roi se regarde dans un miroir."}).json()["id"]
    loc = client.post(f"/api/projects/{pid}/story/bible", json={}).json()["project"]["bible"]["locations"][0]
    assert loc == {"name": "Galerie des Glaces", "description": "hall of mirrors", "place": "galerie-des-glaces",
                   "ambience": "quiet room tone"}


def test_minimax_voice_settings_are_bounded(client):
    client.post("/api/characters", json={"name": "Macron"})
    voice = {"voice_id": "Deep_Voice_Man", "pitch": -3, "speed": 0.9, "emotion": "sad"}
    c = client.put("/api/characters/macron", json={"voice": voice}).json()
    assert (c["voice"]["pitch"], c["voice"]["speed"], c["voice"]["voice_id"]) == (-3, 0.9, "Deep_Voice_Man")
    assert client.put("/api/characters/macron", json={"voice": {**voice, "pitch": -20}}).status_code == 400
    assert client.put("/api/characters/macron", json={"voice": {**voice, "speed": 3}}).status_code == 400


def test_brief_mentions_places_and_foreign_voice(root):
    ctx = _ctx(root)
    ctx.cast[1] = (ctx.cast[1][0], Character(slug="macron", name="Trump", voice=Voice(language="en-US")))
    ctx.places = [Place(slug="rue", name="Rue", description="narrow street", notes="peut changer")]
    text = brief(ctx, with_places=True)
    assert "Parle anglais américain" in text and "[rue] Rue : narrow street (notes : peut changer)" in text
    assert "Parle" not in text.split("[lena]")[1].split("\n")[0]       # French voice: nothing added


def test_a_place_is_drawn_from_its_description(client, context):
    client.post("/api/places", json={"name": "Tranchée"})
    url = "/api/places/tranchee/draw"
    assert client.post(url, json={"style_id": "realiste_film"}).status_code == 400            # no description yet
    client.put("/api/places/tranchee", json={"description": "a muddy WWI trench"})
    r = client.post(url, json={"style_id": "realiste_film"})
    assert r.status_code == 200, r.text
    assert len(r.json()["images"]) == 1 and context.costs.entries()[-1].step == "image:place"
