"""Scenario agent endpoints (steps 1 to 4). Each POST is one Claude call, logged in the
costs; the answer is stored in the project and the updated project is returned."""

from __future__ import annotations

import base64
import io

from fastapi import APIRouter, Depends
from PIL import Image
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.api.projects import get_project
from animstudio.context import AppContext
from animstudio.core import story_lock
from animstudio.core.series import Series, load_series
from animstudio.core.budget import guard
from animstudio.core.catalog import CatalogError, load_mode, load_styles
from animstudio.core.repository import HookSceneProtected
from animstudio.core.schemas import Hook, Project, Scene, Status, Version
from animstudio.pipeline import director, story
from animstudio.production import song

router = APIRouter(prefix="/api/projects/{project_id}/story", tags=["story"])

MIN_SCRIPT_CHARS = 20


def _context(c: AppContext, project: Project) -> story.StoryContext:
    mode = load_mode(c.root, project.mode)
    style = next((s for s in load_styles(c.root) if s.id == project.style), None)
    if style is None:
        raise CatalogError(f"style inconnu : {project.style}")
    cast = []
    for m in project.cast:
        char = c.library.load_snapshot(m.snapshot_dir) if m.snapshot_dir else c.library.get(m.slug)
        cast.append((m, char))
    return story.StoryContext(project=project, mode=mode, style=style, cast=cast, places=c.places.list(),
                              series=load_series(c.cfg.root) if project.settings.in_series else Series())


STEP_NAMES = {"analyze": "analyse", "bible": "bible", "hooks": "accroches", "breakdown": "découpage"}


def _run(c: AppContext, project_id: str, step: str, confirmed: bool, fn):
    """Budget guard, call, cost of the call, updated project. The project is held meanwhile (story_lock): its
    scenario cannot change under the agent, and the agent writes its result on a fresh copy (_fresh)."""
    with story_lock.working(project_id, STEP_NAMES.get(step, step)):
        project = c.repo.get_project(project_id)
        if len(project.script.strip()) < MIN_SCRIPT_CHARS and not project.cast:
            raise CatalogError("écris d'abord un pseudo-scénario (quelques phrases) ou choisis un casting")
        guard(c.cfg, c.costs, project, story.estimate_usd(c.cfg, step), confirmed)
        before = c.costs.total(project.id)
        fn(project, _context(c, project))
    return {"project": get_project(project_id, c), "cost_usd": round(c.costs.total(project.id) - before, 4),
            "mock": c.cfg.mock}


class Run(BaseModel):
    confirmed: bool = False


@router.get("/estimates")
def estimates(project_id: str, c: AppContext = Depends(ctx)):
    c.repo.get_project(project_id, with_scenes=False)
    return {"estimate_usd": {s: story.estimate_usd(c.cfg, s) for s in story.TOKENS},
            "model": c.cfg.llm.model, "mock": c.cfg.mock}


@router.post("/analyze")
def analyze(project_id: str, body: Run, c: AppContext = Depends(ctx)):
    """Step 1: logline, characters found (matched to the cast), clarification questions."""
    def fn(project: Project, sc: story.StoryContext):
        analysis = story.analyze(c.llm, sc)
        fresh = _fresh(c, project_id)
        fresh.analysis, fresh.current_step = analysis, max(fresh.current_step, 2)
        c.repo.save_project(fresh)
    return _run(c, project_id, "analyze", body.confirmed, fn)


@router.post("/bible")
def bible(project_id: str, body: Run, c: AppContext = Depends(ctx)):
    """Step 3: locations, palette, mood (replaces the current bible)."""
    def fn(project: Project, sc: story.StoryContext):
        bible = story.propose_bible(c.llm, sc)
        fresh = _fresh(c, project_id)
        fresh.bible, fresh.current_step = bible, max(fresh.current_step, 3)
        c.repo.save_project(fresh)
    return _run(c, project_id, "bible", body.confirmed, fn)


