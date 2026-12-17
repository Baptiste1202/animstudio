"""Step 5 endpoints: options and prices, prompt preview, background generation of scene start
images (and optional end images: target "end"), choice of the current version. Generations run as asyncio tasks on the server's
event loop; the UI polls the project while some scene is "running"."""

from __future__ import annotations

import asyncio
import hashlib
import logging
from pathlib import PurePosixPath
from typing import Literal

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field

from animstudio.api.characters import MAX_UPLOAD_MB, _edit_models
from animstudio.api.deps import ctx
from animstudio.api.projects import get_project
from animstudio.context import AppContext
from animstudio.core import media
from animstudio.core.budget import guard
from animstudio.core import gpu_queue
from animstudio.core.catalog import CatalogError, load_styles
from animstudio.core.places import PlaceNotFound
from animstudio.core.repository import NotFound
from animstudio.core.schemas import Project, Scene, Status, Version
from animstudio.pipeline.story import mentions
from animstudio.pipeline import face_fix
from animstudio.pipeline.scene_images import (
    SCENE_QUALITIES,
    SceneAssets,
    build_prompt,
    pick_end_references,
    pick_references,
)
from animstudio.providers import specs
from animstudio.providers.base import GenerationFailed
from animstudio.providers.registry import ProviderRegistry

router = APIRouter(prefix="/api/projects/{project_id}/images", tags=["images"])
log = logging.getLogger(__name__)

DEFAULT_MODEL = "flux3_klein_draft"     # drafts ("essai rapide"): local ComfyUI, about a minute per image
FINAL_MODEL = "flux3_klein_local"       # "version finale": slower, fewest errors of the bench
MAX_REFS_TOTAL = 10            # keeps the inline (base64) request well under RunPod's 10 MB limit
_tasks: set[asyncio.Task] = set()

Target = Literal["start", "end"]
# version kind, path, status and error fields of each image of a scene
SLOTS = {"start": ("image", "image_path", "image_status", "image_error"),
         "end": ("end_image", "end_image_path", "end_image_status", "end_image_error")}


def _status(scene: Scene, target: Target) -> Status:
    return getattr(scene, SLOTS[target][2])


def _set_image(scene: Scene, target: Target, path: str | None, status: Status, error: str = "") -> None:
    _, f_path, f_status, f_error = SLOTS[target]
    setattr(scene, f_path, path), setattr(scene, f_status, status), setattr(scene, f_error, error)
    if target == "start":
        scene.image_validated = False


def _prompt_and_refs(c: AppContext, project: Project, scene: Scene, provider_id: str, target: Target):
    assets = _assets(c, project)
    if target == "end":
        if not scene.end_image_prompt.strip():
            raise CatalogError(f"scène {scene.order + 1} : pas de prompt d'image de fin")
        start = None
        if scene.use_last_image and scene.order > 0:
            # chained: the video starts on the previous video's last frame (taken now if that video
            # exists, else that scene's start image stands for it); this scene's own image is stale
            prev = next((o for o in c.repo.get_project(project.id).scenes if o.order == scene.order - 1), None)
            start = prev.image_path if prev and prev.image_path else ""
            if prev and prev.video_path and c.storage.path(prev.video_path).is_file():
                key = f"tmp/frames/{scene.id}_start.png"
                media.last_frame(c.storage.path(prev.video_path), c.storage.path(key))
                start = key
        drawn, refs = pick_end_references(project, scene, assets, _max_refs(c, provider_id), start)
    else:
        drawn, refs = scene, pick_references(project, scene, assets, _max_refs(c, provider_id))
    return assets, refs, build_prompt(project, drawn, assets, refs), drawn


