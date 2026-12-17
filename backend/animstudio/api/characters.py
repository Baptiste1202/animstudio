"""Character library: browse, create, edit, duplicate, delete, add images, and redraw a
character in a series style (source images + style board -> final image)."""

from __future__ import annotations

import asyncio
import json
import subprocess
from datetime import datetime
from pathlib import PurePosixPath
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core import gpu_queue
from animstudio.core.budget import BudgetCheck, ConfirmationRequired
from animstudio.core.catalog import CatalogError, load_styles
from animstudio.core.schemas import Voice, VoiceSample, voice_sample
from animstudio.pipeline import clip_check
from animstudio.pipeline.character_sheet import MAX_SUBJECT_REFS, VIEWS, build_prompt, pick_references
from animstudio.production.voices import production_running, run_worker
from animstudio.providers import specs
from animstudio.providers.local_comfy import free_comfyui, unload_ollama
from animstudio.providers.registry import ProviderRegistry

router = APIRouter(prefix="/api/characters", tags=["characters"])

MAX_UPLOAD_MB = 15
SHEET_PROVIDER = ("image", "qwen_edit_selfhosted")   # local ComfyUI, free


def _out(c: AppContext, char) -> dict:
    data = char.model_dump(mode="json")
    data["image_urls"] = [f"/media/{c.library.image_key(char.slug, n)}" for n in char.reference_images]
    data["source_urls"] = [f"/media/{c.library.image_key(char.slug, n)}" for n in char.source_images]
    data["wardrobe_urls"] = [{s: [f"/media/{c.library.image_key(char.slug, n)}" for n in ns] for s, ns in o.images.items()}
                             for o in char.wardrobe]
    data["style"] = c.library.active_style()
    return data


QUALITIES = {"2k": ("2K (2560×1440)", (2560, 1440)), "4k": ("4K (3840×2160)", (3840, 2160))}


def _edit_models(c: AppContext, qualities: dict = QUALITIES) -> list[dict]:
    """Image models able to redraw from references, with their price for each quality."""
    reg = c.providers
    out = []
    for pid, pcfg in c.cfg.providers.get("image", {}).items():
        if pcfg.kind not in specs.IMAGE_EDIT_KINDS or pcfg.hidden:
            continue
        provider = reg.get("image", pid) if c.cfg.mock or not reg.unavailable_reason("image", pid) else None
        reason = None if provider else reg.unavailable_reason("image", pid)
        prices = {q: (provider.estimate_cost(1, size) if provider else 0.0) for q, (_, size) in qualities.items()}
        out.append({"id": pid, "label": pcfg.label, "note": pcfg.note, "available": provider is not None,
                    "reason": reason, "estimate_usd": prices})
    return out


@router.get("/sheet-views")
def sheet_views(c: AppContext = Depends(ctx)):
    """What the "redraw in a style" panel offers: views, models, qualities and prices."""
    models = _edit_models(c)
    default = next((m for m in models if m["id"] == SHEET_PROVIDER[1]), models[0] if models else None)
    return {
        "views": [{"id": k, "label": v.label} for k, v in VIEWS.items()],
        "models": models,
        "qualities": [{"id": q, "label": label} for q, (label, _) in QUALITIES.items()],
        "default_model": default["id"] if default else None,
        "estimate_usd": default["estimate_usd"]["2k"] if default else 0.0,
        "mock": c.cfg.mock,
    }


class StyleChoice(BaseModel):
    style_id: str


@router.get("/style")
def library_style(c: AppContext = Depends(ctx)):
    """The style the characters are shown and used in, and how many have final images in each style."""
    chars = c.library.list()
    active = c.library.active_style()
    counts = {s.id: sum(1 for ch in chars if (ch.reference_images if s.id == active else ch.style_images.get(s.id)))
              for s in load_styles(c.root)}
    return {"style": active, "with_images": counts, "characters": len(chars)}


@router.put("/style")
def set_library_style(body: StyleChoice, c: AppContext = Depends(ctx)):
    """Switch every character to another style (their images of the other styles are kept aside).
    Projects keep the character versions they already use; new projects take this style."""
    if body.style_id not in {s.id for s in load_styles(c.root)}:
        raise CatalogError(f"style inconnu : {body.style_id}")
    c.library.set_style(body.style_id)
    return library_style(c)


