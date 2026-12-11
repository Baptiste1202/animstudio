"""The series bible (serie.yaml): read and edited from the app's "Série" page."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from animstudio.api.deps import ctx
from animstudio.context import AppContext
from animstudio.core.series import Series, load_series, save_series

router = APIRouter(prefix="/api/series", tags=["series"])


@router.get("")
def get_series(c: AppContext = Depends(ctx)) -> Series:
    return load_series(c.cfg.root)


@router.put("")
def put_series(body: Series, c: AppContext = Depends(ctx)) -> Series:
    return save_series(c.cfg.root, body)
