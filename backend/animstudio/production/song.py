"""Music mode: the episode's song, written and composed for the app's "Musique" panel.

    python -m animstudio.production.song <project_id> --reference <slug> [--n 3] [--rewrite]

The lyricist writes the song once (projects/<id>/musique/chanson.json, kept until --rewrite), then ACE-Step 1.5
composes n new versions (proposition_<k>.flac, each with its own seed, next to the earlier ones), each waiting its
turn on the GPU queue. statut.json tells the app where it is.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import shutil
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
    return tests(c, pid)[0]


def tests(c: AppContext, pid: str) -> tuple[list[dict], list[dict]]:
    """The versions, each with what it tests: its lyrics (A, B… in order of first use: the lyrics are rewritten
    when the scenario changes), a note, the same version sung again in the characters' voices (scripts/music_bench.py
    voices); and the bench's compositions of the same lyrics by other ACE-Step models (music_bench.py compose)."""
    root, sets = folder(c, pid), {}
    trial_dir = root / "essais"

    def lyrics_set(info: dict) -> str:
        return sets.setdefault(info.get("lyrics", ""), chr(65 + len(sets))) if info.get("lyrics") else ""

    versions = []
    for f in sorted(root.glob("proposition_*.json"), key=lambda p: int(p.stem.split("_")[1])):
        info = json.loads(f.read_text())
        audio = next((a for a in f.parent.glob(f"{f.stem}.*") if a.suffix != ".json"), None)
        if audio:
            voices = [{"converter": a.stem[len(f.stem) + 1:], "key": f"projects/{pid}/musique/essais/{a.name}"}
                      for a in sorted(trial_dir.glob(f"{f.stem}_*.flac"))]
            versions.append({**info, "name": audio.name, "key": f"projects/{pid}/musique/{audio.name}",
                             "lyrics_set": lyrics_set(info), "voices": voices})
    trials = []
    for f in sorted(trial_dir.glob("*_s*.json"), key=lambda p: p.stat().st_mtime):
        audio = f.with_suffix(".flac")
        if audio.is_file():
            info = json.loads(f.read_text())
            trials.append({**info, "name": audio.name, "key": f"projects/{pid}/musique/essais/{audio.name}",
                           "lyrics_set": lyrics_set(info)})
    return versions, trials


def remove(c: AppContext, pid: str, name: str) -> None:
    """Deletes what the author does not want to keep (the Music panel's crosses): a version with its raw take and
    the same version sung in other voices, one of those voices, or a bench composition with its inputs."""
    versions, trials = tests(c, pid)
    root, trial_dir = folder(c, pid), folder(c, pid) / "essais"
    voices = {Path(v["key"]).name for x in versions for v in x["voices"]}
    stem = Path(name).stem
    if name in {v["name"] for v in versions}:
        doomed = [*root.glob(f"{stem}.*"), *root.glob(f"{stem}_brut*"), *trial_dir.glob(f"{stem}_*"),
                  root / f"travail_{stem}"]
    elif name in voices:
        doomed = [trial_dir / name, trial_dir / f"{stem}_voix.wav"]
    elif name in {t["name"] for t in trials}:
        doomed = [*trial_dir.glob(f"{stem}.*"), *trial_dir.glob(f"{stem}_brut*")]
    else:
        raise ValueError(f"fichier inconnu : {name}")
    for f in doomed:
        if f.is_dir():
            shutil.rmtree(f)
        else:
            f.unlink(missing_ok=True)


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


def lines_key(lines: list[dict]) -> str:
    return hashlib.sha1(json.dumps([(x["char"], x["text"]) for x in lines], ensure_ascii=False).encode()).hexdigest()[:12]


def lyrics_stale(c: AppContext, pid: str, lines: list[dict] | None = None) -> bool:
    """The lyrics were written from other lines than the project's (the author edited the pseudo-script after:
    Le Boulet, 16 Dec 2026, version 4 sang the agent's lines, not the author's)."""
    out = folder(c, pid)
    if not (out / "chanson.json").is_file():
        return False
    lines = project_lines(c, pid)[0] if lines is None else lines
    src = out / "chanson_source.json"
    return not src.is_file() or json.loads(src.read_text()).get("lines_key") != lines_key(lines)


TRIES = 3           # compositions at most for one version: the one that sings the lyrics best is kept
GOOD_SHARE = 0.9    # lyrics heard (with the first line) from which a composition is kept without another try


