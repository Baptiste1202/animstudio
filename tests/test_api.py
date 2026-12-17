import pytest

from tests.conftest import needs_ffmpeg


def test_health_and_settings(client, monkeypatch):
    monkeypatch.setattr("animstudio.api.system.installed_models", lambda cfg: ["gemma4:31b", "qwen3:14b"])
    assert client.get("/api/health").json() == {"ok": True, "mock": True, "llm": "mock"}
    s = client.get("/api/settings").json()
    assert s["mock"] is True and s["llm"]["model"] == "gemma4:31b" and s["llm_provider"] == "ollama"
    assert s["available_models"] == ["gemma4:31b", "qwen3:14b"] and s["efforts"] == []   # local: no effort
    assert s["keys"] == {"ANTHROPIC_API_KEY": False, "RUNPOD_API_KEY": False}
    r = client.put("/api/settings", json={"model": "qwen3:14b"})
    assert r.status_code == 200 and r.json()["llm"]["model"] == "qwen3:14b"
    r = client.put("/api/settings", json={"model": "llama-absent"})  # not pulled in Ollama
    assert r.status_code == 400 and "ollama pull" in r.json()["detail"]
    r = client.put("/api/settings", json={"mock": False})          # local LLM: no API key needed
    assert r.status_code == 200 and client.get("/api/health").json() == {"ok": True, "mock": False, "llm": "ollama"}


def test_leaving_mock_with_claude_needs_its_key(client, context):
    context.cfg.llm.provider = "anthropic"
    r = client.put("/api/settings", json={"mock": False})          # no key -> refused, stays in mock
    assert r.status_code == 400 and "ANTHROPIC_API_KEY" in r.json()["detail"]
    assert client.get("/api/health").json()["mock"] is True


def test_providers_listed(client):
    items = client.get("/api/providers").json()
    ids = {i["id"] for i in items}
    assert {"wan22_selfhosted", "ltx25_selfhosted", "qwen_edit_selfhosted", "flux3_klein_local", "mmaudio"} <= ids
    assert not ids & {"wan22_public", "seedance15_pro", "seedream_edit", "minimax", "infinitetalk_dub",
                      "nano_banana_2_edit", "nano_banana_pro_edit"}   # paid: hidden, everything runs on the tower


def test_project_crud_and_validation(client):
    p = client.post("/api/projects", json={"title": "Le renard et la lune", "script": "Un renard..."}).json()
    assert p["slug"] == "le-renard-et-la-lune" and p["settings"]["rhythm"] == "nerveux" and p["spent_usd"] == 0
    pid = p["id"]
    r = client.patch(f"/api/projects/{pid}", json={"settings": {"rhythm": "tres_vif"}, "style": "anime"})
    assert r.status_code == 200 and r.json()["settings"]["rhythm"] == "tres_vif"
    assert r.json()["settings"]["subtitles"] is True                    # partial update keeps the rest
    assert client.patch(f"/api/projects/{pid}", json={"settings": {"rhythm": "lent"}}).status_code == 400
    assert client.patch(f"/api/projects/{pid}", json={"style": "inconnu"}).status_code == 400
    assert len(client.get("/api/projects").json()) == 1
    assert client.delete(f"/api/projects/{pid}").status_code == 200
    assert client.get(f"/api/projects/{pid}").status_code == 404


def test_scenes_insert_edit_delete(client, context):
    from animstudio.core.schemas import Scene

    pid = client.post("/api/projects", json={"title": "Test"}).json()["id"]
    hook = context.repo.save_scene(Scene(project_id=pid, order=0, is_hook=True, duration_s=3))
    p = client.post(f"/api/projects/{pid}/scenes", json={}).json()
    assert [s["order"] for s in p["scenes"]] == [0, 1]
    sid = p["scenes"][1]["id"]
    p = client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"duration_s": 7, "summary": "Il saute"}).json()
    assert p["scenes"][1]["start_s"] == 3 and p["scenes"][1]["summary"] == "Il saute"
    p = client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"card": "PARIS, 1789"}).json()
    assert p["scenes"][1]["card"] == "PARIS, 1789"   # text card burnt in at the edit
    assert client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"is_hook": True}).status_code == 400
    # An end image emptied is no longer aimed at by the video
    s = context.repo.get_scene(sid)
    s.end_image_prompt, s.end_image_path = "Close-up", "projects/x/end.png"
    context.repo.save_scene(s)
    client.patch(f"/api/projects/{pid}/scenes/{sid}", json={"end_image_prompt": ""})
    assert context.repo.get_scene(sid).end_image_path is None
    assert client.delete(f"/api/projects/{pid}/scenes/{hook.id}").status_code == 409
    assert len(client.delete(f"/api/projects/{pid}/scenes/{sid}").json()["scenes"]) == 1


