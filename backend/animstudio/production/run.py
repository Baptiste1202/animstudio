"""Makes an episode, all local and free, with the settings validated by the author:

  images   first, the prompts of the scenes whose summary or lines the author changed follow them (local LLM);
           then start images (and end images) of the scenes that have none: FLUX 3 klein, HD, faces fixed
  voix     lignes.json from the scenes, 3 Qwen3-TTS takes per line, the best one picked by Whisper
  clips    LTX-2.5 at 720p (full model), tight pace, the characters' video LoRAs, lips kept or redrawn
  verifier each clip checked (lips, voice, face, look) and redone once when it fails
  film     the episode cut on the words, with and without subtitles (offered at the app's export step)

  python -m animstudio.production.run <project_id> [--etapes images,voix,clips,verifier,film] [--scenes 3,5]

The app's "Fabrication" panel runs this same command in the background. Work folder: output/episodes/<episode>/,
found again from its projet.json; production.json says where it is, production.log tells what it did."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import signal
import traceback
from datetime import datetime
from pathlib import Path

from animstudio.api.scene_images import FINAL_MODEL, _generate_one
from animstudio.api.story import follow
from animstudio.core import gpu_queue
from animstudio.context import AppContext, build_context
from animstudio.core.config import load_config
from animstudio.core.schemas import Project
from animstudio.pipeline import clip_check
from animstudio.production import episode, renumber, voices
from animstudio.providers.local_comfy import free_comfyui, unload_ollama

STEPS = ("images", "voix", "clips", "verifier", "film")
# Validated by the author (11 Dec 2026): 720p (1080p is much slower and worse with Léna's LoRA), the full LTX
# model, the tight pace, one more try for a clip that fails the check, the film cut on the words.
RES, FULL, SEED, PACE, RETRIES = "720p", True, 1234, "nerveux", 1


def work_dir(c: AppContext, project: Project) -> Path:
    """The episode's folder: the one whose projet.json names the project, else a new one."""
    root = c.cfg.output_dir / "episodes"
    root.mkdir(parents=True, exist_ok=True)
    for marker in root.glob("*/projet.json"):
        if json.loads(marker.read_text()).get("project") == project.id:
            return marker.parent
    name = (f"episode-{project.episode}-" if project.episode else "") + project.slug
    work = root / re.sub(r"[^a-z0-9-]+", "-", name.lower())
    (work / "tmp").mkdir(parents=True, exist_ok=True)
    (work / "projet.json").write_text(json.dumps({"project": project.id, "title": project.title}, ensure_ascii=False))
    return work


class Status:
    """production.json: what the app's panel shows."""

    def __init__(self, work: Path, project_id: str, steps: list[str], scenes: list[int]):
        self.path = work / "production.json"
        self.data = {"project": project_id, "steps": steps, "scenes": scenes, "step": None, "done": [],
                     "state": "running", "error": "", "pid": os.getpid(),
                     "started_at": datetime.now().isoformat(timespec="seconds"), "finished_at": None}
        self.save()

    def save(self, **changes) -> None:
        self.data.update(changes)
        self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")


async def images(c: AppContext, pid: str, only: set[int]) -> None:
    for s in c.repo.get_project(pid).scenes:
        order = s.order + 1
        if (only and order not in only) or not s.in_edit:     # left out of the edit by the author
            continue
        if not s.image_path and not (s.use_last_image and s.order > 0):
            await _generate_one(c, pid, s.id, FINAL_MODEL, "hd")
            s = c.repo.get_scene(s.id)
            print(f"scène {order} : image de départ {s.image_status}{f' ({s.image_error})' if s.image_error else ''}",
                  flush=True)
        if s.end_image_prompt.strip() and not s.end_image_path:
            await _generate_one(c, pid, s.id, FINAL_MODEL, "hd", target="end")
            s = c.repo.get_scene(s.id)
            print(f"scène {order} : image de fin {s.end_image_status}", flush=True)


def follow_changes(c: AppContext, pid: str, only: set[int]) -> None:
    """Scenes whose summary or lines the author changed: their prompts follow before anything is drawn."""
    unchained = renumber.unchain_broken(c, pid)
    if unchained:
        print(f"plans enchaînés sur un autre personnage, ils auront leur propre image : {unchained}", flush=True)
    # a start image to draw without a prompt: a shot that was chained (its prompt was left empty)
    stale = [s for s in c.repo.get_project(pid).scenes if (not only or s.order + 1 in only)
             and (s.stale_prompts or (not s.image_path and not s.image_prompt.strip()
                                      and not (s.use_last_image and s.order > 0)))]
    if not stale:
        return
    with gpu_queue.gpu_job(f"{gpu_queue.episode_label(c.repo.get_project(pid))} · prompts mis à jour", pid):
        free_comfyui(c.cfg.comfyui.url, need_gb=22, wait_s=60)      # the GPU goes to the local LLM
        for s in stale:
            s = follow(c, pid, s.id)
            print(f"scène {s.order + 1} : {s.staging_note}", flush=True)


