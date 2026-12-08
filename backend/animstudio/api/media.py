"""Serves stored files to the UI (images, clips, audio). Keys are checked by the storage
layer, so a request cannot read outside storage/.

`?w=` asks for a JPEG preview of an image, at most that wide: the generated PNGs weigh 3 to 4 MB and
the UI shows them 200 px wide, often through a slow SSH tunnel. Previews are cached under
storage/cache/previews, keyed by the source's path, size and date (a replaced file gets a new one)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from PIL import Image

from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core.storage import StorageError

router = APIRouter(tags=["media"])

PREVIEW_WIDTHS = (160, 320, 640, 960)           # a few sizes only: the cache stays small
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}
# Revalidated on each display (a 304 costs nothing): a character photo can be replaced under the same name.
HEADERS = {"Cache-Control": "no-cache"}


def _preview(c: AppContext, src: Path, key: str, w: int) -> Path:
    width = next((x for x in PREVIEW_WIDTHS if x >= w), PREVIEW_WIDTHS[-1])
    st = src.stat()
    name = hashlib.sha1(f"{key}|{st.st_size}|{st.st_mtime_ns}".encode()).hexdigest()[:20]
    dest = c.storage.path(f"cache/previews/{name}_{width}.jpg")
    if dest.is_file():
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(src) as im:
        if im.width <= width:
            return src
        im = im.convert("RGB")
        im.thumbnail((width, width * 4))
        tmp = dest.with_suffix(f".{os.getpid()}.tmp")
        im.save(tmp, "JPEG", quality=82, optimize=True)
    tmp.replace(dest)                           # atomic: a concurrent request never reads half a file
    return dest


@router.get("/media/{key:path}")
def media(key: str, w: int | None = None, c: AppContext = Depends(ctx)):
    try:
        path = c.storage.path(key)
    except StorageError as e:
        raise HTTPException(400, str(e)) from e
    if not path.is_file() or path.name == "animstudio.db" or path.name == "settings.json":
        raise HTTPException(404, "fichier introuvable")
    if w and path.suffix.lower() in IMAGE_SUFFIXES:
        path = _preview(c, path, key, w)
    return FileResponse(path, headers=HEADERS)
