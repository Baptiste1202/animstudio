"""LTX-2.5 with an imposed voice: the clip is generated around a voice we provide (Minimax converted
to Léna), instead of LTX inventing its own. The voice is encoded by LTX's audio VAE and frozen with
a zero noise mask in both stages, so only the image is generated, lips following the voice.

Output: output/bancs-essai/voix-ltx/ltx_voix_imposee_<voice>_<res>.mp4 (our voice track muxed back on top,
so the sound is bit-exact the clean voice, not the VAE round trip).
Usage: python scripts/test_ltx_voix_imposee.py <voice> [480p|720p] [seed]
"""

from __future__ import annotations

import asyncio
import base64
import json
import subprocess
import sys
import time
from pathlib import Path

from animstudio.core.config import load_config, secret
from animstudio.providers import comfy_graphs as cg
from animstudio.providers.runpod_client import RunpodClient

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output" / "bancs-essai" / "voix-ltx"
VOICES = OUT / "voix-minimax"
START_IMAGE = ROOT / "storage" / "projects" / "prj_4374cadd4d" / "scenes" / "scn_1f75ccc8c4" / "image_v1.png"
ENDPOINT = "k2cdl7lkmglt7r"           # animstudio-comfyui
SIZES = {"480p": (480, 832), "720p": (704, 1280)}
USD_PER_GPU_HOUR = 1.89
PROMPT = (
    "A young baker woman in a white linen cap stands in her dark bakery at night, holding a candle. She looks at "
    "the camera with a warm, tired, wry smile and speaks calmly in French, her lips moving precisely with the "
    "words: \"En 1789, on appelait ça la Grande Peur. Aujourd'hui, on appelle ça… lundi.\" Then she shrugs "
    "softly. Her face stays relaxed and natural, soft warm candlelight. The camera stays at medium distance with "
    "a very slow push-in. Painterly 3D animation with hand-painted textures, stable brushstrokes."
)


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-y", "-v", "error", *args], check=True)


def graph(image: str, audio: str, seconds: float, width: int, height: int, seed: int, prefix: str) -> dict:
    g = cg.ltx25_i2v(image, PROMPT, seconds, width, height, seed, prefix)
    # Our voice replaces the empty audio latent, frozen (noise mask 0) in both stages.
    g["50"] = {"class_type": "LoadAudio", "inputs": {"audio": audio}}
    g["51"] = {"class_type": "LTXVAudioVAEEncode", "inputs": {"audio": ["50", 0], "audio_vae": ["3", 0]}}
    g["52"] = {"class_type": "SolidMask", "inputs": {"value": 0.0, "width": 1, "height": 1}}
    g["53"] = {"class_type": "SetLatentNoiseMask", "inputs": {"samples": ["51", 0], "mask": ["52", 0]}}
    del g["22"]
    g["23"]["inputs"]["audio_latent"] = ["53", 0]
    g["33"]["inputs"]["audio_latent"] = ["53", 0]
    return g


async def main(voice: str, res: str, seed: int) -> None:
    src = VOICES / f"{voice}.wav"
    if not src.exists():
        sys.exit(f"voix introuvable : {src}")
    width, height = SIZES[res]
    seconds = round(float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                          "csv=p=0", str(src)], capture_output=True, text=True).stdout), 3)
    frames = cg.ltx_frames(seconds)
    if frames / cg.LTX_FPS < seconds:
        frames += 8
    clip_s = frames / cg.LTX_FPS
    work = OUT / "work"
    work.mkdir(parents=True, exist_ok=True)
    # The voice padded with silence to the exact clip length; the start image as a JPEG.
    wav = work / f"imposee_{voice}.wav"
    ffmpeg("-i", str(src), "-af", f"apad,atrim=0:{clip_s:.4f}", "-ac", "2", "-ar", "44100", str(wav))
    jpg = work / "imposee_start.jpg"
    ffmpeg("-i", str(START_IMAGE), "-vf", "scale=-2:1536", "-q:v", "2", str(jpg))

    tag = f"{voice}_{res}_{seed}"
    g = graph(f"anim_{tag}.jpg", f"anim_{tag}.wav", clip_s, width, height, seed, f"animstudio/imposee_{tag}")
    files = [{"name": f"anim_{tag}.jpg", "image": base64.b64encode(jpg.read_bytes()).decode("ascii")},
             {"name": f"anim_{tag}.wav", "image": base64.b64encode(wav.read_bytes()).decode("ascii")}]
    cfg = load_config(ROOT)
    rp = RunpodClient(secret(cfg, "RUNPOD_API_KEY"), cfg.runpod.api_base, poll_interval_s=3)
    t0 = time.monotonic()
    job = await rp.run(ENDPOINT, {"workflow": g, "images": files})
    print(f"job {job} ({frames} images, {clip_s:.3f} s, {res})", flush=True)
    resp = await rp.wait(ENDPOINT, job, timeout_s=1800)
    entries = [e for e in resp["output"].get("images", []) if str(e.get("filename", "")).endswith(".mp4")]
    if not entries:
        sys.exit(f"pas de vidéo dans la réponse : {json.dumps(resp['output'])[:500]}")
    raw = work / f"imposee_{tag}_raw.mp4"
    raw.write_bytes(base64.b64decode(entries[0]["data"]))
    dest = OUT / f"ltx_voix_imposee_{tag}.mp4"
    ffmpeg("-i", str(raw), "-i", str(src), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
           str(dest))
    gpu_s = (resp.get("executionTime", 0)) / 1000
    line = {"step": "ltx_voix_imposee", "voice": voice, "res": res, "seed": seed, "job": job,
            "wall_s": round(time.monotonic() - t0, 1), "execution_s": gpu_s, "delay_s": resp.get("delayTime", 0) / 1000,
            "cost_usd_execution": round(gpu_s / 3600 * USD_PER_GPU_HOUR, 4)}
    with (OUT / "timings.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(line, ensure_ascii=False) + "\n")
    print(line)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "480p",
                     int(sys.argv[3]) if len(sys.argv) > 3 else 1234))
