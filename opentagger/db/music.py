"""Запити до локальної бази музики."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from uuid import UUID

from opentagger.core.models import Candidate
from opentagger.db.music_schema import SCHEMA_VERSION
from opentagger.matching.normalize import normalize, normalize_artist, squash

_BRACKETS = re.compile(r"\s*[(\[][^)\]]*[)\]]|\s+-\s+.*$")

# У Grateful Dead тисячі записів з однаковою назвою, тому спершу найближчі за тривалістю.
_SEARCH = """
SELECT recording.id FROM search JOIN recording ON recording.id = search.rowid
WHERE search MATCH ?
ORDER BY CASE WHEN ?2 > 0 THEN abs(coalesce(recording.length, 86400000) - ?2) END, recording.id
LIMIT ?3
"""
# CROSS JOIN задає порядок: деякі версії SQLite починали б з усієї таблиці recording.
_CANDIDATES = """
SELECT recording.gid AS recording_gid, recording.comment AS recording_comment,
    coalesce(track.length, recording.length, 0) AS length,
    track.name AS title, track.credit AS credit, track.position AS track,
    medium.position AS disc,
    (SELECT count(*) FROM medium m WHERE m.release = release.id) AS disc_count,
    release.gid AS release_gid, release.name AS album, release.credit AS album_credit,
    release.comment AS release_comment, release.year, release.month, release.day,
    release_status.name AS status, primary_type.name AS primary_type,
    (SELECT group_concat(name, char(31)) FROM (
        SELECT s.name FROM release_group_secondary_type rs
        JOIN secondary_type s ON s.id = rs.secondary_type
        WHERE rs.release_group = release.release_group ORDER BY s.id)) AS secondary_types
FROM json_each(?) wanted
CROSS JOIN recording ON recording.id = wanted.value
JOIN track ON track.recording = recording.id
JOIN medium ON medium.id = track.medium
JOIN release ON release.id = medium.release
JOIN release_group ON release_group.id = release.release_group
LEFT JOIN release_status ON release_status.id = release.status
LEFT JOIN primary_type ON primary_type.id = release_group.primary_type
ORDER BY recording.id, track.id
"""
_CREDITS = """
SELECT credit, name || join_phrase FROM credit_member
WHERE credit IN (SELECT value FROM json_each(?)) ORDER BY credit, position
"""
_RECORDING_BY_GID = """
SELECT id FROM recording WHERE gid = ?1
UNION ALL SELECT recording FROM recording_redirect WHERE gid = ?1
"""
_RELEASE_BY_GID = """
SELECT gid FROM release WHERE gid = ?1
UNION ALL SELECT release.gid FROM release_redirect r JOIN release ON release.id = r.release
WHERE r.gid = ?1
"""


class MusicDbError(Exception):
    """Базу музики не можна відкрити."""


@dataclass(frozen=True, slots=True)
class MusicDbInfo:
    """Коротко про зібрану базу."""

    dump_time: str
    imported_at: str
    recordings: int
    releases: int
    size: int


class MusicDb:
    """З'єднання лише для читання. Кожному процесу й потоку потрібне своє."""

    def __init__(self, path: Path) -> None:
        if not path.is_file():
            raise MusicDbError("Базу музики ще не зібрано")
        self._path = path
        self._db = sqlite3.connect(f"{path.absolute().as_uri()}?mode=ro", uri=True)
        try:
            version = self._db.execute("PRAGMA user_version").fetchone()[0]
        except sqlite3.DatabaseError as error:
            self._db.close()
            raise MusicDbError(f"Файл бази музики пошкоджено: {error}") from error
        if version != SCHEMA_VERSION:
            self._db.close()
            raise MusicDbError("База музики від іншої версії програми, її треба перебудувати")
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA mmap_size = 4294967296")

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> MusicDb:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    @property
    def build_id(self) -> str:
        """Змінюється після кожної перебудови: ключ для кешу результатів."""
        return "/".join(self._db.execute("SELECT dump_time, imported_at FROM source").fetchone())

    def info(self) -> MusicDbInfo:
        row = self._db.execute(
            "SELECT dump_time, imported_at, (SELECT count(*) FROM recording),"
            " (SELECT count(*) FROM release) FROM source"
        ).fetchone()
        return MusicDbInfo(row[0], row[1], row[2], row[3], self._path.stat().st_size)

    def find(
        self, title: str, artist: str, album: str = "", seconds: float = 0, limit: int = 40
    ) -> list[int]:
        """Записи, схожі на трек. Від точних запитів до приблизних, до першого успіху."""
        for query in _queries(title, artist, album):
            rows = self._db.execute(_SEARCH, (query, int(seconds * 1000), limit)).fetchall()
            if rows:
                return [row[0] for row in rows]
        return []

    def search_words(self, text: str, limit: int = 40) -> list[int]:
        """Ручний пошук: усі слова мають бути десь у назві, виконавці чи альбомі."""
        words = _terms(normalize(text), " AND ")
        if not words:
            return []
        return [row[0] for row in self._db.execute(_SEARCH, (words, 0, limit))]

    def recording_by_gid(self, gid: str) -> list[int]:
        """Запис за MBID з урахуванням перенаправлень."""
        raw = _gid_bytes(gid)
        return [row[0] for row in self._db.execute(_RECORDING_BY_GID, (raw,))] if raw else []

    def recording_gid(self, recording: int) -> str:
        """Чинний MBID запису."""
        row = self._db.execute("SELECT gid FROM recording WHERE id = ?", (recording,)).fetchone()
        return str(UUID(bytes=row[0]))

    def recordings_by_isrc(self, isrc: str) -> list[int]:
        code = isrc.replace("-", "").upper()
        rows = self._db.execute("SELECT recording FROM isrc WHERE isrc = ? LIMIT 40", (code,))
        return [row[0] for row in rows]

    def current_release_gid(self, gid: str) -> str:
        """MBID релізу після перенаправлень або порожній рядок, якщо релізу нема."""
        raw = _gid_bytes(gid)
        row = self._db.execute(_RELEASE_BY_GID, (raw,)).fetchone() if raw else None
        return str(UUID(bytes=row[0])) if row else ""

    def candidates(self, recordings: Iterable[int]) -> list[Candidate]:
        """Кожен запис на кожному релізі, де він виходив."""
        rows = self._db.execute(_CANDIDATES, (json.dumps(list(recordings)),)).fetchall()
        credits = self._credits({row[key] for row in rows for key in ("credit", "album_credit")})
        return [_candidate(row, credits) for row in rows]

    def _credits(self, ids: set[int]) -> dict[int, str]:
        names: defaultdict[int, str] = defaultdict(str)
        for credit, part in self._db.execute(_CREDITS, (json.dumps(sorted(ids)),)):
            names[credit] += part
        return names


