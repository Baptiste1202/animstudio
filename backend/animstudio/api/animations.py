"""Step 6 endpoints: video models and prices, prompt preview, background animation of scenes
from their start image, choice of the current version. Same pattern as the scene images:
asyncio tasks, the UI polls the project while some scene is "running"."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import zlib
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from animstudio.api.scene_images import fix_chained_frame
from animstudio.api.deps import ctx
from animstudio.api.projects import get_project
from animstudio.api.story import needs_restaging, restage
from animstudio.context import AppContext
from animstudio.core import media
from animstudio.core.budget import guard
from animstudio.core import gpu_queue
from animstudio.core.catalog import CatalogError, load_styles
from animstudio.core.repository import NotFound
from animstudio.core.schemas import Character, Project, Scene, Status, Version
from animstudio.pipeline.animation import video_prompt
from animstudio.providers import comfy_graphs, specs
from animstudio.providers.base import VideoRequest
from animstudio.providers.registry import ProviderRegistry

router = APIRouter(prefix="/api/projects/{project_id}/videos", tags=["videos"])
log = logging.getLogger(__name__)

RESOLUTIONS = {"480p": "480p (brouillon)", "720p": "720p (final)"}
_tasks: set[asyncio.Task] = set()


def _characters(c: AppContext, project: Project) -> dict[str, Character]:
    out = {}
    for m in project.cast:
        out[m.slug] = c.library.load_snapshot(m.snapshot_dir) if m.snapshot_dir else c.library.get(m.slug)
    return out


def _style(c: AppContext, project: Project):
    style = next((s for s in load_styles(c.root) if s.id == project.style), None)
    if style is None:
        raise CatalogError(f"style inconnu : {project.style}")
    return style


def _seed(project: Project) -> int:
    """Same seed for the whole project: helps a native-audio model keep each voice stable."""
    return zlib.crc32(project.id.encode()) % 2_000_000_000


def _request(c: AppContext, project: Project, scene: Scene, resolution: str,
             chars: dict[str, Character] | None = None) -> VideoRequest:
    pcfg = c.cfg.provider("video", scene.video_provider)
    prompt, audio = video_prompt(project, scene, chars if chars is not None else _characters(c, project),
                                 _style(c, project), pcfg)
    caps = specs.video_capabilities(pcfg)
    if scene.video_prompt_override.strip():
        prompt = scene.video_prompt_override.strip()
    from animstudio.production.episode import video_loras    # (episode imports this module)
    return VideoRequest(prompt=prompt, image=scene.image_path or "", duration_s=scene.duration_s,
                        last_image=scene.end_image_path if caps.last_image else None,
                        resolution=resolution, generate_audio=audio, seed=_seed(project),
                        camera_fixed=caps.camera_fixed and "static" in scene.camera.lower(),
                        loras=video_loras(c, project, scene))


def _estimate(c: AppContext, req: VideoRequest, provider_id: str) -> float:
    pcfg = c.cfg.provider("video", provider_id)
    return specs.video_cost(pcfg, req)


@router.get("/options")
def options(project_id: str, c: AppContext = Depends(ctx)):
    """Video models, and the price of each scene with its current model, per resolution."""
    project = c.repo.get_project(project_id)
    chars = _characters(c, project)
    models = []
    used = {s.video_provider for s in project.scenes}
    for pid, pcfg in c.cfg.providers.get("video", {}).items():
        if pcfg.hidden and pid not in used:     # a retired model stays listed (greyed) for the scenes using it
            continue
        reason = c.providers.unavailable_reason("video", pid) if pcfg.hidden or not c.cfg.mock else None
        caps = specs.video_capabilities(pcfg)
        models.append({"id": pid, "label": pcfg.label, "available": reason is None, "reason": reason,
                       "native_audio": caps.native_audio, "resolutions": caps.resolutions,
                       "last_image": caps.last_image,
                       "deprecated": pcfg.deprecated, "cold_start_usd": specs.cold_start_cost(pcfg)})
    estimates = {}
    for s in project.scenes:
        estimates[s.id] = {r: _estimate(c, _request(c, project, s, r, chars), s.video_provider) for r in RESOLUTIONS}
    return {"models": models, "resolutions": [{"id": k, "label": v} for k, v in RESOLUTIONS.items()],
            "estimates": estimates, "mock": c.cfg.mock}


@router.get("/preview/{scene_id}")
def preview(project_id: str, scene_id: str, resolution: str = Query("480p"), c: AppContext = Depends(ctx)):
    project = c.repo.get_project(project_id, with_scenes=False)
    scene = c.repo.get_scene(scene_id)
    req = _request(c, project, scene, resolution)
    pcfg = c.cfg.provider("video", scene.video_provider)
    auto = video_prompt(project, scene, _characters(c, project), _style(c, project), pcfg)[0]
    return {"prompt": req.prompt, "auto_prompt": auto, "custom": bool(scene.video_prompt_override.strip()),
            "generate_audio": req.generate_audio, "model": pcfg.label, "last_image": bool(req.last_image),
            "last_image_supported": specs.video_capabilities(pcfg).last_image,
            "clips": specs.split_clips(pcfg, scene.duration_s), "estimate_usd": _estimate(c, req, scene.video_provider)}


class Generate(BaseModel):
    scene_ids: list[str] | None = None     # None: every scene with an image and no video yet
    resolution: str = "480p"
    confirmed: bool = False


@router.post("/generate")
async def generate(project_id: str, body: Generate, c: AppContext = Depends(ctx)):
    project = c.repo.get_project(project_id)
    if body.resolution not in RESOLUTIONS:
        raise CatalogError(f"résolution inconnue : {body.resolution}")
    if body.scene_ids is None:
        scenes = []
        for s in project.scenes:                  # in film order: a chained scene follows its predecessor
            if not s.video_path and s.video_status != Status.RUNNING and _start_ready(project, s, scenes):
                scenes.append(s)
    else:
        wanted = set(body.scene_ids)
        scenes = [s for s in project.scenes if s.id in wanted]
    scenes = [s for s in scenes if s.video_status != Status.RUNNING]
    if not scenes:
        raise CatalogError("aucune scène à animer")
    no_image = [s.order + 1 for s in scenes if not _start_ready(project, s, scenes)]
    if no_image:
        raise CatalogError(f"scènes sans image de départ : {', '.join(map(str, no_image))} (étape 5)")
    chars = _characters(c, project)
    estimate, cold = 0.0, {}
    for s in scenes:
        c.providers.get("video", s.video_provider)          # 503 if the model is not usable
        pcfg = c.cfg.provider("video", s.video_provider)
        if body.resolution not in specs.video_capabilities(pcfg).resolutions:
            raise CatalogError(f"{pcfg.label} ne sait pas faire du {body.resolution} (scène {s.order + 1})")
        estimate += _estimate(c, _request(c, project, s, body.resolution, chars), s.video_provider)
        cold[s.video_provider] = specs.cold_start_cost(pcfg)
    estimate = round(estimate + sum(cold.values()), 4)
    guard(c.cfg, c.costs, project, estimate, body.confirmed)
    for s in scenes:
        s.video_status, s.video_error = Status.RUNNING, ""
        c.repo.save_scene(s)
    task = asyncio.create_task(_run_batch(c, project_id, [s.id for s in scenes], body.resolution))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"project": get_project(project_id, c), "started": len(scenes), "estimate_usd": estimate, "mock": c.cfg.mock}


def _chained(s: Scene) -> bool:
    return s.use_last_image and s.order > 0


def _previous(project: Project, s: Scene) -> Scene | None:
    return next((o for o in project.scenes if o.order == s.order - 1), None)


def _start_ready(project: Project, s: Scene, batch: list[Scene]) -> bool:
    """A start image exists, or will: a chained scene starts on the previous scene's video."""
    if not _chained(s):
        return bool(s.image_path)
    prev = _previous(project, s)
    return prev is not None and (bool(prev.video_path) or any(o.id == prev.id for o in batch))


