"""Clips, check and film of an episode with the validated chain, all local and free:
our voice (Qwen3-TTS, see voices.py) -> LTX-2.5 around the imposed voice -> lips synced to it (LatentSync, kept only
when they follow the voice better than LTX's own) -> MMAudio effects -> mix; then each clip checked (lips, voice,
face, look) and redone when it fails; then the film cut on the words.

Driven by animstudio.production.run (one command, or the app's "Fabrication" panel). The work folder holds
voix/lignes.json (id, scene, char, text, emotion), voix/choix.json (line id -> take) and tmp/. Each clip becomes
a new version of the scene (never validated here). film: work/episode.mp4 (+ _sous_titres.mp4). The AI notice
is not burnt in: TikTok shows it from the video's metadata ("Contenu généré par IA", ticked when publishing).
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from animstudio.api.animations import _characters, _style, _take_last_frame
from animstudio.api.story import needs_restaging, restage
from animstudio.api.export import FILM_FILES, film_key
from animstudio.api.scene_images import _assets, fix_chained_frame
from animstudio.core.catalog import load_mode
from animstudio.core.schemas import Status, Version
from animstudio.core.storage import compact_image
from animstudio.core import gpu_queue
from animstudio.pipeline import clip_check, lipsync
from animstudio.pipeline.animation import video_prompt
from animstudio.providers import comfy_graphs as cg
from animstudio.providers.local_comfy import LocalComfyClient, free_comfyui, unload_ollama

import base64

SIZES = {"480p": (480, 832), "720p": (704, 1280), "1080p": (1088, 1920)}   # 1080p: stage 1 at 544x960
LEAD, GAP, TAIL = 0.8, 0.7, 1.2        # silences around the lines, seconds: time to see the reactions
MAX_EXTRA = 1.5                        # more silence at most, to get closer to the planned duration
# --pace nerveux (the mode's social-media rhythm, a cut every ~2 s): tight silences around the lines
PACES = {"normal": (LEAD, GAP, TAIL, MAX_EXTRA), "nerveux": (0.3, 0.4, 0.6, 0.5)}


def set_pace(name: str) -> None:
    """Silences around the lines for the clips made from now on ("nerveux": the validated one)."""
    global LEAD, GAP, TAIL, MAX_EXTRA
    LEAD, GAP, TAIL, MAX_EXTRA = PACES[name]
NEGATIVE_SFX = "human voice, speech, talking, whispering, crowd chatter, singing, music"
TRIM = "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse"


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def seconds(path: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                capture_output=True, text=True).stdout)


def picture_seconds(path: Path) -> float:
    """Length of a clip's picture alone (a whole number of frames), not of its longest stream."""
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip()
    return float(out) if out else seconds(path)