def test_characters_and_cast(client):
    c = client.post("/api/characters", json={"name": "Rouky", "description": "renard roux"}).json()
    assert c["slug"] == "rouky"
    r = client.post("/api/characters/rouky/images", files=[("files", ("face.png", b"\x89PNG", "image/png"))])
    assert r.json()["image_urls"] == ["/media/library/characters/rouky/images/ref_01.png"]
    assert client.get("/media/library/characters/rouky/images/ref_01.png").content == b"\x89PNG"
    assert client.post("/api/characters/rouky/duplicate", json={}).json()["slug"] == "rouky-copie"
    pid = client.post("/api/projects", json={"title": "Cast"}).json()["id"]
    p = client.post(f"/api/projects/{pid}/cast", json={"slug": "rouky"}).json()
    assert p["cast"][0]["character_version"] == 2
    client.put("/api/characters/rouky", json={"outfit": "écharpe"})
    assert client.get(f"/api/projects/{pid}").json()["cast"][0]["character_version"] == 2   # kept
    assert client.delete("/api/characters/rouky").status_code == 200
    assert client.get("/api/characters/rouky").status_code == 404


def test_media_cannot_escape_storage(client):
    assert client.get("/media/animstudio.db").status_code == 404
    assert client.get("/media/settings.json").status_code == 404
    assert client.get("/media/..%2Fconfig.yaml").status_code in (400, 404)


def test_styles_and_modes(client):
    styles = client.get("/api/styles").json()
    n = len(styles)
    assert {"peinture_arcane", "peinture_versailles"} <= {s["id"] for s in styles}
    styles.append({"id": "pixel", "name": "Pixel art", "image_suffix": "pixel art"})
    assert len(client.put("/api/styles", json=styles).json()) == n + 1
    mode = client.get("/api/modes/dessin_anime").json()
    assert mode["hook"]["duration_s"] == [3, 4] and set(mode["rhythms"]) == {"contemplatif", "equilibre", "nerveux", "tres_vif"}
    text = client.get("/api/modes/dessin_anime/yaml").text
    assert client.put("/api/modes/dessin_anime/yaml", json={"text": "id: [oops"}).status_code == 400
    assert client.put("/api/modes/dessin_anime/yaml", json={"text": text}).status_code == 200


def test_costs_endpoints(client, context):
    from animstudio.core.schemas import CostEntry

    context.costs.record(CostEntry(project_id="p1", step="image", provider="seedream_edit", model="seedream", usd=0.027))
    data = client.get("/api/costs", params={"project_id": "p1"}).json()
    assert data["summary"]["total_usd"] == 0.027 and len(data["entries"]) == 1
    csv = client.get("/api/costs/export.csv").text
    assert "seedream_edit" in csv


def test_style_board_upload_copy_delete(client):
    client.post("/api/characters", json={"name": "Léna"})
    client.post("/api/characters/lena/images", files=[("files", ("portrait.jpg", b"JPGa", "image/jpeg")),
                                                     ("files", ("sheet.png", b"PNGb", "image/png"))])
    s = client.post("/api/styles/peinture_arcane/images/from-character", json={"slug": "lena"}).json()
    assert [b["name"] for b in s["board"]] == ["lena_01.jpg", "lena_02.png"]
    assert all(b["characters"] == ["lena"] for b in s["board"])     # copied from a character: shows her
    s = client.post("/api/styles/peinture_arcane/images", files=[("files", ("x.webp", b"RIFF", "image/webp"))]).json()
    assert len(s["board"]) == 3
    assert client.get(s["board"][0]["url"]).content == b"JPGa"
    s = client.delete("/api/styles/peinture_arcane/images/lena_02.png").json()
    assert [b["name"] for b in s["board"]] == ["lena_01.jpg", "ref_01.webp"]
    assert s["board"][1]["characters"] == []
    s = client.put("/api/styles/peinture_arcane/images/ref_01.webp/characters", json={"characters": ["lena"]}).json()
    assert s["board"][1]["characters"] == ["lena"]
    assert client.post("/api/styles/inconnu/images/from-character", json={"slug": "lena"}).status_code == 400
    other = next(x for x in client.get("/api/styles").json() if x["id"] == "anime")
    assert other["board"] == []


