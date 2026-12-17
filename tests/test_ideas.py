"""The author's ideas (page Idées): jotted down, fleshed out by the scenario agent in the background, validated
into a project."""

import time

from animstudio.pipeline import news


def _wait(client, idea_id: str) -> dict:
    for _ in range(100):
        idea = next(i for i in client.get("/api/ideas").json() if i["id"] == idea_id)
        if idea["state"] != "writing":
            return idea
        time.sleep(0.05)
    raise AssertionError("scenario still being written")


def test_an_idea_is_kept_fleshed_out_then_validated_into_a_project(client, context):
    context.library.create("Marine Le Pen", description="woman, blond hair", outfit="1789 dress", personality="leader")
    ideas = client.post("/api/ideas", json={"text": "Marine Le Pen veut interdire les croissants."}).json()
    assert len(ideas) == 1 and ideas[0]["state"] == "new"
    idea_id = ideas[0]["id"]

    assert client.post(f"/api/ideas/{idea_id}/project", json={}).status_code == 400    # nothing to validate yet
    assert client.post(f"/api/ideas/{idea_id}/scenario", json={}).status_code == 200
    idea = _wait(client, idea_id)
    assert idea["state"] == "proposed", idea["error"]
    assert "MARINE LE PEN" in idea["scenario"]["script"]

    r = client.post(f"/api/ideas/{idea_id}/project", json={})
    assert r.status_code == 200
    project = client.get(f"/api/projects/{r.json()['project_id']}").json()
    assert project["script"] == idea["scenario"]["script"]
    assert [i["state"] for i in r.json()["ideas"]] == ["validated"]
    assert client.post(f"/api/ideas/{idea_id}/scenario", json={}).status_code == 400   # already a project


def test_an_empty_idea_is_refused_and_an_idea_can_be_edited_and_deleted(client):
    assert client.post("/api/ideas", json={"text": "  "}).status_code == 400
    idea_id = client.post("/api/ideas", json={"text": "Un"}).json()[0]["id"]
    assert client.put(f"/api/ideas/{idea_id}", json={"text": "Deux"}).json()[0]["text"] == "Deux"
    assert client.delete(f"/api/ideas/{idea_id}").json() == []


def test_the_author_idea_reaches_the_scenario_agent_without_headlines(cfg, context):
    lepen = context.library.create("Marine Le Pen", description="woman", outfit="dress", personality="leader")
    chars = context.library.list()
    idea = news.author_idea("Le Pen ouvre une boulangerie", chars)
    assert idea.characters == [lepen.slug]
    request = news.scenario_request(cfg, idea, [], chars, 60)
    assert "Idée de l'auteur, à étoffer sans trahir son intention : Le Pen ouvre une boulangerie" in request
    assert "Titres de l'actualité" not in request and "Fait réel" not in request


def test_the_author_says_who_is_right_in_the_episode(cfg):
    from animstudio.core.schemas import Character
    chars = [Character(slug="jordan-bardella", name="Jordan Bardella"), Character(slug="lena", name="Léna")]
    idea = news.author_idea("Bardella et les marchés de Noël", chars)
    plain = news.scenario_request(cfg, idea, [], chars, 60, "")
    right = news.scenario_request(cfg, idea, [], chars, 60, "ma thèse", "jordan-bardella")
    assert "Point de vue de cet épisode" not in plain
    assert "c'est Jordan Bardella qui a raison" in right and "jamais Jordan Bardella" in right
    assert "prioritaires sur l'angle et sur tes propres opinions" in right
