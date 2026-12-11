"""Test fixtures: each test gets its own project root (copy of the config files) in a temp
folder, in mock mode, so no test can touch the real storage or call a paid API."""

import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from animstudio.context import build_context
from animstudio.core.config import load_config
from animstudio.main import create_app

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture(autouse=True)
def _no_real_keys(monkeypatch):
    for name in ("ANTHROPIC_API_KEY", "RUNPOD_API_KEY"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name in ("config.yaml", "styles.yaml", "serie.yaml"):
        shutil.copy(REPO / name, tmp_path / name)
    for folder in ("modes", "workflows"):
        shutil.copytree(REPO / folder, tmp_path / folder)
    text = (tmp_path / "config.yaml").read_text(encoding="utf-8")
    text = text.replace("env_file: ../IA_farm/.env", "env_file: .env.test").replace("mock: true", "mock: true")
    (tmp_path / "config.yaml").write_text(text, encoding="utf-8")
    return tmp_path


@pytest.fixture
def cfg(root):
    return load_config(root)


@pytest.fixture
def context(cfg):
    return build_context(cfg)


@pytest.fixture
def client(context):
    return TestClient(create_app(context))


needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg absent")