@router.post("/hooks")
def hooks(project_id: str, body: Run, c: AppContext = Depends(ctx)):
    """Step 4a: hook variants (replaces the previous ones and the choice)."""
    def fn(project: Project, sc: story.StoryContext):
        variants = story.propose_hooks(c.llm, sc)
        fresh = _fresh(c, project_id)
        fresh.hook, fresh.current_step = Hook(variants=variants), max(fresh.current_step, 4)
        c.repo.save_project(fresh)
    return _run(c, project_id, "hooks", body.confirmed, fn)


@router.post("/redo")
def redo(project_id: str, body: Run, c: AppContext = Depends(ctx)):
    """The story again from the current pseudo-script, which is kept as is: analysis, bible and hook variants.
    The author then picks a hook and cuts into scenes (step 4). Held as one run: nothing slips in between."""
    music = c.repo.get_project(project_id, with_scenes=False).mode == "musique"
    with story_lock.working(project_id, "analyse et bible" if music else "analyse, bible et accroches"):
        analyze(project_id, body, c)
        out = bible(project_id, body, c)
        # music mode: no hook variants, the song opens the clip (its first moment)
        return out if music else hooks(project_id, body, c)


@router.get("/busy")
def busy(project_id: str):
    """The story step an agent is running on this project, if any (the page locks the scenario meanwhile)."""
    return {"step": story_lock.busy(project_id)}


def _fresh(c: AppContext, project_id: str) -> Project:
    """The project as it is now (not as it was minutes ago when the agent started), to write a result on."""
    return c.repo.get_project(project_id, with_scenes=False)


class Choose(BaseModel):
    variant_id: str


@router.put("/hooks/chosen")
def choose_hook(project_id: str, body: Choose, c: AppContext = Depends(ctx)):
    story_lock.refuse_if_busy(project_id, "l'accroche")
    project = c.repo.get_project(project_id, with_scenes=False)
    if body.variant_id and body.variant_id not in {v.id for v in project.hook.variants}:
        raise CatalogError(f"variante inconnue : {body.variant_id}")
    project.hook.chosen = body.variant_id or None      # empty: the scenario's own opening
    c.repo.save_project(project)
    return get_project(project_id, c)


class BreakdownRun(Run):
    replace: bool = False      # required when scenes already exist
    # music mode, after the author changed the cut: the shots whose moment did not change are kept as they are
    # (images, videos), the director writes the others around them
    keep_unchanged: bool = False


def unchanged(scenes: list, moments: list[dict]) -> dict[int, object]:
    """Music mode: the shots still matching a moment (same start and sung lines), by moment index. A shot whose
    moment got longer or shorter is kept with its new length: its images still fit, a video made at the old
    length goes to its versions."""
    kept = {}
    for i, m in enumerate(moments):
        lines = [x["text"] for x in (m.get("lines") or ([{"text": m["text"]}] if m["sung"] else []))]
        for s in scenes:
            if abs(s.start_s - m["start"]) < 0.06 and [d.line for d in s.dialogues] == lines:
                if abs(s.duration_s - m["duration"]) >= 0.06:
                    s = s.model_copy(deep=True)
                    if s.video_path:
                        s.versions.append(Version(n=1 + max((v.n for v in s.versions if v.kind == "video"), default=0),
                                                  kind="video", path=s.video_path,
                                                  note=f"vidéo de {s.duration_s:g} s, d'avant le recoupage"))
                        s.video_path, s.video_status, s.video_validated = None, Status.DRAFT, False
                    s.duration_s = m["duration"]
                kept[i] = s
                break
    return kept


