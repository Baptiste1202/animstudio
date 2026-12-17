"""News agent: feed reading, headline selection, checks on the agent's answers, endpoints (mock)."""

import json
from datetime import date, datetime, timedelta

import httpx

from animstudio.core.schemas import Character
from animstudio.pipeline import news

TODAY = date(2026, 12, 7)


def _rss(*items: tuple[str, str]) -> bytes:
    body = "".join(f"<item><title>{t}</title><description>&lt;p&gt;Résumé de {t}&lt;/p&gt;</description>"
                   f"<link>https://ex.fr/{i}</link><pubDate>{d}</pubDate></item>" for i, (t, d) in enumerate(items))
    return f'<?xml version="1.0"?><rss><channel>{body}</channel></rss>'.encode()


def test_feed_parsing_and_selection(cfg):
    raw = _rss(("Budget adopté", "Mon, 07 Dec 2026 09:00:00 +0100"),
               ("Débat au Sénat", "Sun, 06 Dec 2026 08:00:00 +0100"),
               ("Vieille nouvelle", "Sat, 05 Dec 2026 23:00:00 +0100"),
               ("Budget  adopté !", "Mon, 07 Dec 2026 08:00:00 +0100"))          # same title, other punctuation
    items = news.parse_feed(raw, "Journal")
    assert items[0]["summary"] == "Résumé de Budget adopté" and items[0]["link"] == "https://ex.fr/0"
    kept, excluded = news.select_headlines(items, news.window_start(TODAY), per_feed=10, limit=50)
    assert [h.title for h in kept] == ["Budget adopté", "Débat au Sénat"]      # since yesterday 00:00, no duplicate
    assert excluded == 0
    assert [h.id for h in kept] == [1, 2]
    assert len(news.select_headlines(items, news.window_start(TODAY), per_feed=1, limit=50)[0]) == 1
    grim = news.parse_feed(_rss(("Mort d'un militant : la gauche divisée", "Mon, 07 Dec 2026 09:00:00 +0100"),
                                ("Le ministre giflé au marché", "Mon, 07 Dec 2026 09:00:00 +0100"),
                                ("Procès du député : verdict attendu", "Mon, 07 Dec 2026 09:00:00 +0100"),
                                ("La réforme est morte au Sénat", "Mon, 07 Dec 2026 09:00:00 +0100"),
                                ("Le Premier ministre défend son budget", "Mon, 07 Dec 2026 09:00:00 +0100")), "J")
    kept, excluded = news.select_headlines(grim, news.window_start(TODAY), per_feed=10, limit=50)
    assert [h.title for h in kept] == ["Procès du député : verdict attendu",           # judicial news allowed
                                       "Le Premier ministre défend son budget"] and excluded == 3


def test_fetch_keeps_going_when_a_feed_fails(cfg):
    good = _rss(("Réforme des retraites", "Mon, 07 Dec 2026 07:00:00 +0100"))

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=good) if "francetvinfo" in str(request.url) else httpx.Response(503)
    client = httpx.Client(transport=httpx.MockTransport(handler))
    headlines, failed, _ = news.fetch_headlines(cfg, TODAY, client)
    assert headlines and all(h.title == "Réforme des retraites" for h in headlines)
    assert len(failed) == len(cfg.news.feeds) - 2                                 # two France Info feeds answered


def _chars():
    return [Character(slug="lena", name="Léna"), Character(slug="marine-lepen", name="Marine Lepen")]


def test_idea_check_fixes_names_and_catches_unknown_headlines():
    heads = news.sample_headlines(TODAY)
    check = news.check_ideas(heads, _chars(), 1)
    out = news.IdeasOut(ideas=[news.IdeaOut(title="t", headline_ids=[1], news="n", angle="a",
                                            characters=["Léna"], new_characters=["Marine Le Pen", "Sébastien Lecornu"])])
    assert check(out) == []
    assert out.ideas[0].characters == ["lena", "marine-lepen"] and out.ideas[0].new_characters == ["Sébastien Lecornu"]
    bad = news.IdeasOut(ideas=[news.IdeaOut(title="t", headline_ids=[99], news="n", angle="a", characters=["x"],
                                            new_characters=[])])
    assert any("titres" in p for p in check(bad)) and bad.ideas[0].new_characters == ["x"]


