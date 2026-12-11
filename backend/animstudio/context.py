"""Everything a request handler needs, built once from the config (rebuilt when the
Settings page changes the model or the mock mode)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from animstudio.core import gpu_queue
from animstudio.core.config import AppConfig, load_config, secret
from animstudio.core.costs import CostLog
from animstudio.core.db import make_engine, make_session_factory
from animstudio.core.library import CharacterLibrary
from animstudio.core.places import PlaceLibrary
from animstudio.core.repository import Repository
from animstudio.core.storage import LocalStorage
from animstudio.core.style_boards import StyleBoards
from animstudio.llm.base import LLMClient
from animstudio.llm.mock import MockLLM
from animstudio.providers.registry import ProviderRegistry


@dataclass
class AppContext:
    cfg: AppConfig
    storage: LocalStorage
    repo: Repository
    library: CharacterLibrary
    places: PlaceLibrary
    boards: StyleBoards
    costs: CostLog
    providers: ProviderRegistry
    llm: LLMClient

    @property
    def root(self) -> Path:
        return self.cfg.root


def build_context(cfg: AppConfig | None = None) -> AppContext:
    cfg = cfg or load_config()
    storage = LocalStorage(cfg.storage_dir)
    gpu_queue.configure(cfg.storage_dir)
    sessions = make_session_factory(make_engine(cfg.storage_dir / "animstudio.db"))
    costs = CostLog(sessions)
    if cfg.mock:
        llm: LLMClient = MockLLM()
    elif cfg.llm.provider == "ollama":
        from animstudio.llm.ollama import OllamaClient

        llm = OllamaClient(cfg, costs)
    else:
        key = secret(cfg, "ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY absente : renseigne le fichier env ou active le mode mock")
        from animstudio.llm.claude import ClaudeClient

        llm = ClaudeClient(cfg, key, costs)
    return AppContext(
        cfg=cfg,
        storage=storage,
        repo=Repository(sessions),
        library=CharacterLibrary(storage),
        places=PlaceLibrary(storage),
        boards=StyleBoards(storage),
        costs=costs,
        providers=ProviderRegistry(cfg, storage, secret(cfg, "RUNPOD_API_KEY")),
        llm=llm,
    )