@router.get("")
def list_characters(c: AppContext = Depends(ctx)):
    return [_out(c, ch) for ch in c.library.list()]


@router.get("/{slug}")
def get_character(slug: str, c: AppContext = Depends(ctx)):
    return _out(c, c.library.get(slug))


class CharacterCreate(BaseModel):
    name: str
    description: str = ""
    outfit: str = ""
    colors: list[str] = []
    personality: str = ""
    cult: list[str] = []
    voice: Voice | None = None
    tags: list[str] = []
    source: str = "generated"


@router.post("")
def create_character(body: CharacterCreate, c: AppContext = Depends(ctx)):
    fields = body.model_dump(exclude={"name", "voice"})
    if body.voice:
        fields["voice"] = body.voice
    return _out(c, c.library.create(body.name.strip() or "Sans nom", **fields))


@router.put("/{slug}")
def update_character(slug: str, changes: dict, c: AppContext = Depends(ctx)):
    return _out(c, c.library.update(slug, changes))


class Duplicate(BaseModel):
    name: str | None = None


@router.post("/{slug}/duplicate")
def duplicate_character(slug: str, body: Duplicate, c: AppContext = Depends(ctx)):
    return _out(c, c.library.duplicate(slug, body.name))


@router.delete("/{slug}")
def delete_character(slug: str, c: AppContext = Depends(ctx)):
    c.library.delete(slug)
    return {"deleted": slug}


@router.post("/{slug}/images")
async def upload_images(slug: str, files: list[UploadFile] = File(...),
                        role: str = Query("final", pattern="^(final|source)$"), style: str | None = Query(None),
                        c: AppContext = Depends(ctx)):
    """role=final: images already in the series style (used as is in scenes), or in `style` (kept aside for the
    projects of that style when it is not the series style); role=source: photos or other styles, only used to
    generate final images."""
    batch = []
    for f in files:
        data = await f.read()
        if len(data) > MAX_UPLOAD_MB * 1_000_000:
            raise ValueError(f"{f.filename} dépasse {MAX_UPLOAD_MB} Mo")
        batch.append((f.filename or "image.png", data))
    return _out(c, c.library.add_images(slug, batch, role, style=style))


@router.put("/{slug}/images/{name}/first")
def make_first(slug: str, name: str, c: AppContext = Depends(ctx)):
    return _out(c, c.library.make_first(slug, name))


@router.delete("/{slug}/images/{name}")
def delete_image(slug: str, name: str, c: AppContext = Depends(ctx)):
    return _out(c, c.library.remove_image(slug, name))


class Stylize(BaseModel):
    style_id: str
    view: str = "turnaround"
    provider_id: str = SHEET_PROVIDER[1]
    quality: str = "2k"
    confirmed: bool = False


@router.post("/{slug}/stylize")
async def stylize(slug: str, body: Stylize, c: AppContext = Depends(ctx)):
    """Generate one final image of the character in a style (one image of the chosen model)."""
    char = c.library.get(slug)
    if body.view not in VIEWS:
        raise CatalogError(f"vue inconnue : {body.view}")
    style = next((s for s in load_styles(c.root) if s.id == body.style_id), None)
    if style is None:
        raise CatalogError(f"style inconnu : {body.style_id}")
    keys = {n: c.library.image_key(slug, n) for n in [*char.reference_images, *char.source_images]}
    subject, style_refs = pick_references(char, keys, c.boards.keys(style.id))
    if not subject and body.view != "portrait":       # no image yet: the portrait first, from the description
        raise CatalogError("ce personnage n'a pas encore d'image : commence par le portrait (dessiné d'après sa "
                           "description), il servira ensuite de référence aux autres vues")
    if not subject and not char.description.strip():
        raise CatalogError("ajoute une image ou décris le personnage (champ description) avant de le dessiner")

    if body.quality not in QUALITIES:
        raise CatalogError(f"qualité inconnue : {body.quality}")
    pcfg = c.cfg.provider("image", body.provider_id)
    if pcfg.kind not in specs.IMAGE_EDIT_KINDS:
        raise CatalogError(f"{pcfg.label} ne sait pas redessiner à partir d'images")
    size = QUALITIES[body.quality][1]
    provider = c.providers.get("image", body.provider_id)
    estimate = provider.estimate_cost(1, size)
    if estimate > c.cfg.budget.confirm_above_usd and not body.confirmed:
        raise ConfirmationRequired(BudgetCheck(estimate, 0, 0, True, False,
                                               f"Cette image coûte environ {estimate:.2f} $."))
    prompt = build_prompt(char, style, body.view, len(subject), len(style_refs))
    async with gpu_queue.gpu_job_async(f"{char.name} · {VIEWS[body.view].label.split(' (')[0]} · {style.name}"):
        res = await provider.generate(prompt, f"tmp/stylize/{uuid4().hex}.png", references=subject + style_refs,
                                      size=size, negative_prompt=style.negative, style=style.id)
    ProviderRegistry.record(c.costs, res, "image:character_sheet",
                            note=f"{char.name} · {VIEWS[body.view].label} · {style.id} · {pcfg.label} {body.quality}")
    suffix = PurePosixPath(res.key).suffix
    char = c.library.add_images(slug, [(f"{body.view}{suffix}", c.storage.read_bytes(res.key))], "final",
                                style=style.id)
    c.storage.delete(res.key)
    return {"character": _out(c, char), "cost_usd": res.cost_usd, "mock": c.cfg.mock, "prompt": prompt,
            "references": {"subject": len(subject), "style": len(style_refs)}, "model": pcfg.label,
            "quality": body.quality}