def _hooks(line: str = "Bonjour.") -> dict:
    """What the scenario agent writes before the script (retention analysis, 17 Dec 2026)."""
    return {"situation": "faire la queue", "hook": line,
            "hooks": [news.HookTryOut(mechanic="révélation", line=line, first_image="i", score=12)] * news.HOOK_TRIES}


def test_scenario_check():
    idea = news.IdeaOut(title="t", headline_ids=[1], news="n", angle="a", characters=["lena"], new_characters=[])
    check = news.check_scenario(idea, _chars(), 60)
    new = news.NewCharacterOut(name="Sébastien Lecornu", public_figure=True, role="r", description="man", outfit="o",
                               personality="p", voice_notes="v")
    ok = news.ScenarioOut(**_hooks(), title="t", logline="l", script="LÉNA : « Bonjour. » LECORNU : « Une taxe ! » LE PEN : « Non. »",
                          cast=[news.CastOut(slug="Léna", role="r")],
                          new_characters=[new, new.model_copy(update={"name": "Marine Lepen"})])
    assert check(ok) == []
    named_by_id = ok.model_copy(update={"script": "MARINE-LEPEN : « Non. » LÉNA : « Si. » LECORNU : « Bon. »"})
    assert check(named_by_id) == [] and named_by_id.script.startswith("MARINE LEPEN :")
    assert {m.slug for m in ok.cast} == {"lena", "marine-lepen"} and [n.name for n in ok.new_characters] == ["Sébastien Lecornu"]
    absent = ok.model_copy(update={"script": "LÉNA : « Bonjour. »" + " mot" * 500})
    problems = " | ".join(check(absent))
    assert "Lecornu est à créer mais n'apparaît pas" in problems and "trop long" in problems


def test_scenario_request_offers_the_cult_elements_of_the_episode_characters(cfg):
    chars = [Character(slug="lena", name="Léna"),
             Character(slug="marine-lepen", name="Marine Lepen", cult=["Ses chats", "Jamais : son père"]),
             Character(slug="gabriel-attal", name="Gabriel Attal", cult=["« Désmicardiser »"])]
    idea = news.IdeaOut(title="t", headline_ids=[1], news="n", angle="a", characters=["lena", "marine-lepen"],
                        new_characters=[])
    text = news.scenario_request(cfg, idea, [], chars, 60)
    assert "## Éléments cultes des personnages prévus" in text and "- Ses chats" in text and "- Jamais : son père" in text
    assert "Désmicardiser" not in text                     # Attal does not play in this episode
    alone = idea.model_copy(update={"characters": ["lena"]})
    assert "Éléments cultes" not in news.scenario_request(cfg, alone, [], chars, 60)


def test_news_endpoints_end_to_end(client, context):
    assert client.get("/api/news/latest").json()["run"] is None
    run = client.post("/api/news/ideas", json={}).json()
    day = run["day"]
    assert day == str(datetime.now(news.PARIS).date() - timedelta(days=1))
    assert len(run["ideas"]) == 3 and run["headlines"] and run["mock"] is True
    assert client.post(f"/api/news/{day}/ideas/0/project", json={}).status_code >= 400      # no scenario yet
    run = client.post(f"/api/news/{day}/ideas/0/scenario", json={}).json()
    assert run["scenarios"]["0"]["script"]
    # a scenario that needs a new character (the mock client never proposes one)
    key = f"news/{day}.json"
    stored = json.loads(context.storage.read_bytes(key))
    stored["scenarios"]["0"] = {"title": "La taxe", "logline": "l", "script": "LÉNA et LECORNU",
                                "cast": [], "new_characters": [
                                    {"name": "Sébastien Lecornu", "public_figure": True, "role": "Premier ministre du Roi",
                                     "description": "man in his late thirties", "outfit": "black frock coat",
                                     "personality": "First Minister", "voice_notes": "calm"},
                                    {"name": "Inutile", "public_figure": False, "role": "r", "description": "d",
                                     "outfit": "o", "personality": "p", "voice_notes": "v"}]}
    context.storage.write_bytes(key, json.dumps(stored).encode())
    r = client.post(f"/api/news/{day}/ideas/0/project", json={"new_characters": ["Sébastien Lecornu"]}).json()
    assert [c["name"] for c in r["created_characters"]] == ["Sébastien Lecornu"]
    project = client.get(f"/api/projects/{r['project_id']}").json()
    assert project["title"] == "La taxe" and project["script"] == "LÉNA et LECORNU"
    assert [m["role"] for m in project["cast"]] == ["Premier ministre du Roi"]
    char = context.library.get(r["created_characters"][0]["slug"])
    assert char.tags == ["actu"] and char.voice.notes == "calm" and not char.reference_images
    assert client.get("/api/news/latest").json()["run"]["projects"]["0"] == r["project_id"]
    assert client.post("/api/news/../ideas/0/scenario", json={}).status_code >= 400