def _assets(c: AppContext, project: Project) -> SceneAssets:
    chars, costumes = {}, {}
    for m in project.cast:
        char = c.library.load_snapshot(m.snapshot_dir) if m.snapshot_dir else c.library.get(m.slug)
        # The images of the project's style: kept aside when the library was in another style
        names = char.style_images.get(project.style) or char.reference_images
        keys = [f"{m.snapshot_dir}/images/{n}" if m.snapshot_dir else c.library.image_key(m.slug, n) for n in names]
        chars[m.slug] = (char, keys)
        base = f"{m.snapshot_dir}/images/" if m.snapshot_dir else c.library.image_key(m.slug, "_")[:-1]
        costumes[m.slug] = {o.name.strip().lower(): [base + n for n in o.images.get(project.style, [])]
                            for o in char.wardrobe if o.images.get(project.style)}
    places, plates = {}, {}
    for loc in project.bible.locations:
        if loc.place:
            try:
                pl = c.places.get(loc.place)
            except PlaceNotFound:
                continue
            places[pl.slug] = [c.places.image_key(pl.slug, n) for n in pl.images]
            plates[pl.slug] = {v.id: (c.places.image_key(pl.slug, v.plates[project.style]), v.description)
                               for v in pl.views if project.style in v.plates}
    style = next((s for s in load_styles(c.root) if s.id == project.style), None)
    if style is None:
        raise CatalogError(f"style inconnu : {project.style}")
    shows = c.boards.shows(style.id)
    # images showing characters are not style examples for scenes (see style_boards)
    board = [c.boards.key(style.id, n) for n in c.boards.images(style.id) if not shows.get(n)]
    solo = {n: ch[0] for n, ch in shows.items() if len(ch) == 1}
    keys = [*board, *(k for _, ks in chars.values() for k in ks),
            *(c.boards.key(style.id, n) for n in solo)]
    digests = {k: hashlib.sha1(c.storage.read_bytes(k)).hexdigest() for k in keys if c.storage.path(k).is_file()}
    frames: set[str] = set()
    # A board image showing one character alone, in a scene, in the right style: one more reference of
    # that character (after their main image, before their model sheets), not a style example.
    for slug, (char, own) in list(chars.items()):
        known = {digests.get(k) for k in own}
        # One of the character's own images also put on the board as a frame of them: a finished
        # frame (images copied there with "copier les images d'un personnage", <slug>_NN, are sheets).
        board_frames = {digests.get(c.boards.key(style.id, n)) for n, s in solo.items()
                        if s == slug and not n.startswith(f"{slug}_")}
        frames.update(k for k in own if digests.get(k) in board_frames)
        extra = [k for n, s in solo.items() if s == slug
                 for k in [c.boards.key(style.id, n)] if k in digests and digests[k] not in known]
        chars[slug] = (char, own[:1] + extra + own[1:])
        frames.update(extra)
    return SceneAssets(characters=chars, place_images=places, board=board, style=style, digests=digests, frames=frames,
                       plates=plates, costumes=costumes)


async def fix_faces(c: AppContext, provider_id: str, assets: SceneAssets, slugs: list[str], key: str) -> list[str]:
    """The small faces of a realistic image redrawn large with their character's LoRA (see face_fix), when the
    image model has `face_fix` in its params. Returns the names of the faces redrawn."""
    pcfg = c.cfg.provider("image", provider_id)
    if not pcfg.params.get("face_fix") or not assets.style.live_action:
        return []
    chars = {s: (assets.characters[s][0].name, assets.characters[s][1]) for s in slugs if s in assets.characters}
    return await face_fix.fix_small_faces(c.storage, c.providers.get("image", provider_id), key, chars,
                                          assets.style.id)


async def fix_chained_frame(c: AppContext, project: Project, scene: Scene, provider_id: str = FINAL_MODEL) -> list[str]:
    """A chained scene starts on a frame of the previous video (704x1280): its small faces are the most damaged."""
    return await fix_faces(c, provider_id, _assets(c, project), scene.characters, scene.image_path)


def _max_refs(c: AppContext, provider_id: str) -> int:
    return min(MAX_REFS_TOTAL, c.cfg.provider("image", provider_id).params.get("max_refs", MAX_REFS_TOTAL))