def _gid_bytes(gid: str) -> bytes | None:
    try:
        return UUID(gid).bytes
    except ValueError:
        return None


def _terms(normalized: str, joiner: str) -> str:
    return joiner.join(f'"{word}"' for word in dict.fromkeys(normalized.split()))


def _queries(title: str, artist: str, album: str) -> Iterator[str]:
    """Запити FTS5 у порядку від найточнішого."""
    name, who = normalize(title), normalize_artist(artist)
    if not name:
        return
    base = normalize(_BRACKETS.sub("", title)) or name
    whole = " OR ".join(f'"t{squash(text)}"' for text in dict.fromkeys([name, base]))
    if who:
        by_artist = f'exact : "a{squash(who)}"'
        artist_words = _terms(who, " AND ")
        yield f"exact : ({whole}) AND {by_artist}"
        yield f"title : ({_terms(base, ' AND ')}) AND artist : ({artist_words})"
        yield f"title : ({_terms(base, ' OR ')}) AND {by_artist}"
        yield f"exact : ({whole}) AND artist : ({_terms(who, ' OR ')})"
    if album_words := _terms(normalize(album), " AND "):
        yield f"exact : ({whole}) AND album : ({album_words})"
    yield f"exact : ({whole})"


def _candidate(row: sqlite3.Row, credits: dict[int, str]) -> Candidate:
    date = ""
    if row["year"]:
        date = f"{row['year']:04}"
        # Неповні дати ID3v2.3 зберегти не вміє, тому без дня лишається тільки рік.
        if row["month"] and row["day"]:
            date += f"-{row['month']:02}-{row['day']:02}"
    return Candidate(
        recording_id=str(UUID(bytes=row["recording_gid"])),
        title=row["title"],
        artist=credits[row["credit"]],
        release_id=str(UUID(bytes=row["release_gid"])),
        album=row["album"],
        albumartist=credits[row["album_credit"]],
        track=row["track"],
        disc=row["disc"],
        disc_count=row["disc_count"],
        length=row["length"] / 1000,
        date=date,
        primary_type=row["primary_type"] or "",
        secondary_types=tuple((row["secondary_types"] or "").split("\x1f"))
        if row["secondary_types"]
        else (),
        official=row["status"] in ("Official", None),
        recording_comment=row["recording_comment"],
        release_comment=row["release_comment"],
    )
