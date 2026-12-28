"""Файли, які вже розклала програма, та справжні альбоми треків у Singles."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path

from opentagger.core.models import Tags
from opentagger.db.records import tags_from


class ManagedFiles:
    """Шлях → справжнє місце на альбомі (None для файлу, що лежить в альбомі)."""

    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def get(self, paths: Iterable[Path]) -> dict[Path, Tags | None]:
        rows = self._db.execute(
            "SELECT m.path, m.origin FROM json_each(?) w JOIN managed_file m ON m.path = w.value",
            (json.dumps([str(path) for path in paths]),),
        )
        return {Path(path): tags_from(origin) if origin else None for path, origin in rows}
