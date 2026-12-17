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
import math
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
from animstudio.pipeline import clip_check, listen, music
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


def ratings(c: AppContext, pid: str) -> dict[str, int]:
    """The author's stars (0 to 5) for each version, voice trial and bench composition, by file name."""
    f = folder(c, pid) / "notes.json"
    return json.loads(f.read_text()) if f.is_file() else {}


def rate(c: AppContext, pid: str, name: str, stars: int | None) -> dict[str, int]:
    """Stars for one of the listed files (None: not rated any more)."""
    versions, trials = tests(c, pid)
    known = {v["name"] for v in versions} | {t["name"] for t in trials} | \
            {Path(x["key"]).name for v in versions for x in v["voices"]}
    if name not in known:
        raise ValueError(f"fichier inconnu : {name}")
    if stars is not None and not 0 <= stars <= 5:
        raise ValueError("une note va de 0 à 5 étoiles")
    notes = ratings(c, pid)
    if stars is None:
        notes.pop(name, None)
    else:
        notes[name] = stars
    (folder(c, pid) / "notes.json").write_text(json.dumps(notes, ensure_ascii=False, indent=1))
    return notes


def adopt(c: AppContext, pid: str, name: str) -> str:
    """A bench composition (Essais d'autres modèles) becomes a version of the episode's song, cut and placed like
    the others (its lines found word by word), so it can be chosen. Returns the version's file name."""
    trial_dir = folder(c, pid) / "essais"
    info_file = (trial_dir / name).with_suffix(".json")
    if "/" in name or not info_file.is_file():
        raise ValueError(f"essai inconnu : {name}")
    info = json.loads(info_file.read_text())
    if info.get("adopted"):
        return info["adopted"]
    stem = Path(name).stem
    raw = next((f for f in trial_dir.glob(f"{stem}_brut.*") if f.is_file()), None)
    if raw is None:
        raise ValueError(f"la composition brute de cet essai n'existe plus : {name}")
    current = folder(c, pid) / "chanson.json"
    song = listen.version_song(info, music.Song.model_validate_json(current.read_text()) if current.is_file() else None)
    if song is None:
        raise ValueError("les paroles de cet essai ne sont plus celles de la chanson : il ne peut pas devenir une version")
    out = folder(c, pid)
    k = 1 + max((int(p.stem.split("_")[1]) for p in out.glob("proposition_*.json")), default=0)
    kept = out / f"proposition_{k}_brut{raw.suffix}"
    shutil.copy2(raw, kept)
    cut(c, pid, k, kept, song, {"n": k, "seed": info.get("seed"), "model": info.get("model", ""), "tags": info.get("tags", ""),
                                "bpm": song.bpm, "lyrics": info.get("lyrics", ""), "compute_s": info.get("compute_s", 0),
                                "from_trial": name, "made_at": datetime.now().isoformat(timespec="seconds")})
    info["adopted"] = f"proposition_{k}.flac"
    info_file.write_text(json.dumps(info, ensure_ascii=False, indent=1))
    return info["adopted"]


IMPORTED_SECTION_GAP_S = 3.0     # a longer silence between two phrases of an imported song starts a new section


