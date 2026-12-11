"""Character library: browse, create, edit, duplicate, delete, add images, and redraw a
character in a series style (source images + style board -> final image)."""

from __future__ import annotations

from pathlib import PurePosixPath
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core.budget import BudgetCheck, ConfirmationRequired
from animstudio.core.catalog import CatalogError, load_styles
from animstudio.core.schemas import Voice
from animstudio.pipeline.character_sheet import VIEWS, build_prompt, pick_references
from animstudio.providers import specs
from animstudio.providers.registry import ProviderRegistry

router = APIRouter(prefix="/api/characters", tags=["characters"])

MAX_UPLOAD_MB = 15
SHEET_PROVIDER = ("image", "qwen_edit_selfhosted")   # local ComfyUI, free


def _out(c: AppContext, char) -> dict:
    data = char.model_dump(mode="json")
    data["image_urls"] = [f"/media/{c.library.image_key(char.slug, n)}" for n in char.reference_images]
    data["source_urls"] = [f"/media/{c.library.image_key(char.slug, n)}" for n in char.source_images]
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
                        role: str = Query("final", pattern="^(final|source)$"), c: AppContext = Depends(ctx)):
    """role=final: images already in the series style (used as is in scenes);
    role=source: photos or other styles, only used to generate final images."""
    batch = []
    for f in files:
        data = await f.read()
        if len(data) > MAX_UPLOAD_MB * 1_000_000:
            raise ValueError(f"{f.filename} dépasse {MAX_UPLOAD_MB} Mo")
        batch.append((f.filename or "image.png", data))
    return _out(c, c.library.add_images(slug, batch, role))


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
    if not subject:
        raise CatalogError("ajoute d'abord au moins une image (de référence ou finale) à ce personnage")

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
