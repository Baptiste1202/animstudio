"""Image benchmark of the local models: real scenes, same references and prompt as the app.

For each scene, every model gets what the app would send it (references picked for its own limit,
prompt built by the app), at the "hd" size. The scene's current image (made with Nano Banana Pro,
the quality to match) is shown first. Models run one after the other (all images of a model, then
the next one), so each model is loaded once: the first image of a model includes its loading time.

Nothing is added to the projects: images, contact sheets and timings go to output/bancs-essai/images/.
Results are saved after each image (results.json) and those not re-run are kept, so a stopped run loses
nothing and the contact sheets compare every model benched so far. Free (local ComfyUI). Usage:
  python scripts/bench_images.py [--models flux3_klein_local,qwen_edit_selfhosted] [--seeds 11,22]
                                 [--dev-scenes 1]   # FLUX.2 dev is slow: only on the first N scenes
                                 [--scenes df81_s06]   # only these scenes
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import threading
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from animstudio.api.scene_images import _assets
from animstudio.context import build_context
from animstudio.pipeline.scene_images import SCENE_QUALITIES, build_prompt, pick_references
from animstudio.providers.registry import ProviderRegistry

SCENES = [  # (project, scene order starting at 1, what it tests)
    ("prj_4374cadd4d", 1, "E2 s1 Léna seule"),
    ("prj_4374cadd4d", 3, "E2 s3 Macron seul"),
    ("prj_4374cadd4d", 7, "E2 s7 la Cliente + Léna"),
    ("prj_17930bdf81", 6, "E1 s6 Le Pen + Bardella"),
]
# Settings to compare that are not (yet) in config.yaml: name -> (provider, changed parameters)
VARIANTS = {
    "flux3_full": ("flux3_klein_local", {"unet": "flux3-image-klein-bf16.safetensors", "clip": "qwen3vl_4b_bf16.safetensors",
                                         "max_refs": 10, "max_mp": 2.1}),
    "flux3_full_pe": ("flux3_klein_local", {"unet": "flux3-image-klein-bf16.safetensors",
                                            "clip": "qwen3vl_4b_bf16.safetensors", "max_refs": 10, "max_mp": 2.1,
                                            "upsampler": "qwen3.5_9b_flux3_prompt_upsampler_int8_convrot.safetensors"}),
    "flux3_lora_1000": ("flux3_klein_local", {"loras": [{"name": "Léna", "file": "lena_flux3_v1_000001000.safetensors"}]}),
    "flux3_lora_1500": ("flux3_klein_local", {"loras": [{"name": "Léna", "file": "lena_flux3_v1_000001500.safetensors"}]}),
    "flux3_lora_2000": ("flux3_klein_local", {"loras": [{"name": "Léna", "file": "lena_flux3_v1.safetensors"}]}),
    "qwen21": ("qwen21_local", {}),
    "qwen21_pe": ("qwen21_local", {"enhancer": "qwen3.5_9b_qwen_image_2.1_pe_i2i.int8_convrot.safetensors"}),
}
OUT = Path(__file__).resolve().parents[1] / "output" / "bancs-essai" / "images"


class GpuWatch:
    """Peak VRAM (nvidia-smi) and RAM (/proc/meminfo) while a generation runs."""

    def __init__(self):
        self.vram = self.ram = 0
        self._stop = threading.Event()

    def _loop(self):
        while not self._stop.is_set():
            try:
                out = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                     capture_output=True, text=True, timeout=5).stdout
                self.vram = max(self.vram, int(out.split()[0]))
                info = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
                used = int(info["MemTotal"].split()[0]) - int(info["MemAvailable"].split()[0])
                self.ram = max(self.ram, used // 1024)
            except Exception:  # noqa: BLE001 - measurement only
                pass
            self._stop.wait(0.5)

    def __enter__(self):
        self._t = threading.Thread(target=self._loop, daemon=True)
        self._t.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()
        self._t.join()


def sheet(row: list[tuple[str, Path]], title: str, dest: Path, height: int = 640) -> None:
    """One row of labelled images, same height."""
    imgs = []
    for label, path in row:
        im = Image.open(path).convert("RGB")
        im = im.resize((round(im.width * height / im.height), height))
        canvas = Image.new("RGB", (im.width, height + 56), (24, 24, 28))
        canvas.paste(im, (0, 56))
        ImageDraw.Draw(canvas).text((8, 8), label, fill=(240, 240, 240), font=_font(18))
        imgs.append(canvas)
    w = sum(i.width for i in imgs) + 8 * (len(imgs) - 1)
    out = Image.new("RGB", (w, height + 56 + 40), (16, 16, 18))
    ImageDraw.Draw(out).text((8, 8), title, fill=(255, 255, 255), font=_font(22))
    x = 0
    for i in imgs:
        out.paste(i, (x, 40))
        x += i.width + 8
    out.save(dest, quality=88)


def _font(size: int):
    for f in ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/TTF/DejaVuSans.ttf"):
        if Path(f).is_file():
            return ImageFont.truetype(f, size)
    return ImageFont.load_default()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="qwen_edit_selfhosted,flux3_klein_draft,flux3_klein_local")
    ap.add_argument("--seeds", default="11,22")
    ap.add_argument("--dev-scenes", type=int, default=1)
    ap.add_argument("--scenes", default="")
    args = ap.parse_args()
    models, seeds = args.models.split(","), [int(s) for s in args.seeds.split(",")]

    c = build_context()
    cfg = c.cfg.model_copy(update={"mock": False})
    image = dict(cfg.providers["image"])
    for name, (base, params) in VARIANTS.items():
        image[name] = image[base].model_copy(update={"hidden": False, "params": {**image[base].params, **params}})
    cfg = cfg.model_copy(update={"providers": {**cfg.providers, "image": image}})
    reg = ProviderRegistry(cfg, c.storage, None)
    size = SCENE_QUALITIES["hd"][1]
    OUT.mkdir(parents=True, exist_ok=True)

    jobs = []   # (scene key, label, project, scene, assets)
    for pid, order, label in SCENES:
        project = c.repo.get_project(pid)
        scene = next(s for s in project.scenes if s.order == order - 1)
        jobs.append((f"{pid[-4:]}_s{order:02d}", label, project, scene, _assets(c, project)))

    saved = OUT / "results.json"
    old = json.loads(saved.read_text(encoding="utf-8")) if saved.is_file() else []
    results: list[dict] = old
    only = set(filter(None, args.scenes.split(",")))
    for model in models:
        reason = reg.unavailable_reason("image", model)
        if reason:
            print(f"!! {model} : {reason}")
            continue
        provider = reg.get("image", model)
        model_seeds = seeds[:1] if model == "flux2_local" else seeds
        model_jobs = jobs[: args.dev_scenes] if model == "flux2_local" else jobs
        first = True
        for key, label, project, scene, assets in model_jobs:
            if only and key not in only:
                continue
            refs = pick_references(project, scene, assets, image[model].params.get("max_refs", 10))
            prompt = build_prompt(project, scene, assets, refs)
            for seed in model_seeds:
                dest = f"tmp/bench_images/{key}_{model}_{seed}.png"
                t0 = time.monotonic()
                with GpuWatch() as w:
                    res = asyncio.run(provider.generate(prompt, dest, references=refs.keys, size=size, seed=seed))
                wall = round(time.monotonic() - t0, 1)
                out = OUT / f"{key}_{model}_{seed}.png"
                out.write_bytes(c.storage.read_bytes(res.key))
                c.storage.delete(res.key)
                r = {"scene": key, "label": label, "model": model, "seed": seed, "wall_s": wall, "first": first,
                     "refs": len(refs.keys), "size": res.meta.get("size"), "vram_peak_mib": w.vram,
                     "ram_peak_mib": w.ram, "file": str(out), "rewritten_prompt": res.meta.get("rewritten_prompt", "")}
                results = [o for o in results if (o["model"], o["scene"], o["seed"]) != (model, key, seed)] + [r]
                saved.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
                print(json.dumps(r, ensure_ascii=False), flush=True)
                first = False

    for key, label, project, scene, _ in jobs:
        row = [("Nano Banana Pro (référence)", c.storage.path(scene.image_path))] if scene.image_path else []
        row += [(f"{r['model'].replace('_selfhosted', '').replace('_local', '')} seed {r['seed']} · {r['wall_s']} s",
                 Path(r["file"])) for r in results if r["scene"] == key]
        sheet(row, label, OUT / f"planche_{key}.jpg")
    print("BENCH DONE", OUT)


if __name__ == "__main__":
    main()
