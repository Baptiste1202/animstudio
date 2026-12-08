"""Library of places (sets): create, edit, delete, add or remove reference images."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from pydantic import BaseModel

from animstudio.api.characters import MAX_UPLOAD_MB
from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core.schemas import PlaceView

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
