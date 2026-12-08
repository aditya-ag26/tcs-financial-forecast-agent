"""Shared fixtures. Tests run against SQLite and never call a real LLM or network."""

from __future__ import annotations

import os

import pytest

# Must be set before app settings are first loaded.
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ.setdefault("OPENAI_API_KEY", "test-key")


@pytest.fixture(autouse=True)
def _fresh_db(tmp_path, monkeypatch):
    from app.core.config import get_settings
    from app.db.database import init_db, reset_engine

    get_settings.cache_clear()
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    get_settings.cache_clear()
    reset_engine()
    init_db()
    yield
    reset_engine()
    get_settings.cache_clear()
