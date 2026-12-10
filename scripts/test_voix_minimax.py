"""Minimax voices for Léna's line, each also converted to Léna's reference voice (Chatterbox VC on
this PC), then one talking video (InfiniteTalk public endpoint, from the scene's start image).

  voices : output/bancs-essai/voix-ltx/voix-minimax/<voice>.wav and <voice>_lena.wav
  video  : output/bancs-essai/voix-ltx/infinitetalk_<voice>_lena.mp4

Each step is skipped when its output exists.
Usage: python scripts/test_voix_minimax.py voices | video <voice>
"""

from __future__ import annotations

import asyncio
import base64
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

from animstudio.core.config import load_config, secret
from animstudio.providers.runpod_client import RunpodClient, output_url

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "bancs-essai" / "voix-ltx"
VOICES_DIR = OUT / "voix-minimax"
TOOLS = ROOT / "workers" / "voice_tools"
REFERENCE = ROOT / "storage" / "library" / "characters" / "lena" / "voice" / "ref_episode-2_scene13.wav"
START_IMAGE = ROOT / "storage" / "projects" / "prj_4374cadd4d" / "scenes" / "scn_1f75ccc8c4" / "image_v1.png"
LINE = "En 1789, on appelait ça la Grande Peur. Aujourd'hui, on appelle ça… lundi."

# name -> (Minimax voice_id, pitch in semitones). Female system voices, the first one is the
# voice of the previous test (judged too high).
VOICES = {
    "lively_girl": ("Lively_Girl", 0),
    "lively_girl_grave": ("Lively_Girl", -3),
    "wise_woman": ("Wise_Woman", 0),
    "calm_woman": ("Calm_Woman", 0),
    "friendly_person": ("Friendly_Person", 0),
    "inspirational_girl": ("Inspirational_girl", 0),
    "abbess": ("Abbess", 0),
}
TALK_PROMPT = ("A young baker woman in a white linen cap speaks calmly to the camera with a wry smile, natural "
               "head movements, soft candlelight, painterly 3D animation")


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def log(**kw) -> None:
    with (OUT / "timings.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(kw, ensure_ascii=False) + "\n")
    print(kw, flush=True)


def client() -> RunpodClient:
    cfg = load_config(ROOT)
    key = secret(cfg, "RUNPOD_API_KEY")
    if not key:
        sys.exit("RUNPOD_API_KEY introuvable")
    return RunpodClient(key, cfg.runpod.api_base, poll_interval_s=2)


def convert_to_lena(src: Path, dest: Path) -> None:
    """Chatterbox VC on this PC (Docker), no separation: a TTS take is already a clean voice."""
    work = VOICES_DIR / "work"
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, work / src.name)
    shutil.copyfile(REFERENCE, work / "reference.wav")
    cmd = ["docker", "run", "--rm", "--gpus", "all", "-v", f"{work}:/data", "-v", f"{TOOLS}:/tools",
           "animstudio-voice-tools:dev", "python", "/tools/cli.py", "convert", f"/data/{src.name}",
           "/data/reference.wav", f"/data/{src.stem}_vc", "--no-separate"]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        sys.exit(f"conversion {src.name} : {(proc.stderr or proc.stdout)[-600:]}")
    ffmpeg("-i", str(work / f"{src.stem}_vc_voice.wav"), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "44100",
           str(dest))


async def voices() -> None:
    VOICES_DIR.mkdir(parents=True, exist_ok=True)
    rp = client()
    for name, (voice_id, pitch) in VOICES.items():
        wav = VOICES_DIR / f"{name}.wav"
        if not wav.exists():
            t0 = time.monotonic()
            resp = await rp.run_and_wait("minimax-speech-02-hd", {
                "prompt": LINE, "voice_id": voice_id, "speed": 1.0, "volume": 1, "pitch": pitch,
                "emotion": "neutral", "english_normalization": False}, timeout_s=300)
            mp3 = VOICES_DIR / f"{name}.mp3"
            mp3.write_bytes(await rp.download(output_url(resp["output"])))
            ffmpeg("-i", str(mp3), "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ac", "1", "-ar", "44100", str(wav))
            mp3.unlink()
            out = resp.get("output")
            log(step="minimax", voice=name, voice_id=voice_id, pitch=pitch, wall_s=round(time.monotonic() - t0, 1),
                cost=out.get("cost") if isinstance(out, dict) else None)
        lena = VOICES_DIR / f"{name}_lena.wav"
        if not lena.exists():
            t0 = time.monotonic()
            await asyncio.to_thread(convert_to_lena, wav, lena)
            log(step="vc_lena", voice=name, wall_s=round(time.monotonic() - t0, 1), cost_usd=0)


async def video(voice: str) -> None:
    audio = VOICES_DIR / f"{voice}.wav"
    if not audio.exists():
        sys.exit(f"voix inconnue : {audio}")
    dest = OUT / f"infinitetalk_{voice}.mp4"
    if dest.exists():
        return
    image = VOICES_DIR / "work" / "start_480p.jpg"
    image.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg("-i", str(START_IMAGE), "-vf", "scale=-2:1080", "-q:v", "2", str(image))

    def uri(path: Path, mime: str) -> str:
        return f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")

    t0 = time.monotonic()
    rp = client()
    resp = await rp.run_and_wait("infinitetalk", {
        "prompt": TALK_PROMPT, "image": uri(image, "image/jpeg"), "audio": uri(audio, "audio/wav"),
        "size": "480p", "enable_safety_checker": True}, timeout_s=1800)
    raw = OUT / f"infinitetalk_{voice}_raw.mp4"
    raw.write_bytes(await rp.download(output_url(resp["output"])))
    # Our clean voice track on the delivered video (whatever audio the endpoint muxed in).
    ffmpeg("-i", str(raw), "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
           "-b:a", "192k", str(dest))
    out = resp.get("output")
    log(step="infinitetalk_public", voice=voice, job=resp.get("id"), wall_s=round(time.monotonic() - t0, 1),
        cost=out.get("cost") if isinstance(out, dict) else None)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "voices":
        asyncio.run(voices())
    elif len(sys.argv) > 2 and sys.argv[1] == "video":
        asyncio.run(video(sys.argv[2]))
    else:
        sys.exit(__doc__)