def import_song(c: AppContext, pid: str, src: Path, title: str, singer: str) -> str:
    """A song file the author brings (17 Dec 2026: Vianney's « D'or et d'étain » for a clip of the author and his
    partner) becomes a version of the project's song, whole and on its own clock (the author's times in the
    pseudo-script are the song's: « 0:25 début » leaves the intro out). Whisper hears its lines, sung by `singer`
    (a cast slug: the one who mouths them on screen); its tempo is measured. Returns the version's file name."""
    project = c.repo.get_project(pid, with_scenes=False)
    names = {m.slug: c.library.get(m.slug).name for m in project.cast}
    if singer not in names:
        raise ValueError(f"« {singer} » n'est pas au casting : ajoute d'abord celui qui chante")
    out = folder(c, pid)
    out.mkdir(parents=True, exist_ok=True)
    k = 1 + max((int(p.stem.split("_")[1]) for p in out.glob("proposition_*.json")), default=0)
    raw = out / f"proposition_{k}_brut{src.suffix.lower() or '.mp3'}"
    shutil.copy2(src, raw)
    dst = out / f"proposition_{k}.flac"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-ar", "44100", "-ac", "2", str(dst)], check=True)
    heard = clip_check.transcribe_words([dst])[0]
    lines = listen.phrases(heard["words"])
    bpm = listen.tempo(dst) or 100.0
    bar = 240 / bpm
    sections, prev_end = [], None
    for ln in lines:
        if not sections or ln["start"] - prev_end >= IMPORTED_SECTION_GAP_S:
            sections.append(music.SongSection(kind="couplet", bars=1, lines=[]))
        sections[-1].lines.append(music.SongLine(singer=singer, text=ln["text"]))
        prev_end = ln["end"]
    for s, group in zip(sections, _groups(lines)):
        s.bars = max(1, round((group[-1]["end"] - group[0]["start"]) / bar))
    total = audio_seconds(dst)
    song_ = music.Song(title=title, tags="", bpm=round(bpm), sections=sections)
    info = {"n": k, "seed": None, "model": "import", "tags": "", "bpm": round(bpm), "lyrics": "",
            "imported": src.name, "made_at": datetime.now().isoformat(timespec="seconds"), "heard": heard["text"],
            "heard_share": 1.0, "missing": [], "first_word_s": lines[0]["start"] if lines else None,
            "cut_s": [0.0, round(total, 3)], "raw": raw.name, "seconds": round(total, 1), "song": song_.model_dump(),
            "lines": [{"i": i, "singer": names[singer], "text": ln["text"], "start": ln["start"], "end": ln["end"],
                       "score": 1.0} for i, ln in enumerate(lines)]}
    (out / f"proposition_{k}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return dst.name


def _groups(lines: list[dict]) -> list[list[dict]]:
    """The phrases of an imported song by section (see IMPORTED_SECTION_GAP_S)."""
    out = []
    for ln in lines:
        if not out or ln["start"] - out[-1][-1]["end"] >= IMPORTED_SECTION_GAP_S:
            out.append([])
        out[-1].append(ln)
    return out


def new_project(c: AppContext, pid: str, name: str):
    """A song the author likes (a version, or a bench trial) becomes the song of a new project: this project's
    story (pseudo-script, cast, bible, settings), without its shots, with the song as its only version, chosen.
    A trial is cut and its lines placed like any version (a minute at most); the shots are made in the new
    project's Découpage. The lyrics are the song's: not "older than the pseudo-script"."""
    from animstudio.core.schemas import new_id, utc_now
    src, root = c.repo.get_project(pid), folder(c, pid)
    if "/" in name or "\\" in name:
        raise ValueError(f"chanson inconnue : {name}")
    trial = not (name.startswith("proposition_") and (root / name).is_file())
    audio = (root / "essais" / name) if trial else root / name
    if not audio.is_file() or not audio.with_suffix(".json").is_file():
        raise ValueError(f"chanson inconnue : {name}")
    info = json.loads(audio.with_suffix(".json").read_text())
    current = root / "chanson.json"
    song = listen.version_song(info, music.Song.model_validate_json(current.read_text()) if current.is_file() else None)
    if song is None:
        raise ValueError("les paroles de cette chanson ne sont plus connues : elle ne peut pas lancer un projet")
    raw = next((f for f in audio.parent.glob(f"{audio.stem}_brut.*") if f.is_file()), None)
    if trial and raw is None:
        raise ValueError(f"la composition brute de cet essai n'existe plus : {name}")
    label = (f"{COMPOSERS.get(info.get('model', ''), info.get('model', ''))}, tirage {info.get('seed')}" if trial
             else f"version {info.get('n', audio.stem.split('_')[1])}")
    title = f"{src.title} · {label}"
    new = src.model_copy(deep=True, update={
        "id": new_id("prj"), "slug": c.repo.unique_slug(title), "title": title, "episode": None,
        "music_chosen": "", "script_history": [], "scenes": [], "current_step": 4,
        "created_at": utc_now(), "updated_at": utc_now()})
    cast = c.storage.path(f"projects/{pid}/cast")
    if cast.is_dir():                       # the characters as this project has them (their snapshots)
        shutil.copytree(cast, c.storage.path(f"projects/{new.id}/cast"))
    for m in new.cast:
        if m.snapshot_dir:
            m.snapshot_dir = m.snapshot_dir.replace(f"projects/{pid}/", f"projects/{new.id}/", 1)
    c.repo.save_project(new)
    try:
        out = folder(c, new.id)
        out.mkdir(parents=True, exist_ok=True)
        (out / "chanson.json").write_text(song.model_dump_json(indent=1), encoding="utf-8")
        lines = project_lines(c, new.id)[0]
        (out / "chanson_source.json").write_text(json.dumps({"lines_key": lines_key(lines), "lines": lines},
                                                            ensure_ascii=False, indent=1), encoding="utf-8")
        (out / "paroles.txt").write_text(music.ace_lyrics(music.fit_bars(song.model_copy(deep=True)), {}) + "\n",
                                         encoding="utf-8")
        origin = f"{src.title}, {name}"
        if trial:
            kept = out / f"proposition_1_brut{raw.suffix}"
            shutil.copy2(raw, kept)
            cut(c, new.id, 1, kept, song, {"n": 1, "seed": info.get("seed"), "model": info.get("model", ""),
                                           "tags": info.get("tags", ""), "bpm": song.bpm,
                                           "lyrics": info.get("lyrics", ""), "compute_s": info.get("compute_s", 0),
                                           "from": origin, "made_at": datetime.now().isoformat(timespec="seconds")})
            chosen = "proposition_1.flac"
        else:                               # a version is already cut: copied as it is
            chosen = f"proposition_1{audio.suffix}"
            shutil.copy2(audio, out / chosen)
            if raw is not None:
                shutil.copy2(raw, out / f"proposition_1_brut{raw.suffix}")
                info["raw"] = f"proposition_1_brut{raw.suffix}"
            (out / "proposition_1.json").write_text(json.dumps({**info, "n": 1, "song": song.model_dump(), "from": origin},
                                                               ensure_ascii=False, indent=1), encoding="utf-8")
        stars = ratings(c, pid).get(name)
        if stars is not None:
            (out / "notes.json").write_text(json.dumps({chosen: stars}))
    except Exception:
        c.repo.delete_project(new.id)
        shutil.rmtree(c.storage.path(f"projects/{new.id}"), ignore_errors=True)
        raise
    new.music_chosen = chosen
    return c.repo.save_project(new)


LISTEN_VERSION = 4       # bumped when pipeline/listen.py hears differently: the kept timelines are made again


def cuts_file(c: AppContext, pid: str, chosen: str) -> Path:
    """The author's own cut of a version (step Découpage): the start time of each moment."""
    return folder(c, pid) / f"decoupe_{Path(chosen).stem}.json"


def listening(c: AppContext, pid: str, cuts: list[float] | None = None) -> tuple[list[dict], str]:
    """The chosen version as the director hears it: its moments (pipeline/listen.py) and their description,
    cut by the author when they did (or as `cuts` would cut it, to preview a cut not saved yet). The automatic
    timeline is kept next to the version (ecoute_<version>.json) until the version changes."""
    project = c.repo.get_project(pid, with_scenes=False)
    if not project.music_chosen:
        raise ValueError("choisis d'abord la chanson de l'épisode (étape Chanson)")
    root = folder(c, pid)
    audio = root / project.music_chosen
    info_file = audio.with_suffix(".json")
    if not audio.is_file() or not info_file.is_file():
        raise ValueError(f"la version choisie n'existe plus : {project.music_chosen}")
    names = {m.slug: c.library.get(m.slug).name for m in project.cast}
    cache = root / f"ecoute_{audio.stem}.json"
    stamp = [audio.stat().st_mtime, info_file.stat().st_mtime, LISTEN_VERSION]
    kept = json.loads(cache.read_text()) if cache.is_file() else {}
    if kept.get("stamp") == stamp:
        moments = kept["moments"]
    else:
        info = json.loads(info_file.read_text())
        # Each change of singer listened to again, alone (17 Dec 2026: on the whole song Whisper placed them up to
        # a second off, the singer on screen mouthed the other's words): some twenty seconds on the processor
        info["lines"] = listen.refine_turns(info.get("lines", []),
                                            heard_each(listen.turn_spans(info.get("lines", [])), audio, root))
        current = root / "chanson.json"
        song = listen.version_song(info, music.Song.model_validate_json(current.read_text()) if current.is_file() else None)
        # What Whisper hears in the stretches without placed lines, each listened to alone (on the whole song it
        # glues phrases together and misses a block sung twice, 17 Dec 2026): half a minute on the processor
        words = kept.get("words") if kept.get("stamp", [None, None])[:2] == stamp[:2] else None
        if words is None:
            words = heard_in(listen.wordless(listen.timeline(song, info, audio, names)), audio, root)
        moments = listen.timeline(song, info, audio, names, words)
        cache.write_text(json.dumps({"stamp": stamp, "moments": moments, "words": words}, ensure_ascii=False, indent=1))
    own = cuts_file(c, pid, project.music_chosen)
    directions = listen.author_directions(project.script)                        # the author's shot list, timed
    if cuts is None and own.is_file():
        cuts = json.loads(own.read_text())["cuts"]
    # the tempo heard, not the one asked for (17 Dec 2026: HeartMuLa played 156 bpm asked for 129)
    bpm = listen.tempo(audio) or json.loads(info_file.read_text()).get("bpm")
    if (start := listen.clip_start(project.script)) is not None:
        # the author starts the clip there (« 0:25 début »): on the nearest bar, or the bar before a line it would cut
        if bpm:
            bar = 240 / float(bpm)
            phase = listen.bar_phase(audio, bar)
            start = phase + round((start - phase) / bar) * bar
            inside = [x for x in json.loads(info_file.read_text()).get("lines", [])
                      if x["start"] + listen.INSIDE_S < start < x["end"]]
            if inside:
                start = phase + math.floor((inside[0]["start"] - phase) / bar + 0.05) * bar
        moments = listen.since(moments, max(0.0, start))
    if (end := listen.clip_end(project.script)) is not None:
        # the author ends the clip there (« 1:25 fin »): on the nearest bar
        if bpm:
            bar = 240 / float(bpm)
            phase = listen.bar_phase(audio, bar)
            end = phase + round((end - phase) / bar) * bar
        moments = listen.until(moments, end)
    if cuts is None and bpm:
        # cut on the bars, unless the author cut by hand (17 Dec 2026)
        bar = 240 / float(bpm)
        cuts = listen.bar_cuts(moments, bar, listen.bar_phase(audio, bar), directions)
    if cuts is not None:
        moments = listen.recut(moments, cuts, audio)
    moments = listen.direct(moments, directions)
    return moments, listen.describe(moments, names)


def heard_each(spans: list[tuple[float, float]], audio: Path, root: Path) -> list[list[list]]:
    """Whisper's words ([word, start, end], seconds of the song) of each stretch, transcribed alone, stretch by
    stretch."""
    if not spans:
        return []
    tmp = root / "tmp_tours"
    tmp.mkdir(exist_ok=True)
    wavs = []
    for n, (a, b) in enumerate(spans):
        wav = tmp / f"{n}.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{a:.2f}", "-to", f"{b:.2f}", "-i", str(audio),
                        "-ac", "1", "-ar", "16000", str(wav)], check=True)
        wavs.append(wav)
    try:
        out = clip_check.transcribe_words(wavs)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return [[[w, round(s + a, 2), round(e + a, 2)] for w, s, e in r["words"]] for (a, _), r in zip(spans, out)]


