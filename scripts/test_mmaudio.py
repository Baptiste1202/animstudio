"""MMAudio test on this PC: ambience and sound effects generated from the image of an LTX clip,
mixed under the clean voice (the background ducks while the character speaks).

  python scripts/test_mmaudio.py <clip.mp4> <voice.wav> [--variant small_44k] [--offset 0.05]
      [--prompt "..."] [--seed 42]

  -> output/bancs-essai/voix-ltx/mmaudio/<clip>_<variant>.wav   (MMAudio alone)
     output/bancs-essai/voix-ltx/<clip>_mmaudio.mp4             (image + voice + MMAudio)

--offset: seconds the voice is moved earlier to match the lips (LTX's audio VAE leads by ~50 ms).
Docker gets Windows paths from Python, so Git Bash never rewrites the mounts.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "bancs-essai" / "voix-ltx"
WORK = OUT / "mmaudio"
CACHE = ROOT / "storage" / "cache" / "mmaudio"
IMAGE = "animstudio-mmaudio:dev"
PROMPT = "quiet bakery at night, room tone, distant cricket chirping, soft candle flame flicker"


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def mmaudio(clip: Path, out: Path, variant: str, prompt: str, seed: int) -> dict:
    shutil.copyfile(clip, WORK / clip.name)
    cmd = ["docker", "run", "--rm", "--gpus", "all", "-v", f"{CACHE}:/cache", "-v", f"{WORK}:/data", IMAGE,
           f"/data/{clip.name}", f"/data/{out.name}", "--variant", variant, "--prompt", prompt, "--seed", str(seed)]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        tail = "\n".join(ln for ln in (proc.stderr or proc.stdout).splitlines() if "it/s" not in ln)[-1500:]
        sys.exit(f"MMAudio a échoué :\n{tail}")
    line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("{")), "{}")
    return json.loads(line)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("clip", type=Path)
    p.add_argument("voice", type=Path)
    p.add_argument("--variant", default="small_44k")
    p.add_argument("--offset", type=float, default=0.05)
    p.add_argument("--prompt", default=PROMPT)
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    CACHE.mkdir(parents=True, exist_ok=True)

    sfx = WORK / f"{a.clip.stem}_{a.variant}.wav"
    if not sfx.exists():
        t0 = time.monotonic()
        info = mmaudio(a.clip, sfx, a.variant, a.prompt, a.seed)
        info["wall_s"] = round(time.monotonic() - t0, 1)
        with (OUT / "timings.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"step": "mmaudio", "clip": a.clip.name, "cost_usd": 0, **info}) + "\n")
        print(info, flush=True)

    # Voice in front (moved earlier by --offset), MMAudio under it at -8 dB, ducked while she speaks.
    mix = WORK / f"{a.clip.stem}_mmaudio_mix.wav"
    ffmpeg("-i", str(a.voice), "-i", str(sfx), "-filter_complex",
           f"[0:a]atrim=start={a.offset},asetpts=PTS-STARTPTS,aresample=48000,aformat=channel_layouts=stereo,"
           "asplit=2[v][key];"
           "[1:a]aresample=48000,aformat=channel_layouts=stereo,volume=-8dB[bg];"
           "[bg][key]sidechaincompress=threshold=0.02:ratio=6:attack=20:release=400[duck];"
           "[v][duck]amix=inputs=2:duration=longest:normalize=0,loudnorm=I=-16:TP=-1.5:LRA=11[m]",
           "-map", "[m]", str(mix))
    dest = OUT / f"{a.clip.stem}_mmaudio.mp4"
    ffmpeg("-i", str(a.clip), "-i", str(mix), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
           "-b:a", "192k", "-shortest", str(dest))
    print(f"-> {dest}")


if __name__ == "__main__":
    main()
