"""Projects, their cast and their scenes."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from animstudio.core import story_lock
from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core.catalog import CatalogError, load_mode, load_styles
from animstudio.core.schemas import (Bible, CastMember, Hook, Project, ProjectSettings, Scene, Status, keep_script,
                                     story_text)
from animstudio.pipeline.story import adapt_scene_prompts, mentions, script_hash

router = APIRouter(prefix="/api/projects", tags=["projects"])

SCENE_EDITABLE = {
    "summary", "script_excerpt", "characters", "location", "view", "video_prompt_override", "image_prompt", "animation_prompt", "camera", "dialogues",
    "sfx", "ambience", "card", "whole_in_edit", "in_edit", "outfits", "duration_s", "use_last_image", "on_beat", "lips_off", "end_image_prompt", "end_location", "video_provider", "voice_method", "lipsync_method",
    "validated", "image_validated", "animation_validated", "video_validated",
}


def _validate_settings(c: AppContext, project: Project) -> None:
    mode = load_mode(c.root, project.mode)
    if project.style not in {s.id for s in load_styles(c.root)}:
        raise CatalogError(f"style inconnu : {project.style}")
    if mode.allowed_styles and project.style not in mode.allowed_styles:
        raise CatalogError(f"style non autorisé dans ce mode : {project.style}")
    s = project.settings
    if s.rhythm not in mode.rhythms:
        raise CatalogError(f"rythme inconnu : {s.rhythm}")
    for field in ("tone", "audience", "dialogue_density"):
        allowed = mode.options.get(field)
        if allowed and getattr(s, field) not in allowed:
            raise CatalogError(f"valeur inconnue pour {field} : {getattr(s, field)}")
    if not 15 <= project.target_duration_s <= 600:
        raise CatalogError("durée cible hors limites (15 à 600 s)")


def _with_cost(c: AppContext, p: Project) -> dict:
    stale = p.analysis is not None and p.analysis.script_hash != script_hash(p.script)
    return {**p.model_dump(mode="json"), "spent_usd": c.costs.total(p.id), "analysis_stale": stale}


@router.get("")
def list_projects(c: AppContext = Depends(ctx)):
    return [_with_cost(c, p) for p in c.repo.list_projects()]


class ProjectCreate(BaseModel):
    title: str
    mode: str = "dessin_anime"
    script: str = ""


@router.post("")
def create_project(body: ProjectCreate, c: AppContext = Depends(ctx)):
    mode = load_mode(c.root, body.mode)
    d = mode.defaults
    settings = ProjectSettings(**{k: v for k, v in d.items() if k in ProjectSettings.model_fields})
    # A new project takes the style the characters are in (page Personnages), when the mode allows it.
    style = c.library.active_style()
    if mode.allowed_styles and style not in mode.allowed_styles:
        style = d.get("style", "illustratif_2d")
    project = Project(
        slug=c.repo.unique_slug(body.title), title=body.title.strip() or "Sans titre", mode=mode.id,
        style=style, settings=settings,
        target_duration_s=d.get("target_duration_s", 60), language=d.get("language", "fr"), script=body.script,
    )
    _validate_settings(c, project)
    return _with_cost(c, c.repo.save_project(project))


@router.get("/{project_id}")
def get_project(project_id: str, c: AppContext = Depends(ctx)):
    return _with_cost(c, c.repo.get_project(project_id))


class ProjectUpdate(BaseModel):
    title: str | None = None
    mode: str | None = None                   # "dessin_anime" (Histoire) or "musique": the shots follow the song
    stance: str | None = None                 # who is right in this episode (slug); "": Léna
    episode: int | None = None
    script: str | None = None
    style: str | None = None
    settings: dict | None = None
    target_duration_s: int | None = None
    language: str | None = None
    budget_usd: float | None = None
    current_step: int | None = None
    bible: Bible | None = None
    caption: str | None = None
    hashtags: list[str] | None = None
    answers: dict[str, str] | None = None     # clarification answers, by question id
    hook: Hook | None = None                  # hook variants edited by the author


@router.patch("/{project_id}")
def update_project(project_id: str, body: ProjectUpdate, c: AppContext = Depends(ctx)):
    changes = body.model_dump(exclude_unset=True)
    if "script" in changes:
        story_lock.refuse_if_busy(project_id)
    project = c.repo.get_project(project_id, with_scenes=False)
    answers = changes.pop("answers", None)
    if answers is not None:
        if project.analysis is None:
            raise CatalogError("lance d'abord l'analyse du scénario")
        for q in project.analysis.questions:
            if q.id in answers:
                q.answer = answers[q.id].strip()
        changes["analysis"] = project.analysis.model_dump()
    if changes.get("hook") is not None:
        hook = Hook.model_validate(changes["hook"])
        if hook.chosen and hook.chosen not in {v.id for v in hook.variants}:
            raise CatalogError("accroche choisie inconnue")
    if "script" in changes:
        keep_script(project, changes.pop("script") or "", "modifié à la main")
        changes["script"], changes["script_history"] = project.script, [v.model_dump() for v in project.script_history]
    if "settings" in changes:
        changes["settings"] = project.settings.model_copy(update=changes["settings"]).model_dump()
    if changes.get("mode") and changes["mode"] != project.mode:
        # a new mode brings its own pace (the music mode's epic one); the other settings stay the author's
        rhythm = load_mode(c.root, changes["mode"]).defaults.get("rhythm")
        settings = changes.get("settings") or project.settings.model_dump()
        changes["settings"] = {**settings, **({"rhythm": rhythm} if rhythm else {})}
    if "title" in changes:
        changes["slug"] = c.repo.unique_slug(changes["title"], exclude_id=project.id)
    if changes.get("episode") is not None and changes["episode"] < 1:
        raise CatalogError("le numéro d'épisode commence à 1")
    if changes.get("current_step") is not None and not 1 <= changes["current_step"] <= 7:
        raise CatalogError("étape inconnue")
    updated = Project.model_validate({**project.model_dump(), **changes})
    _validate_settings(c, updated)
    c.repo.save_project(updated)
    return get_project(project_id, c)


@router.delete("/{project_id}")
def delete_project(project_id: str, c: AppContext = Depends(ctx)):
    c.repo.get_project(project_id, with_scenes=False)   # 404 if unknown
    c.repo.delete_project(project_id)
    c.storage.delete(f"projects/{project_id}")
    return {"deleted": project_id}


# --- generated files ---

MEDIA_KINDS = {
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
    ".mp4": "video", ".webm": "video", ".mov": "video",
    ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".ogg": "audio",
}
HIDDEN_DIRS = {"_send", "cast"}   # compacted copies sent to RunPod, character snapshots


@router.get("/{project_id}/files")
def project_files(project_id: str, c: AppContext = Depends(ctx)):
    """Images, clips and audio produced for a project, newest first, for the gallery."""
    c.repo.get_project(project_id, with_scenes=False)   # 404 if unknown
    root = c.storage.path(f"projects/{project_id}")
    if not root.is_dir():
        return []
    files = []
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        kind = MEDIA_KINDS.get(p.suffix.lower())
        if not p.is_file() or not kind or HIDDEN_DIRS & set(rel.parts[:-1]):
            continue
        key = c.storage.key_of(p)
        stat = p.stat()
        files.append({"key": key, "url": f"/media/{key}", "name": rel.as_posix(), "kind": kind,
                      "size": stat.st_size, "modified": stat.st_mtime})
    return sorted(files, key=lambda f: f["modified"], reverse=True)


# --- cast ---

class CastAdd(BaseModel):
    slug: str
    role: str | None = None


@router.post("/{project_id}/cast")
def add_cast(project_id: str, body: CastAdd, c: AppContext = Depends(ctx)):
    """Add a library character (or move it to its latest version); the project keeps a copy
    of the version used."""
    project = c.repo.get_project(project_id, with_scenes=False)
    char = c.library.get(body.slug)
    key = c.library.snapshot(char.slug, f"projects/{project.id}/cast/{char.slug}_v{char.version}")
    previous = next((m for m in project.cast if m.slug == char.slug), None)
    role = body.role if body.role is not None else (previous.role if previous else "")
    member = CastMember(character_id=char.id, slug=char.slug, character_version=char.version, snapshot_dir=key,
                        role=role.strip())
    project.cast = [member if m.slug == char.slug else m for m in project.cast] if previous else [*project.cast, member]
    c.repo.save_project(project)
    return get_project(project_id, c)


class CastRole(BaseModel):
    role: str


@router.patch("/{project_id}/cast/{slug}")
def set_cast_role(project_id: str, slug: str, body: CastRole, c: AppContext = Depends(ctx)):
    project = c.repo.get_project(project_id, with_scenes=False)
    member = next((m for m in project.cast if m.slug == slug), None)
    if member is None:
        raise CatalogError(f"{slug} n'est pas au casting")
    member.role = body.role.strip()
    c.repo.save_project(project)
    return get_project(project_id, c)


@router.delete("/{project_id}/cast/{slug}")
def remove_cast(project_id: str, slug: str, c: AppContext = Depends(ctx)):
    project = c.repo.get_project(project_id, with_scenes=False)
    project.cast = [m for m in project.cast if m.slug != slug]
    c.repo.save_project(project)
    return get_project(project_id, c)


# --- scenes ---

class SceneInsert(BaseModel):
    after_order: int | None = None   # None = at the end


@router.post("/{project_id}/scenes")
def insert_scene(project_id: str, body: SceneInsert, c: AppContext = Depends(ctx)):
    c.repo.get_project(project_id, with_scenes=False)
    from animstudio.api.production import check_not_producing      # local: avoids an import cycle
    check_not_producing(c, project_id)
    scenes = c.repo.list_scenes(project_id)
    after = body.after_order if body.after_order is not None else (scenes[-1].order if scenes else -1)
    for sc in scenes:
        if sc.order > after:
            sc.order += 1
            c.repo.save_scene(sc)
    c.repo.save_scene(Scene(project_id=project_id, order=after + 1, summary="Nouvelle scène"))
    c.repo.renumber(project_id)
    _files_follow(c, project_id, [sc.id for sc in scenes])
    return get_project(project_id, c)


def _files_follow(c: AppContext, project_id: str, before: list[str]) -> None:
    """The production's files (voices, line times, staging) follow the scenes' new numbers, and a chained shot
    that now follows someone else's shot gets its own start image."""
    from animstudio.api.production import _found
    from animstudio.production import renumber
    renumber.unchain_broken(c, project_id)
    work = _found(c, project_id)
    if work is None:
        return
    after = {sc.id: sc.order + 1 for sc in c.repo.list_scenes(project_id)}
    renumber.follow(work, {i + 1: after.get(sid) for i, sid in enumerate(before)})


