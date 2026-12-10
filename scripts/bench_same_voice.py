"""Does Seedance 1.5 Pro keep the same voice from one clip to the next?

One start image of Léna (Seedream Edit with her final images as references), then three
clips with three different lines, the same voice description and the same seed. The audio
tracks are extracted so they can be compared by ear. Paid: run with --yes.
Usage: python scripts/bench_same_voice.py [--yes]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys

from animstudio.core.catalog import load_styles
from animstudio.providers.base import VideoRequest

sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
from bench_voice import build, get_project  # noqa: E402  (same setup as the first bench)

VOICE = ("the voice of a young French woman in her twenties, warm, bright and strong, Parisian working-class "
         "accent, speaking French clearly")
LINES = [
    "Du pain pour tout le monde, et pas seulement pour Versailles !",
    "Ils ont caché le blé ? Alors on ira le chercher nous-mêmes.",
    "Ce soir, le faubourg ne dormira pas le ventre vide.",
]
SEED = 1789
SCENE_SIZE = (1080, 1920)
SCENE_PROMPT = (
    "Use the woman from the reference images: same face, long black hair, grey-blue eyes, two beauty marks, "
    "white linen cap, brown laced bodice, ochre skirt, flour-dusted apron. Vertical 9:16 medium close-up. Inside "
    "her small Paris bakery in 1789 at dawn, she stands behind a flour-covered wooden counter with round loaves, "
    "facing the camera, determined look. Warm glow of the bread oven, flour dust in the light beams."
)


def clip_prompt(line: str) -> str:
    return (f"Medium close-up, fixed camera. The baker woman looks into the camera and says in French, with {VOICE}: "
            f'"{line}" Small natural gestures, flour dust floating. No background music.')


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    args = ap.parse_args()
    cfg, storage, repo, library, costs, reg = build()
    project = get_project(repo)
    lena = library.get("lena")
    style = next(s for s in load_styles(cfg.root) if s.id == "peinture_arcane")
    edit, seedance = reg.get("image", "seedream_edit"), reg.get("video", "seedance15_pro")
    base = f"projects/{project.id}/bench_voix_lena"
    req0 = VideoRequest(prompt="", image="", duration_s=5)
    est = edit.estimate_cost(1, SCENE_SIZE) + 3 * seedance.estimate_cost(req0)
    print(f"Estimation : {est:.3f} $ (1 image + 3 clips Seedance 480p de 5 s)")
    if not args.yes:
        print("Rien n'a été lancé. Relance avec --yes.")
        return 0

    refs = [library.image_key("lena", n) for n in lena.reference_images]
    img = await edit.generate(SCENE_PROMPT + " " + style.image_suffix, f"{base}/scene.png", references=refs,
                              size=SCENE_SIZE)
    reg.record(costs, img, "image:scene", project.id, note="même voix : image de Léna")
    print(f"✓ image : {img.cost_usd:.3f} $ → {img.key}")

    async def clip(i: int, line: str):
        req = VideoRequest(prompt=clip_prompt(line), image=img.key, duration_s=5, resolution="480p",
                           generate_audio=True, camera_fixed=True, seed=SEED)
        res = await seedance.generate(req, f"{base}/clip_{i}.mp4")
        reg.record(costs, res, "video", project.id, note=f"même voix : réplique {i}")
        print(f"✓ clip {i} : {res.cost_usd:.3f} $ → {res.key}")
        return res

    results = await asyncio.gather(*(clip(i, l) for i, l in enumerate(LINES, 1)), return_exceptions=True)
    out = cfg.output_dir / "bancs-essai" / "meme-voix"
    out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(storage.path(img.key), out / f"scene{storage.path(img.key).suffix}")
    total = img.cost_usd
    for i, r in enumerate(results, 1):
        if isinstance(r, Exception):
            print(f"✗ clip {i} : {r}")
            continue
        total += r.cost_usd
        src = storage.path(r.key)
        shutil.copyfile(src, out / f"clip_{i}.mp4")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vn", "-c:a", "libmp3lame", "-q:a", "2",
                        str(out / f"voix_{i}.mp3")], check=False)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), "-vn", "-c:a", "libmp3lame", "-q:a", "2",
                        str(storage.path(f"{base}/voix_{i}.mp3"))], check=False)
    (out / "repliques.json").write_text(json.dumps(LINES, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Dépensé : {total:.3f} $ · fichiers dans {out}")
    return 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(asyncio.run(main()))