def heard_in(spans: list[tuple[float, float]], audio: Path, root: Path) -> list[list]:
    """Whisper's words ([word, start, end], seconds of the song) in each stretch, transcribed alone."""
    spans = [(a, b) for a, b in spans if b - a >= 1.0]
    if not spans:
        return []
    tmp = root / "tmp_ecoute"
    tmp.mkdir(exist_ok=True)
    wavs = []
    for n, (a, b) in enumerate(spans):
        wav = tmp / f"{n}.wav"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(0.0, a - 0.3):.2f}", "-to", f"{b + 0.3:.2f}",
                        "-i", str(audio), "-ac", "1", "-ar", "16000", str(wav)], check=True)
        wavs.append(wav)
    try:
        out = clip_check.transcribe_words(wavs)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return [[w, round(s + max(0.0, a - 0.3), 2), round(e + max(0.0, a - 0.3), 2)]
            for (a, _), r in zip(spans, out) for w, s, e in r["words"]]


def save_cuts(c: AppContext, pid: str, cuts: list[float] | None) -> None:
    """The author's cut of the chosen version; None goes back to the automatic one."""
    project = c.repo.get_project(pid, with_scenes=False)
    if not project.music_chosen:
        raise ValueError("choisis d'abord la chanson de l'épisode (étape Chanson)")
    own = cuts_file(c, pid, project.music_chosen)
    if cuts is None:
        own.unlink(missing_ok=True)
    else:
        own.write_text(json.dumps({"cuts": sorted(round(float(x), 2) for x in cuts)}))


