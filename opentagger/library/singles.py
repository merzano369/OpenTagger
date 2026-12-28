"""Спільна папка Singles: сингли та одиночні треки з альбомів."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from opentagger.core.control import JobControl
from opentagger.core.models import Action, PlannedChange, Status, Tags
from opentagger.core.pipeline import Phase
from opentagger.core.settings import Settings
from opentagger.db.plan import PlanStore, album_key

SINGLES = "Singles"
LONELY = "Singles (з альбомів)"
VARIOUS = "Various Artists"
_SUBFOLDERS = {SINGLES: "Сингли", LONELY: "Окремі треки з альбомів"}


def singles_folder(album: str, split: bool) -> Path:
    """Папка для треку з таким тегом альбому відносно бібліотеки."""
    return Path(SINGLES, _SUBFOLDERS[album]) if split else Path(SINGLES)


def forget_singles(tags: Tags) -> Tags:
    """Без даних програми «Singles» у тегу альбому — не альбом, а номер 1 — не номер."""
    if tags.album not in _SUBFOLDERS:
        return tags
    return replace(tags, album="", albumartist="", track=0, disc=0)


def restore_origin(tags: Tags, origin: Tags) -> Tags:
    """Теги зі справжнім альбомом замість «Singles»."""
    return replace(
        tags,
        album=origin.album,
        albumartist=origin.albumartist,
        track=origin.track,
        disc=origin.disc,
        release_id=origin.release_id,
    )


class SinglesStep:
    """Крок конвеєра. Повернення в альбом відбувається саме собою: коли треків альбому стало
    більше за поріг, крок просто не чіпає трек, а справжні теги він уже має."""

    name = "singles"
    phase = Phase.ARRANGE

    def __init__(self, root: Path, settings: Settings) -> None:
        self._root = root
        self._settings = settings

    def run(self, plan: PlanStore, control: JobControl) -> None:
        everyone_various = plan.album_artists_in(self._root / SINGLES) == {VARIOUS}
        for batch in plan.batches(Status.SURE):
            control.checkpoint()
            items = [item for item in batch if item.action is Action.ARRANGE]
            sizes = plan.album_sizes({album_key(item) for item in items})
            moved = []
            for item in items:
                if album := self._singles_album(item, sizes[album_key(item)]):
                    _move(item, album, VARIOUS if everyone_various else item.tags.albumartist)
                    moved.append(item)
            plan.save(moved)

    def _singles_album(self, item: PlannedChange, album_size: int) -> str:
        """Тег альбому для треку, якому місце в Singles, або порожній рядок."""
        s = self._settings
        if s.single_releases and item.candidate and item.candidate.primary_type == "Single":
            return SINGLES
        if s.lonely_tracks and album_size <= s.lonely_threshold:
            return LONELY if s.split_singles else SINGLES
        return ""


def _move(item: PlannedChange, album: str, albumartist: str) -> None:
    tags = item.tags
    item.action = Action.SINGLE
    item.origin = Tags(
        album=tags.album,
        albumartist=tags.albumartist,
        track=tags.track,
        disc=tags.disc,
        release_id=tags.release_id,
    )
    # Без MBID релізу плеєр не розкладе Singles назад на окремі альбоми.
    item.tags = replace(tags, album=album, albumartist=albumartist, track=1, disc=1, release_id="")
