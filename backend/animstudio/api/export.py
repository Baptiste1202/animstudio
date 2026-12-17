"""Step 7 (for now): download the clips as one zip, in film order, for editing elsewhere.

The zip holds the clips (01_…mp4, 02_…mp4), an SRT of the lines on the timeline of the real
clip durations (a starting point: each line is spread over its clip), and montage.txt (order,
durations, lines, TikTok caption). Videos are stored without recompression.

The edited film (animstudio.production.run, step "film") is stored under projects/<id>/film/; the summary lists it
so the page can offer it for download."""

from __future__ import annotations

import zipfile
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core import media
from animstudio.core.catalog import CatalogError
from animstudio.core.schemas import Project, Scene, slugify
from animstudio.production import music_film

router = APIRouter(prefix="/api/projects/{project_id}/export", tags=["export"])

# Stored name -> (label, suffix of the downloaded file name)
FILM_FILES = {"episode_sous_titres.mp4": ("avec sous-titres", "_sous_titres"), "episode.mp4": ("sans sous-titres", "")}


def film_key(project_id: str, name: str) -> str:
    return f"projects/{project_id}/film/{name}"


def _film(c: AppContext, project: Project) -> list[dict]:
    out = []
    for name, (label, suffix) in FILM_FILES.items():
        key = film_key(project.id, name)
        if c.storage.exists(key):
            st = c.storage.path(key).stat()
            out.append({"label": label, "name": f"{project.slug}{suffix}.mp4", "url": f"/media/{key}",
                        "size_mb": round(st.st_size / 1e6, 1), "updated_at": st.st_mtime})
    return out


def _selected(project: Project, include_unvalidated: bool) -> list[Scene]:
    return [s for s in project.scenes if s.video_path and (s.video_validated or include_unvalidated)]


def _name(s: Scene) -> str:
    label = "accroche" if s.is_hook else (slugify(s.summary, 40) if s.summary.strip() else "scene")
    return f"{s.order + 1:02d}_{label}.mp4"


def _srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def build_srt(scenes: list[tuple[Scene, float]], names: dict[str, str]) -> str:
    """Lines on the timeline of the clips placed end to end; each line gets an equal share of its clip."""
    blocks, t, n = [], 0.0, 1
    for scene, duration in scenes:
        lines = scene.dialogues
        for i, d in enumerate(lines):
            start = t + duration * i / len(lines)
            end = t + duration * (i + 1) / len(lines)
            who = names.get(d.character, d.character)
            blocks.append(f"{n}\n{_srt_time(start)} --> {_srt_time(end - 0.05)}\n{who} : {d.line}\n")
            n += 1
        t += duration
    return "\n".join(blocks)


def build_notes(project: Project, scenes: list[tuple[Scene, float]], names: dict[str, str], missing: list[Scene]) -> str:
    out = [f"{project.title}", "=" * len(project.title), ""]
    total = sum(d for _, d in scenes)
    out.append(f"{len(scenes)} clips, {total:.1f} s au total (durées réelles des clips).")
    if missing:
        out.append("Scènes absentes (pas de vidéo validée) : " + ", ".join(str(s.order + 1) for s in missing))
    out.append("")
    t = 0.0
    for scene, duration in scenes:
        out.append(f"{_name(scene)}  [{t:.1f} s → {t + duration:.1f} s]  clip {duration:.1f} s"
                   f" (scène prévue {scene.duration_s:g} s)")
        if scene.summary:
            out.append(f"    {scene.summary}")
        for d in scene.dialogues:
            out.append(f"    {names.get(d.character, d.character)} : « {d.line} »")
        if scene.ambience.strip():
            out.append(f"    ambiance : {scene.ambience.strip()}")
        if scene.sfx.strip():
            out.append(f"    bruitages : {scene.sfx.strip()}")
        t += duration
    out += ["", "Légende TikTok :", project.caption or "(aucune)",
            " ".join(f"#{h}" for h in project.hashtags)]
    if project.settings.ai_label:
        out += ["", "À la publication sur TikTok : cocher « Contenu généré par IA » (affiché au-dessus de la description)."]
    return "\n".join(out) + "\n"


def _duration(c: AppContext, scene: Scene) -> float:
    try:
        return round(media.probe_duration(c.storage.path(scene.video_path)), 3)
    except Exception:                       # noqa: BLE001 - ffprobe missing or unreadable file
        return scene.duration_s


def _names(c: AppContext, project: Project) -> dict[str, str]:
    out = {}
    for m in project.cast:
        try:
            char = c.library.load_snapshot(m.snapshot_dir) if m.snapshot_dir else c.library.get(m.slug)
            out[m.slug] = char.name
        except Exception:                   # noqa: BLE001 - a deleted character keeps its slug
            out[m.slug] = m.slug
    return out


@router.get("/summary")
def summary(project_id: str, include_unvalidated: bool = Query(False), c: AppContext = Depends(ctx)):
    project = c.repo.get_project(project_id)
    chosen = _selected(project, include_unvalidated)
    return {"files": [{"scene_id": s.id, "order": s.order, "name": _name(s), "validated": s.video_validated,
                       "url": f"/media/{s.video_path}"} for s in chosen],
            "missing": [s.order + 1 for s in project.scenes if s not in chosen],
            "size_mb": round(sum(c.storage.path(s.video_path).stat().st_size for s in chosen
                                 if c.storage.path(s.video_path).is_file()) / 1e6, 1),
            "film": _film(c, project),
            # music mode: the shots whose choice changed since the clip was made (0: a shot removed)
            "film_outdated": music_film.outdated(c, project) if project.mode == "musique" else []}


@router.post("/music-film")
def build_music_film(project_id: str, c: AppContext = Depends(ctx)):
    """Music mode: every shot laid on its moment of the song, the whole song underneath (production/music_film.py).
    A couple of minutes of encoding, on the processor: the card keeps generating meanwhile."""
    try:
        return music_film.build(c, c.repo.get_project(project_id))
    except ValueError as e:
        raise CatalogError(str(e)) from e


@router.get("/clips.zip")
def clips_zip(project_id: str, include_unvalidated: bool = Query(False), c: AppContext = Depends(ctx)):
    project = c.repo.get_project(project_id)
    chosen = _selected(project, include_unvalidated)
    if not chosen:
        raise CatalogError("aucun clip à exporter : valide des vidéos à l'étape 6")
    names = _names(c, project)
    timed = [(s, _duration(c, s)) for s in chosen]
    missing = [s for s in project.scenes if s not in chosen]
    tmp: Path = c.storage.path(f"tmp/export/{uuid4().hex}.zip")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(tmp, "w") as z:
        for s, _ in timed:
            z.write(c.storage.path(s.video_path), f"clips/{_name(s)}", compress_type=zipfile.ZIP_STORED)
        z.writestr("sous-titres.srt", build_srt(timed, names), compress_type=zipfile.ZIP_DEFLATED)
        z.writestr("montage.txt", build_notes(project, timed, names, missing), compress_type=zipfile.ZIP_DEFLATED)
    filename = f"{project.slug}_clips{'' if include_unvalidated else '_valides'}.zip"
    return FileResponse(tmp, media_type="application/zip", filename=filename,
                        background=BackgroundTask(tmp.unlink, missing_ok=True))
