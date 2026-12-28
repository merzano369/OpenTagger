"""Файли, які вже розклала програма, та справжні альбоми треків у Singles."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterable
from pathlib import Path

from opentagger.core.models import Tags
from opentagger.db.records import tags_from, to_json


class ManagedFiles:
    """Шлях → справжнє місце на альбомі (None для файлу, що лежить в альбомі)."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def get(self, paths: Iterable[Path]) -> dict[Path, Tags | None]:
        wanted = {_key(path): path for path in paths}
        rows = self._db.execute(
            "SELECT m.path, m.origin FROM json_each(?) w JOIN managed_file m ON m.path = w.value",
            (json.dumps(list(wanted)),),
        )
        return {wanted[key]: tags_from(origin) if origin else None for key, origin in rows}

    def move(self, left: Path, arrived: Path, managed: bool, origin: Tags | None) -> None:
        """Файл переїхав; `managed` — чи пам'ятати його на новому місці."""
        self._db.execute("DELETE FROM managed_file WHERE path = ?", (_key(left),))
        if managed:
            self._db.execute(
                "REPLACE INTO managed_file VALUES (?, ?)",
                (_key(arrived), to_json(origin) if origin else None),
            )


def _key(path: Path) -> str:
    """У Windows папка на диску може зватися singles, а не Singles."""
    return os.path.normcase(path)