async def _run_batch(c: AppContext, project_id: str, scene_ids: list[str], resolution: str) -> None:
    # Two jobs at a time: with a 1-worker self-hosted endpoint, the next job is already queued when
    # the current one ends, so the worker never cools down (and is never paid to wait).
    sem = asyncio.Semaphore(max(1, c.cfg.runpod.max_parallel_jobs))
    project = c.repo.get_project(project_id)
    wanted = set(scene_ids)
    by_order = {s.order: s.id for s in project.scenes if s.id in wanted}
    # Motion fitted to the start images that changed since it was written. All of it before the first video:
    # the local LLM and the video model share the GPU.
    for s in project.scenes:
        if s.id in wanted and needs_restaging(s):
            await asyncio.to_thread(_restage_or_note, c, project_id, s.id)
    done = {sid: asyncio.Event() for sid in scene_ids}

    async def one(sid: str):
        scene = next(s for s in project.scenes if s.id == sid)
        before = by_order.get(scene.order - 1)
        if _chained(scene) and before:
            await done[before].wait()           # outside the semaphore: waiting holds no slot
        try:
            async with sem:
                await _animate_one(c, project_id, sid, resolution)
        finally:
            done[sid].set()
    await asyncio.gather(*(one(sid) for sid in scene_ids))


