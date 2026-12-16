"""The looping episode (16 Dec 2026): the last shot lands on the first shot's start image, the edit keeps both,
and the agents write an ending that leads back to the opening instead of concluding."""

from animstudio.core.catalog import load_mode
from animstudio.core.schemas import Project, Scene
from animstudio.pipeline import director, story
from animstudio.production.episode import loop_end

from tests.test_story import _ctx


def _project(loop: bool, n: int = 3) -> Project:
    p = Project(slug="t", title="T")
    p.settings = p.settings.model_copy(update={"loop": loop})
    p.scenes = [Scene(project_id=p.id, order=i, image_path=f"img/{i}.png", summary=f"scène {i + 1}",
                      characters=["macron"], image_prompt=f"Macron shot {i + 1}") for i in range(n)]
    return p


def test_the_last_shot_lands_on_the_first_image():
    p = _project(True)
    assert loop_end(p, p.scenes[-1]) == "img/0.png"
    assert loop_end(p, p.scenes[1]) is None and loop_end(p, p.scenes[0]) is None
    assert loop_end(_project(False), _project(False).scenes[-1]) is None
    one = _project(True, n=1)
    assert loop_end(one, one.scenes[0]) is None          # a single shot does not land on itself


def test_episodes_made_before_the_rule_do_not_loop(root):
    assert Project(slug="t", title="T").settings.loop is False      # an old project file has no loop field
    assert load_mode(root, "dessin_anime").defaults.get("loop") is True   # a new project loops


def test_the_agents_write_a_looping_ending(root):
    assert story.LOOP_RULE in story.breakdown_task(_ctx(root, loop=True))
    assert story.LOOP_RULE not in story.breakdown_task(_ctx(root, loop=False))
    ctx = _ctx(root, loop=True)
    ctx.project.scenes = _project(True).scenes
    last = ctx.project.scenes[-1]
    assert "Macron shot 1" in director.director_request(ctx, last)
    assert "tourne en boucle" not in director.director_request(ctx, ctx.project.scenes[1])


def test_the_edit_takes_the_timings_of_the_chosen_version(tmp_path):
    # Montage panel (16 Dec 2026): the author may put an older version in the film
    import json
    from animstudio.core.schemas import Version
    from animstudio.production.episode import version_info
    (tmp_path / "tmp").mkdir()
    s = Scene(project_id="p", order=2, video_path="v/2.mp4",
              versions=[Version(n=1, kind="video", path="v/1.mp4"), Version(n=2, kind="video", path="v/2.mp4")])
    latest = {"clip_s": 4.0, "lines": [{"id": "l1", "start": 0.3, "end": 2.0, "text": "a"}]}
    (tmp_path / "tmp" / "scene_03.json").write_text(json.dumps(latest))
    assert version_info(tmp_path, s, 4.0) == (latest, True)           # made before the timings per version
    s.video_path = "v/1.mp4"
    assert version_info(tmp_path, s, 5.2) == (latest, False)          # another length: kept whole, lines for subtitles
    own = {**latest, "clip_s": 5.2}
    (tmp_path / "tmp" / "scene_03_v1.json").write_text(json.dumps(own))
    assert version_info(tmp_path, s, 5.2) == (own, True)
    assert Scene(project_id="p", order=0).in_edit is True
