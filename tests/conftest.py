from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Жоден тест не торкається справжніх даних користувача."""
    path = tmp_path / "home"
    monkeypatch.setenv("OPENTAGGER_HOME", str(path))
    return path
