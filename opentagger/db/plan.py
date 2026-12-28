"""План змін. Лежить у базі, а не в пам'яті, щоб розмір бібліотеки не мав значення."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

from opentagger.core.models import Action, PlannedChange, Problem, Status, Tags
from opentagger.db.records import (
    candidate_from,
    match_from,
    tags_from,
    to_json,
    track_from,
)
from opentagger.matching.normalize import normalize, normalize_artist
from opentagger.matching.versions import song_key

_READ_COLUMNS = (
    "id, track, hint, managed, tags, match, candidate, action, target, origin, cover, problem"
)
_COLUMNS = [*_READ_COLUMNS.split(", "), "path"]
_KEYS = [
    *("item", "path_key", "folder", "status", "changed", "title_key", "artist_key"),
    *("album_key", "place", "recording_id", "target_key"),
]
_READ = f"SELECT {_READ_COLUMNS} FROM plan_row"


def _upsert(table: str, columns: Sequence[str], source: str) -> str:
    key, *rest = columns
    updates = ", ".join(f"{name} = excluded.{name}" for name in rest)
    return (
        f"INSERT INTO {table} ({', '.join(columns)}) {source}"
        f" ON CONFLICT ({key}) DO UPDATE SET {updates}"
    )


_SAVE_ITEM = _upsert("plan_item", _COLUMNS, f"VALUES ({', '.join('?' * len(_COLUMNS))})")
# Номер нового рядка знає лише база, тому ключі прив'язуються за шляхом.
_SAVE_KEYS = _upsert(
    "plan_key", _KEYS, f"SELECT id{', ?' * (len(_KEYS) - 1)} FROM plan_item WHERE path = ?"
)
_BATCH = 500


class PlanStore:
    """Рядки «Було → Стане» поточної бібліотеки."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    @property
    def root(self) -> Path | None:
        row = self._db.execute("SELECT root FROM plan").fetchone()
        return Path(row[0]) if row else None

    def start(self, root: Path) -> None:
        """Почати новий план замість попереднього."""
        self.clear()
        self._db.execute("BEGIN")
        self._db.execute("REPLACE INTO plan VALUES (1, ?)", (str(root),))
        self._db.execute("COMMIT")

    def clear(self) -> None:
        self._db.execute("DELETE FROM plan_key")
        self._db.execute("DELETE FROM plan_item")

    # Запис

    def save(self, items: Iterable[PlannedChange]) -> None:
        """Додати нові рядки (id = 0) або оновити наявні."""
        items = list(items)
        self._db.execute("BEGIN")
        self._db.executemany(_SAVE_ITEM, map(_row, items))
        self._db.executemany(_SAVE_KEYS, map(_keys, items))
        self._db.execute("COMMIT")

    def remember_analysis(self, item_id: int | None = None) -> None:
        """Зафіксувати результат розпізнавання, щоб розкладку можна було перерахувати."""
        where, values = ("", ()) if item_id is None else (" WHERE id = ?", (item_id,))
        self._db.execute(
            f"UPDATE plan_item SET base_tags = tags, base_candidate = candidate{where}", values
        )

    def reset_arrangement(self) -> None:
        """Повернути план до стану одразу після розпізнавання."""
        rows = self._db.execute(
            "SELECT id, base_tags, base_candidate FROM plan_item"
            " WHERE base_tags IS NOT tags OR base_candidate IS NOT candidate"
        ).fetchall()
        for batch in _batches(rows):
            base = {row[0]: row for row in batch}
            items = self.get(list(base))
            for item in items:
                item.tags = tags_from(base[item.id][1])
                item.candidate = candidate_from(base[item.id][2])
            self.save(items)
        self._db.execute(
            "UPDATE plan_item SET action = ?, target = NULL, origin = NULL, cover = '',"
            " problem = CASE problem WHEN ? THEN problem END",
            (Action.ARRANGE, Problem.UNREADABLE),
        )
        self._db.execute("UPDATE plan_key SET target_key = NULL")

    # Читання

    def get(self, ids: Sequence[int]) -> list[PlannedChange]:
        rows = self._db.execute(
            f"{_READ} WHERE id IN (SELECT value FROM json_each(?)) ORDER BY id",
            (json.dumps(list(ids)),),
        )
        return [_item(row) for row in rows]

    def batches(self, *statuses: Status) -> Iterator[list[PlannedChange]]:
        """Усі рядки пакетами. Рядки поточного пакета можна змінювати й зберігати."""
        last = 0
        wanted = json.dumps(statuses or list(Status))
        while True:
            rows = self._db.execute(
                f"{_READ} WHERE id > ? AND status IN (SELECT value FROM json_each(?))"
                " ORDER BY id LIMIT ?",
                (last, wanted, _BATCH),
            ).fetchall()
            if not rows:
                return
            last = rows[-1]["id"]
            yield [_item(row) for row in rows]

    def folder_groups(self, size: int = 200) -> list[list[int]]:
        """Номери рядків, згруповані за папкою; великі папки діляться на частини."""
        groups: list[list[int]] = []
        folder = None
        for item_id, name in self._db.execute(
            "SELECT id, folder FROM plan_row WHERE problem IS NULL ORDER BY folder, id"
        ):
            if name != folder or len(groups[-1]) >= size:
                groups.append([])
                folder = name
            groups[-1].append(item_id)
        return groups

    def count(self, where: str = "all") -> int:
        clause = _FILTERS[where]
        count: int = self._db.execute(f"SELECT count(*) FROM plan_row WHERE {clause}").fetchone()[0]
        return count

    def ids(self, where: str = "all") -> list[int]:
        """Номери рядків для фільтра, за порядком шляхів."""
        clause = _FILTERS[where]
        rows = self._db.execute(f"SELECT id FROM plan_row WHERE {clause} ORDER BY id")
        return [row[0] for row in rows]

    # Запити для дублікатів і Singles

    def album_sizes(self, keys: Iterable[str]) -> dict[str, int]:
        """Скільки різних треків кожного альбому є в бібліотеці. Копії рахуються за один."""
        rows = self._db.execute(
            "SELECT album_key, count(DISTINCT CASE place % 10000 WHEN 0 THEN -id ELSE place END)"
            " FROM plan_row WHERE album_key IN (SELECT value FROM json_each(?))"
            " AND action <> 'duplicate' GROUP BY album_key",
            (json.dumps(list(keys)),),
        )
        return dict(rows.fetchall())

    def same_songs(self) -> list[list[int]]:
        """Групи впевнених треків з однаковими назвою, версією та виконавцем."""
        return self._groups("artist_key, title_key")

    def same_recordings(self) -> list[list[int]]:
        """Групи впевнених треків з однаковим MBID запису."""
        return self._groups("recording_id")

    def _groups(self, columns: str) -> list[list[int]]:
        rows = self._db.execute(
            "SELECT group_concat(id) FROM plan_row WHERE status = 'sure' AND action = 'arrange'"
            f" GROUP BY {columns} HAVING count(*) > 1 ORDER BY min(id)"
        )
        return [sorted(map(int, row[0].split(","))) for row in rows]

    # Запити для нових імен

    def shared_targets(self) -> list[list[int]]:
        """Групи рядків, що претендують на одне ім'я."""
        rows = self._db.execute(
            "SELECT group_concat(id) FROM plan_row WHERE target_key IS NOT NULL"
            " AND problem IS NULL GROUP BY target_key HAVING count(*) > 1"
        )
        return [sorted(map(int, row[0].split(","))) for row in rows]

    def leaving(self, path_keys: Iterable[str]) -> set[str]:
        """Які з цих шляхів звільняться, бо файл звідти переїде."""
        rows = self._db.execute(
            "SELECT path_key FROM plan_row WHERE path_key IN (SELECT value FROM json_each(?))"
            " AND changed AND target_key <> path_key",
            (json.dumps(list(path_keys)),),
        )
        return {row[0] for row in rows}

    def album_artists_in(self, folder: Path) -> set[str]:
        """Виконавці альбому, записані зараз у файлах папки та її підпапок."""
        rows = self._db.execute(
            "SELECT DISTINCT coalesce(json_extract(track, '$.tags.albumartist'), '')"
            " FROM plan_row WHERE folder = ?1 OR substr(folder, 1, length(?2)) = ?2",
            (str(folder), str(folder) + os.sep),
        )
        return {row[0] for row in rows}


