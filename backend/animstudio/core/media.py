"""Small FFmpeg helpers shared by the mock providers, the pipeline and the montage."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path


class MediaError(RuntimeError):
    pass


def tool(name: str = "ffmpeg") -> str:
    path = shutil.which(name)
    if not path:
        raise MediaError(f"{name} introuvable : installe FFmpeg et rouvre le terminal")
    return path


def run(args: list[str]) -> bytes:
    proc = subprocess.run(args, capture_output=True)
    if proc.returncode != 0:
        raise MediaError(proc.stderr.decode("utf-8", "replace")[-600:])
    return proc.stdout


def probe_duration(path: Path) -> float:
    out = run([tool("ffprobe"), "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)])
    return float(json.loads(out)["format"]["duration"])


def extract_audio(src: Path, dest: Path) -> Path:
    """The audio track of a clip (or an audio file) as a 44.1 kHz wav."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    run([tool(), "-v", "error", "-y", "-i", str(src), "-vn", "-ac", "2", "-ar", "44100", str(dest)])
    return dest


def last_frame(video: Path, dest: Path) -> Path:
    """Last frame of a clip, used as the first frame of the next chained clip."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Seek a little before the end and keep overwriting: the audio track may outlast the video,
    # so a seek very close to the container end can land past the last picture.
    run([tool(), "-v", "error", "-y", "-sseof", "-1", "-i", str(video), "-an", "-update", "1", "-q:v", "2", str(dest)])
    if not dest.is_file():
        raise MediaError(f"no frame extracted from {video.name}")
    return dest


def frame_at(video: Path, seconds: float, dest: Path) -> Path:
    """The frame of a clip at `seconds` (its last one when the clip is shorter)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.unlink(missing_ok=True)
    run([tool(), "-v", "error", "-y", "-ss", f"{max(seconds, 0):.3f}", "-i", str(video), "-an", "-frames:v", "1",
         "-q:v", "2", str(dest)])
    if not dest.is_file():
        return last_frame(video, dest)
    return dest


def join_clips(clips: list[Path], dest: Path, seconds: float, skip_first_frame: bool = True) -> Path:
    """Chain clips into one video cut to `seconds`. Chained clips start on the previous clip's
    last frame: that duplicated frame is dropped. Video only (no audio)."""
    args = [tool(), "-v", "error", "-y"]
    for c in clips:
        args += ["-i", str(c)]
    chains = []
    for i in range(len(clips)):
        trim = "trim=start_frame=1," if skip_first_frame and i > 0 else ""
        chains.append(f"[{i}:v]{trim}setpts=PTS-STARTPTS,format=yuv420p[v{i}]")
    inputs = "".join(f"[v{i}]" for i in range(len(clips)))
    graph = ";".join(chains) + f";{inputs}concat=n={len(clips)}:v=1:a=0[out]"
    args += ["-filter_complex", graph, "-map", "[out]", "-t", f"{seconds:.3f}", "-c:v", "libx264", "-crf", "17",
             "-preset", "medium", "-pix_fmt", "yuv420p", "-an"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    run(args + [str(dest)])
    return dest


def still_to_video(image: Path, dest: Path, seconds: float, size: tuple[int, int], fps: int = 16,
                   audio: Path | None = None) -> Path:
    """Video from a still image (gentle zoom), optionally with an audio track. Used by mocks."""
    w, h = size
    frames = max(1, int(seconds * fps))
    vf = (f"scale={w * 2}:{h * 2},zoompan=z='min(zoom+0.0015,1.15)':d={frames}:s={w}x{h}:fps={fps},"
          "format=yuv420p")
    args = [tool(), "-v", "error", "-y", "-loop", "1", "-i", str(image)]
    if audio:
        args += ["-i", str(audio)]
    args += ["-vf", vf, "-t", f"{seconds:.3f}", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"]
    args += ["-c:a", "aac", "-shortest"] if audio else ["-an"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    run(args + [str(dest)])
    return dest


def tone(dest: Path, seconds: float, frequency: int = 440, volume: float = 0.2) -> Path:
    """Sine tone (mock voice)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    run([tool(), "-v", "error", "-y", "-f", "lavfi", "-i",
         f"sine=frequency={frequency}:duration={seconds:.3f}", "-af", f"volume={volume}", str(dest)])
    return dest


def noise(dest: Path, seconds: float, volume: float = 0.05) -> Path:
    """Pink noise (mock sound effects)."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    run([tool(), "-v", "error", "-y", "-f", "lavfi", "-i",
         f"anoisesrc=color=pink:duration={seconds:.3f}", "-af", f"volume={volume}", str(dest)])
    return dest