def test_character_image_delete(client):
    client.post("/api/characters", json={"name": "Max"})
    c = client.post("/api/characters/max/images", files=[("files", ("a.png", b"A", "image/png")),
                                                         ("files", ("b.png", b"B", "image/png"))]).json()
    assert c["reference_images"] == ["ref_01.png", "ref_02.png"]
    c = client.delete("/api/characters/max/images/ref_01.png").json()
    assert c["reference_images"] == ["ref_02.png"]
    assert client.get("/media/library/characters/max/images/ref_01.png").status_code == 404
    assert client.delete("/api/characters/max/images/zzz.png").status_code == 404


def test_project_files_gallery(client, context):
    pid = client.post("/api/projects", json={"title": "Galerie"}).json()["id"]
    assert client.get(f"/api/projects/{pid}/files").json() == []
    st = context.storage
    st.write_bytes(f"projects/{pid}/bench/scene.jpeg", b"img")
    st.write_bytes(f"projects/{pid}/bench/C.mp4", b"vid")
    st.write_bytes(f"projects/{pid}/bench/voice.mp3", b"aud")
    st.write_bytes(f"projects/{pid}/bench/bench.json", b"{}")
    st.write_bytes(f"projects/{pid}/bench/_send/scene_send.jpg", b"tmp")
    st.write_bytes(f"projects/{pid}/cast/lena_v1/images/ref_01.jpg", b"snap")
    files = client.get(f"/api/projects/{pid}/files").json()
    assert sorted((f["name"], f["kind"]) for f in files) == [
        ("bench/C.mp4", "video"), ("bench/scene.jpeg", "image"), ("bench/voice.mp3", "audio")]
    assert client.get(files[0]["url"]).status_code == 200


def test_source_vs_final_images(client):
    client.post("/api/characters", json={"name": "Emmanuel Macron"})
    c = client.post("/api/characters/emmanuel-macron/images?role=source",
                    files=[("files", ("photo1.jpg", b"P1", "image/jpeg")), ("files", ("photo2.png", b"P2", "image/png"))]).json()
    assert c["source_images"] == ["src_01.jpg", "src_02.png"] and c["reference_images"] == []
    assert c["source_urls"][0].endswith("/images/src_01.jpg") and c["version"] == 2
    assert client.post("/api/characters/emmanuel-macron/images?role=autre",
                       files=[("files", ("x.jpg", b"X", "image/jpeg"))]).status_code == 422
    c = client.delete("/api/characters/emmanuel-macron/images/src_01.jpg").json()
    assert c["source_images"] == ["src_02.png"]


@needs_ffmpeg
def test_stylize_in_mock_mode(client, context):
    views = client.get("/api/characters/sheet-views").json()
    assert {v["id"] for v in views["views"]} == {"turnaround", "portrait", "expressions", "costume"}
    assert views["default_model"] == "qwen_edit_selfhosted" and views["estimate_usd"] == 0 and views["mock"] is True
    client.post("/api/characters", json={"name": "Emmanuel Macron", "outfit": "costume sombre"})
    assert client.post("/api/characters/emmanuel-macron/stylize",
                       json={"style_id": "peinture_arcane"}).status_code == 400          # no image yet
    client.post("/api/characters/emmanuel-macron/images?role=source",
                files=[("files", (f"p{i}.jpg", b"P", "image/jpeg")) for i in range(4)])
    client.post("/api/characters", json={"name": "Léna"})
    client.post("/api/characters/lena/images", files=[("files", ("l.jpg", b"L", "image/jpeg"))])
    client.post("/api/styles/peinture_arcane/images/from-character", json={"slug": "lena"})
    r = client.post("/api/characters/emmanuel-macron/stylize", json={"style_id": "peinture_arcane", "view": "portrait"})
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["references"] == {"subject": 3, "style": 1}                # sources capped at 3
    assert "first 3 reference image(s) show the person" in data["prompt"]
    assert "Do not copy the face" in data["prompt"] and "replacing the clothes seen in the reference images: costume sombre" in data["prompt"]
    ch = data["character"]
    assert ch["reference_images"] == ["ref_01.png"] and len(ch["source_images"]) == 4   # sources kept
    assert client.get(ch["image_urls"][0]).status_code == 200
    assert context.costs.entries()[-1].step == "image:character_sheet"
    assert client.post("/api/characters/emmanuel-macron/stylize",
                       json={"style_id": "inconnu"}).status_code == 400


def test_sheet_views_list_models_and_qualities(client):
    v = client.get("/api/characters/sheet-views").json()
    ids = [m["id"] for m in v["models"]]
    assert ids == ["qwen_edit_selfhosted", "flux3_klein_draft", "flux3_klein_local"]   # local models only
    qwen = next(m for m in v["models"] if m["id"] == "qwen_edit_selfhosted")
    assert qwen["estimate_usd"] == {"2k": 0, "4k": 0}                                       # local: free
    assert v["default_model"] == "qwen_edit_selfhosted" and [q["id"] for q in v["qualities"]] == ["2k", "4k"]


