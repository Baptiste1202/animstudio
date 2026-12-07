"""One voice per character across clips (variant D: native voice, then voice conversion).

- reference: the voice of a validated clip (isolated with Demucs) becomes the character's
  reference voice, in the library and in the project's cast copy.
- unify: the voice of a clip is converted to that reference (Chatterbox VC), the background
  sounds and the timing are kept, so the lips stay in sync; the result is a new video version.

Conversion runs on this PC with Docker (free) until the RunPod endpoint is created.
"""

from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.api.projects import get_project
from animstudio.context import AppContext
from animstudio.core.catalog import CatalogError
from animstudio.core.repository import NotFound
from animstudio.core.schemas import Project, Scene, Status, Version
from animstudio.providers.registry import ProviderRegistry
from animstudio.providers.selfhosted import replace_audio

router = APIRouter(prefix="/api/projects/{project_id}/voices", tags=["voices"])
log = logging.getLogger(__name__)
_tasks: set[asyncio.Task] = set()

# The RunPod worker once deployed, else this PC.
PREFERRED = ("chatterbox_vc", "local_docker")


def vc_provider(c: AppContext) -> str:
    vc = c.cfg.providers.get("voice_conversion", {})
    ids = [p for p in PREFERRED if p in vc and not vc[p].hidden]
    if c.cfg.mock:
        return ids[0]
    for pid in ids:
        if c.providers.unavailable_reason("voice_conversion", pid) is None:
            return pid
    raise CatalogError("conversion de voix indisponible : lance Docker (systemctl start docker)")


def _scene(c: AppContext, project_id: str, scene_id: str) -> Scene:
    scene = c.repo.get_scene(scene_id)
    if scene.project_id != project_id:
        raise CatalogError("cette scène n'appartient pas à ce projet")
    return scene


def _speaker(scene: Scene, character: str | None) -> str:
    speakers = list(dict.fromkeys(d.character for d in scene.dialogues))
    if character:
        if character not in speakers:
            raise CatalogError(f"{character} ne parle pas dans cette scène")
        if len(speakers) > 1:
            raise CatalogError("plusieurs personnages parlent dans ce clip : la voix isolée les mélangerait")
        return character
    if len(speakers) != 1:
        raise CatalogError("il faut une scène où un seul personnage parle")
    return speakers[0]


def _set_reference(c: AppContext, project: Project, slug: str, key: str, note: str) -> None:
    """The reference goes into the library (for the next projects) and into this project's cast copy."""
    char = c.library.get(slug)
    c.library.update(slug, {"voice": {**char.voice.model_dump(), "reference_audio": key, "reference_note": note}})
    for m in project.cast:
        if m.slug == slug and m.snapshot_dir:
            path = c.storage.path(m.snapshot_dir) / "character.json"
            data = json.loads(path.read_text("utf-8"))
            data["voice"] = {**data.get("voice", {}), "reference_audio": key, "reference_note": note}
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _reference_of(c: AppContext, project: Project, slug: str) -> tuple[str | None, str]:
    for m in project.cast:
        if m.slug == slug:
            char = c.library.load_snapshot(m.snapshot_dir) if m.snapshot_dir else c.library.get(m.slug)
            return char.voice.reference_audio, char.voice.reference_note
    return None, ""


class Reference(BaseModel):
    character: str | None = None


@router.post("/scenes/{scene_id}/reference")
async def take_reference(project_id: str, scene_id: str, body: Reference, c: AppContext = Depends(ctx)):
    """The voice of this clip becomes the character's reference (about 1 min on this PC)."""
    project = c.repo.get_project(project_id)
    scene = _scene(c, project_id, scene_id)
    if not scene.video_path:
        raise CatalogError("cette scène n'a pas encore de vidéo")
    slug = _speaker(scene, body.character)
    pid = vc_provider(c)
    provider = c.providers.get("voice_conversion", pid)
    key = f"library/characters/{slug}/voice/ref_{project.slug}_scene{scene.order + 1}.wav"
    res = await provider.separate(scene.video_path, key)
    ProviderRegistry.record(c.costs, res, "voice:reference", project_id=project_id, scene_id=scene_id,
                            note=f"voix de référence · scène {scene.order + 1}")
    note = f"{project.title}, scène {scene.order + 1}"
    _set_reference(c, project, slug, key, note)
    return {"project": get_project(project_id, c), "character": slug, "reference_audio": key, "note": note}


@router.post("/scenes/{scene_id}/unify")
async def unify(project_id: str, scene_id: str, c: AppContext = Depends(ctx)):
    """Convert the clip's voice to the speaker's reference voice, in the background."""
    project = c.repo.get_project(project_id)
    scene = _scene(c, project_id, scene_id)
    if not scene.video_path:
        raise CatalogError("cette scène n'a pas encore de vidéo")
    if scene.video_status == Status.RUNNING:
        raise CatalogError("une génération est en cours pour cette scène")
    slug = _speaker(scene, None)
    ref, note = _reference_of(c, project, slug)
    if not ref:
        raise CatalogError("ce personnage n'a pas encore de voix de référence : prends-la sur un clip réussi")
    pid = vc_provider(c)
    scene.video_status, scene.video_error = Status.RUNNING, ""
    c.repo.save_scene(scene)
    task = asyncio.create_task(_unify_one(c, project_id, scene_id, ref, note, pid))
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)
    return {"project": get_project(project_id, c), "provider": pid}


async def _unify_one(c: AppContext, project_id: str, scene_id: str, ref: str, note: str, pid: str) -> None:
    try:
        scene = c.repo.get_scene(scene_id)
        source = scene.video_path
        provider = c.providers.get("voice_conversion", pid)
        n = 1 + max((v.n for v in scene.versions if v.kind == "video"), default=0)
        base = f"projects/{project_id}/scenes/{scene_id}"
        res = await provider.convert(source, ref, f"{base}/voice_v{n}.wav")
        dest = await asyncio.to_thread(replace_audio, source, res.key, f"{base}/video_v{n}.mp4", c.storage)
        ProviderRegistry.record(c.costs, res, "voice:convert", project_id=project_id, scene_id=scene_id,
                                note=f"scène {scene.order + 1} · voix unifiée")
        scene = c.repo.get_scene(scene_id)
        current = next((v for v in scene.versions if v.kind == "video" and v.path == source), None)
        scene.versions.append(Version(n=n, kind="video", prompt=current.prompt if current else "", path=dest,
                                      provider=provider.label, cost_usd=res.cost_usd,
                                      note=f"{current.note if current else ''} · voix unifiée (réf. {note})".strip(" ·")))
        scene.video_path, scene.video_status, scene.video_error, scene.video_validated = dest, Status.READY, "", False
        c.repo.save_scene(scene)
    except Exception as e:                          # noqa: BLE001 - the error is shown on the scene
        log.warning("voice unify %s failed: %s", scene_id, e)
        try:
            scene = c.repo.get_scene(scene_id)
        except NotFound:
            return
        scene.video_status, scene.video_error = Status.FAILED, f"voix : {str(e)[:480]}"
        c.repo.save_scene(scene)
