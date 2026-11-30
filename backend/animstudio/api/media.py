"""Serves stored files to the UI (images, clips, audio). Keys are checked by the storage
layer, so a request cannot read outside storage/."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core.storage import StorageError

router = APIRouter(tags=["media"])


@router.get("/media/{key:path}")
def media(key: str, c: AppContext = Depends(ctx)):
    try:
        path = c.storage.path(key)
    except StorageError as e:
        raise HTTPException(400, str(e)) from e
    if not path.is_file() or path.name == "animstudio.db" or path.name == "settings.json":
        raise HTTPException(404, "fichier introuvable")
    return FileResponse(path)
