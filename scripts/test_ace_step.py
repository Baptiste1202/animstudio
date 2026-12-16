"""Test bench: music and songs for a whole episode with ACE-Step 1.5 (in ComfyUI, model ace_step_1.5_turbo_aio).

16 Dec 2026, the author's question: one audio track for the whole episode (a music bed, or a song the episode is
animated on) instead of lines said one by one, which sound cut up. Each job waits its turn on the GPU queue.

    python scripts/test_ace_step.py jobs.json out_dir

jobs.json: [{"name": "lit_baroque", "tags": "...", "lyrics": "[Instrumental]", "seconds": 45, "bpm": 110,
             "keyscale": "D major", "language": "fr", "seed": 1}, ...]
"""

from __future__ import annotations

import asyncio
import json
import shutil
import sys
import time
import urllib.request
from pathlib import Path

from animstudio.context import build_context
from animstudio.core import gpu_queue
from animstudio.core.config import load_config
from animstudio.providers.local_comfy import free_comfyui, unload_ollama

COMFY_OUT = Path.home() / "ComfyUI" / "output"


def graph(job: dict, prefix: str) -> dict:
    seed = int(job.get("seed", 1))
    return {
        "97": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "ace_step_1.5_turbo_aio.safetensors"}},
        "78": {"class_type": "ModelSamplingAuraFlow", "inputs": {"model": ["97", 0], "shift": 3}},
        "94": {"class_type": "TextEncodeAceStepAudio1.5", "inputs": {
            "clip": ["97", 1], "tags": job["tags"], "lyrics": job.get("lyrics", "[Instrumental]"), "seed": seed,
            "bpm": int(job.get("bpm", 110)), "duration": float(job["seconds"]), "timesignature": str(job.get("time", "4")),
            "language": job.get("language", "fr"), "keyscale": job.get("keyscale", "C major"),
            "generate_audio_codes": True, "cfg_scale": 2.0, "temperature": 0.85, "top_p": 0.9, "top_k": 0, "min_p": 0.0}},
        "47": {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["94", 0]}},
        "98": {"class_type": "EmptyAceStep1.5LatentAudio", "inputs": {"seconds": float(job["seconds"]), "batch_size": 1}},
        "3": {"class_type": "KSampler", "inputs": {"model": ["78", 0], "positive": ["94", 0], "negative": ["47", 0],
                                                    "latent_image": ["98", 0], "seed": seed, "steps": 8, "cfg": 1.0,
                                                    "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "18": {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["3", 0], "vae": ["97", 2]}},
        "106": {"class_type": "SaveAudio", "inputs": {"audio": ["18", 0], "filename_prefix": prefix}},
    }


def post(url: str, data: dict) -> dict:
    req = urllib.request.Request(url, json.dumps(data).encode(), {"Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


def run(url: str, job: dict, out_dir: Path) -> Path:
    prefix = f"animstudio/ace/{job['name']}"
    pid = post(f"{url}/prompt", {"prompt": graph(job, prefix)})["prompt_id"]
    while True:
        hist = json.loads(urllib.request.urlopen(f"{url}/history/{pid}", timeout=60).read())
        if pid in hist:
            status = hist[pid].get("status", {})
            if status.get("status_str") == "error":
                raise RuntimeError(json.dumps(status)[:600])
            files = [f for node in hist[pid]["outputs"].values() for f in node.get("audio", [])]
            if files:
                f = files[0]
                src = COMFY_OUT / f["subfolder"] / f["filename"]
                dst = out_dir / f"{job['name']}{src.suffix}"
                shutil.copy(src, dst)
                return dst
        time.sleep(2)


def main() -> None:
    jobs, out_dir = json.loads(Path(sys.argv[1]).read_text()), Path(sys.argv[2])
    out_dir.mkdir(parents=True, exist_ok=True)
    c = build_context(load_config())               # also points the GPU queue at the app's storage
    for job in jobs:
        with gpu_queue.gpu_job(f"Essai musique : {job['name']}"):
            free_comfyui(c.cfg.comfyui.url, need_gb=12, wait_s=60)
            asyncio.run(unload_ollama(c.cfg.llm.ollama_url))
            t = time.time()
            dst = run(c.cfg.comfyui.url, job, out_dir)
        print(f"{job['name']} : {dst} ({time.time() - t:.0f} s)", flush=True)


if __name__ == "__main__":
    main()
