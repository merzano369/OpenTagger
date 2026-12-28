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
    """
    CREATE TABLE file_cache (
        path     TEXT PRIMARY KEY,
        size     INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        track    TEXT NOT NULL CHECK (json_valid(track))
    ) STRICT;
    CREATE TABLE match_cache (
        path  TEXT PRIMARY KEY REFERENCES file_cache ON DELETE CASCADE,
        key   TEXT NOT NULL,
        match TEXT NOT NULL CHECK (json_valid(match))
    ) STRICT;
    CREATE TABLE plan (
        id   INTEGER PRIMARY KEY CHECK (id = 1),
        root TEXT NOT NULL
    ) STRICT;
    CREATE TABLE plan_item (
        id             INTEGER PRIMARY KEY,
        path           TEXT NOT NULL UNIQUE,
        track          TEXT NOT NULL CHECK (json_valid(track)),
        hint           TEXT NOT NULL CHECK (json_valid(hint)),
        managed        INTEGER NOT NULL CHECK (managed IN (0, 1)),
        tags           TEXT NOT NULL CHECK (json_valid(tags)),
        match          TEXT NOT NULL CHECK (json_valid(match)),
        candidate      TEXT CHECK (json_valid(candidate)),
        base_tags      TEXT CHECK (json_valid(base_tags)),
        base_candidate TEXT CHECK (json_valid(base_candidate)),
        action         TEXT NOT NULL CHECK (action IN ('arrange', 'duplicate', 'single')),
        target         TEXT,
        origin         TEXT CHECK (json_valid(origin)),
        cover          TEXT NOT NULL,
        problem        TEXT
    ) STRICT;
    -- Ключі для пошуку й групування, обчислені з plan_item.
    CREATE TABLE plan_key (
        item         INTEGER PRIMARY KEY REFERENCES plan_item ON DELETE CASCADE,
        path_key     TEXT NOT NULL,
        folder       TEXT NOT NULL,
        status       TEXT NOT NULL,
        changed      INTEGER NOT NULL CHECK (changed IN (0, 1)),
        title_key    TEXT NOT NULL,
        artist_key   TEXT NOT NULL,
        album_key    TEXT NOT NULL,
        place        INTEGER NOT NULL,
        recording_id TEXT NOT NULL,
        target_key   TEXT
    ) STRICT;
    CREATE INDEX plan_key_folder ON plan_key (folder, item);
    CREATE INDEX plan_key_song ON plan_key (artist_key, title_key);
    CREATE INDEX plan_key_album ON plan_key (album_key, place);
    CREATE INDEX plan_key_recording ON plan_key (recording_id);
    CREATE INDEX plan_key_target ON plan_key (target_key);
    CREATE INDEX plan_key_path ON plan_key (path_key);
    CREATE VIEW plan_row AS SELECT * FROM plan_item JOIN plan_key ON plan_key.item = plan_item.id;
    """,
    """
    CREATE TABLE fingerprint (
        path     TEXT PRIMARY KEY,
        size     INTEGER NOT NULL,
        mtime_ns INTEGER NOT NULL,
        duration INTEGER NOT NULL,
        value    TEXT NOT NULL
    ) STRICT;
    CREATE TABLE sound_match (
        fingerprint BLOB PRIMARY KEY CHECK (length(fingerprint) = 32),
        recordings  TEXT NOT NULL CHECK (json_valid(recordings))
    ) STRICT, WITHOUT ROWID;
    """,
    """
    CREATE TABLE managed_file (
        path   TEXT PRIMARY KEY,
        origin TEXT CHECK (json_valid(origin))
    ) STRICT;
    """,
    """
    CREATE TABLE operation (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        root       TEXT NOT NULL,
        started_at TEXT NOT NULL,
        state      TEXT NOT NULL CHECK (state IN ('applying', 'applied', 'undoing', 'undone'))
    ) STRICT;
    CREATE TABLE change (
        id        INTEGER PRIMARY KEY,
        operation INTEGER NOT NULL REFERENCES operation ON DELETE CASCADE,
        source    TEXT NOT NULL,
        target    TEXT NOT NULL,
        old_tags  BLOB,
        new_tags  TEXT CHECK (json_valid(new_tags)),
        cover     TEXT NOT NULL,
        before    TEXT CHECK (json_valid(before)),
        after     TEXT CHECK (json_valid(after)),
        state     TEXT NOT NULL CHECK (state IN ('pending', 'done', 'failed', 'undone')),
        error     TEXT NOT NULL DEFAULT ''
    ) STRICT;
    CREATE INDEX change_operation ON change (operation, id);
    CREATE TABLE picture (
        hash BLOB PRIMARY KEY CHECK (length(hash) = 32),
        data BLOB NOT NULL
    ) STRICT;
    CREATE TABLE change_picture (
        change   INTEGER NOT NULL REFERENCES change ON DELETE CASCADE,
        position INTEGER NOT NULL CHECK (position >= 0),
        picture  BLOB NOT NULL REFERENCES picture,
        PRIMARY KEY (change, position)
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