OUTFIT_MODEL = "flux3_klein_local"     # local, free; the scenes' model, the most faithful to the faces
OUTFIT_SIZE = (1024, 1536)


class OutfitDraw(BaseModel):
    style_id: str


@router.post("/{slug}/wardrobe/{index}/draw")
async def draw_outfit(slug: str, index: int, body: OutfitDraw, c: AppContext = Depends(ctx)):
    """The character wearing one of their costumes (full length), drawn from their own images in the style: it
    goes first among their references in the shots that give them this costume."""
    char = c.library.get(slug)
    if not 0 <= index < len(char.wardrobe):
        raise CatalogError("tenue inconnue")
    item = char.wardrobe[index]
    if not item.description.strip():
        raise CatalogError("décris d'abord la tenue")
    style = next((s for s in load_styles(c.root) if s.id == body.style_id), None)
    if style is None:
        raise CatalogError(f"style inconnu : {body.style_id}")
    names = char.style_images.get(style.id) or (char.reference_images if c.library.active_style() == style.id else [])
    if not names:
        raise CatalogError(f"{char.name} n'a pas encore d'image dans le style « {style.name} » : ajoute ses photos "
                           "ou dessine sa fiche d'abord")
    subject = [c.library.image_key(slug, n) for n in names[:MAX_SUBJECT_REFS]]
    prompt = build_prompt(char.model_copy(update={"outfit": item.description.strip()}), style, "costume",
                          len(subject), 0)
    provider = c.providers.get("image", OUTFIT_MODEL)
    async with gpu_queue.gpu_job_async(f"{char.name} · tenue « {item.name} » · {style.name}"):
        res = await provider.generate(prompt, f"tmp/stylize/{uuid4().hex}.png", references=subject, size=OUTFIT_SIZE,
                                      negative_prompt=style.negative, style=style.id)
    ProviderRegistry.record(c.costs, res, "image:outfit", note=f"{char.name} · {item.name} · {style.id}")
    char = c.library.add_outfit_image(slug, item.name, f"tenue{PurePosixPath(res.key).suffix}",
                                      c.storage.read_bytes(res.key), style.id)
    c.storage.delete(res.key)
    return _out(c, char)


# --- voice samples: what the episode voices are cloned from (Qwen3-TTS) --------------------------------------

def _sample_key(slug: str, stem: str) -> str:
    return f"library/characters/{slug}/voice/{stem}_{uuid4().hex[:6]}.wav"


