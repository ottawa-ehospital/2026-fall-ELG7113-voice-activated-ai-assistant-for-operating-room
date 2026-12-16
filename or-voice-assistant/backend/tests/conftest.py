from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient

import config
import seed
from services import llm_service
from main import app

NOW = datetime(2026, 10, 30, 15, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _reset_llm_state(monkeypatch):
    monkeypatch.setattr(llm_service, "_tools_unsupported", False)


@pytest.fixture()
def now():
    return NOW


@pytest.fixture()
def client(tmp_path, monkeypatch):
    """TestClient on a throwaway database seeded at a fixed moment, with rule-based routing
    (so no test ever needs Ollama). Lifespan is not run, so no simulator or warm-up tasks start."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(config, "IMAGE_DIR", tmp_path / "images")
    monkeypatch.setattr(config, "INTENT_MODE", "rules")
    monkeypatch.setattr(config, "TIMEZONE", "UTC")
    seed.seed(now=NOW, images=False)
    return TestClient(app)
