import json

from animstudio.production import renumber


def test_files_follow_a_removed_scene(tmp_path):
    voix, tmp = tmp_path / "voix", tmp_path / "tmp"
    voix.mkdir(), tmp.mkdir()
    lines = [{"id": f"s0{n}_0", "scene": n, "char": "lena", "text": f"ligne {n}", "emotion": "happy"} for n in (1, 2, 3)]
    (voix / "lignes.json").write_text(json.dumps(lines))
    (voix / "choix.json").write_text(json.dumps({f"s0{n}_0": f"s0{n}_0_2_qwen.wav" for n in (1, 2, 3)}))
    (voix / "echantillons.json").write_text(json.dumps({f"s0{n}_0": "a.wav" for n in (1, 2, 3)}))
    for n in (1, 2, 3):
        (voix / f"s0{n}_0_2_qwen.wav").write_text(f"voix {n}")
        (tmp / f"scene_0{n}.json").write_text(json.dumps({"lines": [lines[n - 1]]}))
        (tmp / f"scene_0{n}_voix_pad.wav").write_text(f"pad {n}")
    (tmp_path / "mise_en_scene_choisie.json").write_text(json.dumps({"3": "calme"}))
    (tmp / "scene_04.json").write_text("")             # a failed clip leaves its file empty

    renumber.follow(tmp_path, {1: 1, 2: None, 3: 2, 4: 3})

    assert (voix / "s02_0_2_qwen.wav").read_text() == "voix 3"
    assert not (voix / "s03_0_2_qwen.wav").exists()
    assert (tmp / "scene_02_voix_pad.wav").read_text() == "pad 3"
    assert [x["id"] for x in json.loads((voix / "lignes.json").read_text())] == ["s01_0", "s02_0"]
    assert json.loads((voix / "lignes.json").read_text())[1]["text"] == "ligne 3"
    assert json.loads((voix / "choix.json").read_text()) == {"s01_0": "s01_0_2_qwen.wav", "s02_0": "s02_0_2_qwen.wav"}
    assert json.loads((tmp / "scene_02.json").read_text())["lines"][0] == {**lines[2], "id": "s02_0", "scene": 2}
    assert json.loads((tmp_path / "mise_en_scene_choisie.json").read_text()) == {"2": "calme"}
    assert (tmp / "scene_03.json").read_text() == ""


def test_a_chained_shot_that_follows_someone_else_is_broken():
    from animstudio.core.schemas import Scene
    from animstudio.production.renumber import chain_broken
    louise = Scene(project_id="p", id="a", order=0, summary="", characters=["louise"])
    lena = Scene(project_id="p", id="b", order=1, summary="", characters=["lena"])
    after_lena = Scene(project_id="p", id="c", order=2, summary="", characters=["louise"], use_last_image=True)
    after_louise = Scene(project_id="p", id="d", order=1, summary="", characters=["louise"], use_last_image=True)
    assert chain_broken(lena, after_lena)
    assert not chain_broken(louise, after_louise)
    assert chain_broken(None, after_louise)
    assert not chain_broken(lena, louise)                # not chained
