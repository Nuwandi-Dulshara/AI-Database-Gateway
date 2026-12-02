"""Shared pytest fixtures for AI Database Gateway tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from backend.database.seed_data import seed_database


@pytest.fixture(scope="session")
def seeded_db_dir(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Path]:
    """Create a deterministic seeded retail.db in a temporary approved directory."""
    approved_dir = tmp_path_factory.mktemp("approved_data")
    db_path = approved_dir / "retail.db"
    seed_database(db_path)
    return db_path, approved_dir

