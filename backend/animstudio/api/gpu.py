"""Our serverless GPU: work session switched on and off by hand, off by itself after N min
without generation. See core/gpu_session.py."""

from __future__ import annotations

from fastapi import APIRouter, Request

router = APIRouter(prefix="/api/gpu", tags=["gpu"])


def _session(request: Request):
    return request.app.state.gpu


@router.get("")
async def status(request: Request):
    return await _session(request).status()


@router.post("/start")
async def start(request: Request):
    s = _session(request)
    await s.start()
    return await s.status()


@router.post("/stop")
async def stop(request: Request):
    s = _session(request)
    await s.stop()
    return await s.status()