def carry_over(old: list, new: list, kept: dict[int, object]) -> None:
    """Music mode, shots written again after a new cut: the images of the old shots that were dropped go to the
    versions of the new shot playing at the same time in the song (the author takes one back in a click), and
    their story to its note. Nothing made is lost."""
    kept_ids = {s.id for s in kept.values()}
    fresh = [s for i, s in enumerate(new) if i not in kept]
    for o in old:
        if o.id in kept_ids or not fresh:
            continue
        end = o.start_s + o.duration_s
        to = max(fresh, key=lambda s: min(end, s.start_s + s.duration_s) - max(o.start_s, s.start_s))
        if min(end, to.start_s + to.duration_s) - max(o.start_s, to.start_s) <= 0:
            continue
        made = [v for v in o.versions if v.path and v.kind in ("image", "end_image", "video")]
        for v in made:
            n = 1 + max((x.n for x in to.versions if x.kind == v.kind), default=0)
            to.versions.append(v.model_copy(update={"n": n, "note": f"plan {o.order + 1} d'avant le recoupage"
                                                                       + (f" · {v.note}" if v.note else "")}))
        if made or o.summary.strip():
            to.staging_note = (to.staging_note + " " if to.staging_note else "") + \
                f"Avant le recoupage, le plan {o.order + 1} ({o.start_s:.1f} s) : {o.summary.strip()}" + \
                (f" — {len(made)} image(s) gardée(s) dans les versions." if made else "")


@router.post("/breakdown")
def breakdown(project_id: str, body: BreakdownRun, c: AppContext = Depends(ctx)):
    """Step 4b: the full list of scenes, starting with the chosen hook. Replaces the scenes."""
    def fn(project: Project, sc: story.StoryContext):
        if project.scenes and not body.replace:
            raise HookSceneProtected("le projet a déjà des scènes : confirme leur remplacement")
        if project.mode == "musique":           # the shots follow the chosen song, as the director heard it
            try:
                moments, heard = song.listening(c, project.id)
            except ValueError as e:
                raise CatalogError(str(e)) from None
            kept = unchanged(project.scenes, moments) if body.keep_unchanged else {}
            scenes, caption, hashtags = story.breakdown(c.llm, sc, c.cfg, moments, heard, kept)
            carry_over(project.scenes, scenes, kept)          # even when all of them are written again
        else:
            scenes, caption, hashtags = story.breakdown(c.llm, sc, c.cfg)
        c.repo.replace_scenes(project.id, scenes)
        fresh = c.repo.get_project(project.id, with_scenes=False)
        fresh.caption, fresh.hashtags = caption, hashtags
        fresh.current_step = max(fresh.current_step, 4)
        c.repo.save_project(fresh)
    return _run(c, project_id, "breakdown", body.confirmed, fn)


@router.post("/direct/{scene_id}")
def direct(project_id: str, scene_id: str, body: Run, c: AppContext = Depends(ctx)):
    """Director's proposal for one scene (framing, acting, camera). Nothing is saved: the author
    applies it with a scene update."""
    project = c.repo.get_project(project_id)
    scene = next((s for s in project.scenes if s.id == scene_id), None)
    if scene is None:
        raise CatalogError("cette scène n'appartient pas à ce projet")
    guard(c.cfg, c.costs, project, story.estimate_usd(c.cfg, "direct"), body.confirmed)
    return director.direct(c.llm, _context(c, project), scene).model_dump()


def needs_restaging(scene: Scene) -> bool:
    """The start image changed since the motion was written for it. A chained scene starts on the last
    frame of the previous video (known only while animating) and a custom video prompt is the author's."""
    return (bool(scene.image_path) and scene.animation_image != scene.image_path
            and not scene.video_prompt_override.strip() and not (scene.use_last_image and scene.order > 0))


def _jpeg_b64(c: AppContext, key: str, max_side: int = 1024) -> str:
    path = c.storage.path(key)
    if not path.is_file():
        raise CatalogError(f"image introuvable : {key}")
    with Image.open(path) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=85)
    return base64.b64encode(buf.getvalue()).decode()