def project_lines(c: AppContext, pid: str) -> tuple[list[dict], dict[str, str]]:
    """The lines to sing: the scenes' once the episode is cut, else the pseudo-script's (a news scenario)."""
    project = c.repo.get_project(pid)
    names = {m.slug: c.library.get(m.slug).name for m in project.cast}
    lines = [] if project.mode == "musique" else voices.lines_of(project)   # music mode: the scenes follow the song
    if lines:
        summary = {s.order + 1: s.summary for s in project.scenes}
        return [{**x, "action": summary.get(x["scene"], "")} for x in lines], names
    keys = {w: slug for slug, name in names.items() for w in [name, *name.split()]}
    return music.scenario_lines(project.script, keys), names


def audio_seconds(path: Path) -> float:
    p = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(p.stdout.strip())


def trim(src: Path, dst: Path, a: float, b: float, fade_out: float = 0.6) -> None:
    """The part [a, b] of a version, with a few ms of fade so the cut does not click (a looping song: no fade out
    to speak of, its end runs into its start)."""
    fade = max(0.0, b - a - fade_out)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af",
                    f"atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st={fade:.3f}:d={fade_out}",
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


# The composers the author can pick for a song (their best, 17 Dec 2026): each composes its versions, the author
# listens and chooses. HeartMuLa's two versions run from their own environment, ACE-Step turbo in ComfyUI.
COMPOSERS = {"heartmula_rl": "HeartMuLa 3B RL", "heartmula": "HeartMuLa 3B", "turbo": "ACE-Step turbo"}
HEART_VERSIONS = {"heartmula_rl": "RL3B", "heartmula": "3B"}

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
    # The whole song is kept (author, 17 Dec 2026): its length is the lyricist's and the composer's business
    total = audio_seconds(raw)
    b = music.end_cut(last, song, total)
    loop = c.repo.get_project(pid, with_scenes=False).settings.loop
    if loop:        # TikTok replays it: a whole number of bars, so the loop comes back on the beat
        bar = 4 * 60 / song.bpm
        b = round(min(total, a + math.ceil((b - a) / bar - 0.05) * bar), 3)
    placed = [{**x, "end": min(x["end"], b)} for x in placed if x["start"] < b - 0.3]
    dst = out / f"proposition_{k}.flac"
    trim(raw, dst, a, b, fade_out=0.08 if loop else 0.6)
    share, missing = music.lyrics_heard(song, heard["text"])
    info = {**info, "heard_share": share, "missing": missing, "heard": heard["text"],
            "first_word_s": None if first is None else round(first - a, 2), "cut_s": [a, b], "raw": raw.name,
            "seconds": round(b - a, 1), "song": song.model_dump(),
            "lines": [{**x, "start": round(x["start"] - a, 2), "end": round(x["end"] - a, 2)} for x in placed]}
    (out / f"proposition_{k}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def recut(c: AppContext, pid: str, k: int) -> dict:
    """Version k cut again from its raw composition (after a change in how versions are cut)."""
    out = folder(c, pid)
    raw = next(out.glob(f"proposition_{k}_brut.*"))
    old = out / f"proposition_{k}.json"
    info = json.loads(old.read_text()) if old.is_file() else {"n": k, "seed": k}
    current = out / "chanson.json"
    song = listen.version_song(info, music.Song.model_validate_json(current.read_text()) if current.is_file() else None)
    if song is None:
        raise ValueError(f"version {k} : ses paroles ne sont plus connues, elle ne peut pas être recoupée")
    return cut(c, pid, k, raw, song, info)


def save_status(c: AppContext, project_id: str, **data) -> None:
    path = folder(c, project_id) / "statut.json"
    old = json.loads(path.read_text()) if path.is_file() else {}
    path.write_text(json.dumps({**old, **data}, ensure_ascii=False, indent=1), encoding="utf-8")


def run(c: AppContext, pid: str, ref_slug: str, n: int, rewrite: bool,
        composers: list[str] = ("heartmula_rl",)) -> None:
    """The lyrics written (`rewrite`, or none yet), then n versions by each composer (in order: versions k, k+1…
    of the first, then the next composer's) on the lyrics as they are. The app runs the two apart (step Chanson:
    1. write the lyrics, n=0; 2. compose them): the lyrics are never rewritten behind the author's back."""
    if unknown := [x for x in composers if x not in COMPOSERS]:
        raise ValueError(f"compositeur inconnu : {', '.join(unknown)}")
    out = folder(c, pid)
    out.mkdir(parents=True, exist_ok=True)
    project = c.repo.get_project(pid)
    ref = music.reference(c.storage.root, ref_slug)
    song_file = out / "chanson.json"
    lines, names = project_lines(c, pid)
    if rewrite or not song_file.is_file():
        save_status(c, pid, step="paroles")
        if not lines:
            raise RuntimeError("aucune réplique à chanter : écris le scénario d'abord")
        looks = {s: c.library.get(s).description.split(".")[0][:160] for s in names}
        song = music.write_song(c.llm, project.title, lines, names, ref, project_id=pid, looks=looks,
                                loop=project.settings.loop)
        song_file.write_text(song.model_dump_json(indent=1), encoding="utf-8")
        (out / "chanson_source.json").write_text(json.dumps({"lines_key": lines_key(lines), "lines": lines},
                                                            ensure_ascii=False, indent=1), encoding="utf-8")
    song = music.fit_bars(music.Song.model_validate_json(song_file.read_text()))
    lyrics = music.ace_lyrics(song, {})
    (out / "paroles.txt").write_text(lyrics + "\n", encoding="utf-8")
    length = music.seconds(song)
    first = 1 + max((int(p.stem.split("_")[1]) for p in out.glob("proposition_*.json")), default=0)
    plan = [(composer, first + j * n + i) for j, composer in enumerate(composers) for i in range(n)]
    for composer, k in plan:
        tries = []
        for a in range(TRIES):
            save_status(c, pid, step=f"composition {k - first + 1}/{len(plan)} ({COMPOSERS[composer]})"
                        + (f", essai {a + 1}" if a else ""))
            seed = k + 1000 * a
            with gpu_queue.gpu_job(f"{gpu_queue.episode_label(project)} · chanson, version {k} ({COMPOSERS[composer]})", pid):
                free_comfyui(c.cfg.comfyui.url, need_gb=22 if composer in HEART_VERSIONS else 12, wait_s=60)
                asyncio.run(unload_ollama(c.cfg.llm.ollama_url))
                t = time.time()
                base = out / f"proposition_{k}_essai_{a + 1}_brut"
                if composer in HEART_VERSIONS:
                    raw = music.heartmula_compose(c.cfg.music, song, base, version=HEART_VERSIONS[composer])
                else:       # ACE-Step turbo, kept to compare: extra time for the intro it adds of its own
                    graph = music.ace_graph(song.tags, lyrics, song.bpm, length + music.INTRO_SLACK_S, seed=seed,
                                            prefix=f"animstudio/musique/{pid}_{k}")
                    raw = music.compose(c.cfg.comfyui.url, graph, base)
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
                shutil.rmtree(x["raw"].parent / f"{x['raw'].stem}_entrees", ignore_errors=True)
        raw = best["raw"].rename(out / f"proposition_{k}_brut{best['raw'].suffix}")
        info = cut(c, pid, k, raw, song, {"n": k, "seed": best["seed"], "reference": ref_slug, "tags": song.tags,
                                          "model": composer,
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
    ap.add_argument("--composers", default="heartmula_rl", help=f"comma-separated, among {', '.join(COMPOSERS)}")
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
        run(c, a.project, a.reference, a.n, a.rewrite, a.composers.split(","))
        save_status(c, a.project, state="done", step="", finished_at=datetime.now().isoformat(timespec="seconds"))
    except BaseException as e:                     # noqa: BLE001 - written for the app's panel, then raised
        save_status(c, a.project, state="failed", error=str(e) or type(e).__name__,
                    finished_at=datetime.now().isoformat(timespec="seconds"))
        traceback.print_exc()
        raise


if __name__ == "__main__":
    main()
