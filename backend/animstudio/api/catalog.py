"""Styles (styles.yaml + style boards) and modes (modes/*.yaml), editable from the UI."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core.catalog import (
    CatalogError,
    Style,
    list_modes,
    load_mode,
    load_styles,
    mode_path,
    save_mode_text,
    save_styles,
)

router = APIRouter(prefix="/api", tags=["catalog"])

MAX_UPLOAD_MB = 15


def _style_out(c: AppContext, s: Style) -> dict:
    shows = c.boards.shows(s.id)
    return {**s.model_dump(),
            "board": [{"name": n, "url": f"/media/{c.boards.key(s.id, n)}", "characters": shows.get(n, [])}
                      for n in c.boards.images(s.id)]}


def _known_style(c: AppContext, style_id: str) -> Style:
    for s in load_styles(c.root):
        if s.id == style_id:
            return s
    raise CatalogError(f"style inconnu : {style_id}")


@router.get("/styles")
def get_styles(c: AppContext = Depends(ctx)):
    return [_style_out(c, s) for s in load_styles(c.root)]


@router.put("/styles")
def put_styles(styles: list[Style], c: AppContext = Depends(ctx)):
    save_styles(c.root, styles)
    return get_styles(c)


@router.post("/styles/{style_id}/images")
async def upload_style_images(style_id: str, files: list[UploadFile] = File(...), c: AppContext = Depends(ctx)):
    style = _known_style(c, style_id)
    for f in files:
        data = await f.read()
        if len(data) > MAX_UPLOAD_MB * 1_000_000:
            raise ValueError(f"{f.filename} dépasse {MAX_UPLOAD_MB} Mo")
        c.boards.add(style_id, f.filename or "image.png", data)
    return _style_out(c, style)


class FromCharacter(BaseModel):
    slug: str


@router.post("/styles/{style_id}/images/from-character")
def style_images_from_character(style_id: str, body: FromCharacter, c: AppContext = Depends(ctx)):
    style = _known_style(c, style_id)
    c.boards.add_from_character(style_id, c.library, body.slug)
    return _style_out(c, style)


class Shows(BaseModel):
    characters: list[str]


@router.put("/styles/{style_id}/images/{name}/characters")
def set_style_image_characters(style_id: str, name: str, body: Shows, c: AppContext = Depends(ctx)):
    """Which characters a board image shows: such images are not sent as style examples."""
    style = _known_style(c, style_id)
    c.boards.set_shows(style_id, name, body.characters)
    return _style_out(c, style)


@router.delete("/styles/{style_id}/images/{name}")
def delete_style_image(style_id: str, name: str, c: AppContext = Depends(ctx)):
    style = _known_style(c, style_id)
    c.boards.remove(style_id, name)
    return _style_out(c, style)


@router.get("/modes")
def get_modes(c: AppContext = Depends(ctx)):
    return [{"id": m.id, "name": m.name, "description": m.description} for m in list_modes(c.root)]


@router.get("/modes/{mode_id}")
def get_mode(mode_id: str, c: AppContext = Depends(ctx)):
    return load_mode(c.root, mode_id).model_dump()


@router.get("/modes/{mode_id}/yaml", response_class=PlainTextResponse)
def get_mode_yaml(mode_id: str, c: AppContext = Depends(ctx)):
    load_mode(c.root, mode_id)   # 400 if unknown
    return mode_path(c.root, mode_id).read_text(encoding="utf-8")


class ModeText(BaseModel):
    text: str


@router.put("/modes/{mode_id}/yaml")
def put_mode_yaml(mode_id: str, body: ModeText, c: AppContext = Depends(ctx)):
    return save_mode_text(c.root, mode_id, body.text).model_dump()