def _restage_or_note(c: AppContext, project_id: str, scene_id: str) -> None:
    try:
        restage(c, project_id, scene_id)
    except Exception as e:                          # noqa: BLE001 - the video is made with the motion as written
        log.warning("restaging %s failed: %s", scene_id, e)
        scene = c.repo.get_scene(scene_id)
        scene.staging_note = f"Mouvement non adapté à l'image ({str(e)[:200]}) : animé tel qu'écrit."
        c.repo.save_scene(scene)


# A chained shot carries the previous clip's last frame, and LTX's drift with it: in episode 7 (Arcane), Léna's
# selfie close-ups went from 0.89 (drawn start image) to 0.70 at the end of the clip, and the next shot started
# from that face (the author found it frightening). The verifier only flags under 0.45.
CHAIN_DROP = 0.10


def _drifted(c: AppContext, project: Project, scene: Scene, prev: Scene, frame_key: str) -> list[tuple[str, float, float]]:
    """The faces of the scene that drifted at the end of the previous clip: (slug, resemblance on the previous drawn
    image, on the last frame), when it dropped by more than CHAIN_DROP."""
    drawn = prev.end_image_path or (prev.image_path if not prev.use_last_image else None)
    if not drawn or not scene.characters:
        return []
    out = []
    try:
        import cv2
        from animstudio.api.scene_images import _assets
        from animstudio.pipeline import clip_check
        assets = _assets(c, project)
        frame, ref = cv2.imread(str(c.storage.path(frame_key))), cv2.imread(str(c.storage.path(drawn)))
        for slug in scene.characters:
            if slug not in assets.characters:
                continue
            keys = assets.characters[slug][1]
            before, after = clip_check.identity(c.storage, ref, keys), clip_check.identity(c.storage, frame, keys)
            if before > -1 and after > -1 and after < before - CHAIN_DROP:
                log.info("scene %s: %s drifted %.2f -> %.2f", scene.order + 1, slug, before, after)
                out.append((slug, before, after))
    except Exception as e:                          # noqa: BLE001 - without the face models, the frame stays
        log.warning("chained drift check skipped: %s", e)
    return out


FACE_REDRAWS = 2        # a drifted face redrawn at most this many times; the best one is kept


def face_prompt(name: str) -> str:
    # 17 Dec 2026, Le Boulet scene 3: "the same expression, mouth and eyes" copied the frame, half-closed eyes included
    return (f"Image 1 is a frame of a film. Redraw the face of {name} so that it is clearly and unmistakably {name}, "
            "exactly the person of the other images: face shape, eyes, eyebrows, nose, mouth, skin and age. The eyes "
            "are wide open and clearly visible, looking in the same direction as in image 1. Keep the head angle, "
            "position and size and the opening of the mouth of image 1, and everything else of image 1 identical: "
            "hair, clothes, lighting, colors, framing, background and the other people. Photorealistic, no text.")


