"""FastAPI application: JSON API under /api, stored files under /media, and the built
frontend (frontend/dist) at / when it exists (in development, Vite serves it instead)."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from animstudio.api import (
    animations,
    catalog,
    characters,
    costs,
    export,
    media,
    music,
    news,
    places,
    production,
    projects,
    scene_images,
    series,
    story,
    gpu,
    gpu_queue,
    ideas,
    system,
    voices,
)
from animstudio.context import AppContext, build_context
from animstudio.core.config import secret
from animstudio.core.gpu_session import GpuSession
from animstudio.core.budget import ConfirmationRequired
from animstudio.core.catalog import CatalogError
from animstudio.core.library import CharacterNotFound
from animstudio.core.places import PlaceNotFound
from animstudio.core.repository import HookSceneProtected, NotFound
from animstudio.core.storage import StorageError
from animstudio.llm.base import LLMError, LLMRefusal
from animstudio.providers.base import GenerationFailed, ProviderUnavailable


def _error(status: int, message: str, **extra) -> JSONResponse:
    return JSONResponse({"detail": message, **extra}, status_code=status)


def create_app(context: AppContext | None = None) -> FastAPI:
    app = FastAPI(title="AnimStudio", version="0.1.0")
    app.state.ctx = context or build_context()
    app.state.ctx.repo.reset_running()     # background generations do not survive a restart
    app.state.gpu = GpuSession(app.state.ctx.cfg, secret(app.state.ctx.cfg, "RUNPOD_API_KEY"))

    @app.on_event("startup")
    async def _gpu_sync():
        await app.state.gpu.sync()         # a session left on by a crash is switched off

    for r in (system.router, catalog.router, projects.router, story.router, scene_images.router, animations.router, export.router,
              voices.router, gpu.router, characters.router, places.router, costs.router, media.router, news.router,
              series.router, production.router, gpu_queue.router, music.router, ideas.router):
        app.include_router(r)

    @app.exception_handler(NotFound)
    @app.exception_handler(CharacterNotFound)
    @app.exception_handler(PlaceNotFound)
    async def _not_found(_: Request, e: Exception):
        return _error(404, str(e))

    @app.exception_handler(HookSceneProtected)
    async def _conflict(_: Request, e: Exception):
        return _error(409, str(e))

    @app.exception_handler(ConfirmationRequired)
    async def _confirm(_: Request, e: ConfirmationRequired):
        return _error(428, str(e), budget=e.check.__dict__)   # confirmation required, nothing was spent

    @app.exception_handler(ProviderUnavailable)
    async def _unavailable(_: Request, e: Exception):
        return _error(503, str(e))

    @app.exception_handler(LLMRefusal)
    async def _refusal(_: Request, e: LLMRefusal):
        return _error(422, str(e), category=e.category)

    @app.exception_handler(LLMError)
    @app.exception_handler(GenerationFailed)
    async def _upstream(_: Request, e: Exception):
        return _error(502, str(e))

    @app.exception_handler(CatalogError)
    @app.exception_handler(StorageError)
    @app.exception_handler(ValueError)
    async def _bad_request(_: Request, e: Exception):
        return _error(400, str(e))

    dist = app.state.ctx.root / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            target = (dist / path).resolve()
            if path and dist in target.parents and target.is_file():
                return FileResponse(target)
            return FileResponse(dist / "index.html")   # client-side routes

    return app
