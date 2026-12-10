"""Test of a character's LTX-2.5 video LoRA: the same start images (drawn by FLUX 3 klein) animated with and
without the LoRA, same seed and prompt, then the face measured against the character's photos.

Usage: python scripts/test_lora_video.py <out_dir> [images] [videos] [report]
  (t2v_* clips: no start image, text only: the purest test of the LoRA)
  images  draws the new Klein start images (wide shot from behind, profile) into <out_dir>/depart/
  videos  runs every LTX variant of PLAN into <out_dir>/clips/ (skips the clips already there)
  report  face similarity per clip, a frame grid and a side-by-side video per start image

Written for Léna's first video LoRA (10 Dec 2026, lena_video_ltx25_v1, trained on the dev model). The project
files are not changed: images are drawn under storage/tmp/ then copied out.
"""

from __future__ import annotations

import asyncio
import base64
import json
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from animstudio.api.scene_images import _prompt_and_refs, fix_faces  # noqa: E402
from animstudio.context import build_context  # noqa: E402
from animstudio.core.storage import compact_image  # noqa: E402
from animstudio.providers import comfy_graphs as cg  # noqa: E402
from animstudio.providers.local_comfy import LocalComfyClient  # noqa: E402

PROJECT, SCENE = "prj_0deb0c64d2", "scn_51e573f086"      # episode 4, scene 1: Léna alone in her bakery
KLEIN = "flux3_klein_local"
LORA = "lena_video_ltx25_v1"
SEED, SECONDS, W, H = 1234, 5.0, 704, 1280
EP4 = "storage/projects/prj_0deb0c64d2/scenes"

# New start images: shots where the start frame does not give LTX the face (back turned, profile, small),
# so the face it draws while she turns comes from the model, or from the LoRA.
NEW_IMAGES = {
    "k1_dos": "Medium-wide shot of the bakery: Léna stands near the bread oven, seen from behind in three-quarter back "
              "view, her face turned away toward the oven, her long hair down her back, visible from head to knees.",
    "k2_profil": "Medium shot, strict side view: Léna in profile behind the counter, kneading dough with floured "
                 "hands, looking down at the dough, her face seen only in profile.",
}

STARTS = {
    "e1_selfie": (f"{EP4}/scn_51e573f086/image_v2.png",
                  "Léna, a young woman with long dark brown hair and ice-blue eyes, in a 1789 bakery, films herself "
                  "like a selfie. She bursts out laughing, turns her head to look over her shoulder at the oven behind "
                  "her, then turns back to the lens and winks. Handheld phone camera, natural light."),
    "e2_objet": (f"{EP4}/scn_1d41a54f65/image_v2.png",
                 "Léna, a young woman with long dark brown hair and ice-blue eyes, lowers the small wooden oven model "
                 "out of frame, turns her head away to glance at the bakery behind her, then turns back toward the "
                 "camera with a big smile and talks to the lens. Handheld phone camera, natural light."),
    "k1_dos": (None,
               "Léna, a young woman with long dark brown hair and ice-blue eyes, turns around, notices the camera, "
               "smiles and walks toward it across the bakery until she is framed from the waist up, then talks to "
               "the lens. Static camera, natural light."),
    "k2_profil": (None,
                  "Léna, a young woman with long dark brown hair and ice-blue eyes, stops kneading, looks up, turns "
                  "her head toward the camera, laughs and talks to the lens while brushing flour off her hands. "
                  "Static camera, natural light."),
}

# Text to video, no start image at all: only the LoRA can give LTX Léna's face (the purest test of it).
T2V = {
    "t2v_selfie": "Léna, a woman, with long dark brown hair and ice-blue eyes, in a white linen blouse and a laced brown "
                  "bodice, films herself selfie-style in a rustic 1789 bakery with stone walls and wooden beams. She "
                  "laughs, turns her head toward the bread oven, then back to the lens and talks to the camera. "
                  "Photorealistic, handheld phone camera, natural light.",
    "t2v_four": "Léna, a woman, with long dark brown hair and ice-blue eyes, in a white linen blouse and a laced brown "
                "bodice, pulls a loaf out of a stone bread oven with a wooden peel in a 1789 bakery, turns around toward "
                "the camera and smiles. Medium shot, photorealistic, static camera, warm firelight.",
}
STARTS.update({k: (None, v) for k, v in T2V.items()})

