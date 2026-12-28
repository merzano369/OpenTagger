from __future__ import annotations

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from opentagger.cli import main
from opentagger.core.settings import GenreMode, Settings
from opentagger.db import app


def test_settings_survive_restart(tmp_path: Path) -> None:
    settings = replace(Settings(), genre_mode=GenreMode.SELECTED, lonely_threshold=3, covers=False)
    db = app.connect(tmp_path / "app.db")
    app.SettingsStore(db).save(settings)
    db.close()
    db = app.connect(tmp_path / "app.db")
    assert app.SettingsStore(db).load() == settings
    db.close()


@pytest.mark.parametrize(
    ("name", "raw"),
    [("sure_score", "40"), ("lonely_threshold", "0"), ("covers", "maybe"), ("nope", "1")],
)
def test_wrong_values_are_rejected(name: str, raw: str) -> None:
    with pytest.raises(ValueError):
        Settings().with_value(name, raw)


def test_failed_migration_leaves_database_untouched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.connect(tmp_path / "app.db").close()
    version = len(app.MIGRATIONS)
    broken = (*app.MIGRATIONS, "CREATE TABLE extra (x); CREATE TABLE extra (x)")
    with monkeypatch.context() as patch, pytest.raises(sqlite3.Error):
        patch.setattr(app, "MIGRATIONS", broken)
        app.connect(tmp_path / "app.db")
    db = app.connect(tmp_path / "app.db")
    assert db.execute("PRAGMA user_version").fetchone()[0] == version
    assert not db.execute("SELECT 1 FROM sqlite_master WHERE name = 'extra'").fetchone()
    db.close()


def test_newer_database_is_refused(tmp_path: Path) -> None:
    db = app.connect(tmp_path / "app.db")
    db.execute("PRAGMA user_version = 999")
    db.close()
    with pytest.raises(app.NewerDatabaseError):
        app.connect(tmp_path / "app.db")


def test_cli_settings(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["settings", "lonely_threshold", "2"]) == 0
    assert main(["settings", "lonely_threshold"]) == 0
    assert capsys.readouterr().out.endswith("lonely_threshold = 2\n")
    assert main(["settings", "sure_score", "abc"]) == 1
