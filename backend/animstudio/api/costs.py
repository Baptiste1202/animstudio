"""Cost page data: entries, totals by project / step / provider / video model / day, CSV export."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import Response

from animstudio.api.deps import ctx
from animstudio.context import AppContext

router = APIRouter(prefix="/api/costs", tags=["costs"])


@router.get("")
def costs(project_id: str | None = None, c: AppContext = Depends(ctx)):
    return {
        "summary": c.costs.summary(project_id),
        "entries": [e.model_dump(mode="json") for e in c.costs.entries(project_id)],
    }


@router.get("/export.csv")
def export_csv(project_id: str | None = None, c: AppContext = Depends(ctx)):
    name = f"couts_{project_id or 'tous'}.csv"
    # BOM so that Excel opens the accents correctly
    return Response("﻿" + c.costs.to_csv(project_id), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})