@router.post("/{slug}/voice-samples")
async def add_voice_sample(slug: str, file: UploadFile = File(...), text: str = Form(...), emotions: str = Form(""),
                           source: str = Form(""), c: AppContext = Depends(ctx)):
    """A recording of the character's voice (5 to 20 s, one voice, no music) and its exact words. emotions: the
    lines' emotions it serves (angry, happy…, comma separated); none: the default sample."""
    char = c.library.get(slug)
    data = await file.read()
    if len(data) > MAX_UPLOAD_MB * 1_000_000:
        raise CatalogError(f"{file.filename} dépasse {MAX_UPLOAD_MB} Mo")
    if not text.strip():
        raise CatalogError("écris les mots exacts de l'extrait : la voix est clonée à partir d'eux")
    key = _sample_key(slug, PurePosixPath(file.filename or "voix").stem[:40] or "voix")
    raw = c.storage.path(key).with_suffix(".upload")
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_bytes(data)
    try:                                            # any audio or video file: mono wav, 24 kHz
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-vn", "-ac", "1", "-ar", "24000",
                        str(c.storage.path(key))], check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        raise CatalogError(f"fichier audio illisible : {e.stderr.decode()[-200:]}") from None
    finally:
        raw.unlink(missing_ok=True)
    heard = (await asyncio.to_thread(clip_check.transcribe, [c.storage.path(key)]))[0]
    extra = clip_check.extra_lead(text, heard)
    if extra:
        c.storage.path(key).unlink(missing_ok=True)
        raise CatalogError(f"l'extrait commence par « {extra} », absent de son texte : le clone le prendrait pour "
                           "sa façon de commencer et le dirait avant chaque réplique. Coupe-le dans le son, ou "
                           "ajoute-le au texte.")
    sample = VoiceSample(audio=key, text=text.strip(), source=source.strip(),
                         emotions=[x.strip() for x in emotions.split(",") if x.strip()])
    voice = char.voice.model_copy(update={"samples": [*char.voice.samples, sample]})
    return _out(c, c.library.update(slug, {"voice": voice.model_dump()}))


@router.delete("/{slug}/voice-samples/{index}")
def remove_voice_sample(slug: str, index: int, c: AppContext = Depends(ctx)):
    char = c.library.get(slug)
    if not 0 <= index < len(char.voice.samples):
        raise CatalogError("extrait de voix inconnu")
    samples = [s for i, s in enumerate(char.voice.samples) if i != index]
    return _out(c, c.library.update(slug, {"voice": {**char.voice.model_dump(), "samples": [s.model_dump() for s in samples]}}))


@router.post("/{slug}/voice-candidates")
async def propose_voice(slug: str, file: UploadFile = File(...), text: str = Form(...), source: str = Form(""),
                        say: str = Form(...), c: AppContext = Depends(ctx)):
    """A recording proposed as the character's voice without replacing it: the clone says `say` with it, and
    both wait among the tries as a candidate (listen, then "Garder cette voix" makes it the default sample)."""
    if c.cfg.mock:
        raise CatalogError("mode simulation : la voix serait dite par le vrai modèle de la tour")
    c.library.get(slug)
    data = await file.read()
    if len(data) > MAX_UPLOAD_MB * 1_000_000:
        raise CatalogError(f"{file.filename} dépasse {MAX_UPLOAD_MB} Mo")
    if not text.strip() or not say.strip():
        raise CatalogError("écris les mots exacts de l'extrait et la phrase à lui faire dire")
    folder = _tries_dir(c, slug)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"extrait_{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:4]}"
    raw, ref = folder / f"{stem}.upload", folder / f"{stem}_ref.wav"
    raw.write_bytes(data)
    try:                                            # same level as the episodes' samples: mono 24 kHz, -20 LUFS
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-vn", "-ac", "1", "-ar", "24000",
                        "-af", "loudnorm=I=-20:TP=-2", str(ref)], check=True, capture_output=True)
    except subprocess.CalledProcessError as e:
        raise CatalogError(f"fichier audio illisible : {e.stderr.decode()[-200:]}") from None
    finally:
        raw.unlink(missing_ok=True)
    job = {"takes": [{"text": say.strip(), "sample": str(ref), "sample_text": text.strip(), "seed": 1,
                      "out": str(folder / f"{stem}.wav")}]}
    try:
        await _run_voices(c, job, folder / f"{stem}_job.json")
    except CatalogError:
        ref.unlink(missing_ok=True)
        raise
    base = f"library/characters/{slug}/voice/essais"
    _save_try(c, slug, stem, {"audio": f"{base}/{stem}.wav", "text": say.strip(), "emotion": "",
                              "sample": f"{base}/{stem}_ref.wav",
                              "label": f"Extrait : {source.strip() or file.filename}",
                              "adopt": {"audio": f"{base}/{stem}_ref.wav", "text": text.strip(),
                                        "source": source.strip() or (file.filename or "")}})
    return _tries(c, slug)