@router.get("/options")
def options(project_id: str, c: AppContext = Depends(ctx)):
    c.repo.get_project(project_id, with_scenes=False)
    models = _edit_models(c, SCENE_QUALITIES)
    ids = [m["id"] for m in models if m["available"]]
    return {
        "models": models,
        "qualities": [{"id": q, "label": label} for q, (label, _) in SCENE_QUALITIES.items()],
        "default_model": DEFAULT_MODEL if DEFAULT_MODEL in ids else (ids[0] if ids else None),
        "final_model": FINAL_MODEL if FINAL_MODEL in ids else None,
        "mock": c.cfg.mock,
    }


@router.get("/preview/{scene_id}")
def preview(project_id: str, scene_id: str, provider_id: str = Query(DEFAULT_MODEL), target: Target = Query("start"),
            c: AppContext = Depends(ctx)):
    """The exact prompt and references a generation would send (nothing is generated)."""
    project = c.repo.get_project(project_id, with_scenes=False)
    scene = c.repo.get_scene(scene_id)
    assets, refs, prompt, drawn = _prompt_and_refs(c, project, scene, provider_id, target)
    pcfg = c.cfg.provider("image", provider_id)
    drawn_slugs = [s for s in drawn.characters if s in assets.characters]
    sent = {lab for lab, r in zip(refs.labels, refs.roles) if r == "character"}
    names = [assets.characters[s][0].name for s in drawn_slugs]
    text = (scene.end_image_prompt if target == "end" else scene.image_prompt).lower()
    return {"prompt": prompt,
            "references": [{"url": f"/media/{k}", "label": lab, "role": r}
                           for k, lab, r in zip(refs.keys, refs.labels, refs.roles)],
            "model": pcfg.label, "max_refs": _max_refs(c, provider_id),
            "characters": names,
            "characters_without_reference": [n for n in names if n not in sent],
            "place_sent": "place" in refs.roles or "plate" in refs.roles,
            # cast members the scene's own prompt names although they are not ticked for this scene
            "named_not_ticked": [ch.name for slug, (ch, _) in assets.characters.items()
                                 if slug not in drawn_slugs and mentions(ch.name, text)]}


class Generate(BaseModel):
    scene_ids: list[str] | None = None     # None: every missing image (start images, and end images asked for)
    provider_id: str = DEFAULT_MODEL
    quality: str = "hd"
    target: Target = "start"               # "end": the scenes' end images (scene_ids required)
    confirmed: bool = False


@router.post("/generate")
async def generate(project_id: str, body: Generate, c: AppContext = Depends(ctx)):
    project = c.repo.get_project(project_id)
    if body.quality not in SCENE_QUALITIES:
        raise CatalogError(f"définition inconnue : {body.quality}")
    pcfg = c.cfg.provider("image", body.provider_id)
    if pcfg.kind not in specs.IMAGE_EDIT_KINDS:
        raise CatalogError(f"{pcfg.label} ne sait pas dessiner à partir d'images de référence")
    if body.scene_ids is None:
        if body.target == "end":
            raise CatalogError("choisis les scènes dont générer l'image de fin")
        scenes = [s for s in project.scenes if not s.image_path and not (s.use_last_image and s.order > 0)]
        # an end image is generated when the author wrote its prompt (after the start image, its reference)
        ends = [s for s in project.scenes if s.end_image_prompt.strip() and not s.end_image_path
                and s.end_image_status != Status.RUNNING]
    else:
        wanted = set(body.scene_ids)
        scenes, ends = [s for s in project.scenes if s.id in wanted], []
    scenes = [s for s in scenes if _status(s, body.target) != Status.RUNNING]
    if not scenes and not ends:
        raise CatalogError("aucune scène à générer")
    if body.target == "end":
        empty = [s.order + 1 for s in scenes if not s.end_image_prompt.strip()]
        if empty:
            raise CatalogError(f"pas de prompt d'image de fin : scène(s) {', '.join(map(str, empty))}")
    size = SCENE_QUALITIES[body.quality][1]
    provider = c.providers.get("image", body.provider_id)
    estimate = provider.estimate_cost(len(scenes) + len(ends), size)
    guard(c.cfg, c.costs, project, estimate, body.confirmed)
    for s in scenes:
        setattr(s, SLOTS[body.target][2], Status.RUNNING), setattr(s, SLOTS[body.target][3], "")
        c.repo.save_scene(s)
    for s in ends:
        s = c.repo.get_scene(s.id)                 # may have just been saved as a start job
        s.end_image_status, s.end_image_error = Status.RUNNING, ""
        c.repo.save_scene(s)
    task = asyncio.create_task(_run_batch(c, project_id, [s.id for s in scenes], body.provider_id, body.quality,
                                          body.target, [s.id for s in ends]))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"project": get_project(project_id, c), "started": len(scenes) + len(ends), "end_images": len(ends),
            "estimate_usd": estimate, "mock": c.cfg.mock}