def restage(c: AppContext, project_id: str, scene_id: str) -> Scene:
    """The director looks at the scene's start image and fits the motion and camera to it (local vision
    model). The previous motion is kept in the versions; the story and the lines do not change."""
    project = c.repo.get_project(project_id)
    scene = next((s for s in project.scenes if s.id == scene_id), None)
    if scene is None:
        raise CatalogError("cette scène n'appartient pas à ce projet")
    if not scene.image_path:
        raise CatalogError(f"la scène {scene.order + 1} n'a pas d'image de départ")
    image = scene.image_path
    out = director.stage_from_image(c.llm, _context(c, project), scene, _jpeg_b64(c, image))
    scene = c.repo.get_scene(scene_id)
    motion = out.animation_prompt.strip()
    if motion != scene.animation_prompt.strip():
        n = 1 + max((v.n for v in scene.versions if v.kind == "animation_prompt"), default=0)
        scene.versions.append(Version(n=n, kind="animation_prompt", prompt=scene.animation_prompt,
                                      note="mouvement d'avant l'adaptation à l'image"))
    scene.animation_prompt, scene.camera = motion, out.camera.strip() or scene.camera
    scene.animation_image = image
    warn = [] if out.fits_story else ["L'image ne permet pas de raconter la scène : régénère-la."]
    scene.staging_note = " ".join(warn + out.remarks)
    c.repo.save_scene(scene)
    return scene


@router.post("/restage/{scene_id}")
def restage_scene(project_id: str, scene_id: str, c: AppContext = Depends(ctx)):
    """Fits the scene's motion to its current start image now (it is also done before animating)."""
    restage(c, project_id, scene_id)
    return get_project(project_id, c)


# --- Prompts following the story ----------------------------------------------------------------------

def _same(a: str, b: str) -> bool:
    return " ".join(a.split()).strip().lower() == " ".join(b.split()).strip().lower()


def follow(c: AppContext, project_id: str, scene_id: str) -> Scene:
    """The director rewrites the scene's prompts so they tell what happens and the lines as the author wrote
    them. A start or end image whose prompt changed is drawn again (the old one stays in the versions); the
    motion is fitted to the image again before animating."""
    project = c.repo.get_project(project_id)
    scene = next((s for s in project.scenes if s.id == scene_id), None)
    if scene is None:
        raise CatalogError("cette scène n'appartient pas à ce projet")
    out = director.follow_story(c.llm, _context(c, project), scene, scene.prompts_written_for)
    scene = c.repo.get_scene(scene_id)
    redraw = scene.image_prompt.strip() and not _same(out.image_prompt, scene.image_prompt)
    redraw_end = scene.end_image_prompt.strip() and not _same(out.end_image_prompt, scene.end_image_prompt)
    motion = out.animation_prompt.strip()
    if not _same(motion, scene.animation_prompt):
        n = 1 + max((v.n for v in scene.versions if v.kind == "animation_prompt"), default=0)
        scene.versions.append(Version(n=n, kind="animation_prompt", prompt=scene.animation_prompt,
                                      note="mouvement d'avant la mise à jour des prompts"))
        scene.animation_image = None                 # written without looking at the image: fitted again
    scene.image_prompt, scene.end_image_prompt = out.image_prompt.strip(), out.end_image_prompt.strip()
    scene.animation_prompt, scene.camera = motion, out.camera.strip() or scene.camera
    if redraw:
        scene.image_path, scene.image_status, scene.image_error, scene.image_validated = None, Status.DRAFT, "", False
    if redraw_end:
        scene.end_image_path, scene.end_image_status, scene.end_image_error = None, Status.DRAFT, ""
    redrawn = [x for x, on in (("image de départ à redessiner", redraw), ("image de fin à redessiner", redraw_end)) if on]
    scene.staging_note = " ".join(["Prompts mis à jour :" if out.remarks or redrawn else "Prompts relus, rien à changer.",
                                   *out.remarks, *(f"({x})" for x in redrawn)]).strip()
    scene.prompts_written_for = ""
    c.repo.save_scene(scene)
    return scene


class Follow(BaseModel):
    every_scene: bool = False      # also the scenes not changed by the author: all the prompts checked at once


@router.post("/follow")
def follow_scenes(project_id: str, body: Follow, c: AppContext = Depends(ctx)):
    """The prompts of every scene whose story the author changed (or of every scene) made to follow it."""
    for s in c.repo.get_project(project_id).scenes:
        if body.every_scene or s.stale_prompts:
            follow(c, project_id, s.id)
    return get_project(project_id, c)


@router.post("/follow/{scene_id}")
def follow_scene(project_id: str, scene_id: str, c: AppContext = Depends(ctx)):
    follow(c, project_id, scene_id)
    return get_project(project_id, c)
