"""Кеш результатів: незмінений файл не читають і не розпізнають удруге."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable, Sequence
from pathlib import Path

from opentagger.core.models import Match, Track
from opentagger.db.records import match_from, to_json, track_from


class FileCache:
    """Теги й властивості файлу за шляхом, розміром і часом зміни."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def get(self, files: Iterable[tuple[Path, int, int]]) -> dict[Path, Track]:
        """Для кожного (шлях, розмір, час зміни), якщо файл не змінився."""
        wanted = {str(path): (path, size, mtime) for path, size, mtime in files}
        rows = self._db.execute(
            "SELECT c.path, c.size, c.mtime_ns, c.track FROM json_each(?) w"
            " JOIN file_cache c ON c.path = w.value",
            (json.dumps(list(wanted)),),
        )
        found = {}
        for key, size, mtime, track in rows:
            path, *stat = wanted[key]
            if stat == [size, mtime]:
                found[path] = track_from(track)
        return found

    def put(self, tracks: Sequence[Track]) -> None:
        self._db.execute("BEGIN")
        # REPLACE видаляє старий рядок, а з ним і застарілий результат розпізнавання.
        self._db.executemany(
            "REPLACE INTO file_cache VALUES (?, ?, ?, ?)",
            [(str(t.path), t.size, t.mtime_ns, to_json(t)) for t in tracks],
        )
        self._db.execute("COMMIT")

    def forget_missing(self, root: Path) -> None:
        """Прибрати файли бібліотеки, яких уже нема в щойно складеному плані."""
        self._db.execute(
            "DELETE FROM file_cache WHERE substr(path, 1, length(?1)) = ?1"
            " AND path NOT IN (SELECT path FROM plan_item)",
            (str(root),),
        )


class MatchCache:
    """Результати розпізнавання. Ключ описує все, від чого вони залежать."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def get(self, paths: Sequence[Path], key: str) -> list[Match] | None:
        """Результати для всієї групи файлів або None, якщо хоч одного бракує."""
        rows = dict(
            self._db.execute(
                "SELECT m.path, m.match FROM json_each(?) w JOIN match_cache m ON m.path = w.value"
                " WHERE m.key = ?",
                (json.dumps([str(path) for path in paths]), key),
            ).fetchall()
        )
        if len(rows) != len(paths):
            return None
        return [match_from(rows[str(path)]) for path in paths]

    def put(self, paths: Sequence[Path], key: str, matches: Sequence[Match]) -> None:
        self._db.execute("BEGIN")
        self._db.executemany(
            "REPLACE INTO match_cache VALUES (?, ?, ?)",
            [(str(p), key, to_json(m)) for p, m in zip(paths, matches, strict=True)],
        )
        self._db.execute("COMMIT")