async def _run_batch(c: AppContext, project_id: str, scene_ids: list[str], provider_id: str, quality: str,
                     target: Target = "start", end_ids: list[str] | tuple = ()) -> None:
    """`end_ids`: end images to draw too, each after the start image of its scene if that one is
    in the batch (the start image is a reference of the end image)."""
    sem = asyncio.Semaphore(max(1, c.cfg.runpod.max_parallel_jobs))
    done = {sid: asyncio.Event() for sid in scene_ids}

    async def one(sid: str, tgt: Target):
        if tgt != target and sid in done:       # an extra end job waits for its start image
            await done[sid].wait()              # outside the semaphore: waiting holds no slot
        try:
            async with sem:
                await _generate_one(c, project_id, sid, provider_id, quality, tgt)
        finally:
            if tgt == target and sid in done:
                done[sid].set()
    await asyncio.gather(*(one(sid, target) for sid in scene_ids), *(one(sid, "end") for sid in end_ids))


async def _generate_one(c: AppContext, project_id: str, scene_id: str, provider_id: str, quality: str,
                        target: Target = "start") -> None:
    try:
        label = (f"{gpu_queue.episode_label(c.repo.get_project(project_id, with_scenes=False))} · image "
                 f"{'de fin ' if target == 'end' else ''}scène {c.repo.get_scene(scene_id).order + 1}")
    except NotFound:
        return
    try:
        async with gpu_queue.gpu_job_async(label, project_id):
            await _draw(c, project_id, scene_id, provider_id, quality, target)
    except gpu_queue.JobCancelled:
        scene = c.repo.get_scene(scene_id)
        setattr(scene, SLOTS[target][2], Status.DRAFT)
        c.repo.save_scene(scene)


