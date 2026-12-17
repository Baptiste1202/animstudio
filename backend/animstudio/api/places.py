"""Library of places (sets): create, edit, delete, add or remove reference images."""

from __future__ import annotations

from pathlib import PurePosixPath
from uuid import uuid4

from fastapi import APIRouter, Depends, File, UploadFile
from PIL import Image
from pydantic import BaseModel

from animstudio.api.characters import MAX_UPLOAD_MB
from animstudio.api.deps import ctx
from animstudio.api.scene_images import FINAL_MODEL
from animstudio.context import AppContext
from animstudio.core import gpu_queue
from animstudio.core.catalog import CatalogError, load_styles
from animstudio.core.schemas import PlaceView
from animstudio.providers.registry import ProviderRegistry

router = APIRouter(prefix="/api/places", tags=["places"])


def _out(c: AppContext, place) -> dict:
    data = place.model_dump(mode="json")
    data["image_urls"] = [f"/media/{c.places.image_key(place.slug, n)}" for n in place.images]
    return data


@router.get("")
def list_places(c: AppContext = Depends(ctx)):
    return [_out(c, p) for p in c.places.list()]


class PlaceCreate(BaseModel):
    name: str
    description: str = ""
    notes: str = ""
    tags: list[str] = []


@router.post("")
def create_place(body: PlaceCreate, c: AppContext = Depends(ctx)):
    return _out(c, c.places.create(body.name, description=body.description, notes=body.notes, tags=body.tags))


@router.put("/{slug}")
def update_place(slug: str, changes: dict, c: AppContext = Depends(ctx)):
    return _out(c, c.places.update(slug, changes))


@router.delete("/{slug}")
def delete_place(slug: str, c: AppContext = Depends(ctx)):
    c.places.delete(slug)
    return {"deleted": slug}


@router.post("/{slug}/images")
async def upload_images(slug: str, files: list[UploadFile] = File(...), c: AppContext = Depends(ctx)):
    batch = []
    for f in files:
        data = await f.read()
        if len(data) > MAX_UPLOAD_MB * 1_000_000:
            raise ValueError(f"{f.filename} dépasse {MAX_UPLOAD_MB} Mo")
        batch.append((f.filename or "image.png", data))
    return _out(c, c.places.add_images(slug, batch))


@router.put("/{slug}/views")
def set_views(slug: str, views: list[PlaceView], c: AppContext = Depends(ctx)):
    """Camera axes of the place, each with its plate per style (the whole list is replaced)."""
    return _out(c, c.places.set_views(slug, views))


@router.delete("/{slug}/images/{name}")
def delete_image(slug: str, name: str, c: AppContext = Depends(ctx)):
    return _out(c, c.places.remove_image(slug, name))


PLACE_SIZE = (1152, 2048)      # vertical, like the shots


class PlaceDraw(BaseModel):
    style_id: str


@router.post("/{slug}/draw")
async def draw_place(slug: str, body: PlaceDraw, c: AppContext = Depends(ctx)):
    """An image of the place drawn from its description, empty, in a style (17 Dec 2026: the sets of a clip through
    six eras, none photographed): a guide the shots of that place share."""
    place = c.places.get(slug)
    if not place.description.strip():
        raise CatalogError("décris d'abord le lieu (en anglais)")
    style = next((s for s in load_styles(c.root) if s.id == body.style_id), None)
    if style is None:
        raise CatalogError(f"style inconnu : {body.style_id}")
    prompt = (f"Vertical 9:16 establishing image of an empty set: {place.description.strip().rstrip('.')}. Nobody in "
              "it: no people, no characters, no animals. A wide view that shows the whole place, its materials, light "
              "and atmosphere. No text, no watermark. " + style.image_suffix.strip().rstrip(".") + ".")
    provider = c.providers.get("image", FINAL_MODEL)
    async with gpu_queue.gpu_job_async(f"Lieu {place.name} · {style.name}"):
        res = await provider.generate(prompt, f"tmp/plates/{uuid4().hex}.png", references=[], size=PLACE_SIZE,
                                      negative_prompt=style.negative, style=style.id)
    ProviderRegistry.record(c.costs, res, "image:place", note=f"{place.name} · {style.id}")
    data = c.storage.read_bytes(res.key)
    c.storage.delete(res.key)
    return _out(c, c.places.add_images(slug, [(f"lieu{PurePosixPath(res.key).suffix}", data)]))