PROMPT_FIELDS = ("image_prompt", "end_image_prompt", "animation_prompt")


def _cast_names(c: AppContext, project: Project) -> dict[str, tuple[str, str]]:
    """slug -> (name, short look) of the project's cast, as frozen in the project."""
    out = {}
    for m in project.cast:
        ch = c.library.load_snapshot(m.snapshot_dir) if m.snapshot_dir else c.library.get(m.slug)
        out[m.slug] = (ch.name, ", ".join(x for x in (ch.description, ch.outfit) if x)[:300])
    return out


def _follow_characters(c: AppContext, project_id: str, scene: Scene, changes: dict) -> None:
    """Saved from the Découpage: the prompts must agree with the characters ticked. Rewrite them (local
    LLM) when they name a cast member who is not ticked (removed now or earlier), or when a character
    was just ticked and no prompt names them."""
    before, after = scene.characters, changes["characters"]
    cast = _cast_names(c, c.repo.get_project(project_id, with_scenes=False))
    removed_slugs = [s for s in cast if s not in after]
    added_slugs = [s for s in after if s not in before]
    name = lambda s: cast.get(s, (s, ""))[0]   # noqa: E731
    prompts = {k: changes.get(k, getattr(scene, k)) for k in PROMPT_FIELDS}
    removed = [name(s) for s in removed_slugs if any(mentions(name(s), v) for v in prompts.values())]
    added = [name(s) for s in added_slugs if not any(mentions(name(s), v) for v in prompts.values())]
    if not removed and not added:
        return                                 # the prompts already agree with the new characters
    changes.update(adapt_scene_prompts(c.llm, project_id, prompts, [name(s) for s in after], removed, added,
                                       {cast[s][0]: cast[s][1] for s in added_slugs if s in cast}))


