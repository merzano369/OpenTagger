"""Жанр з назви папки."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from opentagger.core.control import JobControl
from opentagger.core.models import PlannedChange
from opentagger.core.pipeline import Phase
from opentagger.core.settings import GenreMode
from opentagger.db.plan import PlanStore
from opentagger.library.singles import SINGLES
from opentagger.matching.normalize import normalize_artist


class GenreStep:
    """Крок конвеєра. Іде до розпізнавання: пізніше файли переїдуть з папок жанрів."""

    name = "genre"
    phase = Phase.ANALYSE

    def __init__(self, root: Path, mode: GenreMode) -> None:
        self._root = root
        self._mode = mode

    def run(self, plan: PlanStore, control: JobControl) -> None:
        for items in plan.batches():
            control.checkpoint()
            changed = []
            for item in items:
                genre = self._genre(item)
                if genre and genre != item.tags.genre:
                    item.tags = replace(item.tags, genre=genre)
                    changed.append(item)
            plan.save(changed)

    def _genre(self, item: PlannedChange) -> str:
        if self._mode is GenreMode.SELECTED:
            return self._root.name
        parts = item.track.path.relative_to(self._root).parts
        # Після розкладки папка верхнього рівня — це виконавець або Singles, а не жанр.
        if item.managed or len(parts) < 2 or parts[0] == SINGLES:
            return ""
        people = {normalize_artist(name) for name in (item.hint.artist, item.hint.albumartist)}
        return "" if normalize_artist(parts[0]) in people else parts[0]
