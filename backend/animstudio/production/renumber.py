"""A production's files follow the scenes when the author adds or removes one.

The work folder names everything by scene number: voice takes `voix/s07_0_2_qwen.wav`, line ids `s07_0` in
lignes.json / choix.json / echantillons.json, `tmp/scene_07.json` (the lines' times the film reads), `tmp/s07_0.wav`,
`tmp/film_07.mp4`, and the keys of mise_en_scene_choisie.json. Removing scene 2 renumbers 3 as 2: without this, the
film would give scene 2 the lines and subtitles of the old scene 2, and every voice after it would be said again.
16 Dec 2026: three silent shots cut from "Le Marché de Noël" once its first clips were made.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

LINE_ID = re.compile(r"^s(\d{2})(_\d+)$")
FILE = re.compile(r"^(s|scene_|film_)(\d{2})((?:_|\.).*)$")


def _line_id(line_id: str, moves: dict[int, int | None]) -> str | None:
    m = LINE_ID.match(line_id)
    if not m or int(m.group(1)) not in moves:
        return line_id
    new = moves[int(m.group(1))]
    return None if new is None else f"s{new:02d}{m.group(2)}"


def _lines(lines: list[dict], moves: dict[int, int | None]) -> list[dict]:
    out = []
    for x in lines:
        new = _line_id(x.get("id", ""), moves)
        if new is None:
            continue
        out.append({**x, "id": new, **({"scene": moves.get(x["scene"], x["scene"])} if "scene" in x else {})})
    return out


def _json(path: Path, fix) -> None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):       # missing, or left empty by a failed clip (16 Dec 2026: it stopped a removal)
        return
    path.write_text(json.dumps(fix(data), indent=1, ensure_ascii=False), encoding="utf-8")


def follow(work: Path, moves: dict[int, int | None]) -> None:
    """moves: old scene number -> new one (None: the scene was removed; its files go). Numbers from 1."""
    moves = {old: new for old, new in moves.items() if old != new}
    if not moves or not work.is_dir():
        return
    renames = []
    for folder in (work / "voix", work / "tmp"):
        for f in sorted(folder.glob("*")) if folder.is_dir() else []:
            m = FILE.match(f.name)
            if not m or int(m.group(2)) not in moves:
                continue
            new = moves[int(m.group(2))]
            if new is None:
                f.unlink()
            else:
                renames.append((f, f.with_name(f"{m.group(1)}{new:02d}{m.group(3)}")))
    for f, _ in renames:                                    # in two passes: 3 -> 2 while 2 -> 1
        f.rename(f.with_name(f.name + ".renum"))
    for f, target in renames:
        f.with_name(f.name + ".renum").rename(target)
    voix, tmp = work / "voix", work / "tmp"
    _json(voix / "lignes.json", lambda lines: _lines(lines, moves))

    def ids(d: dict) -> dict:
        out = {}
        for k, v in d.items():
            new = _line_id(k, moves)
            if new is not None:
                m = FILE.match(v) if isinstance(v, str) else None
                if m and m.group(1) == "s" and int(m.group(2)) in moves and moves[int(m.group(2))] is not None:
                    v = f"s{moves[int(m.group(2))]:02d}{m.group(3)}"
                out[new] = v
        return out

    _json(voix / "choix.json", ids)
    _json(voix / "echantillons.json", ids)
    for f in tmp.glob("scene_[0-9][0-9].json") if tmp.is_dir() else []:
        _json(f, lambda info: {**info, "lines": _lines(info.get("lines", []), moves)})

    def staging(d: dict) -> dict:
        out = {}
        for k, v in d.items():
            new = moves.get(int(k), int(k)) if k.isdigit() else k
            if new is None:
                continue
            if isinstance(v, dict):
                v = {**v, "shots": [{**s, "lines": [i for i in (_line_id(x, moves) for x in s["lines"]) if i]}
                                    if "lines" in s else s for s in v.get("shots", [])]}
            out[str(new) if isinstance(new, int) else new] = v
        return out

    _json(work / "mise_en_scene_choisie.json", staging)


def chain_broken(prev, scene) -> bool:
    """A chained shot (it starts on the previous shot's last frame) whose previous shot does not show all its
    characters: it would start on someone else. Removing three scenes of "Le Marché de Noël" put Louise's
    announcement after a Léna shot, and Léna said Louise's lines (16 Dec 2026)."""
    return bool(scene.use_last_image) and (prev is None or not set(scene.characters) <= set(prev.characters))


def unchain_broken(c, project_id: str) -> list[int]:
    """Broken chains get their own start image again (drawn at the next images step; their prompt is written
    first, a chained shot has none). Returns the scenes' numbers."""
    from animstudio.core.schemas import Status
    scenes = c.repo.list_scenes(project_id)
    out = []
    for prev, scene in zip([None, *scenes[:-1]], scenes):
        if chain_broken(prev, scene):
            scene.use_last_image = False
            if scene.image_path:                # that frame came from the previous shot: it stays in the versions
                scene.image_path, scene.image_status, scene.image_validated = None, Status.DRAFT, False
            c.repo.save_scene(scene)
            out.append(scene.order + 1)
    return out