# (start, variant name, full recipe, LoRA file or None, strength)
FINAL = f"{LORA}.safetensors"
PLAN = [
    *[(s, v, False, lora, k) for s in T2V for v, lora, k in (("sans", None, 0), ("lora_1.0", FINAL, 1.0))],
    *[(s, v, False, lora, k) for s in ("k1_dos", "k2_profil", "e1_selfie", "e2_objet")
      for v, lora, k in (("sans", None, 0), ("lora_1.0", FINAL, 1.0), ("lora_0.6", FINAL, 0.6))],
    *[(s, f"complet_{v}", True, lora, k) for s in ("k1_dos", "k2_profil")
      for v, lora, k in (("sans", None, 0), ("lora_1.0", FINAL, 1.0))],
    *[("k1_dos", f"pas{n}_1.0", False, f"{LORA}_{n:09d}.safetensors", 1.0) for n in (500, 1000, 1500)],
]


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True)


def start_image(out: Path, start: str) -> Path:
    src = STARTS[start][0]
    return ROOT / src if src else out / "depart" / f"{start}.png"


async def images(out: Path) -> None:
    c = build_context()
    project = c.repo.get_project(PROJECT)
    base = c.repo.get_scene(SCENE)
    (out / "depart").mkdir(parents=True, exist_ok=True)
    provider = c.providers.get("image", KLEIN)
    for name, shot in NEW_IMAGES.items():
        dest = out / "depart" / f"{name}.png"
        if dest.is_file():
            continue
        scene = base.model_copy(update={"image_prompt": shot})
        assets, refs, prompt, drawn = _prompt_and_refs(c, project, scene, KLEIN, "start")
        key = f"tmp/lora_video_test/{name}.png"
        res = await provider.generate(prompt, key, references=refs.keys, size=(W, H), seed=SEED,
                                      negative_prompt=assets.style.negative, style=assets.style.id)
        fixed = await fix_faces(c, KLEIN, assets, drawn.characters, res.key)
        shutil.copyfile(c.storage.path(res.key), dest)
        (out / "depart" / f"{name}.txt").write_text(prompt + (f"\n\nvisages retouchés : {fixed}" if fixed else ""))
        print(f"image {name}: {res.seconds} s", flush=True)


def with_lora(g: dict, full: bool, lora: str, strength: float) -> dict:
    """LoRA on every transformer of the graph: the distilled one (stage 2, and stage 1 when not full) and the
    dev one of the full recipe (stage 1)."""
    g["70"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["1", 0], "lora_name": lora,
                                                               "strength_model": strength}}
    for guider in ("25", "35"):
        if g[guider]["inputs"]["model"] == ["1", 0]:
            g[guider]["inputs"]["model"] = ["70", 0]
    if full:
        g["71"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": ["60", 0], "lora_name": lora,
                                                                   "strength_model": strength}}
        g["61"]["inputs"]["model"] = ["71", 0]
    return g


async def videos(out: Path) -> None:
    c = build_context()
    client = LocalComfyClient(c.cfg.comfyui.url, ollama_url=c.cfg.llm.ollama_url)
    clips = out / "clips"
    clips.mkdir(parents=True, exist_ok=True)
    log = out / "clips" / "temps.json"
    times = json.loads(log.read_text()) if log.is_file() else {}
    for start, variant, full, lora, strength in PLAN:
        dest = clips / f"{start}__{variant}.mp4"
        if dest.is_file():
            continue
        tag = f"loratest_{start}"
        g = cg.ltx25_i2v(f"{tag}.jpg", STARTS[start][1], SECONDS, W, H, SEED, f"animstudio/{tag}_{variant}")
        files = []
        if start in T2V:                    # no start image: the empty latent is sampled as is
            for k in ("10", "11", "12", "21", "32"):
                del g[k]
            g["23"]["inputs"]["video_latent"], g["33"]["inputs"]["video_latent"] = ["20", 0], ["31", 0]
        else:
            jpg = out / "tmp" / f"{start}.jpg"
            jpg.parent.mkdir(exist_ok=True)
            compact_image(start_image(out, start), jpg, 1920)
            files = [{"name": f"{tag}.jpg", "image": base64.b64encode(jpg.read_bytes()).decode()}]
        if full:
            cg.ltx25_full(g)
        if lora:
            with_lora(g, full, lora, strength)
        t0 = asyncio.get_running_loop().time()
        try:
            resp = await client.run_and_wait(None, {"workflow": g, "images": files}, timeout_s=5400 if full else 1800)
        except Exception as e:  # noqa: BLE001 - one failed variant must not stop the night's test
            print(f"{start} {variant}: ÉCHEC {e}", flush=True)
            times[f"{start}__{variant}"] = f"échec : {str(e)[:300]}"
            log.write_text(json.dumps(times, ensure_ascii=False, indent=1))
            continue
        mp4 = next(e for e in resp["output"]["images"] if e["filename"].endswith(".mp4"))
        dest.write_bytes(base64.b64decode(mp4["data"]))
        times[f"{start}__{variant}"] = round(asyncio.get_running_loop().time() - t0)
        log.write_text(json.dumps(times, ensure_ascii=False, indent=1))
        print(f"{start} {variant}: {times[f'{start}__{variant}']} s", flush=True)