async def _draw(c: AppContext, project_id: str, scene_id: str, provider_id: str, quality: str, target: Target) -> None:
    pcfg = c.cfg.provider("image", provider_id)
    kind = SLOTS[target][0]
    try:
        project = c.repo.get_project(project_id, with_scenes=False)
        scene = c.repo.get_scene(scene_id)
        assets, refs, prompt, drawn = _prompt_and_refs(c, project, scene, provider_id, target)
        if not refs.keys:
            raise GenerationFailed("aucune image de référence : ajoute des images finales aux personnages "
                                   "ou une planche au style")
        n = 1 + max((v.n for v in scene.versions if v.kind == kind), default=0)
        provider = c.providers.get("image", provider_id)
        res = await provider.generate(prompt, f"projects/{project_id}/scenes/{scene_id}/{kind}_v{n}.png",
                                      references=refs.keys, size=SCENE_QUALITIES[quality][1],
                                      negative_prompt=assets.style.negative, style=assets.style.id)
        ProviderRegistry.record(c.costs, res, "image:scene", project_id=project_id, scene_id=scene_id,
                                note=f"scène {scene.order + 1}{' (fin)' if target == 'end' else ''} · {pcfg.label} {quality}")
        fixed = await fix_faces(c, provider_id, assets, drawn.characters, res.key)
        scene = c.repo.get_scene(scene_id)          # it may have been edited meanwhile
        scene.versions.append(Version(n=n, kind=kind, prompt=prompt, path=res.key, provider=pcfg.label,
                                      cost_usd=res.cost_usd,
                                      note=quality + (f" · visages retouchés : {', '.join(fixed)}" if fixed else "")))
        _set_image(scene, target, res.key, Status.READY)
        c.repo.save_scene(scene)
    except Exception as e:                          # noqa: BLE001 - the error is shown on the scene
        log.warning("scene %s image %s failed: %s", target, scene_id, e)
        try:
            scene = c.repo.get_scene(scene_id)
        except NotFound:
            return                                  # deleted while generating
        setattr(scene, SLOTS[target][2], Status.FAILED)
        setattr(scene, SLOTS[target][3], str(e)[:500] or e.__class__.__name__)
        c.repo.save_scene(scene)


IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def _add_version(c: AppContext, scene, data: bytes, suffix: str, target: Target = "start", **version) -> None:
    """Store an image (imported or copied, so free) as the scene's new current start or end image."""
    kind = SLOTS[target][0]
    n = 1 + max((v.n for v in scene.versions if v.kind == kind), default=0)
    key = f"projects/{scene.project_id}/scenes/{scene.id}/{kind}_v{n}{suffix}"
    c.storage.write_bytes(key, data)
    scene.versions.append(Version(n=n, kind=kind, path=key, cost_usd=0.0, **version))
    _set_image(scene, target, key, Status.READY)
    c.repo.save_scene(scene)


def _own_scene(c: AppContext, project_id: str, scene_id: str, target: Target = "start"):
    scene = c.repo.get_scene(scene_id)
    if scene.project_id != project_id:
        raise CatalogError("cette scène n'appartient pas à ce projet")
    if _status(scene, target) == Status.RUNNING:
        raise CatalogError("une génération est en cours pour cette scène")
    return scene


RETOUCH_SYSTEM = """Tu écris en anglais la consigne de retouche d'une image de dessin animé, pour un modèle d'image qui
modifie une image existante (image 1) d'après d'autres images de référence. L'auteur a écrit en français ce qu'il
veut changer : tu en fais une consigne précise et complète, qui nomme les personnages par leur nom et dit à quoi sert
chaque image de référence (« as in image 3 »), puis tu termines par « Keep everything else of image 1 identical:
framing, the other people, background, lighting and colors. ». Une personne remplacée par un personnage prend sa
place, sa posture et son geste exacts, avec le visage, la coiffure et la tenue du personnage. Tu ne rajoutes rien
que l'auteur n'a pas demandé."""


class RetouchOut(BaseModel):
    prompt: str = Field(description="La consigne de retouche pour le modèle d'image, en anglais")


class Retouch(BaseModel):
    instruction: str                  # the author's words: what changes in the image
    characters: list[str] = []        # whose references go with it ([]: the scene's characters)
    scene_ref: int | None = None      # another scene (its number) whose start image goes as a reference too


@router.post("/scenes/{scene_id}/retouch")
async def retouch(project_id: str, scene_id: str, body: Retouch, c: AppContext = Depends(ctx)):
    """The start image changed where the author says, the rest kept (a new version; the old one stays)."""
    scene = _own_scene(c, project_id, scene_id)
    if not scene.image_path:
        raise CatalogError("cette scène n'a pas encore d'image de départ à retoucher")
    if not body.instruction.strip():
        raise CatalogError("écris ce qu'il faut changer dans l'image")
    other = None
    if body.scene_ref:
        other = next((s for s in c.repo.get_project(project_id).scenes if s.order == body.scene_ref - 1), None)
        if other is None or not other.image_path:
            raise CatalogError(f"la scène {body.scene_ref} n'a pas d'image de départ")
    scene.image_status, scene.image_error = Status.RUNNING, ""
    c.repo.save_scene(scene)
    task = asyncio.create_task(_retouch(c, project_id, scene_id, body.instruction.strip(), body.characters,
                                        other.image_path if other else None, body.scene_ref))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return get_project(project_id, c)