def test_an_invented_character_never_opens_the_episode(cfg):
    chars = [Character(slug="lena", name="Léna", tags=["héroïne"], source_images=["a.jpg"]),
             Character(slug="jean-luc-melenchon", name="Jean-Luc Mélenchon", source_images=["m.jpg"]),
             Character(slug="gaspard-le-crieur", name="Gaspard le Crieur")]
    idea = news.IdeaOut(title="t", headline_ids=[], news="n", angle="a",
                        characters=["lena", "jean-luc-melenchon", "gaspard-le-crieur"], new_characters=[])
    cast = [news.CastOut(slug=s, role="r") for s in idea.characters]
    script = ("0s | Rue | GASPARD : « Alerte ! »\n5s | Boulangerie | MÉLENCHON : « Erreur de modération ! »\n"
              "10s | Boulangerie | LÉNA : « T'as liké. »")
    out = news.ScenarioOut(title="t", logline="l", script=script, cast=cast, new_characters=[])
    assert any("personnalité réelle" in p for p in news.check_scenario(idea, chars, 60)(out))
    out.script = "\n".join(reversed(script.splitlines()))     # Léna first: refused too
    assert any("personnalité réelle" in p for p in news.check_scenario(idea, chars, 60)(out))
    out.script = script.splitlines()[1] + "\n" + script.splitlines()[0]
    assert not any("personnalité réelle" in p for p in news.check_scenario(idea, chars, 60)(out))
    text = news.scenario_request(cfg, idea, [], chars, 60)
    assert "Personnalités réelles (l'une d'elles ouvre l'épisode) : Jean-Luc Mélenchon" in text
    assert "Personnages inventés (jamais en ouverture) : Léna, Gaspard le Crieur" in text


def test_a_looping_ending_comes_back_to_the_opening_politician(cfg):
    # 16 Dec 2026: an ending that concludes loses the audience; the episode loops on its opening politician
    chars = [Character(slug="lena", name="Léna", tags=["héroïne"], source_images=["a.jpg"]),
             Character(slug="marine-lepen", name="Marine Le Pen", source_images=["m.jpg"])]
    idea = news.IdeaOut(title="t", headline_ids=[], news="n", angle="a", characters=["lena", "marine-lepen"],
                        new_characters=[])
    cast = [news.CastOut(slug=s, role="r") for s in idea.characters]
    check = news.check_scenario(idea, chars, 60)
    start = "0s | Plan moyen | Marine au comptoir. | MARINE : « Le prix pour sauver la France ! »\n"
    loop = news.ScenarioOut(**_hooks("Le prix pour sauver la France !"), title="t", logline="l", cast=cast, new_characters=[], script=start +
                            "5s | Plan moyen | Léna croise les bras. | LÉNA : « Et la clé ? »\n"
                            "10s | Plan moyen | Marine au comptoir, comme au début. | MARINE : « Un détail ! »")
    assert check(loop) == []
    wink = loop.model_copy(update={"script": loop.script + "\n15s | Selfie | Léna, clin d'œil. | LÉNA : « Bref. »"})
    problems = " | ".join(check(wink))
    assert "revient sur Marine Le Pen" in problems and "ne dit pas au revoir" in problems
    plot = loop.model_copy(update={"script": loop.script.replace("Un détail !", "Une manœuvre des mondialistes !")})
    assert any("cliché complotiste" in p for p in check(plot))