def report(out: Path) -> None:
    clips = sorted((out / "clips").glob("*.mp4"))
    p = subprocess.run([sys.executable, str(ROOT / "scripts/face_similarity.py"), *map(str, clips)],
                       capture_output=True, text=True)
    (out / "ressemblance.txt").write_text(p.stdout + p.stderr)
    print(p.stdout, p.stderr)
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    grids = out / "comparaisons"
    grids.mkdir(exist_ok=True)
    for start in STARTS:
        order = [v for s, v, *_ in PLAN if s == start]
        mine = sorted((x for x in clips if x.name.startswith(start + "__")),
                      key=lambda x: order.index(x.stem.split("__")[1]) if x.stem.split("__")[1] in order else 99)
        if not mine:
            continue
        # one column per variant, labelled: a side-by-side video and a grid of 4 moments
        cols = [(x, x.stem.split("__")[1]) for x in mine]
        n = len(cols)
        inputs = sum((["-i", str(x)] for x, _ in cols), [])
        chains = "".join(f"[{i}:v]scale=360:-2,drawtext=fontfile={font}:text='{lab}':x=10:y=10:fontsize=26:"
                         f"fontcolor=white:box=1:boxcolor=black@0.6[v{i}];" for i, (_, lab) in enumerate(cols))
        stack = "".join(f"[v{i}]" for i in range(n)) + f"hstack=inputs={n}[v]" if n > 1 else "[v0]null[v]"
        ffmpeg(*inputs, "-filter_complex", chains + stack, "-map", "[v]", "-c:v", "libx264", "-crf", "20",
               "-pix_fmt", "yuv420p", str(grids / f"{start}.mp4"))
        frames = grids / "tmp"
        frames.mkdir(exist_ok=True)
        rows = []
        for t in (0.5, 1.8, 3.2, 4.6):
            for i, (x, _) in enumerate(cols):
                ffmpeg("-ss", f"{t}", "-i", str(x), "-frames:v", "1", "-vf", "scale=300:-2", str(frames / f"{t}_{i}.png"))
            row = frames / f"row_{t}.png"
            ins = sum((["-i", str(frames / f"{t}_{i}.png")] for i in range(n)), [])
            ffmpeg(*ins, "-filter_complex", "".join(f"[{i}:v]" for i in range(n)) + f"hstack=inputs={n}"
                   if n > 1 else "null", str(row))
            rows.append(row)
        ins = sum((["-i", str(r)] for r in rows), [])
        head = grids / "tmp" / "head.png"
        ffmpeg("-f", "lavfi", "-i", f"color=c=black:s={300 * n}x40", "-frames:v", "1", "-vf",
               ",".join(f"drawtext=fontfile={font}:text='{lab}':x={300 * i + 8}:y=8:fontsize=22:fontcolor=white"
                        for i, (_, lab) in enumerate(cols)), str(head))
        ffmpeg("-i", str(head), *ins, "-filter_complex", "".join(f"[{i}:v]" for i in range(len(rows) + 1))
               + f"vstack=inputs={len(rows) + 1}", str(grids / f"{start}.jpg"))
        shutil.rmtree(frames)


if __name__ == "__main__":
    out = Path(sys.argv[1]).resolve()
    steps = sys.argv[2:] or ["images", "videos", "report"]
    if "images" in steps:
        asyncio.run(images(out))
    if "videos" in steps:
        asyncio.run(videos(out))
    if "report" in steps:
        report(out)
