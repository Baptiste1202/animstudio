"""The series bible (serie.yaml): one file read by the news agent and the story agents, edited in the app."""

from animstudio.core.series import Series, load_series, save_series
from animstudio.pipeline import news, story

from tests.test_story import _ctx


def test_the_repository_bible_holds_every_section(root):
    s = load_series(root)
    assert s.name and s.universe and s.satire and s.language and s.opening and s.ending
    assert any("jamais sur Léna" in r for r in s.opening)


def test_saved_bible_reads_back_the_same(root):
    s = Series(name=" Série ", universe="Un monde.", satire=["Règle 1", "  "], language=["Parler simple"],
               opening=["Ouvrir fort"], ending=["Finir sur Léna"])
    saved = save_series(root, s)
    assert saved.satire == ["Règle 1"] and load_series(root) == saved
    assert (root / "serie.yaml").read_text(encoding="utf-8").startswith("# La bible de la série")


def test_every_agent_reads_the_bible(root, cfg):
    save_series(root, Series(universe="Univers témoin.", satire=["Satire témoin"], language=["Langue témoin"],
                             opening=["Ouverture témoin"], ending=["Fin témoin"]))
    idea = news.IdeaOut(title="t", headline_ids=[], news="n", angle="a", characters=[], new_characters=[])
    text = news.scenario_request(cfg, idea, [], [], 60)
    assert all(w in text for w in ("Univers témoin", "Satire témoin", "Langue témoin", "Ouverture témoin", "Fin témoin"))
    assert "Satire témoin" in news.ideas_request(cfg, [], [], 3)
    ctx = _ctx(root)
    ctx.series = load_series(root)
    brief = story.brief(ctx)
    assert all(w in brief for w in ("Univers témoin", "Satire témoin", "Langue témoin", "Ouverture témoin", "Fin témoin"))


def test_saving_keeps_the_hand_written_file(root, tmp_path):
    # the app's save writes the file as it is written by hand: comments, the universe as a block, one rule per line
    text = (root / "serie.yaml").read_text(encoding="utf-8")
    tmp_path = tmp_path / "copie"
    tmp_path.mkdir()
    save_series(tmp_path, load_series(root))
    assert (tmp_path / "serie.yaml").read_text(encoding="utf-8") == text
    odd = Series(name="Nom : avec # dièse", universe="Ligne « une » : x\n\nLigne 2 'quote'  ",
                 satire=['Des "guillemets" et une # dans une règle'], ending=["- tiret: deux points"])
    saved = save_series(tmp_path, odd)
    assert load_series(tmp_path) == saved and saved.universe == "Ligne « une » : x\n\nLigne 2 'quote'\n"