def _measured(c: AppContext, project: Project, frame_key: str, slugs: list[str]) -> list[tuple[str, float, float]]:
    """The faces the author asked to redraw, with their resemblance on the frame now (as before and after)."""
    import cv2
    from animstudio.api.scene_images import _assets
    from animstudio.pipeline import clip_check
    assets, frame = _assets(c, project), cv2.imread(str(c.storage.path(frame_key)))
    out = []
    for slug in slugs:
        if slug in assets.characters:
            score = clip_check.identity(c.storage, frame, assets.characters[slug][1])
            out.append((slug, score, score))
    return out


async def restore_faces(c: AppContext, project_id: str, scene: Scene, force: list[str] | None = None) -> list[str]:
    """Chained scene, its start image just taken from the previous clip: a face whose resemblance dropped too low
    there is redrawn on that frame from the character's references (everything else kept), again if still too low,
    the best kept. Faces that held stay as they are. Returns the names redrawn.
    force: the characters the author asked to redraw, whatever the measure: the best redraw always replaces the face
    (one redraw, a second when the first looks less like the character than the frame did)."""
    import cv2
    from animstudio.api.scene_images import FINAL_MODEL, _assets
    from animstudio.pipeline import clip_check
    from PIL import Image
    project = c.repo.get_project(project_id)
    prev = _previous(project, scene)
    if force is not None:
        drifted = await asyncio.to_thread(_measured, c, project, scene.image_path, force)
    else:
        drifted = await asyncio.to_thread(_drifted, c, project, scene, prev, scene.image_path) if prev else []
    if not drifted:
        return []
    assets, provider, key, names = _assets(c, project), c.providers.get("image", FINAL_MODEL), scene.image_path, []
    for slug, before, after in drifted:
        char, refs = assets.characters[slug]
        best, score = None, (-2.0 if force is not None else after)
        for _ in range(FACE_REDRAWS):
            w, h = Image.open(c.storage.path(key)).size
            size = (round(w * 1.5 / 16) * 16, round(h * 1.5 / 16) * 16)
            res = await provider.generate(face_prompt(char.name), f"tmp/frames/{scene.id}_{slug}_{uuid4().hex[:8]}.png",
                                          references=[key, *refs[:2]], size=size, style=project.style)
            # drawn larger for detail, measured and kept at the frame's size (a face 1.5x too big goes undetected)
            Image.open(c.storage.path(res.key)).convert("RGB").resize((w, h), Image.LANCZOS).save(c.storage.path(res.key))
            got = await asyncio.to_thread(lambda k=res.key: clip_check.identity(c.storage, cv2.imread(str(c.storage.path(k))), refs))
            log.info("scene %s: %s redrawn, resemblance %.2f (frame %.2f, drawn %.2f)", scene.order + 1, slug, got, after, before)
            if got > score:
                if best:
                    c.storage.delete(best)
                best, score = res.key, got
            else:
                c.storage.delete(res.key)
            if score >= before - CHAIN_DROP:
                break
        if best:
            c.storage.path(key).write_bytes(c.storage.path(best).read_bytes())
            c.storage.delete(best)
            names.append(char.name)
    if names:
        scene = c.repo.get_scene(scene.id)
        v = next(v for v in scene.versions if v.kind == "image" and v.path == key)
        v.note += f" · visage redessiné : {', '.join(names)}"
        c.repo.save_scene(scene)
    return names


