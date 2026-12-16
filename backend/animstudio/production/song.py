"""Music mode: the episode's song, written and composed for the app's "Musique" panel.

    python -m animstudio.production.song <project_id> --reference <slug> [--n 3] [--rewrite]

The lyricist writes the song once (projects/<id>/musique/chanson.json, kept until --rewrite), then ACE-Step 1.5
composes n new versions (proposition_<k>.flac, each with its own seed, next to the earlier ones), each waiting its
turn on the GPU queue. statut.json tells the app where it is.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import time
import traceback
from datetime import datetime
from pathlib import Path

from animstudio.context import AppContext, build_context
from animstudio.core import gpu_queue
from animstudio.core.config import load_config
from animstudio.pipeline import clip_check, music
from animstudio.production import voices
from animstudio.providers.local_comfy import free_comfyui, unload_ollama


def folder(c: AppContext, pid: str) -> Path:
    return c.storage.path(f"projects/{pid}/musique")


def proposals(c: AppContext, pid: str) -> list[dict]:
    out = []
    for f in sorted(folder(c, pid).glob("proposition_*.json"), key=lambda p: int(p.stem.split("_")[1])):
        info = json.loads(f.read_text())
        audio = next((a for a in f.parent.glob(f"{f.stem}.*") if a.suffix != ".json"), None)
        if audio:
            out.append({**info, "name": audio.name, "key": f"projects/{pid}/musique/{audio.name}"})
    return out


def project_lines(c: AppContext, pid: str) -> tuple[list[dict], dict[str, str]]:
    """The lines to sing: the scenes' once the episode is cut, else the pseudo-script's (a news scenario)."""
    project = c.repo.get_project(pid)
    names = {m.slug: c.library.get(m.slug).name for m in project.cast}
    lines = voices.lines_of(project)
    if lines:
        summary = {s.order + 1: s.summary for s in project.scenes}
        return [{**x, "action": summary.get(x["scene"], "")} for x in lines], names
    keys = {w: slug for slug, name in names.items() for w in [name, *name.split()]}
    return music.scenario_lines(project.script, keys), names


def audio_seconds(path: Path) -> float:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(p.stdout.strip())


def trim(src: Path, dst: Path, a: float, b: float) -> None:
    """The part [a, b] of a version, with a few ms of fade so the cut does not click."""
    fade = max(0.0, b - a - 0.6)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af",
                    f"atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={fade:.3f}:d=0.6",
                    str(dst)], check=True)


def save_status(c: AppContext, project_id: str, **data) -> None:
    path = folder(c, project_id) / "statut.json"
    old = json.loads(path.read_text()) if path.is_file() else {}
    path.write_text(json.dumps({**old, **data}, ensure_ascii=False, indent=1), encoding="utf-8")


def run(c: AppContext, pid: str, ref_slug: str, n: int, rewrite: bool) -> None:
    out = folder(c, pid)
    out.mkdir(parents=True, exist_ok=True)
    project = c.repo.get_project(pid)
    ref = music.reference(c.storage.root, ref_slug)
    song_file = out / "chanson.json"
    if rewrite or not song_file.is_file():
        save_status(c, pid, step="paroles")
        lines, names = project_lines(c, pid)
        if not lines:
            raise RuntimeError("aucune réplique à chanter : écris le scénario d'abord")
        looks = {s: c.library.get(s).description.split(".")[0][:160] for s in names}
        song = music.write_song(c.llm, project.title, lines, names, ref, project_id=pid, looks=looks)
        song_file.write_text(song.model_dump_json(indent=1), encoding="utf-8")
    song = music.Song.model_validate_json(song_file.read_text())
    lyrics = music.ace_lyrics(song, {})
    (out / "paroles.txt").write_text(lyrics + "\n", encoding="utf-8")
    length = music.seconds(song)
    first = 1 + max((int(p.stem.split("_")[1]) for p in out.glob("proposition_*.json")), default=0)
    for k in range(first, first + n):
        save_status(c, pid, step=f"composition {k - first + 1}/{n}")
        with gpu_queue.gpu_job(f"{gpu_queue.episode_label(project)} · chanson, version {k}", pid):
            free_comfyui(c.cfg.comfyui.url, need_gb=12, wait_s=60)
            asyncio.run(unload_ollama(c.cfg.llm.ollama_url))
            t = time.time()
            # extra time for the intro ACE-Step adds of its own, so the last lines are still sung
            graph = music.ace_graph(song.tags, lyrics, song.bpm, length + music.INTRO_SLACK_S, seed=k,
                                    prefix=f"animstudio/musique/{pid}_{k}")
            raw = music.compose(c.cfg.comfyui.url, graph, out / f"proposition_{k}_brut")
        heard = clip_check.transcribe_timed([raw])[0]
        # the version as the episode plays it: the voice one bar in, the tail after the last line trimmed
        a = music.start_cut(heard["first"], song.bpm)
        b = music.end_cut(heard["last"], song, audio_seconds(raw))
        dst = out / f"proposition_{k}{raw.suffix}"
        trim(raw, dst, a, b)
        share, missing = music.lyrics_heard(song, heard["text"])
        (out / f"proposition_{k}.json").write_text(json.dumps({
            "heard_share": share, "missing": missing, "heard": heard["text"],
            "first_word_s": None if heard["first"] is None else round(heard["first"] - a, 2),
            "cut_s": [a, b], "raw": raw.name,
            "n": k, "seed": k, "reference": ref_slug, "tags": song.tags, "bpm": song.bpm, "seconds": round(b - a, 1),
            "lyrics": lyrics, "made_at": datetime.now().isoformat(timespec="seconds"),
            "compute_s": round(time.time() - t)}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"version {k} : {dst.name} ({time.time() - t:.0f} s)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--reference", required=True)
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--rewrite", action="store_true")
    a = ap.parse_args()
    c = build_context(load_config())
    folder(c, a.project).mkdir(parents=True, exist_ok=True)
    save_status(c, a.project, state="running", step="", error="", pid=os.getpid(),
                started_at=datetime.now().isoformat(timespec="seconds"), finished_at=None)
    try:
        run(c, a.project, a.reference, a.n, a.rewrite)
        save_status(c, a.project, state="done", step="", finished_at=datetime.now().isoformat(timespec="seconds"))
    except BaseException as e:                     # noqa: BLE001 - written for the app's panel, then raised
        save_status(c, a.project, state="failed", error=str(e) or type(e).__name__,
                    finished_at=datetime.now().isoformat(timespec="seconds"))
        traceback.print_exc()
        raise


if __name__ == "__main__":
    main()