async def _retouch(c: AppContext, project_id: str, scene_id: str, instruction: str, slugs: list[str],
                   other_key: str | None, other_n: int | None) -> None:
    from PIL import Image
    scene = c.repo.get_scene(scene_id)
    label = f"{gpu_queue.episode_label(c.repo.get_project(project_id, with_scenes=False))} · retouche image scène {scene.order + 1}"
    error = ""
    try:
        async with gpu_queue.gpu_job_async(label, project_id):
            project = c.repo.get_project(project_id, with_scenes=False)
            assets = _assets(c, project)
            chars = [x for x in (slugs or scene.characters) if x in assets.characters]
            refs, lines = [scene.image_path], [f"Ce que l'auteur veut changer : {instruction}", "Image 1 : l'image à retoucher."]
            for x in chars:
                keys = assets.characters[x][1][:2]
                lines.append(f"Image{'s' if len(keys) > 1 else ''} {', '.join(str(len(refs) + 1 + i) for i in range(len(keys)))} : "
                             f"{assets.characters[x][0].name} (référence).")
                refs += keys
            if other_key:
                refs.append(other_key)
                lines.append(f"Image {len(refs)} : l'image de la scène {other_n}, à laquelle l'auteur renvoie.")
            out = await asyncio.to_thread(
                c.llm.structured, output_model=RetouchOut, system=RETOUCH_SYSTEM, user="\n".join(lines),
                purpose="retouch_image", project_id=project_id,
                mock_answer=lambda: RetouchOut(prompt=f"{instruction}. Keep everything else of image 1 identical."))
            n = 1 + max((v.n for v in scene.versions if v.kind == "image"), default=0)
            try:
                size = Image.open(c.storage.path(scene.image_path)).size
            except Exception:                       # noqa: BLE001 - not an image PIL reads: the usual size
                size = SCENE_QUALITIES["hd"][1]
            res = await c.providers.get("image", FINAL_MODEL).generate(
                out.prompt, f"projects/{project_id}/scenes/{scene_id}/image_v{n}.png", references=refs,
                size=(round(size[0] / 16) * 16, round(size[1] / 16) * 16), negative_prompt=assets.style.negative,
                style=assets.style.id)
            fixed = await fix_faces(c, FINAL_MODEL, assets, chars, res.key)
            scene = c.repo.get_scene(scene_id)
            current = next((v for v in scene.versions if v.kind == "image" and v.path == scene.image_path), None)
            # a chained shot's start stays "the end of the previous video" (kept at animation), retouched
            chained = current is not None and current.provider == "dernière image"
            note = (current.note + " · " if chained else "") + f"retouchée : {instruction}" + (
                f" · visages retouchés : {', '.join(fixed)}" if fixed else "")
            scene.versions.append(Version(n=n, kind="image", prompt=out.prompt, path=res.key, cost_usd=res.cost_usd,
                                          provider="dernière image" if chained else c.cfg.provider("image", FINAL_MODEL).label,
                                          note=note))
            scene.image_path = res.key
            c.repo.save_scene(scene)
    except gpu_queue.JobCancelled:
        pass
    except Exception as e:                          # noqa: BLE001 - the image stays as it was
        log.warning("retouch of scene %s failed: %s", scene_id, e)
        error = f"retouche impossible ({e}) : l'image reste telle quelle"
    try:
        scene = c.repo.get_scene(scene_id)
    except NotFound:
        return
    scene.image_status, scene.image_error = Status.READY, error
    c.repo.save_scene(scene)