def cut(c: AppContext, pid: str, k: int, raw: Path, song: music.Song, info: dict, heard: dict | None = None) -> dict:
    """Version k as the episode plays it, from its raw composition: the voice one bar after the start (the first
    line of the lyrics, found word by word: a shout in the band's intro is not it), the tail after the last line
    trimmed. Its json: the lyrics heard, where each line is sung (seconds of the cut version), the cut."""
    out = folder(c, pid)
    heard = heard or clip_check.transcribe_words([raw])[0]
    first, last, placed = music.sung_span(song, heard["words"])
    a = music.start_cut(first, song.bpm)
    b = music.end_cut(last, song, audio_seconds(raw))
    dst = out / f"proposition_{k}{raw.suffix}"
    trim(raw, dst, a, b)
    share, missing = music.lyrics_heard(song, heard["text"])
    info = {**info, "heard_share": share, "missing": missing, "heard": heard["text"],
            "first_word_s": None if first is None else round(first - a, 2), "cut_s": [a, b], "raw": raw.name,
            "seconds": round(b - a, 1),
            "lines": [{**x, "start": round(x["start"] - a, 2), "end": round(x["end"] - a, 2)} for x in placed]}
    (out / f"proposition_{k}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def recut(c: AppContext, pid: str, k: int) -> dict:
    """Version k cut again from its raw composition (after a change in how versions are cut)."""
    out = folder(c, pid)
    raw = next(out.glob(f"proposition_{k}_brut.*"))
    old = out / f"proposition_{k}.json"
    info = json.loads(old.read_text()) if old.is_file() else {"n": k, "seed": k}
    song = music.Song.model_validate_json((out / "chanson.json").read_text())
    return cut(c, pid, k, raw, song, info)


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
    lines, names = project_lines(c, pid)
    stale = lyrics_stale(c, pid, lines)
    if stale and not rewrite:
        print("le pseudo-scénario a changé depuis les paroles : elles sont réécrites", flush=True)
    if rewrite or stale or not song_file.is_file():
        save_status(c, pid, step="paroles")
        if not lines:
            raise RuntimeError("aucune réplique à chanter : écris le scénario d'abord")
        looks = {s: c.library.get(s).description.split(".")[0][:160] for s in names}
        song = music.write_song(c.llm, project.title, lines, names, ref, project_id=pid, looks=looks)
        song_file.write_text(song.model_dump_json(indent=1), encoding="utf-8")
        (out / "chanson_source.json").write_text(json.dumps({"lines_key": lines_key(lines), "lines": lines},
                                                            ensure_ascii=False, indent=1), encoding="utf-8")
    song = music.fit_bars(music.Song.model_validate_json(song_file.read_text()))
    lyrics = music.ace_lyrics(song, {})
    (out / "paroles.txt").write_text(lyrics + "\n", encoding="utf-8")
    length = music.seconds(song)
    first = 1 + max((int(p.stem.split("_")[1]) for p in out.glob("proposition_*.json")), default=0)
    for k in range(first, first + n):
        tries = []
        for a in range(TRIES):
            save_status(c, pid, step=f"composition {k - first + 1}/{n}" + (f", essai {a + 1}" if a else ""))
            seed = k + 1000 * a
            with gpu_queue.gpu_job(f"{gpu_queue.episode_label(project)} · chanson, version {k}", pid):
                free_comfyui(c.cfg.comfyui.url, need_gb=12, wait_s=60)
                asyncio.run(unload_ollama(c.cfg.llm.ollama_url))
                t = time.time()
                # extra time for the intro ACE-Step adds of its own, so the last lines are still sung
                graph = music.ace_graph(song.tags, lyrics, song.bpm, length + music.INTRO_SLACK_S, seed=seed,
                                        prefix=f"animstudio/musique/{pid}_{k}")
                raw = music.compose(c.cfg.comfyui.url, graph, out / f"proposition_{k}_essai_{a + 1}_brut")
                compute = round(time.time() - t)
            heard = clip_check.transcribe_words([raw])[0]
            share, missing = music.lyrics_heard(song, heard["text"])
            tries.append({"raw": raw, "seed": seed, "heard": heard, "share": share, "compute_s": compute,
                          "first_line": first_line(song) not in missing})
            print(f"version {k}, essai {a + 1} : paroles comprises {share:.0%}"
                  + ("" if tries[-1]["first_line"] else ", première ligne pas entendue"), flush=True)
            if share >= GOOD_SHARE and tries[-1]["first_line"]:
                break
        best = max(tries, key=lambda x: (x["first_line"] and x["share"] >= GOOD_SHARE, x["share"]))
        for x in tries:
            if x is not best:
                x["raw"].unlink(missing_ok=True)
        raw = best["raw"].rename(out / f"proposition_{k}_brut{best['raw'].suffix}")
        info = cut(c, pid, k, raw, song, {"n": k, "seed": best["seed"], "model": "turbo", "reference": ref_slug, "tags": song.tags,
                                          "bpm": song.bpm, "lyrics": lyrics,
                                          "made_at": datetime.now().isoformat(timespec="seconds"),
                                          "compute_s": sum(x["compute_s"] for x in tries),
                                          "tries": [x["share"] for x in tries]}, best["heard"])
        print(f"version {k} : paroles comprises {info['heard_share']:.0%}, voix à {info['first_word_s']} s, "
              f"{info['seconds']} s" + (f", meilleure de {len(tries)} compositions" if len(tries) > 1 else ""),
              flush=True)


def first_line(song: music.Song) -> str:
    return next((l.text for s in song.sections for l in s.lines), "")

def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--reference", required=True)
    ap.add_argument("--n", type=int, default=3)
    ap.add_argument("--rewrite", action="store_true")
    ap.add_argument("--recut", type=int, nargs="*", help="cut these versions again from their raw composition")
    a = ap.parse_args()
    c = build_context(load_config())
    if a.recut:
        for k in a.recut:
            info = recut(c, a.project, k)
            print(f"version {k} : voix à {info['first_word_s']} s, {info['seconds']} s", flush=True)
        return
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
