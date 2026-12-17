"""Music mode's film: every shot laid on its moment of the song, the whole song underneath.

Each shot's clip already starts at its moment of the song (api/animations._with_sound). The film takes from each
clip exactly the frames of its slot on the song's timeline (start_s to start_s + duration_s), counted on the film's
own frames so that rounding never piles up. Where a shot has no video, or is left out of the edit, the previous
picture is held, so every later shot stays on its words. The song is laid once, whole, under the joined picture:
never cut, never joined back from pieces (joined AAC pieces drift behind the lips, see production/episode.py)."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from animstudio.context import AppContext
from animstudio.core.schemas import Project

FPS = 24
FRAME = "scale=1080:1920:force_original_aspect_ratio=increase:flags=lanczos,crop=1080:1920,setsar=1"
ENCODE = ["-c:v", "libx264", "-crf", "16", "-preset", "medium", "-pix_fmt", "yuv420p", "-r", str(FPS)]
FILM = "episode.mp4"
MADE_OF = "montage.json"        # the clip each shot of the film was made from (None: the previous picture held)
TO_END_S = 4.0          # a last shot ending this close to the song's end runs to it; else the music fades out
FADE_S = 1.5


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def _seconds(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True).stdout.strip()
    return float(out) if out else 0.0


def outdated(c: AppContext, project: Project) -> list[int]:
    """The shots (numbers) whose clip in the film is no longer the one chosen: another version, left out or put back
    in the edit, a shot added or removed. [] when the film follows the choices, or there is no note of it."""
    key = f"projects/{project.id}/film/{MADE_OF}"
    if not c.storage.exists(key):
        return []
    made = json.loads(c.storage.read_bytes(key))
    now = {s.id: (s.video_path if s.in_edit and s.video_path else None) for s in project.scenes}
    return sorted(s.order + 1 for s in project.scenes if made.get(s.id, "absent") != now[s.id]) \
        or ([0] if set(made) - set(now) else [])


def slots(project: Project, song_s: float) -> list[tuple[int, int]]:
    """(first frame, frame count) of each shot on the film, in shot order; the last one runs to the song's end."""
    out = []
    for i, s in enumerate(project.scenes):
        a = round(s.start_s * FPS)
        b = round((s.start_s + s.duration_s) * FPS)
        if i == len(project.scenes) - 1 and song_s - (s.start_s + s.duration_s) <= TO_END_S:
            b = max(b, round(song_s * FPS))
        out.append((a, max(1, b - a)))
    return out


def build(c: AppContext, project: Project) -> dict:
    """Joins the shots on the song into projects/<id>/film/episode.mp4. Returns its length and the held shots."""
    if project.mode != "musique" or not project.music_chosen:
        raise ValueError("pas de chanson choisie : le clip se monte sur la chanson de l'étape Chanson")
    song = c.storage.path(f"projects/{project.id}/musique/{project.music_chosen}")
    if not song.is_file():
        raise ValueError(f"la chanson choisie ({project.music_chosen}) est introuvable")
    scenes = sorted(project.scenes, key=lambda s: s.order)
    if not scenes:
        raise ValueError("aucun plan : crée les plans à l'étape Découpage")
    project = project.model_copy(update={"scenes": scenes})
    work = c.storage.path(f"tmp/film_musique/{project.id}")
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    song_s = _seconds(song)
    parts, held, prev = [], [], None
    for s, (_, n) in zip(scenes, slots(project, song_s)):
        part = work / f"plan_{s.order + 1:02d}.mp4"
        src = c.storage.path(s.video_path) if s.video_path else None
        if s.in_edit and src is not None and src.is_file() and src.stat().st_size > 0:
            # its own frames from the start (the clip starts on its moment of the song), the last one held if short
            _ffmpeg("-i", str(src), "-an", "-vf", f"fps={FPS},{FRAME},tpad=stop_mode=clone:stop_duration=30",
                    "-frames:v", str(n), *ENCODE, str(part))
        else:
            held.append(s.order + 1)
            if prev is None:            # nothing before it: black
                _ffmpeg("-f", "lavfi", "-i", f"color=black:s=1080x1920:r={FPS}", "-frames:v", str(n), *ENCODE, str(part))
            else:
                still = work / f"plan_{s.order + 1:02d}.png"
                _ffmpeg("-sseof", "-0.2", "-i", str(prev), "-update", "1", str(still))
                _ffmpeg("-loop", "1", "-i", str(still), "-vf", FRAME, "-frames:v", str(n), *ENCODE, str(part))
        parts.append(part)
        prev = part
    lst = work / "plan.txt"
    lst.write_text("".join(f"file '{p}'\n" for p in parts))
    picture = work / "image.mp4"
    _ffmpeg("-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "copy", str(picture))
    total = sum(n for _, n in slots(project, song_s)) / FPS
    begin = slots(project, song_s)[0][0] / FPS          # « 0:25 début »: the song from the first shot's moment
    out = work / FILM
    fade = f",afade=t=out:st={total - FADE_S:.3f}:d={FADE_S}" if begin + total < song_s - 0.5 else ""   # « 1:25 fin »
    fade = (",afade=t=in:d=0.05" if begin > 0 else "") + fade
    _ffmpeg("-i", str(picture), "-ss", f"{begin:.3f}", "-i", str(song), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
            "-af", f"apad{fade}", "-c:a", "aac", "-b:a", "192k", "-t", f"{total:.3f}", str(out))
    key = f"projects/{project.id}/film/{FILM}"
    c.storage.copy_in(out, key)
    c.storage.delete(f"projects/{project.id}/film/episode_sous_titres.mp4")  # a story film's, not this song's
    c.storage.write_bytes(f"projects/{project.id}/film/{MADE_OF}", json.dumps(
        {s.id: (None if s.order + 1 in held else s.video_path) for s in scenes}).encode())
    shutil.rmtree(work, ignore_errors=True)
    return {"seconds": round(total, 2), "held": held, "url": f"/media/{key}"}