async def say_better(c: AppContext, pid: str, work: Path, bad: list[dict]) -> None:
    """Lines no take says (Lisnard's "For sure" heard as "force", 16 Dec 2026): the local LLM gives a spelling to
    read them with, the takes are said again, and the spelling stays only if a take then says the line better."""
    if not bad:
        return
    says = voices.respell(c.llm, bad, pid)
    await unload_ollama(c.cfg.llm.ollama_url)               # the GPU goes back to Qwen3-TTS
    if not says:
        return
    before = {x["id"]: x for x in bad if x["id"] in says}

    def set_says(values: dict[str, str]) -> None:
        for line_id, say in values.items():
            x = before[line_id]
            scene = next(s for s in c.repo.get_project(pid).scenes if s.order + 1 == x["scene"])
            scene.dialogues[int(line_id.split("_")[1])].say = say
            c.repo.save_scene(scene)

    set_says(says)
    lines = voices.write_lines(work, c.repo.get_project(pid))     # the respelled lines lose their takes
    voices.make_takes(c, work, lines)
    voices.pick_takes(work, lines, voices.default_recordings(c, lines))
    heard = json.loads((work / "voix" / "entendu.json").read_text())
    worse = {i: before[i].get("say", "") for i in says if heard.get(i, {}).get("said", 0) <= 
             clip_check.said_ratio(before[i], before[i]["heard"])}
    for i, say in says.items():
        verdict = "gardée" if i not in worse else "abandonnée"
        print(f"{i} : prononciation « {say} » {verdict} (entendu « {heard.get(i, {}).get('heard', '')} »)", flush=True)
    if worse:                                                 # back to how they were said
        set_says(worse)
        lines = voices.write_lines(work, c.repo.get_project(pid))
        voices.make_takes(c, work, lines)
        voices.pick_takes(work, lines, voices.default_recordings(c, lines))


async def produce(c: AppContext, pid: str, steps: list[str], only: set[int], retries: int = RETRIES) -> Path:
    project = c.repo.get_project(pid)
    work = work_dir(c, project)
    status = Status(work, pid, steps, sorted(only))
    episode.set_pace(PACE)
    comfy = c.cfg.comfyui.url
    try:
        for step in STEPS:
            if step not in steps:
                continue
            status.save(step=step)
            print(f"=== {datetime.now():%H:%M:%S} {step}", flush=True)
            if step in ("images", "clips"):
                follow_changes(c, pid, only)
            if step == "clips" and "images" not in steps:
                await images(c, pid, only)      # before animating: the images a prompt update asked to redraw
            if step == "images":
                await images(c, pid, only)
            elif step == "voix":
                async with gpu_queue.gpu_job_async(f"{gpu_queue.episode_label(project)} · voix", pid):
                    free_comfyui(comfy, need_gb=12, wait_s=60)          # the GPU goes to Qwen3-TTS
                    await unload_ollama(c.cfg.llm.ollama_url)
                    lines = voices.write_lines(work, c.repo.get_project(pid))
                    voices.make_takes(c, work, lines)
                    if only:                    # a scene whose voice is asked again: its takes are chosen again
                        voices.forget_picks(work, [x["id"] for x in lines if x["scene"] in only])
                    voices.pick_takes(work, lines, voices.default_recordings(c, lines))
                    await say_better(c, pid, work, voices.unsaid(work, lines))
                new = voices.unheard(c, lines)
                if new and "clips" in steps:
                    raise RuntimeError(f"voix à écouter avant les clips : {', '.join(new)}. Page Personnages, "
                                       "voix : « Voix écoutée » ou « Garder cette voix », puis relance la fabrication.")
            elif step == "clips":
                await episode.clips(c, pid, work, only, RES, SEED, FULL)
            elif step == "verifier":
                await episode.verify(c, pid, work, only, retries, RES, SEED, FULL)
            elif step == "film":
                async with gpu_queue.gpu_job_async(f"{gpu_queue.episode_label(project)} · montage", pid):
                    episode.film(c, pid, work, tight=True)
            status.save(done=status.data["done"] + [step])
        status.save(state="done", step=None, finished_at=datetime.now().isoformat(timespec="seconds"))
        print(f"=== {datetime.now():%H:%M:%S} terminé", flush=True)
    except BaseException as e:                     # noqa: BLE001 - written for the app's panel, then raised
        status.save(state="stopped" if isinstance(e, KeyboardInterrupt) else "failed", error=str(e)[:500],
                    finished_at=datetime.now().isoformat(timespec="seconds"))
        traceback.print_exc()
        raise
    return work


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--etapes", default=",".join(STEPS), help=f"parmi {', '.join(STEPS)}")
    ap.add_argument("--scenes", default="", help="numéros de scènes (1, 2…) ; toutes par défaut")
    ap.add_argument("--relancer", type=int, default=RETRIES, help="verifier : nouveaux essais au plus par clip raté")
    a = ap.parse_args()
    steps = [s.strip() for s in a.etapes.split(",") if s.strip()]
    if unknown := [s for s in steps if s not in STEPS]:
        ap.error(f"étapes inconnues : {', '.join(unknown)}")
    def stop(*_):
        raise KeyboardInterrupt                     # the app's "Arrêter": production.json says "stopped"
    signal.signal(signal.SIGTERM, stop)
    cfg = load_config()
    cfg.mock = False            # local and free models only (Ollama, ComfyUI, Docker, Qwen, Whisper)
    work = asyncio.run(produce(build_context(cfg), a.project, steps, {int(x) for x in a.scenes.split(",") if x},
                               a.relancer))
    print("dossier :", work, flush=True)


if __name__ == "__main__":
    main()
