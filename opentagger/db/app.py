"""Файл даних програми: підключення, міграції та налаштування."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import asdict
from pathlib import Path

from opentagger.core.settings import Settings

# Кожен елемент переводить базу на наступну версію. Старі елементи не змінювати.
MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE setting (
        name  TEXT PRIMARY KEY,
        value TEXT NOT NULL CHECK (json_valid(value))
    ) STRICT, WITHOUT ROWID;
    """,
)


class NewerDatabaseError(Exception):
    """Базу створила новіша версія програми."""


def connect(path: Path) -> sqlite3.Connection:
    """Відкрити дані програми й довести схему до поточної версії."""
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=30, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode = WAL")
    # Журнал змін має пережити вимкнення світла.
    db.execute("PRAGMA synchronous = FULL")
    db.execute("PRAGMA foreign_keys = ON")
    _migrate(db)
    return db


def _migrate(db: sqlite3.Connection) -> None:
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version > len(MIGRATIONS):
        db.close()
        raise NewerDatabaseError("Дані створено новішою версією програми. Оновіть програму.")
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        try:
            db.executescript(f"BEGIN IMMEDIATE; {script}; PRAGMA user_version = {number}; COMMIT;")
        except sqlite3.Error:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise


class SettingsStore:
    """Зберігає лише те, що користувач змінив, щоб нові стандартні значення діяли."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def load(self) -> Settings:
        rows = self._db.execute("SELECT name, value FROM setting")
        return Settings.from_stored({name: json.loads(value) for name, value in rows})

    def save(self, settings: Settings) -> None:
        defaults = asdict(Settings())
        changed = {k: v for k, v in asdict(settings).items() if v != defaults[k]}
        with self._db:
            self._db.execute("BEGIN")
            self._db.execute("DELETE FROM setting")
            self._db.executemany(
                "INSERT INTO setting VALUES (?, ?)",
                [(name, json.dumps(value, ensure_ascii=False)) for name, value in changed.items()],
            )