@router.patch("/{project_id}/scenes/{scene_id}")
def update_scene(project_id: str, scene_id: str, changes: dict, c: AppContext = Depends(ctx)):
    scene = c.repo.get_scene(scene_id)
    if scene.project_id != project_id:
        raise CatalogError("cette scène n'appartient pas à ce projet")
    follow = changes.pop("follow_characters", False)   # Découpage: rewrite the prompts if the cast changed
    unknown = set(changes) - SCENE_EDITABLE
    if unknown:
        raise CatalogError(f"champs non modifiables : {', '.join(sorted(unknown))}")
    if "video_provider" in changes and changes["video_provider"] not in c.cfg.providers.get("video", {}):
        raise CatalogError(f"modèle vidéo inconnu : {changes['video_provider']}")
    # prompts written in this request by the author or the director (not by the cast rewrite below)
    written = any(k in changes and changes[k] != getattr(scene, k) for k in (*PROMPT_FIELDS, "camera"))
    if follow and "characters" in changes:
        _follow_characters(c, project_id, scene, changes)
    if "end_image_prompt" in changes and not changes["end_image_prompt"].strip():
        changes.update(end_image_path=None, end_image_status=Status.DRAFT, end_image_error="")   # no longer aimed at
    if scene.image_path and any(k in changes and changes[k] != getattr(scene, k) for k in ("animation_prompt", "camera")):
        changes["animation_image"] = scene.image_path   # written by the author with the image in front of them
    new = Scene.model_validate({**scene.model_dump(), **changes})
    # What happens or a line changed: the prompts were written for the story as it was (kept until they follow).
    # Prompts written now by the author or the director follow the scene as it is.
    if written:
        new.prompts_written_for = ""
    elif story_text(new) != story_text(scene) and not scene.prompts_written_for:
        new.prompts_written_for = story_text(scene)
    if new.prompts_written_for == story_text(new):
        new.prompts_written_for = ""                   # changed back as it was
    c.repo.save_scene(new)
    c.repo.renumber(project_id)          # durations changed -> timecodes
    return get_project(project_id, c)


@router.delete("/{project_id}/scenes/{scene_id}")
def delete_scene(project_id: str, scene_id: str, c: AppContext = Depends(ctx)):
    from animstudio.api.production import check_not_producing
    check_not_producing(c, project_id)
    before = [sc.id for sc in c.repo.list_scenes(project_id)]
    c.repo.delete_scene(scene_id)        # 409 for the hook scene
    _files_follow(c, project_id, before)
    return get_project(project_id, c)