def _take_last_frame(c: AppContext, project_id: str, scene: Scene) -> Scene:
    """Chained scene: its start image becomes the last frame of the previous scene's current video (a face that
    drifted there is then redrawn, see restore_faces)."""
    project = c.repo.get_project(project_id)
    prev = _previous(project, scene)
    if prev is None or not prev.video_path:
        raise CatalogError(f"la scène {scene.order} n'a pas de vidéo : impossible d'enchaîner sur sa dernière image")
    n = 1 + max((v.n for v in scene.versions if v.kind == "image"), default=0)
    key = f"projects/{project_id}/scenes/{scene.id}/image_v{n}.png"
    if project.mode == "musique" and project.music_chosen:
        # its pre-roll sings the end of the previous shot again: it starts where that song is, PRE_ROLL_S before
        # the previous shot's end (each clip starts at its shot's start in the song)
        media.frame_at(c.storage.path(prev.video_path), max(0.0, prev.duration_s - min(PRE_ROLL_S, scene.start_s)),
                       c.storage.path(key))
    else:
        media.last_frame(c.storage.path(prev.video_path), c.storage.path(key))
    note = f"fin de la vidéo de la scène {prev.order + 1}"
    scene.versions.append(Version(n=n, kind="image", path=key, provider="dernière image", note=note))
    scene.image_path, scene.image_status, scene.image_error = key, Status.READY, ""
    c.repo.save_scene(scene)
    return scene


async def _animate_one(c: AppContext, project_id: str, scene_id: str, resolution: str) -> None:
    label = (f"{gpu_queue.episode_label(c.repo.get_project(project_id, with_scenes=False))} · animation scène "
             f"{c.repo.get_scene(scene_id).order + 1}")
    try:
        async with gpu_queue.gpu_job_async(label, project_id):
            await _animate(c, project_id, scene_id, resolution)
    except gpu_queue.JobCancelled:
        scene = c.repo.get_scene(scene_id)
        scene.video_status = Status.DRAFT
        c.repo.save_scene(scene)


PRE_ROLL_S = 0.5        # a sung shot is made from this much of the song before it, then cut: the lips are set


def off_screen(moments: list[dict], cast: set[str], scene: Scene, until: float) -> list[tuple[float, float]]:
    """Seconds of the song, from the shot's start to `until`, where a member of the cast who is not in the shot
    sings: muted in the sound LTX animates on (Le Boulet, 17 Dec 2026: Marine mouthed Léna's lines). A line sung by
    someone in the shot, or by a group outside the cast (the chorus), is kept; so is a line the scene gives to someone
    in the shot (the author made Bardella sing Léna's « C'est courageux », 17 Dec 2026). A shot with its lips off
    gets no voice at all: LTX moves the lips of whoever is on screen with the voice it hears (18 Dec 2026)."""
    on = set(scene.characters)
    given = {d.line.strip() for d in scene.dialogues if d.character in on}
    out = []
    for m in moments:
        if not m.get("sung"):
            continue
        lines = m.get("lines") or [{"singer": m["singer"], "text": m.get("text", "")}]
        singers = {x["singer"] for x in lines}
        if not scene.lips_off and (singers & on or not singers & cast
                                   or all(x.get("text", "").strip() in given for x in lines)):
            continue
        a, b = max(scene.start_s, m["start"]), min(until, m["end"])
        if b > a:
            out.append((round(a, 3), round(b, 3)))
    return out


def _off_screen(c: AppContext, project: Project, scene: Scene, until: float) -> list[tuple[float, float]]:
    from animstudio.production import song
    try:
        moments, _ = song.listening(c, project.id)
    except Exception:                       # noqa: BLE001 - no timeline: nothing muted
        return []
    return off_screen(moments, {m.slug for m in project.cast}, scene, until)


