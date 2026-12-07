"""Health, settings (model selector, mock mode) and provider availability."""

from __future__ import annotations

import shutil

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from animstudio.api.deps import ctx
from animstudio.context import AppContext, build_context
from animstudio.core.config import env_file_path, save_settings, secret
from animstudio.llm.ollama import installed_models

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health(c: AppContext = Depends(ctx)):
    return {"ok": True, "mock": c.cfg.mock, "llm": c.llm.name}


def _llm_models(c: AppContext) -> list[str]:
    """Ollama: the models installed on this PC (the current one first if it is missing)."""
    if c.cfg.llm.provider != "ollama":
        return c.cfg.llm.available_models
    models = installed_models(c.cfg)
    return models if c.cfg.llm.model in models else [c.cfg.llm.model, *models]


def _settings(c: AppContext) -> dict:
    local = c.cfg.llm.provider == "ollama"
    env = env_file_path(c.cfg)
    return {
        "mock": c.cfg.mock,
        "llm": {"model": c.cfg.llm.model, "effort": c.cfg.llm.effort, "fallbacks": c.cfg.llm.fallbacks},
        "llm_provider": c.cfg.llm.provider,
        "available_models": _llm_models(c),
        "efforts": [] if local else ["low", "medium", "high", "xhigh", "max"],
        "env_file": str(env) if env else None,
        "env_file_found": bool(env and env.is_file()),
        "keys": {name: bool(secret(c.cfg, name)) for name in ("ANTHROPIC_API_KEY", "RUNPOD_API_KEY")},
        "ffmpeg": bool(shutil.which("ffmpeg")),
        "budget": c.cfg.budget.model_dump(),
    }


@router.get("/settings")
def get_settings(c: AppContext = Depends(ctx)):
    return _settings(c)


class SettingsUpdate(BaseModel):
    mock: bool | None = None
    model: str | None = None
    effort: str | None = None


@router.put("/settings")
def put_settings(body: SettingsUpdate, request: Request, c: AppContext = Depends(ctx)):
    changes: dict = {}
    if body.mock is not None:
        if body.mock is False and c.cfg.llm.provider == "anthropic" and not secret(c.cfg, "ANTHROPIC_API_KEY"):
            raise ValueError("impossible de quitter le mode mock : ANTHROPIC_API_KEY absente du fichier env")
        changes["mock"] = body.mock
    if body.model is not None:
        if c.cfg.llm.provider == "ollama" and body.model not in installed_models(c.cfg):
            raise ValueError(f"modèle absent d'Ollama : {body.model} (ollama pull {body.model})")
        changes["llm.model"] = body.model
    if body.effort is not None:
        if body.effort not in ("low", "medium", "high", "xhigh", "max"):
            raise ValueError(f"effort inconnu : {body.effort}")
        changes["llm.effort"] = body.effort
    cfg = save_settings(c.cfg, changes)
    request.app.state.ctx = build_context(cfg)   # new LLM client / providers
    return _settings(request.app.state.ctx)


@router.get("/providers")
async def providers(c: AppContext = Depends(ctx)):
    return [s.model_dump() for s in await c.providers.statuses()]