class VoiceDesign(BaseModel):
    instruct: str                   # the voice, described (English works best): "nasal, high-energy male voice…"
    text: str                       # what the invented voice says: it becomes the sample's words
    apply: bool = False             # False: a candidate among the tries, kept with "Garder cette voix"


@router.post("/{slug}/voice-design")
async def design_voice(slug: str, body: VoiceDesign, c: AppContext = Depends(ctx)):
    """A voice invented from its description (Qwen3-TTS VoiceDesign, about a minute), for a character with no
    real recording. It is first a candidate among the tries (listen, then "Garder cette voix"); apply=True makes
    it the default sample at once."""
    if c.cfg.mock:
        raise CatalogError("mode simulation : la voix serait inventée par le vrai modèle de la tour")
    c.library.get(slug)
    if not body.instruct.strip() or not body.text.strip():
        raise CatalogError("décris la voix et écris la phrase qu'elle doit dire")
    folder = _tries_dir(c, slug)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"inventee_{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:4]}"
    job = {"design": [{"text": body.text.strip(), "instruct": body.instruct.strip(), "seed": 1,
                       "out": str(folder / f"{stem}.wav")}]}
    await _run_voices(c, job, folder / f"{stem}_job.json")
    key = f"library/characters/{slug}/voice/essais/{stem}.wav"
    _save_try(c, slug, stem, {"audio": key, "text": body.text.strip(), "emotion": "", "sample": "",
                              "label": f"Voix inventée : {body.instruct.strip()}",
                              "adopt": {"audio": key, "text": body.text.strip(),
                                        "source": f"voix inventée (Qwen3-TTS VoiceDesign) : {body.instruct.strip()}"}})
    if body.apply:
        return _out(c, _adopt(c, slug, stem))
    return _tries(c, slug)


# --- trying a voice: a sentence said with the clone, as in an episode ---------------------------------------

MAX_TRIES = 12           # plain tries kept; candidates stay until one is adopted or removed


def _tries_dir(c: AppContext, slug: str):
    return c.storage.path(f"library/characters/{slug}/voice/essais")


def _tries(c: AppContext, slug: str) -> list[dict]:
    """The last tries, newest first: {audio, text, emotion, sample, at}."""
    folder = _tries_dir(c, slug)
    files = [f for f in folder.glob("*.json") if not f.name.endswith("_job.json")] if folder.is_dir() else []
    out = [t for t in (json.loads(f.read_text("utf-8")) for f in files) if "at" in t]   # not a running try
    return sorted(out, key=lambda t: t["at"], reverse=True)


@router.get("/{slug}/voice-tries")
def voice_tries(slug: str, c: AppContext = Depends(ctx)):
    c.library.get(slug)
    return _tries(c, slug)


class VoiceTry(BaseModel):
    text: str
    emotion: str = "neutral"


@router.post("/{slug}/voice-tries")
async def try_voice(slug: str, body: VoiceTry, c: AppContext = Depends(ctx)):
    """The sentence said by Qwen3-TTS with the character's sample for that emotion (the same cloning as the
    episodes' voices, one take, on the tower's GPU). The last MAX_TRIES are kept to listen again."""
    if c.cfg.mock:
        raise CatalogError("mode simulation : la voix serait dite par le vrai modèle de la tour")
    char = c.library.get(slug)
    sample = voice_sample(char.voice, body.emotion)
    if sample is None:
        raise CatalogError("ce personnage n'a pas encore de voix de référence")
    if not body.text.strip():
        raise CatalogError("écris la phrase à faire dire")
    folder = _tries_dir(c, slug)
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"essai_{datetime.now():%Y%m%d_%H%M%S}_{uuid4().hex[:4]}"
    job = {"takes": [{"text": body.text.strip(), "sample": str(c.storage.path(sample.audio)), "sample_text": sample.text,
                      "seed": 1, "out": str(folder / f"{stem}.wav")}]}
    await _run_voices(c, job, folder / f"{stem}_job.json")
    _save_try(c, slug, stem, {"audio": f"library/characters/{slug}/voice/essais/{stem}.wav", "text": body.text.strip(),
                              "emotion": body.emotion, "sample": sample.audio})
    plain = [x for x in _tries(c, slug) if not x.get("adopt")]
    for old in plain[MAX_TRIES:]:                      # the oldest plain tries go
        _remove_try(c, slug, old)
    return _tries(c, slug)


