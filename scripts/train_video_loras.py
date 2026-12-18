"""The characters' video LoRAs in one command (18 Dec 2026): captions, configs, then each training in turn, each one
holding the card in the app's GPU queue (the app's images and videos wait for it, and it waits for them).

  .venv/bin/python scripts/train_video_loras.py                      # everyone with enough clips
  .venv/bin/python scripts/train_video_loras.py --only marine-lepen,jordan-bardella

Nothing heavy beside it (tests, Whisper, clips being cut): it takes 24 GB of the 30 GB of RAM. Outside VS Code, which
the kernel closes with it when the RAM runs out: systemd-run --user --unit=lora-video --working-directory=$PWD <command>

Each training: ~/ai-toolkit/config/video/<slug>_video_ltx25_v1.yaml (Léna's v1 settings, 1000 to 2000 steps after the number of clips), a RAM
watchdog, the final LoRA copied to ~/ComfyUI/models/loras/. Log: output/lora/entrainement.log."""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import json
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(REPO / "scripts"))
import lora_video_data as data                      # noqa: E402
from animstudio.core import gpu_queue               # noqa: E402

TOOLKIT = Path.home() / "ai-toolkit"
LORAS = Path.home() / "ComfyUI/models/loras"
LOG = REPO / "output/lora/entrainement.log"
MIN_CLIPS = 8                                       # fewer: not worth a night (Léna's v1 had 26)


def log(*a) -> None:
    line = time.strftime("%d/%m %H:%M:%S ") + " ".join(map(str, a))
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def free_card(keep_llm: bool = False) -> None:
    """Nothing left on the card: the LLM unloaded (unless it is the next to work), ComfyUI's models freed."""
    try:
        if keep_llm:
            raise OSError
        for m in json.load(urllib.request.urlopen(f"{data.OLLAMA}/api/ps", timeout=10)).get("models", []):
            urllib.request.urlopen(urllib.request.Request(f"{data.OLLAMA}/api/generate", method="POST",
                                   data=json.dumps({"model": m["name"], "keep_alive": 0}).encode()), timeout=60)
    except OSError:
        pass
    try:
        urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:8188/free", method="POST",
                               data=b'{"unload_models":true,"free_memory":true}',
                               headers={"Content-Type": "application/json"}), timeout=30)
    except OSError:
        pass
    if not keep_llm:        # /free leaves ComfyUI 5 GB of RAM: a training needs 24 of the 30 (killed on 18 Dec 2026)
        subprocess.run(["systemctl", "--user", "restart", "comfyui.service"], check=False)
    time.sleep(15)
    used = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader"],
                          capture_output=True, text=True).stdout.strip()
    log("carte libérée :", used)


def train(p: data.Person) -> bool:
    cfg = data.make_config(p)
    name = cfg.stem
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTORCH_CUDA_ALLOC_CONF": "expandable_segments:True",
           "MODELS_PATH": str(Path.home() / "ComfyUI/models")}
    with (REPO / f"output/lora/train_{name}.log").open("a") as out:
        proc = subprocess.Popen([str(TOOLKIT / ".venv/bin/python"), "run_nomove.py", str(cfg)], cwd=TOOLKIT,
                                stdout=out, stderr=subprocess.STDOUT, env=env)
        while proc.poll() is None:                  # RAM watchdog (30 GB on the tower)
            avail = int(next(l for l in open("/proc/meminfo") if l.startswith("MemAvailable")).split()[1]) // 1024
            if avail < 800:
                log(f"{p.slug}: mémoire vive trop basse ({avail} Mo), entraînement arrêté")
                proc.kill()
            time.sleep(3)
    final = TOOLKIT / f"output/{name}/{name}.safetensors"
    if proc.returncode == 0 and final.is_file():
        shutil.copy(final, LORAS / final.name)
        log(f"{p.slug}: LoRA prête -> {LORAS / final.name}")
        return True
    log(f"{p.slug}: échec (code {proc.returncode}) ; points de sauvegarde tous les 250 pas dans {final.parent}")
    return False


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default="", help="slugs separated by commas (everyone by default)")
    a = ap.parse_args()
    LOG.parent.mkdir(parents=True, exist_ok=True)
    gpu_queue.configure(REPO / "storage")
    order = a.only.split(",") if a.only else [p.slug for p in data.PEOPLE]     # in the order asked
    people = sorted((p for p in data.PEOPLE if p.slug in order), key=lambda p: order.index(p.slug))
    ready = []
    for p in people:
        n = len(list(data.dataset(p).glob("*.mp4")))
        if n < MIN_CLIPS:
            log(f"{p.slug}: {n} extraits seulement (au moins {MIN_CLIPS}), pas d'entraînement")
        else:
            ready.append(p)
    if not ready:
        return
    with gpu_queue.gpu_job("LoRA vidéo : légendes des extraits"):
        free_card(keep_llm=True)                    # the image models out, or Gemma runs on the processor
        for p in ready:
            data.make_captions(p)
            log(f"{p.slug}: légendes écrites")
    for p in ready:
        with gpu_queue.gpu_job(f"LoRA vidéo : entraînement {p.name}"):
            free_card()
            log(f"{p.slug}: entraînement ({len(list(data.dataset(p).glob('*.mp4')))} extraits, {data.steps(p)} pas)")
            for attempt in range(3):            # the card overflows by a few MB now and then: what is cached stays
                if train(p):
                    break
                free_card()


if __name__ == "__main__":
    main()
