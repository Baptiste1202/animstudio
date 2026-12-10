"""Voice benchmark (P1): one 5 s talking shot, same character, same line, several methods.

  B  fixed TTS voice (Minimax) + InfiniteTalk image -> talking video (public endpoint)
  C  Seedance 1.5 Pro with native audio (voice + sound effects generated with the video)

Shared inputs: a character sheet (Seedream T2I) saved in the library, and the start image
of the shot (Seedream Edit, with the sheet as reference). Each step is skipped when its
output already exists (use --redo <step> to regenerate). Costs go to the cost log of the
project "Banc d'essai voix"; results are copied to output/bancs-essai/voix/.

Paid: run only with --yes, after reading the estimate it prints.
Usage: python scripts/bench_voice.py --variants B,C [--yes] [--redo sheet,scene,voice,B,C]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import sys
import time

from animstudio.core.config import load_config, secret
from animstudio.core.costs import CostLog
from animstudio.core.db import make_engine, make_session_factory
from animstudio.core.library import CharacterLibrary, CharacterNotFound
from animstudio.core.repository import Repository
from animstudio.core.schemas import Project, ProjectSettings, Voice, slugify
from animstudio.core.storage import LocalStorage
from animstudio.providers.base import VideoRequest
from animstudio.providers.registry import ProviderRegistry

PROJECT_TITLE = "Banc d'essai voix"
STYLE = ("painterly stylized illustration, hand-painted textures, strong ink outlines, dramatic warm rim lighting, "
         "visible brush strokes")
NEGATIVE = "photorealistic, 3D render, flat vector, blurry, text, watermark, extra fingers, deformed hands"

CHARACTER = dict(
    name="Margot",
    description=("Femme d'une trentaine d'années, robuste et vive, taches de rousseur, yeux verts perçants, "
                 "épais cheveux auburn relevés en chignon lâche sous une coiffe de lin blanc où est épinglée "
                 "une cocarde tricolore, fine cicatrice au sourcil gauche, avant-bras farinés."),
    outfit=("Corsage brun lacé sur une chemise écrue aux manches retroussées, jupe rayée rouge brique et crème, "
            "grand tablier blanc taché de farine, sabots de bois ; souvent une pelle à pain en bois à la main."),
    colors=["#F2E8D5", "#A63A2B", "#2B3A67", "#6B4226", "#C9772B"],
    personality=("Boulangère du faubourg Saint-Antoine en 1789. Généreuse, gouailleuse et courageuse : elle "
                 "nourrit le quartier et tient tête aux accapareurs de blé. Héroïne du peuple malgré elle."),
    voice=Voice(provider="minimax", voice_id="Wise_Woman", emotion="neutral",
                notes="Voix de femme de 30 ans, chaude, forte, un peu rauque, accent populaire parisien."),
    tags=["1789", "révolution", "boulangère", "héroïne"],
)

SHEET_PROMPT = (
    "Character design turnaround sheet of one woman, three views side by side on a plain light grey background: "
    "front view, side profile view, full body view. Margot, a 1789 Parisian baker woman in her thirties, sturdy "
    "and lively, freckles, piercing green eyes, thick auburn hair in a loose bun under a white linen cap with a "
    "pinned blue-white-red tricolour cockade, thin scar on the left eyebrow, flour-dusted forearms. Brown laced "
    "bodice over an off-white shirt with rolled-up sleeves, striped brick-red and cream skirt, large white apron "
    "dusted with flour, wooden clogs, holding a long wooden bread peel. Same face, same outfit and same colors in "
    "every view, neutral standing pose, even lighting. " + STYLE + ". No text, no labels."
)
SCENE_PROMPT = (
    "Use the woman from the reference sheet: same face, freckles, auburn hair, white cap with the tricolour "
    "cockade, same outfit and colors. Vertical 9:16 medium close-up shot. Inside her small Paris bakery in 1789 "
    "at dawn, she stands behind a flour-covered wooden counter with round country loaves, facing the camera, chin "
    "raised, proud and defiant half-smile, one hand resting on a round loaf. Warm glow of the bread oven behind "
    "her, flour dust floating in the light beams, old stone walls, wicker baskets. " + STYLE + ". No text."
)
LINE = "Tant que j'aurai du levain, personne dans ce quartier n'aura faim !"
TALK_PROMPT = ("A proud baker woman speaks to the camera with a defiant half-smile, natural head movements, "
               "expressive eyebrows, flour dust floating in the warm light, fixed camera, painterly animation")
SEEDANCE_PROMPT = (
    "Medium close-up, fixed camera. The baker woman looks straight into the camera, slaps the round loaf on the "
    "counter and says in French, with the strong, warm, slightly husky voice of a 30-year-old Parisian working "
    f'woman: "{LINE}" A puff of flour rises from the counter. Sound: the thud of the loaf, the crackle of the oven '
    "fire. No background music. Painterly animation, hand-painted textures preserved."
)

SHEET_SIZE = (1536, 864)
SCENE_SIZE = (720, 1280)


def build():
    cfg = load_config()
    cfg = cfg.model_copy(update={"mock": False})          # in memory only: settings.json is untouched
    key = secret(cfg, "RUNPOD_API_KEY")
    if not key:
        sys.exit("RUNPOD_API_KEY absente du fichier env")
    storage = LocalStorage(cfg.storage_dir)
    sessions = make_session_factory(make_engine(cfg.storage_dir / "animstudio.db"))
    return cfg, storage, Repository(sessions), CharacterLibrary(storage), CostLog(sessions), \
        ProviderRegistry(cfg, storage, key)


def get_project(repo: Repository) -> Project:
    slug = slugify(PROJECT_TITLE)
    for p in repo.list_projects():
        if p.slug == slug:
            return p
    return repo.save_project(Project(slug=slug, title=PROJECT_TITLE, style="peinture_arcane",
                                     settings=ProjectSettings(rhythm="equilibre", tone="aventure")))


def get_character(library: CharacterLibrary):
    try:
        return library.get("margot")
    except CharacterNotFound:
        return library.create(**CHARACTER)


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variants", default="B,C")
    ap.add_argument("--redo", default="")
    ap.add_argument("--yes", action="store_true", help="dépenser pour de vrai")
    args = ap.parse_args()
    variants = {v.strip().upper() for v in args.variants.split(",") if v.strip()}
    redo = {r.strip() for r in args.redo.split(",") if r.strip()}

    cfg, storage, repo, library, costs, reg = build()
    project = get_project(repo)
    char = get_character(library)
    base = f"projects/{project.id}/bench"
    manifest_key = f"{base}/bench.json"
    manifest = json.loads(storage.read_bytes(manifest_key)) if storage.exists(manifest_key) else {}

    sheet_p, edit_p = reg.get("image", "seedream_t2i"), reg.get("image", "seedream_edit")
    tts, talk, seedance = reg.get("tts", "minimax"), reg.get("lipsync", "infinitetalk_public"), \
        reg.get("video", "seedance15_pro")

    def todo(step: str) -> bool:
        return step in redo or step not in manifest

    need_sheet = todo("sheet") and (not char.reference_images or "sheet" in redo)
    estimate = {
        "sheet": sheet_p.estimate_cost(1, SHEET_SIZE) if need_sheet else 0,
        "scene": edit_p.estimate_cost(1, SCENE_SIZE) if todo("scene") else 0,
        "voice": tts.estimate_cost(LINE) if "B" in variants and todo("voice") else 0,
        "B": talk.estimate_cost(5, "480p") if "B" in variants and todo("B") else 0,
        "C": seedance.estimate_cost(VideoRequest(prompt="", image="", duration_s=5)) if "C" in variants and todo("C") else 0,
    }
    total = sum(estimate.values())
    print("Estimation :", ", ".join(f"{k} {v:.3f} $" for k, v in estimate.items() if v), f"→ total {total:.3f} $")
    if not args.yes:
        print("Rien n'a été lancé. Relance avec --yes pour dépenser.")
        return 0

    async def step(name: str, coro, cost_step: str):
        t0 = time.monotonic()
        res = await coro
        reg.record(costs, res, cost_step, project.id, note=f"banc d'essai voix : {name}")
        manifest[name] = {"key": res.key, "usd": res.cost_usd, "estimated": res.estimated,
                          "seconds": round(time.monotonic() - t0, 1), "request_id": res.request_id}
        storage.write_bytes(manifest_key, json.dumps(manifest, indent=2, ensure_ascii=False).encode())
        print(f"✓ {name} : {res.cost_usd:.3f} $ {'(estimé)' if res.estimated else ''} en {manifest[name]['seconds']} s → {res.key}")
        return res

    # 1. character sheet (kept in the library: it becomes the reference for every episode)
    if need_sheet:
        res = await step("sheet", sheet_p.generate(SHEET_PROMPT, f"{base}/sheet.png", size=SHEET_SIZE,
                                                    negative_prompt=NEGATIVE), "image:character_sheet")
        char = library.add_image(char.slug, "sheet" + storage.path(res.key).suffix, storage.read_bytes(res.key))
    sheet_key = library.image_key(char.slug, char.reference_images[0])

    # 2. start image of the shot
    if todo("scene"):
        await step("scene", edit_p.generate(SCENE_PROMPT, f"{base}/scene_start.png", references=[sheet_key],
                                            size=SCENE_SIZE), "image:scene")
    scene_key = manifest["scene"]["key"]

    # 3. variants: B (voice then InfiniteTalk) and C (Seedance) run in parallel
    async def variant_b():
        if todo("voice"):
            await step("voice", tts.synthesize(LINE, char.voice.model_dump(), f"{base}/voice.wav"), "tts")
        if todo("B"):
            await step("B", talk.lipsync(scene_key, manifest["voice"]["key"], TALK_PROMPT,
                                         f"{base}/B_infinitetalk.mp4", "480p"), "lipsync")

    async def variant_c():
        if todo("C"):
            req = VideoRequest(prompt=SEEDANCE_PROMPT, image=scene_key, duration_s=5, resolution="480p",
                               generate_audio=True, camera_fixed=True)
            await step("C", seedance.generate(req, f"{base}/C_seedance_native.mp4"), "video")

    jobs = ([variant_b()] if "B" in variants else []) + ([variant_c()] if "C" in variants else [])
    results = await asyncio.gather(*jobs, return_exceptions=True)
    failed = [r for r in results if isinstance(r, Exception)]
    for e in failed:
        print(f"✗ {e}")

    # copy for easy viewing
    out = cfg.output_dir / "bancs-essai" / "voix"
    out.mkdir(parents=True, exist_ok=True)
    for name, item in manifest.items():
        src = storage.path(item["key"])
        if src.exists():
            shutil.copyfile(src, out / f"{name}{src.suffix}")
    spent = sum(i["usd"] for i in manifest.values())
    print(f"Dépensé sur ce banc d'essai : {spent:.3f} $ · fichiers dans {out}")
    return 1 if failed else 0


if __name__ == "__main__":
    for s in (sys.stdout, sys.stderr):
        s.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(asyncio.run(main()))