def test_an_authors_idea_is_read_as_an_argument_and_carried_by_who_is_right(cfg):
    from animstudio.core.schemas import Character
    from animstudio.pipeline.news import ScenarioOut, author_idea, scenario_request
    chars = [Character(slug="jordan-bardella", name="Jordan Bardella"), Character(slug="lena", name="Léna")]
    idea = author_idea("si le pays avait un problème d'extrême droite, il protégerait les mosquées", chars)
    text = scenario_request(cfg, idea, [], chars, 60, stance="jordan-bardella")
    assert "raisonnement par l'absurde" in text and "Cette thèse est celle de Jordan Bardella" in text
    assert "Cette thèse est celle de" not in scenario_request(cfg, idea, [], chars, 60)
    assert list(ScenarioOut.model_fields)[0] == "thesis"      # written first: the reading comes before the script


def test_five_hooks_are_tried_and_the_first_line_names_the_anomaly_in_eight_words(cfg):
    """Retention analysis (17 Dec 2026): the everyday situation first, five hooks scored, the best developed; its
    first line in 8 words at most."""
    chars = [Character(slug="lena", name="Léna", tags=["héroïne"], source_images=["a.jpg"])]
    idea = news.IdeaOut(title="t", headline_ids=[], news="n", angle="a", characters=["lena"], new_characters=[])
    check = news.check_scenario(idea, chars, 20)
    sc = news.ScenarioOut(**_hooks("Le pain est interdit."), title="t", logline="l", cast=[news.CastOut(slug="lena", role="r")],
                          new_characters=[], script="0s | Gros plan | Léna. | LÉNA : « Le pain est interdit. »")
    assert check(sc) == []
    few = sc.model_copy(update={"hooks": sc.hooks[:2], "situation": ""})
    assert len(check(few)) == 2
    long = sc.model_copy(update={"script": "0s | Gros plan | Léna. | LÉNA : « Dans ce royaume il est désormais strictement "
                                           "interdit de dire que le pain est cher. »"})
    assert any("première réplique du script" in p for p in check(long))


def test_a_scenario_that_fails_the_control_is_written_again_with_the_critics_notes(cfg, monkeypatch):
    """Under 12/16, or 0 on « the anomaly reads without sound » or « a precise question »: written once again with the
    critic's notes, the better of the two kept."""
    chars = [Character(slug="lena", name="Léna", tags=["héroïne"], source_images=["a.jpg"])]
    idea = news.IdeaOut(title="t", headline_ids=[], news="n", angle="a", characters=["lena"], new_characters=[])
    reviews = iter([{"total": 13, "passed": False, "scores": [{"criterion": c, "score": 0 if i == 0 else 2, "why": "w"}
                                                             for i, c in enumerate(news.CRITERIA)], "fix": "montre l'anomalie"},
                    {"total": 15, "passed": True, "scores": [], "fix": ""}])
    monkeypatch.setattr(news, "review_scenario", lambda llm, sc: next(reviews))
    notes = []
    real = news._write_scenario
    monkeypatch.setattr(news, "_write_scenario", lambda *a: notes.append(a[6]) or real(*a))
    from animstudio.llm.mock import MockLLM
    sc = news.write_scenario(MockLLM(), cfg, idea, [], chars, 20, "mes consignes")
    assert sc.review["total"] == 15 and sc.review["rewritten"] and len(notes) == 2
    assert notes[1].startswith("mes consignes") and "13/16" in notes[1] and "montre l'anomalie" in notes[1]
    assert news.critique({"total": 9, "scores": [{"criterion": "x", "score": 1, "why": "y"}], "fix": ""}).count("x : 1/2") == 1
