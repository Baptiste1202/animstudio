"""Lip sync after LTX: the voice is imposed on LTX, which often moves the wrong mouth (or none) when
several people are on screen. Each speaker of a clip gets one LatentSync pass (docker image
animstudio-lipsync:dev, workers/lipsync) with a track holding only their lines, so their mouth stays closed
while someone else talks. LatentSync redraws the largest face of the picture: the pass gets instead where
the speaker's face is over time, found with the face_fix models (YuNet + SFace against the character's
references), and redraws the face nearest to it. A fixed crop does not work: faces move, the camera
pushes in, and a two-shot can end on a close-up.

A speaker who is not seen (off screen, back turned on most frames) is left as LTX drew them.
"""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
from pathlib import Path

from animstudio.pipeline import face_fix

log = logging.getLogger(__name__)

IMAGE = "animstudio-lipsync:dev"
# 40 denoising steps: a sharper mouth than the 20 of LatentSync's default (author's A/B on Marine Le Pen, 11 Dec 2026)
STEPS = 40
STEP = 3              # one frame in STEP is looked at to follow the speaker's face
SEEN = 0.4            # the speaker must be found on this share of those frames


def speaker_track(storage, video: Path, speaker: str, characters: dict[str, list[str]]) -> list[list[float]] | None:
    """Where `speaker`'s face is over the clip: [[seconds, center x, center y, face height], ...], or None
    when they are found on too few frames (off screen, back turned)."""
    import cv2
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or 24
    height = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    track, looked, i = [], 0, 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if i % STEP == 0:
            looked += 1
            faces = [f for f in face_fix.detect(storage, frame) if f.h / height >= face_fix.TINY]
            who = [face_fix.identify(storage, frame, f, characters) for f in faces]
            mine = [f for f, w in zip(faces, who) if w == speaker]
            if not mine and who.count(None) == 1 and speaker not in who and len(faces) <= len(characters):
                mine = [faces[who.index(None)]]   # three-quarter view: the one face left once the others are known
            if len(mine) > 1:   # someone not in the cast (an extra) passes for the only character: the closest face
                mine = [max(mine, key=lambda f: face_fix.similarity(storage, frame, f, characters[speaker]))]
            if mine:
                f = max(mine, key=lambda f: f.w * f.h)
                track.append([round(i / fps, 3), *(round(v, 1) for v in f.center), round(f.h, 1)])
        i += 1
    cap.release()
    return track if looked and len(track) >= SEEN * looked else None


def track_of(voice: Path, lines: list[dict], speaker: str, out: Path) -> Path | None:
    """The clip's voice track with only `speaker`'s lines audible (None if they have none)."""
    spans = [(x["start"], x["end"]) for x in lines if x.get("char") == speaker]
    if not spans:
        return None
    keep = "+".join(f"between(t,{s - 0.05:.3f},{e + 0.1:.3f})" for s, e in spans)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(voice), "-af", f"volume=0:enable='not({keep})'", str(out)],
                   check=True)
    return out


def sync(storage, video: Path, voice: Path, lines: list[dict], characters: dict[str, list[str]],
         names: dict[str, str], out: Path) -> list[str]:
    """Lip-syncs every speaker of `lines` (dicts with char, start, end) seen in `video`; writes `out` (25 fps,
    the video's audio kept) and returns the names synced. `characters`: slug -> reference keys of the
    characters on screen. Nothing synced: `out` is a copy of `video`."""
    work = storage.path("tmp/lipsync")
    work.mkdir(parents=True, exist_ok=True)
    cache = storage.path("cache/lipsync")
    cache.mkdir(parents=True, exist_ok=True)
    current = work / f"{out.stem}_in.mp4"
    shutil.copyfile(video, current)
    done = []
    for speaker in dict.fromkeys(x["char"] for x in lines):
        if speaker not in characters or not face_fix.available(storage):
            continue
        track = speaker_track(storage, current, speaker, characters)
        if track is None:
            log.info("lipsync %s: %s not seen, left as is", video.name, speaker)
            continue
        audio = track_of(voice, lines, speaker, work / f"{out.stem}_{speaker}.wav")
        if audio is None:
            continue
        where = work / f"{out.stem}_{speaker}.json"
        where.write_text(json.dumps(track))
        result = work / f"{out.stem}_{speaker}.mp4"
        cmd = ["docker", "run", "--rm", "--gpus", "all", "-v", f"{cache}:/cache", "-v", f"{work}:/data", IMAGE,
               f"/data/{current.name}", f"/data/{audio.name}", f"/data/{result.name}", "--track", f"/data/{where.name}", "--steps", str(STEPS)]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode != 0 or not result.is_file():
            log.warning("lipsync %s / %s failed: %s", video.name, speaker, (p.stderr or p.stdout)[-400:])
            continue
        current = result
        done.append(names.get(speaker, speaker))
    shutil.copyfile(current, out)
    return done
