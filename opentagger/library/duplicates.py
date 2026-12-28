"""Пошук дублікатів. Зайві копії переносяться в окрему папку, а не видаляються."""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import replace
from pathlib import Path

from opentagger.core.control import JobControl
from opentagger.core.models import Action, PlannedChange
from opentagger.core.pipeline import Phase
from opentagger.core.settings import Settings
from opentagger.db.plan import PlanStore, album_key
from opentagger.files.paths import free_path
from opentagger.library.scan import duplicates_dir

_COPY_MARK = re.compile(r"\(\d+\)$")


class DuplicatesStep:
    """Крок конвеєра: з кількох копій лишає найкращу на найкращому місці."""

    name = "duplicates"
    phase = Phase.ARRANGE

    def __init__(self, root: Path, settings: Settings) -> None:
        self._root = root
        self._target = duplicates_dir(root)
        self._settings = settings

    def run(self, plan: PlanStore, control: JobControl) -> None:
        # Другий прохід бачить лише те, що лишив перший.
        for find in (plan.same_songs, plan.same_recordings):
            for ids in find():
                control.checkpoint()
                items = plan.get(ids)
                for group in self._same_length(items):
                    if len(group) > 1:
                        self._resolve(group, plan)
                plan.save(items)

    def _same_length(self, items: Sequence[PlannedChange]) -> Iterator[list[PlannedChange]]:
        """Копії відрізняються тривалістю не більше ніж на допуск."""
        group: list[PlannedChange] = []
        for item in sorted(items, key=lambda i: (i.track.duration, i.id)):
            limit = self._settings.duration_tolerance
            if group and item.track.duration - group[0].track.duration > limit:
                yield group
                group = []
            group.append(item)
        yield group

    def _resolve(self, group: list[PlannedChange], plan: PlanStore) -> None:
        kept = []
        for place in _places(group):
            best = max(place, key=_rank)
            kept.append(best)
            _inherit_genre(best, place)
            self._discard([item for item in place if item is not best])

        sizes = plan.album_sizes({album_key(item) for item in kept})
        albums = [item for item in kept if self._in_album(item, sizes)]
        singles = [item for item in kept if item not in albums]
        if not singles:
            return  # Трек на двох повних альбомах — не дублікат.
        best = max(singles, key=_rank)
        if not albums:
            self._discard([item for item in singles if item is not best])
            return
        worst = min(albums, key=_rank)
        if best.track.quality > worst.track.quality:
            genre = worst.tags.genre or best.tags.genre
            best.tags = replace(worst.tags, genre=genre)
            best.candidate = worst.candidate
            singles.remove(best)
            singles.append(worst)
        self._discard(singles)

    def _in_album(self, item: PlannedChange, sizes: dict[str, int]) -> bool:
        s = self._settings
        if s.single_releases and item.candidate and item.candidate.primary_type == "Single":
            return False
        return sizes.get(album_key(item), 0) > (s.lonely_threshold if s.lonely_tracks else 1)

    def _discard(self, items: Sequence[PlannedChange]) -> None:
        for item in items:
            item.action = Action.DUPLICATE
            item.tags = item.track.tags
            item.target = free_path(self._target / item.track.path.relative_to(self._root))


def _inherit_genre(best: PlannedChange, place: Sequence[PlannedChange]) -> None:
    """Жанр не береться з бази, тож разом із гіршою копією він зник би назавжди."""
    if not best.tags.genre:
        genre = next((item.tags.genre for item in place if item.tags.genre), "")
        best.tags = replace(best.tags, genre=genre)


def _places(group: Sequence[PlannedChange]) -> list[list[PlannedChange]]:
    """Копії в одній папці або на одному місці того самого альбому претендують на одне місце."""
    places: list[list[PlannedChange]] = []
    for item in group:
        same = [place for place in places if any(_same_place(item, other) for other in place)]
        places = [place for place in places if place not in same]
        places.append([*(other for place in same for other in place), item])
    return places


def _same_place(one: PlannedChange, two: PlannedChange) -> bool:
    if one.track.path.parent == two.track.path.parent:
        return True
    where = [(album_key(i), i.tags.disc, i.tags.track) for i in (one, two)]
    return where[0] == where[1]


def _rank(item: PlannedChange) -> tuple[object, ...]:
    """Якість, потім ім'я без «(1)», потім коротший шлях; id робить вибір однозначним."""
    path = item.track.path
    clean = not _COPY_MARK.search(path.stem)
    return (item.track.quality, clean, -len(str(path)), -item.id)