def _song_moment(c: AppContext, project: Project, scene: Scene, n: int) -> tuple[str, float, float] | None:
    """Music mode: the moment of the chosen song under this shot, as long as the video LTX makes (whole blocks
    of frames: a little more than the shot, the song goes on), to impose as its soundtrack, from PRE_ROLL_S before
    the shot (cut afterwards, see _with_sound). (key, clip length, pre-roll); None otherwise."""
    if project.mode != "musique" or not project.music_chosen:
        return None
    song = c.storage.path(f"projects/{project.id}/musique/{project.music_chosen}")
    if not song.is_file():
        return None
    pre = round(min(PRE_ROLL_S, scene.start_s), 3)
    frames = comfy_graphs.ltx_frames(scene.duration_s + pre)
    while frames / comfy_graphs.LTX_FPS < scene.duration_s + pre:
        frames += 8
    clip_s = frames / comfy_graphs.LTX_FPS
    key = f"projects/{project.id}/scenes/{scene.id}/chanson_v{n}.wav"
    t0 = scene.start_s - pre
    mute = "".join(f"volume=enable='between(t,{a - t0:.3f},{b - t0:.3f})':volume=0,"
                   for a, b in _off_screen(c, project, scene, t0 + clip_s))
    c.storage.path(key).parent.mkdir(parents=True, exist_ok=True)     # its image may come from another scene's folder
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{t0:.3f}", "-i", str(song), "-af",
                    f"{mute}apad,atrim=0:{clip_s:.4f}", "-ac", "2", "-ar", "44100", str(c.storage.path(key))], check=True)
    return key, clip_s, pre


def _with_sound(video: Path, song: Path, start_s: float, length: float, pre: float) -> None:
    """The pre-roll cut off and the song laid back from the shot's start as the clip's sound (LTX's own is the song
    encoded and decoded again). The clip then starts at `start_s` of the song, `length` seconds long."""
    tmp = video.with_name(video.stem + "_son.mp4")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{pre:.3f}", "-i", str(video), "-ss", f"{start_s:.3f}",
                    "-i", str(song), "-map", "0:v", "-map", "1:a", "-t", f"{length:.3f}", "-c:v", "libx264",
                    "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", str(tmp)], check=True)
    tmp.replace(video)


def _fresh_frame(c: AppContext, project_id: str, scene: Scene) -> bool:
    """The scene's start image is already the last frame of the previous scene's current video."""
    prev = _previous(c.repo.get_project(project_id), scene)
    current = next((v for v in scene.versions if v.kind == "image" and v.path == scene.image_path), None)
    made = next((v.created_at for v in (prev.versions if prev else []) if v.kind == "video" and v.path == prev.video_path), None)
    return (prev is not None and current is not None and made is not None and current.provider == "dernière image"
            and current.note.split(" · ")[0] == f"fin de la vidéo de la scène {prev.order + 1}"   # retouched or not
            and current.created_at >= made)


class RedrawFaces(BaseModel):
    characters: list[str] = []         # []: every character of the scene


@router.post("/scenes/{scene_id}/redraw-faces")
async def redraw_faces(project_id: str, scene_id: str, body: RedrawFaces, c: AppContext = Depends(ctx)):
    """The author forces it: the chained scene starts from the previous video's last frame, taken again as it is,
    with the faces redrawn from the references (in the GPU queue); the old start image stays in the versions."""
    scene = c.repo.get_scene(scene_id)
    if scene.project_id != project_id or not _chained(scene):
        raise CatalogError("cette scène ne démarre pas sur la fin de la précédente (case « plan continu »)")
    if Status.RUNNING in (scene.image_status, scene.video_status):
        raise CatalogError("cette scène est déjà en cours de génération")
    slugs = [x for x in body.characters if x in scene.characters] or list(scene.characters)
    if not slugs:
        raise CatalogError("aucun personnage dans cette scène")
    scene = _take_last_frame(c, project_id, scene)
    scene.image_status, scene.image_error = Status.RUNNING, ""
    c.repo.save_scene(scene)
    task = asyncio.create_task(_redraw_faces(c, project_id, scene_id, slugs))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return get_project(project_id, c)


async def _redraw_faces(c: AppContext, project_id: str, scene_id: str, slugs: list[str]) -> None:
    scene = c.repo.get_scene(scene_id)
    label = (f"{gpu_queue.episode_label(c.repo.get_project(project_id, with_scenes=False))} · visage redessiné "
             f"scène {scene.order + 1}")
    error = ""
    try:
        async with gpu_queue.gpu_job_async(label, project_id):
            await restore_faces(c, project_id, scene, force=slugs)
    except gpu_queue.JobCancelled:
        pass
    except Exception as e:                          # noqa: BLE001 - the last frame stays, as it is
        log.exception("face redraw of scene %s failed", scene.order + 1)
        error = f"visage non redessiné ({e}) : la dernière image reste telle quelle"
    scene = c.repo.get_scene(scene_id)
    scene.image_status, scene.image_error = Status.READY, error
    c.repo.save_scene(scene)