async def _run_voices(c: AppContext, job: dict, job_file) -> None:
    """Qwen3-TTS on the GPU, or on the processor while an episode production holds it (a few times slower)."""
    if production_running(c.cfg.output_dir):
        job["device"] = "cpu"

    def free_gpu() -> None:                     # in the worker thread, once the GPU queue gives us the card
        free_comfyui(c.cfg.comfyui.url, need_gb=8, wait_s=60)
        asyncio.run(unload_ollama(c.cfg.llm.ollama_url))
    try:
        await asyncio.to_thread(run_worker, job, job_file, free_gpu)
    except RuntimeError as e:
        raise CatalogError(str(e)) from None
    finally:
        job_file.unlink(missing_ok=True)


def _save_try(c: AppContext, slug: str, stem: str, info: dict) -> None:
    info["at"] = datetime.now().isoformat(timespec="seconds")
    (_tries_dir(c, slug) / f"{stem}.json").write_text(json.dumps(info, ensure_ascii=False), "utf-8")


def _remove_try(c: AppContext, slug: str, info: dict) -> None:
    stem = PurePosixPath(info["audio"]).stem
    c.storage.path(info["audio"]).unlink(missing_ok=True)
    adopt = info.get("adopt", {}).get("audio")
    if adopt and adopt != info["audio"]:
        c.storage.path(adopt).unlink(missing_ok=True)
    (_tries_dir(c, slug) / f"{stem}.json").unlink(missing_ok=True)


def _find_try(c: AppContext, slug: str, stem: str) -> dict:
    info = next((x for x in _tries(c, slug) if PurePosixPath(x["audio"]).stem == stem), None)
    if info is None:
        raise CatalogError(f"essai introuvable : {stem}")
    return info


def _adopt(c: AppContext, slug: str, stem: str):
    """The candidate's reference becomes the character's default sample (the tagged ones, angry…, stay)."""
    info = _find_try(c, slug, stem)
    adopt = info.get("adopt")
    if not adopt:
        raise CatalogError("cet essai n'est pas une voix candidate")
    key = _sample_key(slug, "voix")
    c.storage.path(key).parent.mkdir(parents=True, exist_ok=True)
    c.storage.path(key).write_bytes(c.storage.path(adopt["audio"]).read_bytes())
    char = c.library.get(slug)
    sample = VoiceSample(audio=key, text=adopt["text"], source=adopt.get("source", info.get("label", "")))
    others = [s for s in char.voice.samples if s.emotions]
    voice = char.voice.model_copy(update={"samples": [sample, *others], "heard": key})   # chosen by ear
    for t in _tries(c, slug):                          # the app shows which candidate is the voice now
        if t.get("adopt"):
            stem_t = PurePosixPath(t["audio"]).stem
            t["kept"] = stem_t == stem
            (_tries_dir(c, slug) / f"{stem_t}.json").write_text(json.dumps(t, ensure_ascii=False), "utf-8")
    return c.library.update(slug, {"voice": voice.model_dump()})


@router.post("/{slug}/voice-heard")
def voice_heard(slug: str, c: AppContext = Depends(ctx)):
    """The author listened to the character's default voice and keeps it: productions may make clips with it."""
    char = c.library.get(slug)
    default = voice_sample(char.voice, None)
    if default is None:
        raise CatalogError("ce personnage n'a pas encore de voix")
    return _out(c, c.library.update(slug, {"voice": {**char.voice.model_dump(), "heard": default.audio}}))


@router.post("/{slug}/voice-tries/{stem}/adopt")
def adopt_voice(slug: str, stem: str, c: AppContext = Depends(ctx)):
    """Keep this candidate voice: it becomes the default sample of the character's lines."""
    return _out(c, _adopt(c, slug, stem))


@router.delete("/{slug}/voice-tries/{stem}")
def remove_voice_try(slug: str, stem: str, c: AppContext = Depends(ctx)):
    _remove_try(c, slug, _find_try(c, slug, stem))
    return _tries(c, slug)
