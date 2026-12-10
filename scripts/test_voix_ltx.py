"""Voice test on LTX-2.5 clips (metallic native voice): two fixes compared on the same clips.

  vc   free, on this PC: Demucs + Chatterbox VC convert the clip's voice to Léna's reference voice
       (a clean Seedance take), timing kept -> <clip>_vc.mp4
  dub  Minimax Speech 02 HD says the exact line, then InfiniteTalk (Hub worker, our endpoint) redoes
       the lips of the LTX clip on that voice; the clip's background sounds (Demucs) are mixed back
       -> <clip>_dub.mp4

Each step is skipped when its output exists. Results in output/bancs-essai/voix-ltx/.
Usage: python scripts/test_voix_ltx.py vc|dub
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
SRC = ROOT / "output" / "test-modeles-ouverts"
OUT = ROOT / "output" / "bancs-essai" / "voix-ltx"
TOOLS = ROOT / "workers" / "voice_tools"
IMAGE = "animstudio-voice-tools:dev"
REFERENCE = ROOT / "storage" / "library" / "characters" / "lena" / "voice" / "ref_episode-2_scene13.wav"
START_IMAGE = ROOT / "storage" / "projects" / "prj_4374cadd4d" / "scenes" / "scn_1f75ccc8c4" / "image_v1.png"

CLIPS = {"ltx25_s13b_480p": (448, 832), "ltx25_s13_720p": (704, 1280)}
LINE = "En 1789, on appelait ça la Grande Peur. Aujourd'hui, on appelle ça… lundi."
MINIMAX = {"endpoint": "minimax-speech-02-hd", "voice_id": "Lively_Girl", "emotion": "neutral"}
DUB_ENDPOINT = "iyrfu7qpangxpd"      # animstudio-infinitetalk-dub (wlsdml1114/Infinitetalk_Runpod_hub)
DUB_PROMPT = ("A young baker woman speaks calmly to the camera with a wry smile, natural head movements, "
              "painterly 3D animation")


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def docker(work: Path, *args: str) -> dict:
    cmd = ["docker", "run", "--rm", "--gpus", "all", "-v", f"{work}:/data", "-v", f"{TOOLS}:/tools", IMAGE,
           "python", "/tools/cli.py", *args]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        sys.exit(f"docker {args[0]} : {(proc.stderr or proc.stdout)[-800:]}")
    line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("{")), "{}")
    return json.loads(line)


def log(**kw) -> None:
    with (OUT / "timings.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(kw, ensure_ascii=False) + "\n")
    print(kw, flush=True)


def mux(video: Path, audio: Path, dest: Path) -> None:
    ffmpeg("-i", str(video), "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
           "-b:a", "192k", "-shortest", str(dest))


def run_vc() -> None:
    work = OUT / "work"
    work.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(REFERENCE, work / "reference.wav")
    for name in CLIPS:
        dest = OUT / f"{name}_vc.mp4"
        if dest.exists():
            continue
        shutil.copyfile(SRC / f"{name}.mp4", work / f"{name}.mp4")
        t0 = time.monotonic()
        info = docker(work, "convert", f"/data/{name}.mp4", "/data/reference.wav", f"/data/{name}_vc")
        mux(SRC / f"{name}.mp4", work / f"{name}_vc_mix.wav", dest)
        log(solution="vc", clip=name, cost_usd=0, **{**info, "wall_s": round(time.monotonic() - t0, 1)})


def background(name: str) -> Path:
    """The clip's sounds without the voice (Demucs), to mix back under the dubbed voice."""
    work = OUT / "work"
    work.mkdir(parents=True, exist_ok=True)
    bg = work / f"{name}_sep_background.wav"
    if not bg.exists():
        shutil.copyfile(SRC / f"{name}.mp4", work / f"{name}.mp4")
        docker(work, "separate", f"/data/{name}.mp4", f"/data/{name}_sep")
    return bg


async def run_dub() -> None:
    cfg = load_config(ROOT)
    key = secret(cfg, "RUNPOD_API_KEY")
    if not key:
        sys.exit("RUNPOD_API_KEY introuvable")
    client = RunpodClient(key, cfg.runpod.api_base, poll_interval_s=5)
    OUT.mkdir(parents=True, exist_ok=True)

    voice_mp3, voice_wav = OUT / "voix_minimax.mp3", OUT / "voix_minimax.wav"
    if not voice_wav.exists():
        t0 = time.monotonic()
        resp = await client.run_and_wait(MINIMAX["endpoint"], {
            "prompt": LINE, "voice_id": MINIMAX["voice_id"], "speed": 1.0, "volume": 1, "pitch": 0,
            "emotion": MINIMAX["emotion"], "english_normalization": False}, timeout_s=300)
        voice_mp3.write_bytes(await client.download(output_url(resp["output"])))
        ffmpeg("-i", str(voice_mp3), "-ac", "1", "-ar", "44100", str(voice_wav))
        log(solution="dub", step="tts", wall_s=round(time.monotonic() - t0, 1), job=resp.get("id"),
            cost=(resp.get("output") or {}).get("cost") if isinstance(resp.get("output"), dict) else None)
    wav_b64 = base64.b64encode(voice_wav.read_bytes()).decode("ascii")

    async def dub(name: str, size: tuple[int, int]) -> None:
        # The Hub release (skyreelsV3_v0.7_blackwell) only does image -> talking video: it animates
        # the clip's start image (cropped to the clip's size) on the Minimax voice.
        raw = OUT / f"{name}_dub_raw.mp4"
        if not raw.exists():
            t0 = time.monotonic()
            image = OUT / "work" / f"{name}_start.jpg"
            image.parent.mkdir(parents=True, exist_ok=True)
            w, h = size
            ffmpeg("-i", str(START_IMAGE), "-vf", f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h}",
                   "-q:v", "2", str(image))
            payload = {"prompt": DUB_PROMPT, "image_base64": base64.b64encode(image.read_bytes()).decode("ascii"),
                       "wav_base64": wav_b64, "width": w, "height": h}
            job = await client.run(DUB_ENDPOINT, payload)
            print(f"{name} : job {job}", flush=True)
            resp = await client.wait(DUB_ENDPOINT, job, timeout_s=3600)
            raw.write_bytes(base64.b64decode(resp["output"]["video"]))
            log(solution="dub", step="infinitetalk", clip=name, job=job, wall_s=round(time.monotonic() - t0, 1),
                execution_ms=resp.get("executionTime"), delay_ms=resp.get("delayTime"))

    # Sequential: one worker at most on the endpoint, and the first job pays the cold start.
    for name, size in CLIPS.items():
        await dub(name, size)
    for name in CLIPS:
        dest = OUT / f"{name}_dub.mp4"
        if dest.exists():
            continue
        bg = await asyncio.to_thread(background, name)
        mix = OUT / "work" / f"{name}_dub_mix.wav"
        ffmpeg("-i", str(voice_wav), "-i", str(bg), "-filter_complex",
               "[0:a]aformat=channel_layouts=stereo[v];[v][1:a]amix=inputs=2:duration=first:normalize=0[m]",
               "-map", "[m]", "-ar", "44100", str(mix))
        mux(OUT / f"{name}_dub_raw.mp4", mix, dest)
        log(solution="dub", step="mix", clip=name)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    part = sys.argv[1] if len(sys.argv) > 1 else ""
    if part == "vc":
        run_vc()
    elif part == "dub":
        asyncio.run(run_dub())
    else:
        sys.exit(__doc__)