def has_audio(path: Path) -> bool:
    return bool(subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a", "-show_entries", "stream=index",
                                "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.strip())


def voice_track(work: Path, order: int, planned_s: float = 0, ids: list[str] | None = None,
                name: str = "", tail: float | None = None) -> tuple[Path, float, list[dict]]:
    """The scene's lines (or only `ids`) one after the other; returns the track, its length and each
    line's times."""
    tail = TAIL if tail is None else tail       # read at call time: --pace changes it
    voix = work / "voix"
    lines = [x for x in json.loads((voix / "lignes.json").read_text())
             if x["scene"] == order and (ids is None or x["id"] in ids)]
    pick = json.loads((voix / "choix.json").read_text())
    parts, times, t = [], [], LEAD
    for x in lines:
        clean = work / "tmp" / f"{x['id']}.wav"
        ffmpeg("-i", str(voix / pick[x["id"]]), "-af", f"{TRIM},loudnorm=I=-18:TP=-2", "-ar", "44100", "-ac", "1", str(clean))
        d = seconds(clean)
        parts.append(clean)
        times.append({**x, "start": round(t, 3), "end": round(t + d, 3)})
        t += d + GAP
    total = t - GAP + tail
    total += min(MAX_EXTRA, max(0.0, planned_s - total))
    out = work / "tmp" / f"scene_{order:02d}{name}_voix.wav"
    if not parts:                           # a shot without lines (an insert, a reaction): silence, as planned
        total = max(total, min(planned_s or 2.5, 3.0))
        ffmpeg("-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", f"{total:.3f}", str(out))
        return out, total, times
    inputs, mix = [], []
    for i, (p, x) in enumerate(zip(parts, times)):
        inputs += ["-i", str(p)]
        mix.append(f"[{i}:a]adelay={int(x['start'] * 1000)}:all=1[a{i}]")
    ffmpeg(*inputs, "-filter_complex", ";".join(mix) + ";" + "".join(f"[a{i}]" for i in range(len(parts)))
           + f"amix=inputs={len(parts)}:normalize=0,apad,atrim=0:{total:.3f}[m]", "-map", "[m]", "-ar", "44100", "-ac", "2", str(out))
    return out, total, times


async def shot(c, client, image: Path, prompt: str, voice: Path, total: float, res: str, seed: int, full: bool,
               tag: str, work: Path, end: Path | None = None,
               loras: list[tuple[str, float]] = ()) -> tuple[Path, Path, float]:
    """One LTX shot around an imposed voice track: (raw video, padded voice, length). `end`: the last frame
    the shot must land on (camera pull-back, someone who came in)."""
    frames = cg.ltx_frames(total)
    while frames / cg.LTX_FPS < total:
        frames += 8
    clip_s = frames / cg.LTX_FPS
    padded = work / "tmp" / f"{tag}_voix_pad.wav"
    ffmpeg("-i", str(voice), "-af", f"apad,atrim=0:{clip_s:.4f}", "-ac", "2", "-ar", "44100", str(padded))
    jpg = work / "tmp" / f"{tag}.jpg"
    compact_image(image, jpg, 1920)
    w, h = SIZES[res]
    g = cg.ltx25_i2v(f"{tag}.jpg", prompt, clip_s, w, h, seed, f"animstudio/{tag}")
    if full:
        cg.ltx25_full(g)
    for lora in loras:
        cg.ltx25_lora(g, *lora)
    g["50"] = {"class_type": "LoadAudio", "inputs": {"audio": f"{tag}.wav"}}
    g["51"] = {"class_type": "LTXVAudioVAEEncode", "inputs": {"audio": ["50", 0], "audio_vae": ["3", 0]}}
    g["53"] = {"class_type": "LTXVFreezeLatent", "inputs": {"latent": ["51", 0]}}   # the voice is kept as is
    del g["22"]
    g["23"]["inputs"]["audio_latent"] = g["33"]["inputs"]["audio_latent"] = ["53", 0]
    sources = [(f"{tag}.jpg", jpg), (f"{tag}.wav", padded)]
    if end is not None:
        end_jpg = work / "tmp" / f"{tag}_end.jpg"
        compact_image(end, end_jpg, 1920)
        cg.ltx25_end_image(g, end_jpg.name)
        sources.append((end_jpg.name, end_jpg))
    files = [{"name": n, "image": base64.b64encode(p.read_bytes()).decode()} for n, p in sources]
    resp = await client.run_and_wait(None, {"workflow": g, "images": files}, timeout_s=5400 if full else 1200)
    raw = work / "tmp" / f"{tag}_raw.mp4"
    raw.write_bytes(base64.b64decode(next(e for e in resp["output"]["images"] if e["filename"].endswith(".mp4"))["data"]))
    return raw, padded, clip_s


LIPS_TIE = 0.02     # LTX's own mouth kept unless LatentSync's follows the voice better by more than this
# Painted styles: LatentSync redraws the mouth at low resolution, which shows against the painted texture (author,
# 11 Dec 2026, ep 7 scene 2: 0.61 LTX / 0.70 LatentSync, "les lèvres font basse résolution"): it must win clearly.
LIPS_TIE_PAINTED = 0.15


def _lora(spec: str) -> tuple[str, float] | None:
    file, _, strength = spec.strip().partition(":")
    return (file, float(strength or 1.0)) if file else None


def video_lora(c, slug: str) -> tuple[str, float] | None:
    """The character's video LoRA (sheet field video_lora, "file.safetensors:strength"), used on the shots where
    they are alone."""
    try:
        return _lora(c.library.get(slug).video_lora)
    except Exception:                               # noqa: BLE001 - an extra without a sheet
        return None


def video_loras(c, project, scene) -> list[tuple[str, float]]:
    """The LoRAs of a shot: the style's (every shot of the style), then the character's on their shots alone. A
    character's LoRA is trained on live-action footage: only in live-action styles (painted, it brings the
    photographed face back)."""
    style = _style(c, project)
    out = [x for x in [_lora(getattr(style, "video_lora", "") or "")] if x]
    if len(scene.characters) == 1 and getattr(style, "live_action", False):
        out += [x for x in [video_lora(c, scene.characters[0])] if x]
    return out


# MMAudio's room tones carry a loud rumble (half their energy under 150 Hz, 11 Dec 2026): cut, it hums under the voices
BG = "aresample=48000,aformat=channel_layouts=stereo,highpass=f=150:poles=2,loudnorm=I=-30:TP=-6:LRA=15"


def mix_audio(voice: Path, sfx: Path, out: Path, spoken: bool = True) -> None:
    """The voice over the ambience and sound effects, ducked under it. A shot without lines keeps the
    ambience at the level it has under the voices (normalizing it to a voice's loudness made it roar)."""
    if not spoken:
        ffmpeg("-i", str(voice), "-i", str(sfx), "-filter_complex",      # the silent voice track gives the length
               f"[1:a]{BG},apad[bg];[0:a]aresample=48000,aformat=channel_layouts=stereo,volume=0[v];"
               "[v][bg]amix=inputs=2:duration=first:normalize=0[m]", "-map", "[m]", "-ar", "48000", str(out))
        return
    ffmpeg("-i", str(voice), "-i", str(sfx), "-filter_complex",
           "[0:a]atrim=start=0.05,asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,asplit=2[v][key];"
           f"[1:a]{BG}[bg];"
           "[bg][key]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=400[duck];"
           "[v][duck]amix=inputs=2:duration=longest:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[m]",
           "-map", "[m]", "-ar", "48000", str(out))


def loop_end(project, scene) -> str | None:
    """The last frame of the episode's last shot when the episode loops: the first shot's start image."""
    scenes = sorted(project.scenes, key=lambda s: s.order)
    if not project.settings.loop or not scenes or scene.order != scenes[-1].order or scene.order == scenes[0].order:
        return None
    return scenes[0].image_path or None


async def clip(c, client, project, scene, work: Path, res: str, seed: int, full: bool, sync: bool = True) -> None:
    order = scene.order + 1
    loras = video_loras(c, project, scene)
    if scene.use_last_image and scene.order > 0:
        scene = _take_last_frame(c, project.id, scene)
        fixed = await fix_chained_frame(c, project, scene)     # small faces of a 704x1280 frame redrawn
        if fixed:
            print(f"scene {order}: visages retouchés sur l'image de départ : {', '.join(fixed)}", flush=True)
    pcfg = c.cfg.provider("video", "ltx25_selfhosted")
    prompt, _ = video_prompt(project, scene, _characters(c, project), _style(c, project), pcfg)
    if scene.video_prompt_override.strip():
        prompt = scene.video_prompt_override.strip()
    # Staging chosen for this computation only (the project's own texts are not changed): a prompt,
    # or a list of shots {"lines": [ids], "prompt": ..., "image": storage key (default: the scene's),
    # "end_image": storage key of the last frame (default: the scene's end image for a single shot),
    # "tail": seconds after the last line (default TAIL), for an action that ends the shot}
    chosen = work / "mise_en_scene_choisie.json"
    staging = json.loads(chosen.read_text()).get(str(order)) if chosen.is_file() else None
    shots = staging["shots"] if isinstance(staging, dict) else [{"prompt": staging or prompt}]
    raws, pads, times, t0 = [], [], [], 0.0
    for i, s in enumerate(shots):
        name = f"_{i + 1}" if len(shots) > 1 else ""
        voice, total, lines = voice_track(work, order, 0 if len(shots) > 1 else scene.duration_s, s.get("lines"), name,
                                         s.get("tail", TAIL))
        image = c.storage.path(s.get("image") or scene.image_path)
        end_key = s.get("end_image") or (scene.end_image_path if len(shots) == 1 else None)
        if end_key is None and i == len(shots) - 1:
            end_key = loop_end(project, scene)
        raw, padded, clip_s = await shot(c, client, image, s["prompt"], voice, total, res, seed, full,
                                         f"scene_{order:02d}{name}", work, c.storage.path(end_key) if end_key else None,
                                         loras)
        raws.append(raw), pads.append(padded)
        times += [{**x, "start": round(x["start"] + t0, 3), "end": round(x["end"] + t0, 3)} for x in lines]
        t0 += clip_s
    prompt = " || ".join(s["prompt"] for s in shots)
    raw, padded, clip_s = raws[0], pads[0], t0
    if len(shots) > 1:                      # cut between the shots
        raw, padded = work / "tmp" / f"scene_{order:02d}_raw.mp4", work / "tmp" / f"scene_{order:02d}_voix_pad.wav"
        n = len(raws)
        ffmpeg(*sum((["-i", str(r)] for r in raws), []), "-filter_complex",
               "".join(f"[{i}:v]" for i in range(n)) + f"concat=n={n}:v=1:a=0[v]", "-map", "[v]",
               "-c:v", "libx264", "-crf", "14", "-preset", "slow", "-pix_fmt", "yuv420p", str(raw))
        ffmpeg(*sum((["-i", str(p)] for p in pads), []), "-filter_complex",
               "".join(f"[{i}:a]" for i in range(n)) + f"concat=n={n}:v=0:a=1[a]", "-map", "[a]", str(padded))
    free_comfyui(client.url, need_gb=20, wait_s=60)
    await unload_ollama(c.cfg.llm.ollama_url)    # LatentSync needs ~18 GB
    synced, lips_note = [], ""
    if sync and times and not scene.lips_off:   # LTX often moves the wrong mouth, or none: lips redrawn on the voice
        assets = _assets(c, project)
        on_screen = {s: assets.characters[s][1] for s in scene.characters if s in assets.characters}
        names = {s: assets.characters[s][0].name for s in on_screen}
        out = work / "tmp" / f"scene_{order:02d}_levres.mp4"
        synced = lipsync.sync(c.storage, raw, padded, times, on_screen, names, out)
        if synced and len(scene.characters) == 1 and len({x["char"] for x in times}) == 1:
            # One face, one speaker: LTX's own mouth is kept when it follows the voice as well as LatentSync's,
            # it is sharper (11 Dec 2026: better on Marine Le Pen without a LoRA, worse on Léna with hers)
            own, redrawn = clip_check.lip_sync(c.storage, raw, padded), clip_check.lip_sync(c.storage, out, padded)
            lips_note = f"lèvres LTX {own:.2f} / LatentSync {redrawn:.2f}"
            tie = LIPS_TIE if getattr(_style(c, project), "live_action", False) else LIPS_TIE_PAINTED
            if own >= redrawn - tie:
                synced = []
                lips_note += " : celles de LTX"
            print(f"scene {order}: {lips_note}", flush=True)
        if synced:
            raw = out
            print(f"scene {order}: lèvres synchronisées : {', '.join(synced)}", flush=True)
    # Ambience and sound effects from the scene's text alone (MMAudio), under the voice: from the image,
    # MMAudio invents speech that matches the moving lips (gibberish under the real lines)
    mm = c.storage.path("tmp/mmaudio")
    mm.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(raw, mm / raw.name)
    sfx = mm / f"scene_{order:02d}.wav"
    cache = c.storage.path("cache/mmaudio")
    cache.mkdir(parents=True, exist_ok=True)
    text = ", ".join(x for x in (scene.sfx.strip(), scene.ambience.strip()) if x)
    p = subprocess.run(["docker", "run", "--rm", "--gpus", "all", "-v", f"{cache}:/cache", "-v", f"{mm}:/data",
                        "animstudio-mmaudio:dev", f"/data/{raw.name}", f"/data/{sfx.name}", "--prompt", text,
                        "--negative", NEGATIVE_SFX, "--text-only", "--variant", "large_44k_v2"], capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError("MMAudio : " + (p.stderr or p.stdout)[-600:])
    shutil.copyfile(sfx, work / "tmp" / f"scene_{order:02d}_sfx.wav")     # kept for `remix` (tmp/mmaudio is shared)
    mix = work / "tmp" / f"scene_{order:02d}_mix.wav"
    mix_audio(padded, sfx, mix, bool(times))
    scene = c.repo.get_scene(scene.id)
    n = 1 + max((v.n for v in scene.versions if v.kind == "video"), default=0)
    key = f"projects/{project.id}/scenes/{scene.id}/video_v{n}.mp4"
    ffmpeg("-i", str(raw), "-i", str(mix), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
           "-shortest", str(c.storage.path(key)))
    if not usable(c.storage.path(key)):        # a write cut short (16 Dec 2026: an empty v1 came back as the clip)
        raise RuntimeError(f"clip vide après l'assemblage : {key}")
    scene.versions.append(Version(n=n, kind="video", prompt=prompt, path=key, provider=pcfg.label,
                                  note=f"{res}{' · LTX complet' if full else ''}{f" · LoRA vidéo {', '.join(x[0] for x in loras)}" if loras else ''}"
                                       " · voix imposée + bruitages"
                                       + (f" · lèvres synchronisées : {', '.join(synced)}" if synced else "")
                                       + (f" · {lips_note}" if lips_note else "")))
    scene.video_path, scene.video_status, scene.video_error, scene.video_validated = key, Status.READY, "", False
    c.repo.save_scene(scene)
    info = json.dumps({"clip_s": clip_s, "lines": times, "takes": {x["id"]: pick_of(work).get(x["id"]) for x in times}},
                      ensure_ascii=False)
    (work / "tmp" / f"scene_{order:02d}.json").write_text(info)
    (work / "tmp" / f"scene_{order:02d}_v{n}.json").write_text(info)      # the timings of this version, for the edit
    print(f"ok scene {order} {clip_s:.1f} s v{n}", flush=True)


def usable(video: Path) -> bool:
    return video.is_file() and video.stat().st_size > 0


def pick_of(work: Path) -> dict:
    f = work / "voix" / "choix.json"
    return json.loads(f.read_text()) if f.is_file() else {}


def version_info(work: Path, scene, clip_s: float) -> tuple[dict, bool]:
    """The timings of the scene's chosen video (the author may pick an older version in the Montage panel), and
    whether they are exact: its own, or the latest ones when they fit its length. Otherwise the latest ones serve
    the subtitles only (the voice starts at the same point in every version): the clip is kept whole, nothing
    muted."""
    order = scene.order + 1
    n = next((v.n for v in scene.versions if v.kind == "video" and v.path == scene.video_path), None)
    own = work / "tmp" / f"scene_{order:02d}_v{n}.json"
    if n is not None and own.is_file():
        return json.loads(own.read_text()), True
    latest = work / "tmp" / f"scene_{order:02d}.json"
    if latest.is_file():
        info = json.loads(latest.read_text())
        return info, abs(info.get("clip_s", 0) - clip_s) < 0.1
    return {"clip_s": clip_s, "lines": []}, False


def take_seed(scene, seed: int) -> int:
    """A scene made again gets a new take: same image, prompt and seed gave the same motion (16 Dec 2026: Lisnard's
    lips, too still in scene 2, stayed as still when the scene was redone). The first take keeps the project seed."""
    done = sum(1 for v in scene.versions if v.kind == "video")
    return seed + 7919 * done


async def clips(c, pid: str, work: Path, only: set[int], res: str, seed: int, full: bool, sync: bool = True) -> None:
    client = LocalComfyClient(c.cfg.comfyui.url, ollama_url=c.cfg.llm.ollama_url)
    # Motion fitted to the start images drawn or replaced since it was written (a staging chosen in
    # mise_en_scene_choisie.json is the author's and stays as is). Before any clip: the GPU is shared.
    chosen = work / "mise_en_scene_choisie.json"
    staged = set(json.loads(chosen.read_text())) if chosen.is_file() else set()
    todo = [s for s in c.repo.get_project(pid).scenes
            if (not only or s.order + 1 in only) and s.in_edit and str(s.order + 1) not in staged and needs_restaging(s)]
    if todo:
        async with gpu_queue.gpu_job_async(f"{gpu_queue.episode_label(c.repo.get_project(pid))} · mouvements adaptés aux images", pid):
            for s in todo:
                order = s.order + 1
                try:
                    s = restage(c, pid, s.id)
                    print(f"scene {order} : mouvement adapté à l'image : {s.staging_note or 'inchangé'}", flush=True)
                except Exception as e:              # noqa: BLE001 - animated with the motion as written
                    print(f"scene {order} : mouvement non adapté ({e})", flush=True)
    for order in [s.order + 1 for s in c.repo.get_project(pid).scenes if s.in_edit]:   # left out of the edit: no GPU
        if only and order not in only:
            continue
        project = c.repo.get_project(pid)
        scene = next(s for s in project.scenes if s.order == order - 1)
        try:
            async with gpu_queue.gpu_job_async(f"{gpu_queue.episode_label(project)} · clip scène {order}", pid):
                await clip(c, client, project, scene, work, res, take_seed(scene, seed), full, sync)
        except Exception as e:                      # noqa: BLE001 - the other scenes go on
            print(f"ECHEC scene {order}: {e}", flush=True)


# --- verifier: every clip checked (lips, voice, face, look), the failed ones done again -------------------

def _takes(work: Path, line_id: str) -> list[Path]:
    return sorted((work / "voix").glob(f"{line_id}_*_qwen.wav"))


def check_clip(c, project, scene, work: Path, heard: dict[str, str], look: bool = True) -> dict:
    """The checks of the scene's current clip: {"problems": [...], "lips", "face", "base", "bad_lines", ...}."""
    order = scene.order + 1
    info = json.loads((work / "tmp" / f"scene_{order:02d}.json").read_text())
    video, voice = c.storage.path(scene.video_path), work / "tmp" / f"scene_{order:02d}_voix_pad.wav"
    out = {"scene": order, "path": scene.video_path, "problems": [], "lips": None, "face": None, "base": None,
           "bad_lines": [], "look": []}
    if info["lines"] and voice.is_file():
        out["lips"] = round(clip_check.lip_sync(c.storage, video, voice), 2)
        if out["lips"] < clip_check.LIPS_MIN:
            out["problems"].append(f"lèvres qui ne suivent pas la voix ({out['lips']:.2f})")
    for x in info["lines"]:
        ratio = clip_check.said_ratio(x, heard.get(x["id"], ""))
        if heard.get(x["id"]) is not None and ratio < clip_check.VOICE_MIN:
            out["bad_lines"].append(x["id"])
            out["problems"].append(f"voix {x['id']} : « {heard[x['id']]} » au lieu de « {x['text']} »")
    assets = _assets(c, project)
    if len(scene.characters) == 1 and scene.characters[0] in assets.characters:
        import cv2
        keys = assets.characters[scene.characters[0]][1]
        start = cv2.imread(str(work / "tmp" / f"scene_{order:02d}.jpg"))
        out["base"] = round(clip_check.identity(c.storage, start, keys), 2) if start is not None else None
        out["face"] = round(clip_check.clip_identity(c.storage, video, keys), 2)
        if (out["base"] is not None and out["base"] > -1 and -1 < out["face"] < out["base"] - clip_check.FACE_DROP
                and out["face"] < clip_check.FACE_MIN):
            out["problems"].append(f"visage qui n'est plus le même ({out['face']:.2f} contre {out['base']:.2f} "
                                   "sur l'image de départ)")
    if look:
        names = [assets.characters[s][0].name for s in scene.characters if s in assets.characters]
        try:
            seen = clip_check.look(c.llm, clip_check.three_frames(video), scene.summary or scene.image_prompt, names,
                                   project.id)
        except Exception as e:                      # noqa: BLE001 - the other checks still count
            out["look"] = [f"regard impossible : {str(e)[:120]}"]
        else:
            out["look"] = seen.problems
            if seen.serious and seen.problems:
                out["problems"] += [f"à l'image : {x}" for x in seen.problems]
    return out


def better_take(work: Path, line: dict, current: str) -> str | None:
    """The take of this line that says its text best, when it is better than the current one."""
    takes = _takes(work, line["id"])
    texts = clip_check.transcribe(takes)
    scored = sorted(((clip_check.said_ratio(line, h), t.name) for t, h in zip(takes, texts)), reverse=True)
    if scored and scored[0][1] != current and scored[0][0] >= clip_check.VOICE_MIN:
        return scored[0][1]
    return None


def heard_lines(work: Path, lines: list[dict]) -> dict[str, str]:
    """What Whisper hears of each line: its trimmed take, or the whole take when that is heard better (16 Dec 2026:
    "For sure !" trimmed to 0.6 s was heard as nothing, the whole take as "for sure")."""
    pick = json.loads((work / "voix" / "choix.json").read_text())
    trimmed = clip_check.transcribe([work / "tmp" / f"{x['id']}.wav" for x in lines])
    whole = clip_check.transcribe([work / "voix" / pick[x["id"]] for x in lines])
    return {x["id"]: max((a, b), key=lambda h: clip_check.said_ratio(x, h)) for x, a, b in zip(lines, trimmed, whole)}


SCENE_FILES = ("{}.json", "{}_voix_pad.wav", "{}_voix.wav", "{}_sfx.wav", "{}_mix.wav")


async def verify(c, pid: str, work: Path, only: set[int], retries: int, res: str, seed: int, full: bool,
                 look: bool = True) -> None:
    """Checks every clip (or `only`), redoes the failed ones up to `retries` times (another voice take when the
    voice is wrong, another seed otherwise) and keeps the best version; report in verification.md."""
    client = LocalComfyClient(c.cfg.comfyui.url, ollama_url=c.cfg.llm.ollama_url)
    pick_file = work / "voix" / "choix.json"
    project = c.repo.get_project(pid)
    # a clip the author validated (or chose in the Montage panel) is theirs: never checked and redone
    scenes = [s for s in project.scenes if s.video_path and s.in_edit and not s.video_validated
              and (not only or s.order + 1 in only)
              and (work / "tmp" / f"scene_{s.order + 1:02d}.json").is_file()]
    lines = [x for s in scenes for x in json.loads((work / "tmp" / f"scene_{s.order + 1:02d}.json").read_text())["lines"]]
    heard = heard_lines(work, lines)
    if look:
        free_comfyui(client.url, need_gb=22, wait_s=120)
    report = []
    for scene in scenes:
        async with gpu_queue.gpu_job_async(f"{gpu_queue.episode_label(project)} · vérification scène "
                                           f"{scene.order + 1}", pid):
            order = scene.order + 1
            tag = f"scene_{order:02d}"
            result = check_clip(c, project, scene, work, heard, look)
            print(f"scene {order}: {'; '.join(result['problems']) or 'ok'}", flush=True)
            history = [result]
            for attempt in range(1, retries + 1):
                if not result["problems"]:
                    break
                pick = json.loads(pick_file.read_text())
                changed = {}
                for line_id in result["bad_lines"]:
                    line = next(x for x in lines if x["id"] == line_id)
                    take = better_take(work, line, pick[line_id])
                    if take:
                        changed[line_id] = take
                if result["bad_lines"] and not changed and len(result["problems"]) == len(result["bad_lines"]):
                    print(f"scene {order}: aucune autre prise ne dit le texte, à refaire à la main", flush=True)
                    break
                keep = {f: (work / "tmp" / f.format(tag)).read_bytes() for f in SCENE_FILES if (work / "tmp" / f.format(tag)).is_file()}
                before = pick_file.read_text()
                if changed:
                    pick_file.write_text(json.dumps({**pick, **changed}, indent=1, ensure_ascii=False))
                    print(f"scene {order}: autre prise pour {', '.join(changed)}", flush=True)
                await unload_ollama(c.cfg.llm.ollama_url)
                try:
                    await clip(c, client, project, scene, work, res, seed + 101 * attempt, full)
                except Exception as e:                  # noqa: BLE001 - the clip as it was stays
                    print(f"scene {order}: nouvel essai en échec ({e})", flush=True)
                    break
                scene = c.repo.get_scene(scene.id)
                if changed:
                    for line_id, take in changed.items():
                        heard[line_id] = clip_check.transcribe([work / "voix" / take])[0]
                if look:
                    free_comfyui(client.url, need_gb=22, wait_s=120)
                new = check_clip(c, project, scene, work, heard, look)
                print(f"scene {order}, essai {attempt + 1}: {'; '.join(new['problems']) or 'ok'}", flush=True)
                history.append(new)
                if ((len(new["problems"]), -(new["lips"] or 0)) > (len(result["problems"]), -(result["lips"] or 0))
                        and usable(c.storage.path(result["path"]))):
                    # worse than before: the previous clip, its timings and its voice takes come back
                    scene.video_path = result["path"]
                    c.repo.save_scene(scene)
                    for f, data in keep.items():
                        (work / "tmp" / f.format(tag)).write_bytes(data)
                    pick_file.write_text(before)
                    print(f"scene {order}: l'essai est moins bon, la version précédente est gardée", flush=True)
                else:
                    result = new
            report.append({"scene": order, "final": result, "tries": history})
    (work / "verification.json").write_text(json.dumps(report, indent=1, ensure_ascii=False))
    md = ["# Vérification des plans", "", "| Plan | Lèvres | Visage (départ) | Problèmes restants | Essais |",
          "|---|---|---|---|---|"]
    for r in report:
        f = r["final"]
        face = f"{f['face']} ({f['base']})" if f["face"] is not None else "–"
        md.append(f"| {r['scene']} | {f['lips'] if f['lips'] is not None else '–'} | {face} | "
                  f"{'<br>'.join(f['problems']) or 'aucun'} | {len(r['tries'])} |")
    (work / "verification.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("rapport :", work / "verification.md", flush=True)


def remix(c, pid: str, work: Path, only: set[int]) -> None:
    """The scenes' sound mixed again (voice, ambience, effects) on their current video, without animating
    anything: a new version of each clip."""
    for scene in c.repo.get_project(pid).scenes:
        order = scene.order + 1
        voice, sfx = work / "tmp" / f"scene_{order:02d}_voix_pad.wav", work / "tmp" / f"scene_{order:02d}_sfx.wav"
        if (only and order not in only) or not scene.video_path or not voice.is_file() or not sfx.is_file():
            continue
        info = json.loads((work / "tmp" / f"scene_{order:02d}.json").read_text())
        mix = work / "tmp" / f"scene_{order:02d}_mix.wav"
        mix_audio(voice, sfx, mix, bool(info["lines"]))
        n = 1 + max((v.n for v in scene.versions if v.kind == "video"), default=0)
        key = f"projects/{pid}/scenes/{scene.id}/video_v{n}.mp4"
        # the video as animated (an earlier remix may have cut it to a shorter sound)
        last = next(v for v in reversed(scene.versions) if v.kind == "video" and "son remixé" not in v.note)
        ffmpeg("-i", str(c.storage.path(last.path)), "-i", str(mix), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
               "-c:a", "aac", "-b:a", "192k", "-shortest", str(c.storage.path(key)))
        scene.versions.append(last.model_copy(update={"n": n, "path": key, "note": last.note + " · son remixé"}))
        scene.video_path = key
        c.repo.save_scene(scene)
        print(f"scene {order}: son remixé", flush=True)


def ass_time(t: float) -> str:
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


# --cut serre: the author's own edits (11 Dec 2026) cut on the words: a shot starts as its first word does and
# ends as its last word does (0.05 s and 0.09 s on average), where ours kept 0.8 to 1.5 s of silence after each line
CUT_HEAD, CUT_TAIL, SILENT_MAX = 0.05, 0.2, 1.8   # seconds kept before the first word / after the last; a shot without words


def cut_window(info: dict, clip_s: float, tight: bool) -> tuple[float, float]:
    """The part of a clip kept in the film, in the clip's own seconds: all of it, or (tight) from its first
    word to its last one, and at most SILENT_MAX of a shot without words."""
    if not tight:
        return 0.0, clip_s
    if not info["lines"]:
        return 0.0, min(clip_s, SILENT_MAX)
    a = max(0.0, min(x["start"] for x in info["lines"]) - CUT_HEAD)
    return a, min(clip_s, max(x["end"] for x in info["lines"]) + CUT_TAIL)


def film(c, pid: str, work: Path, speed: float | None = None, tight: bool = False) -> None:
    """The episode from the scenes' current clips, each played `speed` times faster (images and voices, pitch
    kept; default: the mode's video.speed), then the same with burnt-in subtitles. `tight`: each clip cut on
    its words (see cut_window)."""
    project = c.repo.get_project(pid)
    if project.episode is None:             # a film makes it an episode of the series: the next number
        bare = c.repo.get_project(pid, with_scenes=False)
        bare.episode = max((p.episode or 0 for p in c.repo.list_projects()), default=0) + 1
        c.repo.save_project(bare)
    speed = speed or float(load_mode(c.root, project.mode).video.get("speed", 1.0) or 1.0)
    parts, events, cards, t = [], [], [], 0.0
    shown = [s.order for s in project.scenes if s.video_path and s.in_edit]
    picks = pick_of(work)
    for s in project.scenes:
        if not s.in_edit:
            print("hors montage :", s.order + 1)
            continue
        if not s.video_path:
            print("absente :", s.order + 1)
            continue
        src = c.storage.path(s.video_path)
        if not usable(src):
            raise RuntimeError(f"scène {s.order + 1} : le clip choisi ({s.video_path.rsplit('/', 1)[-1]}) est vide ou "
                               "absent ; choisis une autre version dans le panneau Montage")
        norm = work / "tmp" / f"film_{s.order + 1:02d}.mp4"
        info, exact = version_info(work, s, seconds(src))
        if not exact:
            print(f"scène {s.order + 1} : version sans son propre minutage, gardée entière", flush=True)
        a, b = cut_window(info, seconds(src), tight and not s.whole_in_edit and exact)
        if project.settings.loop and shown:  # a looping film starts on its first image and ends on it
            a = 0.0 if s.order == shown[0] else a
            b = seconds(src) if s.order == shown[-1] else b
        mute, heard = "", None              # the noise a take makes before its first word, silenced
        for x in info["lines"]:
            take = work / "tmp" / f"{x['id']}.wav"
            if not exact or info.get("takes", {}).get(x["id"], picks.get(x["id"])) != picks.get(x["id"]):
                continue                    # an older version said with another take: its noise is not measured
            w = clip_check.lead_noise(take, x["text"]) if take.is_file() else 0.0
            if w > 0:
                heard = clip_check.samples(src) if heard is None else heard
                at = clip_check.locate(clip_check.samples(take), heard, x["start"])
                # in the clip's own seconds: the cut (-ss after the input) keeps them, before atempo
                mute += f"volume=enable='between(t,{at:.3f},{at + w:.3f})':volume=0,"
        ffmpeg("-i", str(src), "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-vf", f"setpts=PTS/{speed},scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
               "crop=1080:1920,fps=24,format=yuv420p", "-af", f"{mute}atempo={speed},afade=t=in:d=0.02,afade=t=out:st={max(0.0, (b - a) / speed - 0.03):.3f}:d=0.03",
               "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(norm))
        d = picture_seconds(norm)
        if s.card.strip():
            cards.append((t, t + d, s.card.strip()))
        for x in info["lines"]:
            events.append((t + (x["start"] - a) / speed, t + min(x["end"] + 0.15 - a, b - a) / speed, x["text"]))
        parts.append((norm, d))
        t += d
    # Picture and sound joined apart: the concat demuxer laid each clip at the end of its longest stream and
    # every AAC clip brought its encoder delay, the sound ran 0.25 s behind the lips by the end of a 45 s
    # episode (Lisnard, 16 Dec 2026). The picture is copied, each clip exactly its frames; the sound is
    # decoded, cut to the same length and joined as PCM.
    lst = work / "tmp" / "film.txt"
    lst.write_text("".join(f"file '{p}'\nduration {d:.6f}\n" for p, d in parts))
    picture = work / "tmp" / "film_image.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-map", "0:v", "-c:v", "copy", str(picture))
    sounds = []
    for p, d in parts:
        wav = p.with_name(p.stem + "_son.wav")
        src = ["-i", str(p), "-map", "0:a"] if has_audio(p) else ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo"]
        ffmpeg(*src, "-af", f"apad,atrim=end_sample={round(d * 48000)}", "-ar", "48000", "-ac", "2",
               "-c:a", "pcm_s16le", str(wav))
        sounds.append(wav)
    sound_list = work / "tmp" / "film_son.txt"
    sound_list.write_text("".join(f"file '{w}'\n" for w in sounds))
    out = work / "episode.mp4"
    ffmpeg("-i", str(picture), "-f", "concat", "-safe", "0", "-i", str(sound_list), "-map", "0:v", "-map", "1:a",
           "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(out))
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name, Fontname, Fontsize, PrimaryColour, OutlineColour, BackColour, Bold, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
            "Style: S,DejaVu Sans,58,&H00FFFFFF,&H00000000,&H00000000,1,1,5,1,2,90,90,420,1\n"
            # Text card (place and date, time skip): a small paper label low on the left, clear of the TikTok
            # buttons and above the subtitles. The author does not want a big title on the picture (11 Dec 2026)
            "Style: C,DejaVu Serif,44,&H00283038,&H00DCE8F0,&H00DCE8F0,0,3,14,0,1,90,150,760,1\n\n[Events]\n"
            "Format: Layer, Start, End, Style, Text\n")
    ass = work / "sous_titres.ass"
    ass.write_text(head + "".join(f"Dialogue: 1,{ass_time(a)},{ass_time(b)},C,{txt}\n" for a, b, txt in cards)
                   + "".join(f"Dialogue: 0,{ass_time(a)},{ass_time(b)},S,{txt}\n" for a, b, txt in events),
                   encoding="utf-8")
    ffmpeg("-i", str(out), "-vf", f"ass={ass}", "-c:v", "libx264", "-crf", "17", "-preset", "slow", "-c:a", "copy", str(work / "episode_sous_titres.mp4"))
    if cards:                               # the cards are part of the story: burnt into the version without subtitles too
        only = work / "cartons.ass"
        only.write_text(head + "".join(f"Dialogue: 1,{ass_time(a)},{ass_time(b)},C,{txt}\n" for a, b, txt in cards),
                        encoding="utf-8")
        plain = work / "tmp" / "episode_sans_cartons.mp4"
        out.replace(plain)
        ffmpeg("-i", str(plain), "-vf", f"ass={only}", "-c:v", "libx264", "-crf", "17", "-preset", "slow", "-c:a", "copy", str(out))
    for name in FILM_FILES:                 # offered for download at the app's export step
        c.storage.copy_in(work / name, film_key(pid, name))
    print("film", round(t, 1), "s", f"(accéléré x{speed:g})" if speed != 1 else "")
