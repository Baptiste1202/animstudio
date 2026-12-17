"""Music mode in the app: the song references, and each project's song (lyrics, versions, the one chosen)."""

from __future__ import annotations

import json
import os
import subprocess
import sys

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core.catalog import CatalogError
from animstudio.pipeline import music
from animstudio.production import song
from animstudio.production.voices import _alive

router = APIRouter(tags=["music"])


@router.get("/api/music/references")
def references(c: AppContext = Depends(ctx)):
    return [{k: r.get(k) for k in ("slug", "title", "artist", "bpm", "style_tags", "usage")}
            for r in music.references(c.storage.root)]


def _status(c: AppContext, pid: str) -> dict:
    path = song.folder(c, pid) / "statut.json"
    status = json.loads(path.read_text()) if path.is_file() else {}
    if status.get("state") == "running" and not _alive(int(status.get("pid") or 0)):
        status["state"], status["error"] = "failed", status.get("error") or "le calcul s'est arrêté"
    return status


@router.get("/api/projects/{project_id}/music")
def project_music(project_id: str, c: AppContext = Depends(ctx)):
    project = c.repo.get_project(project_id, with_scenes=False)
    f = song.folder(c, project_id) / "chanson.json"
    versions, trials = song.tests(c, project_id)
    return {"reference": project.music_reference, "chosen": project.music_chosen,
            "song": json.loads(f.read_text()) if f.is_file() else None,
            "lyrics": (f.parent / "paroles.txt").read_text() if (f.parent / "paroles.txt").is_file() else "",
            "proposals": versions, "trials": trials, "ratings": song.ratings(c, project_id), "status": _status(c, project_id),
            "lyrics_stale": song.lyrics_stale(c, project_id),
            "composers": [{"id": k, "name": v} for k, v in song.COMPOSERS.items()]}


class Compose(BaseModel):
    reference: str
    n: int = 3                     # versions by each composer
    models: list[str] = ["heartmula_rl"]    # composers (song.COMPOSERS), the author ticks them
    rewrite: bool = False          # the lyricist writes the song again (else the versions use the same lyrics)


@router.post("/api/projects/{project_id}/music")
def compose(project_id: str, body: Compose, c: AppContext = Depends(ctx)):
    if c.cfg.mock:
        raise CatalogError("mode simulation : la musique utilise les vrais modèles de la tour, désactive-le")
    if not (c.storage.root / music.SONGS / body.reference / "musique.json").is_file():
        raise CatalogError(f"morceau de référence inconnu : {body.reference}")
    if not body.models or set(body.models) - set(song.COMPOSERS):
        raise CatalogError("choisis au moins un compositeur parmi : " + ", ".join(song.COMPOSERS.values()))
    if not 1 <= body.n <= 6 or body.n * len(body.models) > 12:
        raise CatalogError("de 1 à 6 versions par compositeur, 12 au plus à la fois")
    if _status(c, project_id).get("state") == "running":
        raise CatalogError("une chanson est déjà en cours pour ce projet")
    project = c.repo.get_project(project_id, with_scenes=False)
    if project.music_reference != body.reference:
        project.music_reference = body.reference
        c.repo.save_project(project)
    out = song.folder(c, project_id)
    out.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-m", "animstudio.production.song", project_id, "--reference", body.reference,
           "--n", str(body.n), "--composers", ",".join(body.models)] + (["--rewrite"] if body.rewrite else [])
    with open(out / "musique.log", "a", encoding="utf-8") as log:
        log.write(f"\n### {' '.join(cmd[1:])}\n")
        log.flush()
        p = subprocess.Popen(cmd, cwd=c.cfg.root, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                             env={**os.environ, "PYTHONUNBUFFERED": "1"})
    song.save_status(c, project_id, state="running", pid=p.pid, error="")
    return project_music(project_id, c)


class Choose(BaseModel):
    name: str                      # a version's file name, "" to choose none


@router.put("/api/projects/{project_id}/music/chosen")
def choose(project_id: str, body: Choose, c: AppContext = Depends(ctx)):
    if body.name and body.name not in {p["name"] for p in song.proposals(c, project_id)}:
        raise CatalogError("version inconnue")
    project = c.repo.get_project(project_id, with_scenes=False)
    project.music_chosen = body.name
    c.repo.save_project(project)
    return project_music(project_id, c)


class Rate(BaseModel):
    name: str                      # a version's, voice trial's or bench composition's file name
    stars: int | None              # 0 to 5; None to remove the rating


@router.put("/api/projects/{project_id}/music/ratings")
def rate(project_id: str, body: Rate, c: AppContext = Depends(ctx)):
    c.repo.get_project(project_id, with_scenes=False)          # 404 if unknown
    try:
        song.rate(c, project_id, body.name, body.stars)
    except ValueError as e:
        raise CatalogError(str(e)) from None
    return project_music(project_id, c)


@router.get("/api/projects/{project_id}/music/listen")
def listen_to_chosen(project_id: str, c: AppContext = Depends(ctx)):
    """What the director hears in the chosen version: its moments, sung or not, and the music's energy."""
    try:
        moments, text = song.listening(c, project_id)
        project = c.repo.get_project(project_id, with_scenes=False)
        manual = song.cuts_file(c, project_id, project.music_chosen).is_file()
    except ValueError as e:
        raise CatalogError(str(e)) from None
    return {"moments": moments, "text": text, "manual": manual}


class Cuts(BaseModel):
    cuts: list[float] | None       # the start time of each moment; None: the automatic cut


@router.post("/api/projects/{project_id}/music/cuts/preview")
def preview_cuts(project_id: str, body: Cuts, c: AppContext = Depends(ctx)):
    """The moments as this cut would make them, nothing saved (the author tries a cut before validating it)."""
    try:
        moments, text = song.listening(c, project_id, body.cuts)
    except ValueError as e:
        raise CatalogError(str(e)) from None
    return {"moments": moments, "text": text, "manual": body.cuts is not None}


@router.put("/api/projects/{project_id}/music/cuts")
def save_cuts(project_id: str, body: Cuts, c: AppContext = Depends(ctx)):
    """The author's cut of the chosen version, used by the next cut into scenes."""
    try:
        song.save_cuts(c, project_id, body.cuts)
    except ValueError as e:
        raise CatalogError(str(e)) from None
    return listen_to_chosen(project_id, c)


class Adopt(BaseModel):
    name: str                      # a bench composition's file name (essais/)


@router.post("/api/projects/{project_id}/music/adopt")
def adopt(project_id: str, body: Adopt, c: AppContext = Depends(ctx)):
    """A composer's trial becomes a version (cut, its lines placed) and the episode's song."""
    if _status(c, project_id).get("state") == "running":
        raise CatalogError("une chanson est en cours de composition : attends qu'elle finisse")
    try:
        name = song.adopt(c, project_id, body.name)
    except ValueError as e:
        raise CatalogError(str(e)) from None
    return choose(project_id, Choose(name=name), c)
