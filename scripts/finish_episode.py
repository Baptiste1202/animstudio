"""Clips of an episode with the validated voice chain, all local and free:
our voice (Qwen3-TTS) -> LTX-2.5 around the imposed voice -> lips synced to it (LatentSync, one pass per
speaker) -> MMAudio effects -> mix.

  python scripts/finish_episode.py <project_id> <work_dir> clips [--scenes 1,2] [--res 720p]
  python scripts/finish_episode.py <project_id> <work_dir> film [--speed 1.2] [--cut serre]

work_dir/voix: lignes.json (id, scene, char, text) and choix.json (line id -> wav file name).
Each clip becomes a new version of the scene (never validated here). film: work_dir/episode.mp4
(+ _sous_titres.mp4 with burnt-in subtitles). The AI notice is not burnt in: TikTok shows it from the
video's metadata ("Contenu généré par IA", ticked when publishing).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
from pathlib import Path

from animstudio.api.animations import _characters, _style, _take_last_frame
from animstudio.api.story import needs_restaging, restage
from animstudio.api.export import FILM_FILES, film_key
from animstudio.api.scene_images import _assets, fix_chained_frame
from animstudio.context import build_context
from animstudio.core.catalog import load_mode
from animstudio.core.config import load_config
from animstudio.core import media
from animstudio.core.schemas import Status, Version
from animstudio.core.storage import compact_image
from animstudio.pipeline import lipsync
from animstudio.pipeline.animation import video_prompt
from animstudio.providers import comfy_graphs as cg
from animstudio.providers.local_comfy import LocalComfyClient, free_comfyui, unload_ollama

import base64

SIZES = {"480p": (480, 832), "720p": (704, 1280), "1080p": (1088, 1920)}   # 1080p: stage 1 at 544x960
LEAD, GAP, TAIL = 0.8, 0.7, 1.2        # silences around the lines, seconds: time to see the reactions
MAX_EXTRA = 1.5                        # more silence at most, to get closer to the planned duration
# --pace nerveux (the mode's social-media rhythm, a cut every ~2 s): tight silences around the lines
PACES = {"normal": (LEAD, GAP, TAIL, MAX_EXTRA), "nerveux": (0.3, 0.4, 0.6, 0.5)}
NEGATIVE_SFX = "human voice, speech, talking, whispering, crowd chatter, singing, music"
TRIM = "silenceremove=start_periods=1:start_threshold=-45dB,areverse,silenceremove=start_periods=1:start_threshold=-45dB,areverse"


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def seconds(path: Path) -> float:
    return float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                                capture_output=True, text=True).stdout)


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
               lora: tuple[str, float] | None = None) -> tuple[Path, Path, float]:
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
    if lora:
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


# Video LoRAs (--lora slug=file:strength): used on the shots where that character is alone
VIDEO_LORAS: dict[str, tuple[str, float]] = {}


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


async def clip(c, client, project, scene, work: Path, res: str, seed: int, full: bool, sync: bool = True) -> None:
    order = scene.order + 1
    lora = VIDEO_LORAS.get(scene.characters[0]) if len(scene.characters) == 1 else None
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
        raw, padded, clip_s = await shot(c, client, image, s["prompt"], voice, total, res, seed, full,
                                         f"scene_{order:02d}{name}", work, c.storage.path(end_key) if end_key else None,
                                         lora)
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
    synced = []
    if sync and times:                      # LTX often moves the wrong mouth, or none: lips redrawn on the voice
        assets = _assets(c, project)
        on_screen = {s: assets.characters[s][1] for s in scene.characters if s in assets.characters}
        names = {s: assets.characters[s][0].name for s in on_screen}
        out = work / "tmp" / f"scene_{order:02d}_levres.mp4"
        synced = lipsync.sync(c.storage, raw, padded, times, on_screen, names, out)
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
    scene.versions.append(Version(n=n, kind="video", prompt=prompt, path=key, provider=pcfg.label,
                                  note=f"{res}{' · LTX complet' if full else ''}{f' · LoRA vidéo {lora[0]}' if lora else ''}"
                                       " · voix imposée + bruitages"
                                       + (f" · lèvres synchronisées : {', '.join(synced)}" if synced else "")))
    scene.video_path, scene.video_status, scene.video_error, scene.video_validated = key, Status.READY, "", False
    c.repo.save_scene(scene)
    (work / "tmp" / f"scene_{order:02d}.json").write_text(json.dumps({"clip_s": clip_s, "lines": times}, ensure_ascii=False))
    print(f"ok scene {order} {clip_s:.1f} s v{n}", flush=True)


async def clips(c, pid: str, work: Path, only: set[int], res: str, seed: int, full: bool, sync: bool = True) -> None:
    client = LocalComfyClient(c.cfg.comfyui.url, ollama_url=c.cfg.llm.ollama_url)
    # Motion fitted to the start images drawn or replaced since it was written (a staging chosen in
    # mise_en_scene_choisie.json is the author's and stays as is). Before any clip: the GPU is shared.
    chosen = work / "mise_en_scene_choisie.json"
    staged = set(json.loads(chosen.read_text())) if chosen.is_file() else set()
    for s in c.repo.get_project(pid).scenes:
        order = s.order + 1
        if (not only or order in only) and str(order) not in staged and needs_restaging(s):
            try:
                s = restage(c, pid, s.id)
                print(f"scene {order} : mouvement adapté à l'image : {s.staging_note or 'inchangé'}", flush=True)
            except Exception as e:                  # noqa: BLE001 - animated with the motion as written
                print(f"scene {order} : mouvement non adapté ({e})", flush=True)
    for order in [s.order + 1 for s in c.repo.get_project(pid).scenes]:
        if only and order not in only:
            continue
        project = c.repo.get_project(pid)
        scene = next(s for s in project.scenes if s.order == order - 1)
        try:
            await clip(c, client, project, scene, work, res, seed, full, sync)
        except Exception as e:                      # noqa: BLE001 - the other scenes go on
            print(f"ECHEC scene {order}: {e}", flush=True)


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
    speed = speed or float(load_mode(c.root, project.mode).video.get("speed", 1.0) or 1.0)
    parts, events, cards, t = [], [], [], 0.0
    for s in project.scenes:
        if not s.video_path:
            print("absente :", s.order + 1)
            continue
        src = c.storage.path(s.video_path)
        norm = work / "tmp" / f"film_{s.order + 1:02d}.mp4"
        info = json.loads((work / "tmp" / f"scene_{s.order + 1:02d}.json").read_text())
        a, b = cut_window(info, seconds(src), tight)
        ffmpeg("-i", str(src), "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-vf", f"setpts=PTS/{speed},scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,"
               "crop=1080:1920,fps=24,format=yuv420p", "-af", f"atempo={speed},afade=t=in:d=0.02,afade=t=out:st={max(0.0, (b - a) / speed - 0.03):.3f}:d=0.03",
               "-c:v", "libx264", "-crf", "16", "-preset", "slow", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(norm))
        if s.card.strip():
            cards.append((t, t + seconds(norm), s.card.strip()))
        for x in info["lines"]:
            events.append((t + (x["start"] - a) / speed, t + min(x["end"] + 0.15 - a, b - a) / speed, x["text"]))
        parts.append(norm)
        t += seconds(norm)
    lst = work / "tmp" / "film.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    out = work / "episode.mp4"
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", str(out))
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


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("project"), ap.add_argument("work", type=Path), ap.add_argument("what", choices=["clips", "remix", "film"])
    ap.add_argument("--scenes", default=""), ap.add_argument("--res", default="720p"), ap.add_argument("--seed", type=int, default=1234)
    ap.add_argument("--full", action="store_true", help="LTX-2.5 dev model (slower, better)")
    ap.add_argument("--no-lipsync", action="store_true", help="keep the mouths as LTX drew them")
    ap.add_argument("--lora", action="append", default=[], metavar="SLUG=FILE:STRENGTH",
                    help="clips: a character's video LoRA, on the shots where they are alone (repeatable)")
    ap.add_argument("--pace", choices=sorted(PACES), default="normal", help="clips: silences around the lines")
    ap.add_argument("--speed", type=float, default=None, help="film: speed-up of every scene (default: the mode's)")
    ap.add_argument("--cut", choices=["large", "serre"], default="large",
                    help="film: whole clips, or each one cut on its first and last word")
    a = ap.parse_args()
    work = a.work.resolve()
    (work / "tmp").mkdir(parents=True, exist_ok=True)
    LEAD, GAP, TAIL, MAX_EXTRA = PACES[a.pace]
    cfg = load_config()
    cfg.mock = False        # this script only uses the local, free models (Ollama, ComfyUI, Docker)
    ctx = build_context(cfg)
    for x in a.lora:
        slug, spec = x.split("=", 1)
        file, _, strength = spec.partition(":")
        VIDEO_LORAS[slug] = (file, float(strength or 1.0))
    if a.what == "clips":
        asyncio.run(clips(ctx, a.project, work, {int(x) for x in a.scenes.split(",") if x}, a.res, a.seed, a.full, not a.no_lipsync))
    elif a.what == "remix":
        remix(ctx, a.project, work, {int(x) for x in a.scenes.split(",") if x})
    else:
        film(ctx, a.project, work, a.speed, a.cut == "serre")