@needs_ffmpeg
def test_stylize_with_chosen_model(client, context):
    client.post("/api/characters", json={"name": "Léna"})
    client.post("/api/characters/lena/images", files=[("files", ("l.jpg", b"L", "image/jpeg"))])
    r = client.post("/api/characters/lena/stylize", json={"style_id": "peinture_arcane", "provider_id": "flux3_klein_local",
                                                         "quality": "4k"}).json()
    assert r["model"] == "FLUX 3 klein (local, version finale)" and r["quality"] == "4k"
    assert "FLUX 3 klein (local, version finale) 4k" in context.costs.entries()[-1].note
    assert client.post("/api/characters/lena/stylize", json={"style_id": "peinture_arcane",
                                                             "provider_id": "seedream_t2i"}).status_code == 400
    assert client.post("/api/characters/lena/stylize", json={"style_id": "peinture_arcane",
                                                             "quality": "8k"}).status_code == 400


def test_character_main_image(client):
    client.post("/api/characters", json={"name": "Cliente"})
    client.post("/api/characters/cliente/images", files=[("files", ("old.png", b"A", "image/png")),
                                                         ("files", ("new.png", b"B", "image/png"))])
    c = client.put("/api/characters/cliente/images/ref_02.png/first").json()
    assert c["reference_images"] == ["ref_02.png", "ref_01.png"]
    assert client.put("/api/characters/cliente/images/zzz.png/first").status_code == 404


def test_library_style_endpoint_and_new_projects(client, context):
    context.library.create("Attal")
    r = client.get("/api/characters/style").json()
    assert r["style"] == "peinture_arcane" and r["characters"] == 1
    assert client.put("/api/characters/style", json={"style_id": "inconnu"}).status_code >= 400
    r = client.put("/api/characters/style", json={"style_id": "realiste_1789"}).json()
    assert r["style"] == "realiste_1789" and r["with_images"]["realiste_1789"] == 0
    assert client.get("/api/characters").json()[0]["style"] == "realiste_1789"
    assert client.post("/api/projects", json={"title": "Réel"}).json()["style"] == "realiste_1789"


def test_a_project_is_made_in_the_story_or_the_music_mode_and_can_switch(client):
    modes = {m["id"]: m["name"] for m in client.get("/api/modes").json()}
    assert modes == {"dessin_anime": "Histoire", "musique": "Musique"}
    p = client.post("/api/projects", json={"title": "Chanson", "mode": "musique"}).json()
    assert p["mode"] == "musique" and p["settings"]["rhythm"] == "epique"
    p = client.patch(f"/api/projects/{p['id']}", json={"mode": "dessin_anime"}).json()
    assert p["mode"] == "dessin_anime" and p["settings"]["rhythm"] == "nerveux"
    assert client.patch(f"/api/projects/{p['id']}", json={"mode": "inconnu"}).status_code == 400


def test_a_character_wears_a_costume_of_their_wardrobe(client, context):
    """17 Dec 2026, a clip through six eras: the character drawn in each costume from their own photos."""
    client.post("/api/characters", json={"name": "Bap"})
    client.post("/api/characters/bap/images?role=final&style=realiste_film",
                files=[("files", ("b.jpg", b"B", "image/jpeg"))])
    client.put("/api/characters/bap", json={"wardrobe": [{"name": "poilu", "description": ""}]})
    url = "/api/characters/bap/wardrobe/0/draw"
    assert client.post(url, json={"style_id": "realiste_film"}).status_code == 400          # not described yet
    client.put("/api/characters/bap", json={"wardrobe": [{"name": "poilu", "description": "horizon-blue greatcoat"}]})
    assert client.post("/api/characters/bap/wardrobe/0/draw", json={"style_id": "peinture_arcane"}).status_code == 400
    r = client.post(url, json={"style_id": "realiste_film"})
    assert r.status_code == 200, r.text
    ch = r.json()
    assert ch["wardrobe"][0]["images"] == {"realiste_film": ["out_01.png"]} and ch["wardrobe"][0]["description"]
    assert client.get(ch["wardrobe_urls"][0]["realiste_film"][0]).status_code == 200
    assert context.costs.entries()[-1].step == "image:outfit"
    ch = client.delete("/api/characters/bap/images/out_01.png").json()
    assert ch["wardrobe"][0]["images"] == {"realiste_film": []}
