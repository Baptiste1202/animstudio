"""Application configuration.

Sources, lowest priority first:
1. config.yaml at the project root (versioned, commented);
2. storage/settings.json (written by the Settings page: model, effort, mock mode);
3. secrets from the env file named by `env_file` (default ../IA_farm/.env), then os.environ.

Secrets never go into the config objects: read them with `secret()`.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field


def project_root() -> Path:
    """Folder holding config.yaml (override with ANIMSTUDIO_ROOT, used by tests)."""
    env = os.environ.get("ANIMSTUDIO_ROOT")
    if env:
        return Path(env).resolve()
    for parent in Path(__file__).resolve().parents:
        if (parent / "config.yaml").is_file():
            return parent
    raise RuntimeError("config.yaml introuvable : lance AnimStudio depuis son dossier")


class PathsConfig(BaseModel):
    storage: str = "storage"
    output: str = "output"


class ServerConfig(BaseModel):
    host: str = "127.0.0.1"
    port: int = 8770


class LLMPrice(BaseModel):
    input: float
    output: float
    cache_read: float = 0.0


class LLMConfig(BaseModel):
    provider: str = "anthropic"          # anthropic (paid API) | ollama (local, free)
    ollama_url: str = "http://127.0.0.1:11434"
    num_ctx: int = 32768                 # Ollama context window (its default is too small for the mode prompts)
    model: str = "claude-sonnet-5-5"
    effort: str = "medium"
    max_tokens: int = 16000
    fallbacks: str | None = "default"
    available_models: list[str] = Field(default_factory=lambda: ["claude-sonnet-5-5"])
    prices_usd_per_mtok: dict[str, LLMPrice] = Field(default_factory=dict)


class RunpodConfig(BaseModel):
    api_base: str = "https://api.runpod.ai/v2"
    poll_interval_s: float = 1.0
    max_parallel_jobs: int = 2
    request_limit_mb: float = 9.5
    image_max_side: int = 1920
    gpu_endpoint_id: str | None = None   # our serverless GPU (work sessions, keep-warm delay)
    gpu_auto_off_min: int = 15
    gpu_session_workers: int = 2         # machines kept warm in a session (endpoint max must allow it)
    gpu_usd_per_hour: list[float] = [1.34, 1.89]


class ComfyUIConfig(BaseModel):
    url: str = "http://127.0.0.1:8188"   # ComfyUI running on this PC (providers with transport: local_comfyui)


class ProviderConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    kind: str
    label: str
    endpoint_id: str | None = None
    transport: str = "data_uri"
    pricing: dict[str, Any] = Field(default_factory=dict)
    params: dict[str, Any] = Field(default_factory=dict)
    deprecated: bool = False
    replacement: str | None = None
    hidden: bool = False                 # kept for old scenes that name it, never offered nor used
    workflow: str | None = None
    note: str = ""


class NewsFeed(BaseModel):
    name: str
    url: str


class NewsConfig(BaseModel):
    """News agent: public RSS feeds read for the previous day's news."""
    feeds: list[NewsFeed] = Field(default_factory=list)
    per_feed: int = 12                   # headlines kept per feed, so that no source takes all the room
    max_headlines: int = 90            # the series the stories are transposed into: serie.yaml (core/series.py)


class MusicConfig(BaseModel):
    """Music mode's composer: HeartMuLa (Apache 2.0, chosen by the author on 17 Dec 2026: good music, clear lyrics,
    voices not metallic), run from its own folder and environment."""
    heartmula_dir: Path = Path.home() / "music-models" / "heartlib"
    heartmula_version: str = "RL3B"      # ckpt/HeartMuLa-oss-<version>: the January 2026 RL one follows styles best


class BudgetConfig(BaseModel):
    default_project_usd: float = 5.0
    confirm_above_usd: float = 0.5


class AppConfig(BaseModel):
    root: Path
    env_file: str | None = None
    mock: bool = True
    paths: PathsConfig = Field(default_factory=PathsConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    llm: LLMConfig = Field(default_factory=LLMConfig)
    runpod: RunpodConfig = Field(default_factory=RunpodConfig)
    comfyui: ComfyUIConfig = Field(default_factory=ComfyUIConfig)
    providers: dict[str, dict[str, ProviderConfig]] = Field(default_factory=dict)
    budget: BudgetConfig = Field(default_factory=BudgetConfig)
    news: NewsConfig = Field(default_factory=NewsConfig)
    music: MusicConfig = Field(default_factory=MusicConfig)

    @property
    def storage_dir(self) -> Path:
        return (self.root / self.paths.storage).resolve()

    @property
    def output_dir(self) -> Path:
        return (self.root / self.paths.output).resolve()

    @property
    def settings_file(self) -> Path:
        return self.storage_dir / "settings.json"

    def provider(self, category: str, provider_id: str) -> ProviderConfig:
        try:
            return self.providers[category][provider_id]
        except KeyError:
            raise KeyError(f"fournisseur inconnu : {category}/{provider_id}") from None


def _deep_merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(root: Path | None = None) -> AppConfig:
    root = (root or project_root()).resolve()
    raw = yaml.safe_load((root / "config.yaml").read_text(encoding="utf-8")) or {}
    storage = root / raw.get("paths", {}).get("storage", "storage")
    overrides_file = storage / "settings.json"
    if overrides_file.is_file():
        raw = _deep_merge(raw, json.loads(overrides_file.read_text(encoding="utf-8")))
    return AppConfig(root=root, **raw)


# Only these keys can be changed from the UI (the rest stays in config.yaml).
EDITABLE_SETTINGS = {"mock": bool, "llm.model": str, "llm.effort": str}


def save_settings(cfg: AppConfig, changes: dict[str, Any]) -> AppConfig:
    """Persist UI changes ({"mock": False, "llm.model": "..."}) to storage/settings.json."""
    current: dict = {}
    if cfg.settings_file.is_file():
        current = json.loads(cfg.settings_file.read_text(encoding="utf-8"))
    for dotted, value in changes.items():
        if dotted not in EDITABLE_SETTINGS:
            raise ValueError(f"réglage non modifiable depuis l'interface : {dotted}")
        if not isinstance(value, EDITABLE_SETTINGS[dotted]):
            raise ValueError(f"valeur invalide pour {dotted}")
        # Ollama models are the ones installed locally: checked by the caller (api/system.py)
        if dotted == "llm.model" and cfg.llm.provider != "ollama" and value not in cfg.llm.available_models:
            raise ValueError(f"modèle non proposé : {value}")
        node = current
        *parents, leaf = dotted.split(".")
        for p in parents:
            node = node.setdefault(p, {})
        node[leaf] = value
    cfg.settings_file.parent.mkdir(parents=True, exist_ok=True)
    cfg.settings_file.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return load_config(cfg.root)


def env_file_path(cfg: AppConfig) -> Path | None:
    if not cfg.env_file:
        return None
    return (cfg.root / cfg.env_file).resolve()


def secret(cfg: AppConfig, name: str) -> str | None:
    """Value of a secret: process environment first, then the configured env file."""
    value = os.environ.get(name)
    if value:
        return value
    path = env_file_path(cfg)
    if path and path.is_file():
        return dotenv_values(path).get(name) or None
    return None
