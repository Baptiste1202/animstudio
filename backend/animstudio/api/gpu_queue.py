"""The GPU queue, for the app's side panel: what runs on the card, what waits, what just finished."""

from __future__ import annotations

from fastapi import APIRouter

from animstudio.core import gpu_queue
from animstudio.core.catalog import CatalogError

router = APIRouter(prefix="/api/gpu-queue", tags=["gpu-queue"])


@router.get("/jobs")
def jobs():
    return gpu_queue.jobs()


@router.delete("/jobs/{job_id}")
def cancel(job_id: str):
    """Remove a waiting job (a running one is stopped where it was started, e.g. the production panel)."""
    if not gpu_queue.cancel(job_id):
        raise CatalogError("seule une tâche en attente peut être retirée de la file")
    return gpu_queue.jobs()
