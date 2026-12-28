"""Журнал операцій: усе, що потрібно для скасування та відновлення після збою."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from opentagger.core.models import Tags
from opentagger.db.managed import ManagedFiles
from opentagger.db.records import tags_from, to_json
from opentagger.library.tags import Snapshot


class OperationState(StrEnum):
    APPLYING = "applying"
    APPLIED = "applied"
    UNDOING = "undoing"
    UNDONE = "undone"


class ChangeState(StrEnum):
    PENDING = "pending"
    DONE = "done"
    FAILED = "failed"
    UNDONE = "undone"


@dataclass(frozen=True, slots=True)
class Operation:
    """Одне натискання «Застосувати»."""

    id: int
    root: Path
    started_at: str
    state: OperationState
    done: int
    failed: int


@dataclass(frozen=True, slots=True)
class Placement:
    """Що програма знає про файл на певному місці: чи розкладала його й звідки він родом."""

    managed: bool = False
    origin: Tags | None = None


@dataclass(slots=True)
class Change:
    """Одна зміна одного файлу. `old` і `new` порожні, якщо файл лише переноситься."""

    source: Path
    target: Path
    old: Snapshot | None = None
    new: Tags | None = None
    cover: str = ""
    before: Placement = Placement()
    after: Placement = Placement()
    state: ChangeState = ChangeState.PENDING
    error: str = ""
    id: int = 0


_CHANGES = "SELECT * FROM change WHERE operation = ? AND state IN (SELECT value FROM json_each(?))"


class Journal:
    """Кожен запис потрапляє на диск раніше, ніж змінюється файл."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db
        self._managed = ManagedFiles(db)

    # Операції

    def start(self, root: Path) -> int:
        now = datetime.now().isoformat(" ", "seconds")
        row = self._db.execute(
            "INSERT INTO operation (root, started_at, state) VALUES (?, ?, ?) RETURNING id",
            (str(root), now, OperationState.APPLYING),
        ).fetchone()
        return int(row[0])

    def set_state(self, operation: int, state: OperationState) -> None:
        self._db.execute("UPDATE operation SET state = ? WHERE id = ?", (state, operation))

    def drop_pending(self, operation: int) -> None:
        """Забути зміни, до яких після зупинки так і не дійшло."""
        self._db.execute(
            "DELETE FROM change WHERE operation = ? AND state = ?", (operation, ChangeState.PENDING)
        )

    def finish(self, operation: int) -> None:
        """Операція без жодної зміни в історії не потрібна."""
        self.set_state(operation, OperationState.APPLIED)
        self._db.execute(
            "DELETE FROM operation WHERE id = ?1"
            " AND NOT EXISTS (SELECT 1 FROM change WHERE operation = ?1)",
            (operation,),
        )

    def operations(self) -> list[Operation]:
        """Історія, найновіші перші."""
        rows = self._db.execute(
            "SELECT o.id, o.root, o.started_at, o.state,"
            " count(*) FILTER (WHERE c.state IN ('done', 'undone')) AS done,"
            " count(*) FILTER (WHERE c.state = 'failed') AS failed"
            " FROM operation o LEFT JOIN change c ON c.operation = o.id"
            " GROUP BY o.id ORDER BY o.id DESC"
        )
        return [Operation(r[0], Path(r[1]), r[2], OperationState(r[3]), r[4], r[5]) for r in rows]

    # Зміни

    def add(self, operation: int, changes: Sequence[Change]) -> None:
        """Записати наміри одним надійним записом на диск."""
        self._db.execute("BEGIN")
        for change in changes:
            row = self._db.execute(
                "INSERT INTO change (operation, source, target, old_tags, new_tags, cover,"
                " before, after, state, error) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) RETURNING id",
                (
                    operation,
                    str(change.source),
                    str(change.target),
                    change.old.data if change.old else None,
                    to_json(change.new) if change.new else None,
                    change.cover,
                    _placement_json(change.before),
                    _placement_json(change.after),
                    change.state,
                    change.error,
                ),
            ).fetchone()
            change.id = row[0]
            for position, data in enumerate(change.old.pictures if change.old else ()):
                digest = hashlib.sha256(data).digest()
                self._db.execute("INSERT OR IGNORE INTO picture VALUES (?, ?)", (digest, data))
                self._db.execute(
                    "INSERT INTO change_picture VALUES (?, ?, ?)", (change.id, position, digest)
                )
        self._db.execute("COMMIT")

    def settle(self, changes: Iterable[Change]) -> None:
        """Записати, чим закінчилися зміни, і де тепер лежать файли."""
        self._db.execute("BEGIN")
        for change in changes:
            self._db.execute(
                "UPDATE change SET state = ?, error = ?, new_tags = ? WHERE id = ?",
                (
                    change.state,
                    change.error,
                    to_json(change.new) if change.new else None,
                    change.id,
                ),
            )
            if change.error:
                continue
            if change.state is ChangeState.DONE:
                self._place(change.source, change.target, change.after)
            elif change.state is ChangeState.UNDONE:
                self._place(change.target, change.source, change.before)
        self._db.execute("COMMIT")

    def _place(self, left: Path, arrived: Path, placement: Placement) -> None:
        self._managed.move(left, arrived, placement.managed, placement.origin)

    def sources(self, operation: int) -> set[Path]:
        """Файли, наміри щодо яких уже записано."""
        rows = self._db.execute("SELECT source FROM change WHERE operation = ?", (operation,))
        return {Path(row[0]) for row in rows}

    def changes(
        self, operation: int, *states: ChangeState, newest_first: bool = False, batch: int = 50
    ) -> Iterator[list[Change]]:
        """Зміни пакетами. Стани пакета можна змінювати під час обходу."""
        order, sign = ("DESC", "<") if newest_first else ("ASC", ">")
        last = 1 << 62 if newest_first else 0
        while True:
            rows = self._db.execute(
                f"{_CHANGES} AND id {sign} ? ORDER BY id {order} LIMIT ?",
                (operation, json.dumps(states), last, batch),
            ).fetchall()
            if not rows:
                return
            last = rows[-1]["id"]
            yield [self._change(row) for row in rows]

    def errors(
        self, operation: int, *states: ChangeState, limit: int = 100
    ) -> list[tuple[Path, str]]:
        """Файли, які не вдалося змінити або повернути, і причини."""
        rows = self._db.execute(
            "SELECT source, error FROM change WHERE operation = ? AND error <> ''"
            " AND state IN (SELECT value FROM json_each(?)) ORDER BY id LIMIT ?",
            (operation, json.dumps(states), limit),
        )
        return [(Path(source), error) for source, error in rows]

    def clear_errors(self, operation: int, *states: ChangeState) -> None:
        """Нова спроба не має бачити помилок попередньої."""
        self._db.execute(
            "UPDATE change SET error = '' WHERE operation = ?"
            " AND state IN (SELECT value FROM json_each(?))",
            (operation, json.dumps(states)),
        )

    def count(self, operation: int, state: ChangeState) -> int:
        row = self._db.execute(
            "SELECT count(*) FROM change WHERE operation = ? AND state = ?", (operation, state)
        ).fetchone()
        return int(row[0])

    def folders(self, operation: int, column: str, state: ChangeState) -> set[Path]:
        """Папки, звідки (source) або куди (target) переносилися файли."""
        query = {
            "source": "SELECT DISTINCT source FROM change WHERE operation = ? AND state = ?",
            "target": "SELECT DISTINCT target FROM change WHERE operation = ? AND state = ?",
        }[column]
        return {Path(row[0]).parent for row in self._db.execute(query, (operation, state))}

    def _change(self, row: sqlite3.Row) -> Change:
        old = None
        if row["old_tags"] is not None:
            pictures = self._db.execute(
                "SELECT p.data FROM change_picture c JOIN picture p ON p.hash = c.picture"
                " WHERE c.change = ? ORDER BY c.position",
                (row["id"],),
            )
            old = Snapshot(row["old_tags"], tuple(picture[0] for picture in pictures))
        return Change(
            source=Path(row["source"]),
            target=Path(row["target"]),
            old=old,
            new=tags_from(row["new_tags"]) if row["new_tags"] else None,
            cover=row["cover"],
            before=_placement(row["before"]),
            after=_placement(row["after"]),
            state=ChangeState(row["state"]),
            error=row["error"],
            id=row["id"],
        )


def _placement_json(placement: Placement) -> str | None:
    """NULL — файл не розкладали; JSON null — лежить в альбомі; об'єкт — справжній альбом."""
    return to_json(placement.origin) if placement.managed else None


def _placement(text: str | None) -> Placement:
    if text is None:
        return Placement()
    return Placement(True, None if text == "null" else tags_from(text))
