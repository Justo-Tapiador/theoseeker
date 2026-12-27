"""Shared pytest fixtures."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

from theoseeker.core.config import Settings  # noqa: E402
from theoseeker.storage.repository import Repository  # noqa: E402


@pytest.fixture()
def repo(tmp_path) -> Repository:
    """A fresh repository backed by a temporary SQLite file."""
    return Repository(f"sqlite:///{tmp_path / 'test.db'}")


@pytest.fixture()
def settings(tmp_path) -> Settings:
    """Settings with a temporary database and offline provider."""
    s = Settings()
    s.storage.database_url = f"sqlite:///{tmp_path / 'test.db'}"
    s.reporting.output_dir = str(tmp_path / "reports")
    s.llm.provider = "mock"
    return s
