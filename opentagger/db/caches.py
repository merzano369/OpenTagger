"""Кеш результатів: незмінений файл не читають і не розпізнають удруге."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Sequence
from pathlib import Path

from opentagger.core.models import Match, Track
from opentagger.db.records import match_from, to_json, track_from
from opentagger.matching.acoustid import Fingerprint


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


class SoundCache:
    """Відбитки файлів і відповіді AcoustID на них."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def fingerprints(self, tracks: Iterable[Track]) -> dict[Path, Fingerprint]:
        """Відбитки незмінених файлів."""
        wanted = {str(track.path): track for track in tracks}
        rows = self._db.execute(
            "SELECT f.* FROM json_each(?) w JOIN fingerprint f ON f.path = w.value",
            (json.dumps(list(wanted)),),
        )
        return {
            track.path: Fingerprint(row["duration"], row["value"])
            for row in rows
            if (track := wanted[row["path"]])
            and (track.size, track.mtime_ns) == (row["size"], row["mtime_ns"])
        }

    def put_fingerprint(self, track: Track, fingerprint: Fingerprint) -> None:
        self._db.execute(
            "REPLACE INTO fingerprint VALUES (?, ?, ?, ?, ?)",
            (str(track.path), track.size, track.mtime_ns, fingerprint.duration, fingerprint.value),
        )

    def matches(self, fingerprint: Fingerprint) -> dict[str, float] | None:
        """Збережена відповідь; None — ще не питали."""
        row = self._db.execute(
            "SELECT recordings FROM sound_match WHERE fingerprint = ?", (_digest(fingerprint),)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def put_matches(self, fingerprint: Fingerprint, matches: dict[str, float]) -> None:
        self._db.execute(
            "REPLACE INTO sound_match VALUES (?, ?)", (_digest(fingerprint), json.dumps(matches))
        )


def _digest(fingerprint: Fingerprint) -> bytes:
    return hashlib.sha256(f"{fingerprint.duration}/{fingerprint.value}".encode()).digest()