_FILTERS = {
    "all": "1",
    "sure": "status = 'sure'",
    "doubt": "status = 'doubt'",
    "missing": "status = 'missing'",
    "duplicates": "action = 'duplicate'",
    "singles": "action = 'single'",
    "problems": "problem IS NOT NULL",
    "changed": "changed",
}
FILTERS = tuple(_FILTERS)


def _batches(rows: Sequence[Any]) -> Iterator[Sequence[Any]]:
    for start in range(0, len(rows), _BATCH):
        yield rows[start : start + _BATCH]


def target_key(path: Path) -> str:
    """Windows не розрізняє регістр, тож однаковими вважаються й такі імена."""
    return os.path.normpath(path).casefold()


def _known_tags(item: PlannedChange) -> Tags:
    """Поки трек не впізнано, про його місце на альбомі відомо лише з підказок."""
    return item.tags if item.status is Status.SURE else item.hint


def album_key(item: PlannedChange) -> str:
    """Однаковий для треків одного альбому; порожній, якщо альбом невідомий."""
    tags = _known_tags(item)
    if not tags.album:
        return ""
    # Сингл часто зветься так само, як альбом, але його треки до альбому не належать.
    single = item.candidate is not None and item.candidate.primary_type == "Single"
    artist = normalize_artist(tags.albumartist or tags.artist)
    return f"{artist}/{normalize(tags.album)}{'/single' if single else ''}"


def _row(item: PlannedChange) -> tuple[Any, ...]:
    return (
        item.id or None,
        to_json(item.track),
        to_json(item.hint),
        item.managed,
        to_json(item.tags),
        to_json(item.match),
        to_json(item.candidate) if item.candidate else None,
        item.action,
        str(item.target) if item.target else None,
        to_json(item.origin) if item.origin else None,
        item.cover,
        item.problem,
        str(item.track.path),
    )


def _keys(item: PlannedChange) -> tuple[Any, ...]:
    known = _known_tags(item)
    return (
        target_key(item.track.path),
        str(item.track.path.parent),
        item.status,
        item.has_changes,
        song_key(item.candidate) if item.candidate else normalize(known.title),
        normalize_artist(known.artist),
        album_key(item),
        known.disc * 10_000 + known.track,
        known.recording_id,
        target_key(item.target) if item.target else None,
        str(item.track.path),
    )


def _item(row: sqlite3.Row) -> PlannedChange:
    track = track_from(row["track"])
    return PlannedChange(
        track=track,
        tags=tags_from(row["tags"]),
        id=row["id"],
        hint=tags_from(row["hint"]),
        managed=bool(row["managed"]),
        match=match_from(row["match"]),
        candidate=candidate_from(row["candidate"]),
        action=Action(row["action"]),
        target=Path(row["target"]) if row["target"] else None,
        origin=tags_from(row["origin"]) if row["origin"] else None,
        cover=row["cover"],
        problem=Problem(row["problem"]) if row["problem"] else None,
    )