@router.post("/scenes/{scene_id}/last-frame")
def take_last_frame(project_id: str, scene_id: str, c: AppContext = Depends(ctx)):
    """A chained scene starts from the previous video's last frame as it is (no drift check): kept at animation."""
    scene = c.repo.get_scene(scene_id)
    if scene.project_id != project_id or not _chained(scene):
        raise CatalogError("cette scène ne démarre pas sur la fin de la précédente (case « plan continu »)")
    _take_last_frame(c, project_id, scene)
    return get_project(project_id, c)


async def _animate(c: AppContext, project_id: str, scene_id: str, resolution: str) -> None:
    try:
        project = c.repo.get_project(project_id, with_scenes=False)
        scene = c.repo.get_scene(scene_id)
        if _chained(scene) and not _fresh_frame(c, project_id, scene):
            scene = await asyncio.to_thread(_take_last_frame, c, project_id, scene)
            await restore_faces(c, project_id, scene)
            scene = c.repo.get_scene(scene_id)
            await fix_chained_frame(c, c.repo.get_project(project_id), scene)
        req = _request(c, project, scene, resolution)
        pcfg = c.cfg.provider("video", scene.video_provider)
        n = 1 + max((v.n for v in scene.versions if v.kind == "video"), default=0)
        provider = c.providers.get("video", scene.video_provider)
        song = _song_moment(c, project, scene, n) if pcfg.kind in specs.LTX_KINDS else None
        if song:
            req.audio, req.duration_s = song[0], song[1]
        res = await provider.generate(req, f"projects/{project_id}/scenes/{scene_id}/video_v{n}.mp4")
        if song and not c.cfg.mock:
            await asyncio.to_thread(_with_sound, c.storage.path(res.key),
                                    c.storage.path(f"projects/{project_id}/musique/{project.music_chosen}"),
                                    scene.start_s, song[1] - song[2], song[2])
        ProviderRegistry.record(c.costs, res, "video", project_id=project_id, scene_id=scene_id,
                                note=f"scène {scene.order + 1} · {pcfg.label} {resolution}"
                                     + (" · sur la chanson" if song else " · son natif" if req.generate_audio else ""))
        scene = c.repo.get_scene(scene_id)
        scene.versions.append(Version(n=n, kind="video", prompt=req.prompt, path=res.key, provider=pcfg.label,
                                      cost_usd=res.cost_usd, note=resolution + (" · sur la chanson" if song else
                                                                                " · son" if req.generate_audio else "")
                                      + (f" · LoRA vidéo {', '.join(f for f, _ in req.loras)}"
                                         if req.loras and res.meta.get("loras") else "")))
        scene.video_path, scene.video_status, scene.video_error = res.key, Status.READY, ""
        scene.video_validated = False
        c.repo.save_scene(scene)
    except Exception as e:                          # noqa: BLE001 - the error is shown on the scene
        log.warning("scene video %s failed: %s", scene_id, e)
        try:
            scene = c.repo.get_scene(scene_id)
        except NotFound:
            return
        scene.video_status, scene.video_error = Status.FAILED, str(e)[:500] or e.__class__.__name__
        c.repo.save_scene(scene)


class Current(BaseModel):
    version: int


@router.put("/scenes/{scene_id}/current")
def set_current(project_id: str, scene_id: str, body: Current, c: AppContext = Depends(ctx)):
    scene = c.repo.get_scene(scene_id)
    if scene.project_id != project_id:
        raise CatalogError("cette scène n'appartient pas à ce projet")
    v = next((v for v in scene.versions if v.kind == "video" and v.n == body.version), None)
    if v is None or not v.path:
        raise CatalogError(f"version inconnue : {body.version}")
    scene.video_path, scene.video_validated = v.path, False
    c.repo.save_scene(scene)
    return get_project(project_id, c)