@router.post("/scenes/{scene_id}/upload")
async def upload_scene_image(project_id: str, scene_id: str, file: UploadFile = File(...),
                             target: Target = Query("start"), c: AppContext = Depends(ctx)):
    """An image made elsewhere becomes the scene's start (or end) image (new version, free)."""
    scene = _own_scene(c, project_id, scene_id, target)
    suffix = PurePosixPath(file.filename or "image.png").suffix.lower()
    if suffix not in IMAGE_EXTS:
        raise CatalogError(f"format d'image non accepté : {suffix or '(aucun)'}")
    data = await file.read()
    if len(data) > MAX_UPLOAD_MB * 1_000_000:
        raise CatalogError(f"{file.filename} dépasse {MAX_UPLOAD_MB} Mo")
    _add_version(c, scene, data, suffix, target, provider="import", note=f"importée ({file.filename})")
    return get_project(project_id, c)


class CopyFrom(BaseModel):
    source_scene_id: str
    target: Target = "start"


@router.put("/scenes/{scene_id}/copy")
def copy_from_scene(project_id: str, scene_id: str, body: CopyFrom, c: AppContext = Depends(ctx)):
    """Reuse a scene's current start image (free): copied as a new version of this scene's start
    or end image (a scene's own start image can become its end image)."""
    scene, source = _own_scene(c, project_id, scene_id, body.target), c.repo.get_scene(body.source_scene_id)
    if source.project_id != project_id:
        raise CatalogError("ces scènes n'appartiennent pas à ce projet")
    if (source.id == scene.id and body.target == "start") or not source.image_path:
        raise CatalogError("la scène source n'a pas d'image")
    src_version = next((v for v in source.versions if v.kind == "image" and v.path == source.image_path), None)
    _add_version(c, scene, c.storage.read_bytes(source.image_path), PurePosixPath(source.image_path).suffix or ".png",
                 prompt=src_version.prompt if src_version else "",
                 provider=src_version.provider if src_version else None,
                 target=body.target, note=f"copiée de la scène {source.order + 1}")
    return get_project(project_id, c)


@router.delete("/scenes/{scene_id}/end")
def remove_end_image(project_id: str, scene_id: str, c: AppContext = Depends(ctx)):
    """The video no longer has a forced last frame (the end image stays in the versions)."""
    scene = _own_scene(c, project_id, scene_id, "end")
    _set_image(scene, "end", None, Status.DRAFT)
    c.repo.save_scene(scene)
    return get_project(project_id, c)


@router.post("/scenes/{scene_id}/to-board")
def add_to_board(project_id: str, scene_id: str, c: AppContext = Depends(ctx)):
    """A scene image that nails the style becomes a style example for the next generations."""
    project = c.repo.get_project(project_id, with_scenes=False)
    scene = c.repo.get_scene(scene_id)
    if scene.project_id != project_id or not scene.image_path:
        raise CatalogError("cette scène n'a pas d'image")
    name = c.boards.add(project.style, PurePosixPath(scene.image_path).name, c.storage.read_bytes(scene.image_path),
                        characters=scene.characters)
    return {"style": project.style, "name": name}


class Current(BaseModel):
    version: int
    target: Target = "start"


@router.put("/scenes/{scene_id}/current")
def set_current(project_id: str, scene_id: str, body: Current, c: AppContext = Depends(ctx)):
    """Use an earlier image version as the scene's start (or end) image."""
    scene = c.repo.get_scene(scene_id)
    if scene.project_id != project_id:
        raise CatalogError("cette scène n'appartient pas à ce projet")
    v = next((v for v in scene.versions if v.kind == SLOTS[body.target][0] and v.n == body.version), None)
    if v is None or not v.path:
        raise CatalogError(f"version inconnue : {body.version}")
    _set_image(scene, body.target, v.path, Status.READY)
    c.repo.save_scene(scene)
    return get_project(project_id, c)
