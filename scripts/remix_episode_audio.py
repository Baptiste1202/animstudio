"""Test bench: one soundtrack for the whole episode, on the film as it is cut (images untouched).

16 Dec 2026, the author: the lines sound cut up from one shot to the next. Each clip carries its own mix (its voice
over its own ambience, made by MMAudio for that shot alone, loudness-normalized on its own) and the film is cut on
the words: at every cut the background changes and the level jumps. Here the voices are taken back from each
scene's voice track, at the very place the film plays them (lips stay in sync), leveled once for the whole episode,
over one continuous ambience, and optionally a music bed ducked under the voices.

    python scripts/remix_episode_audio.py <project_id> <out.mp4> [--ambience amb.wav] [--music bed.flac]
           [--music-db -14] [--make-ambience "prompt" amb.wav]
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
from pathlib import Path

from animstudio.context import build_context
from animstudio.core import gpu_queue
from animstudio.core.config import load_config
from animstudio.core.modes import load_mode
from animstudio.production.episode import NEGATIVE_SFX, cut_window, seconds
from animstudio.production.run import work_dir


def ff(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def make_ambience(c, prompt: str, out: Path, length: float = 10.0) -> None:
    """MMAudio (text only) on a black clip: a few seconds of ambience, looped later with crossfades."""
    mm = c.storage.path("tmp/mmaudio")
    mm.mkdir(parents=True, exist_ok=True)
    black = mm / "noir_ambiance.mp4"
    ff("-f", "lavfi", "-i", f"color=black:s=640x360:d={length}", "-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={length}",
       "-shortest", str(black))
    cache = c.storage.path("cache/mmaudio")
    with gpu_queue.gpu_job("Essai son : ambiance continue"):
        subprocess.run(["docker", "run", "--rm", "--gpus", "all", "-v", f"{cache}:/cache", "-v", f"{mm}:/data",
                        "animstudio-mmaudio:dev", f"/data/{black.name}", "/data/ambiance.wav", "--prompt", prompt,
                        "--negative", NEGATIVE_SFX + ", music, speech, voices", "--text-only", "--variant",
                        "large_44k_v2"], check=True, capture_output=True)
    shutil.copyfile(mm / "ambiance.wav", out)


def voices_track(c, pid: str, work: Path, out: Path) -> float:
    """Each scene's voice, cut and sped up as the film cuts its clip, end to end: the film's own timeline."""
    project = c.repo.get_project(pid)
    speed = float(load_mode(c.root, project.mode).video.get("speed", 1.0) or 1.0)
    parts = []
    for s in project.scenes:
        if not s.video_path:
            continue
        n = s.order + 1
        info = json.loads((work / "tmp" / f"scene_{n:02d}.json").read_text())
        a, b = cut_window(info, seconds(c.storage.path(s.video_path)), True)
        d = seconds(work / "tmp" / f"film_{n:02d}.mp4")
        voice = work / "tmp" / f"scene_{n:02d}_voix_pad.wav"
        seg = work / "tmp" / f"remix_{n:02d}.wav"
        if info["lines"] and voice.is_file():
            ff("-i", str(voice), "-af", f"atrim=start={a:.3f}:end={b:.3f},asetpts=PTS-STARTPTS,atempo={speed},"
               f"aresample=48000,aformat=channel_layouts=stereo,apad,atrim=end={d:.3f}", str(seg))
        else:
            ff("-f", "lavfi", "-i", f"anullsrc=r=48000:cl=stereo:d={d:.3f}", str(seg))
        parts.append(seg)
    lst = work / "tmp" / "remix.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    ff("-f", "concat", "-safe", "0", "-i", str(lst), "-af", "loudnorm=I=-16:TP=-1.5:LRA=7", "-ar", "48000", str(out))
    return seconds(out)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("out")
    ap.add_argument("--ambience")
    ap.add_argument("--music")
    ap.add_argument("--music-db", type=float, default=-14)
    ap.add_argument("--make-ambience", nargs=2, metavar=("PROMPT", "WAV"))
    a = ap.parse_args()
    c = build_context(load_config())
    if a.make_ambience:
        make_ambience(c, a.make_ambience[0], Path(a.make_ambience[1]))
        return
    project = c.repo.get_project(a.project)
    work = work_dir(c, project)
    voice = work / "tmp" / "remix_voix.wav"
    length = voices_track(c, a.project, work, voice)
    inputs, chains, mix = ["-i", str(work / "episode_sous_titres.mp4"), "-i", str(voice)], [], ["[v]"]
    chains.append("[1:a]asplit=2[v][key0]")
    keys = ["key0"]
    if a.ambience:
        inputs += ["-stream_loop", "-1", "-i", a.ambience]
        i = len(inputs) // 2 - 1 if False else sum(1 for x in inputs if x == "-i") - 1
        chains.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,highpass=f=120,loudnorm=I=-34:TP=-10:LRA=15,"
                      f"atrim=end={length:.3f},afade=t=in:d=0.5,afade=t=out:st={length - 1:.3f}:d=1[amb]")
        mix.append("[amb]")
    if a.music:
        inputs += ["-i", a.music]
        i = sum(1 for x in inputs if x == "-i") - 1
        chains.append("[key0]asplit=2[key0][key1]")
        chains.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,loudnorm=I=-16:TP=-2,volume={a.music_db}dB,"
                      f"atrim=end={length:.3f},afade=t=in:d=0.3,afade=t=out:st={length - 1.5:.3f}:d=1.5[mus0];"
                      "[mus0][key1]sidechaincompress=threshold=0.02:ratio=8:attack=15:release=350[mus]")
        mix.append("[mus]")
    chains.append("[key0]anullsink")
    chains.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=first:normalize=0,alimiter=limit=0.89[a]")
    ff(*inputs, "-filter_complex", ";".join(chains), "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
       "-b:a", "192k", "-shortest", a.out)
    print(a.out, f"{length:.1f} s", flush=True)


if __name__ == "__main__":
    main()