PLATE_STYLE_REFS = 4             # style board images sent with the plate to redraw: the look, never their content


class PlateDraw(BaseModel):
    style_id: str
    source_style: str | None = None      # the plate redrawn (default: the first style this axis has a plate in)


def plate_prompt(view: PlaceView, style, n_style: int) -> str:
    look = (f" Images 2 to {n_style + 1} only show the drawing style to match: take nothing else from them, "
            "no person, no object, no furniture.") if n_style else ""
    # v1 asked for "the same time of day and light sources": the model kept the photo's flat light and only
    # outlined it. The room and the framing are kept; the light and the paint are the style's.
    return ("Repaint image 1 entirely in the target style below. It is an empty room seen from a fixed camera "
            f"position ({view.description}). Keep exactly the same room: the same layout, walls, openings, "
            "furniture and objects at the same places, the same camera position, height, angle and lens. Do not "
            "keep the photograph's flat light and textures: relight it the way the style lights its scenes, from "
            "the room's own light sources (window, fire, candles), with warm saturated pools of light against deep "
            "shadows, and paint every surface with visible brushwork, as a frame of the animated series, not a "
            "filtered photograph." + look +
            " Nobody in the room: no people, no characters, no animals. No text, no watermark. Target style: "
            f"{style.image_suffix}.")


@router.post("/{slug}/views/{view_id}/plate")
async def draw_plate(slug: str, view_id: str, body: PlateDraw, c: AppContext = Depends(ctx)):
    """This camera axis's plate in another style, redrawn from its plate in a style it has (same room, same
    framing), with the style's board for the look. The new image becomes the axis's plate for that style."""
    place = c.places.get(slug)
    view = next((v for v in place.views if v.id == view_id), None)
    if view is None:
        raise CatalogError(f"axe inconnu : {view_id}")
    style = next((s for s in load_styles(c.root) if s.id == body.style_id), None)
    if style is None:
        raise CatalogError(f"style inconnu : {body.style_id}")
    source = body.source_style or next((s for s in view.plates if s != style.id), None)
    if not source or source not in view.plates:
        raise CatalogError("cet axe n'a de plateau dans aucun autre style : ajoute d'abord une image de la pièce vide")
    src_key = c.places.image_key(slug, view.plates[source])
    width, height = Image.open(c.storage.path(src_key)).size
    style_refs = c.boards.keys(style.id)[:PLATE_STYLE_REFS]
    provider = c.providers.get("image", FINAL_MODEL)
    async with gpu_queue.gpu_job_async(f"Plateau {place.name} · {view.name} · {style.name}"):
        res = await provider.generate(plate_prompt(view, style, len(style_refs)), f"tmp/plates/{uuid4().hex}.png",
                                      references=[src_key, *style_refs], size=(width, height),
                                      negative_prompt=style.negative, style=style.id)
    ProviderRegistry.record(c.costs, res, "image:place_plate", note=f"{place.name} · {view.name} · {style.id}")
    data = c.storage.read_bytes(res.key)
    c.storage.delete(res.key)
    place = c.places.add_images(slug, [(f"plate{PurePosixPath(res.key).suffix}", data)])
    views = [v.model_copy(update={"plates": {**v.plates, style.id: place.images[-1]}}) if v.id == view_id else v
             for v in place.views]
    return _out(c, c.places.set_views(slug, views))
