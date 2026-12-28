"""Обхід бібліотеки й читання тегів."""

from __future__ import annotations

import os
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from itertools import islice
from pathlib import Path

from opentagger.core.control import JobControl
from opentagger.core.models import AUDIO_SUFFIXES, PlannedChange, Problem, Tags, Track
from opentagger.core.pipeline import Phase
from opentagger.db.caches import FileCache
from opentagger.db.managed import ManagedFiles
from opentagger.db.plan import PlanStore
from opentagger.files.paths import io_path, unlimited
from opentagger.library.singles import forget_singles, restore_origin
from opentagger.library.tags import read_track
from opentagger.matching.filename import complete_hint

TEMP_PREFIX = ".opentagger-"
_BATCH = 500


def duplicates_dir(root: Path) -> Path:
    """Папка поруч із бібліотекою; для кореня диска — всередині, бо поруч місця нема."""
    return root.with_name(f"{root.name}_дублікати") if root.name else root / "_дублікати"


def audio_files(root: Path) -> Iterator[Path]:
    """Аудіофайли в сталому порядку, без папки дублікатів і тимчасових файлів."""
    skipped = duplicates_dir(root)
    start = unlimited(root)
    for folder, folders, files in os.walk(start):
        here = root / Path(folder).relative_to(start)
        folders[:] = sorted(name for name in folders if here / name != skipped)
        for name in sorted(files):
            if Path(name).suffix.lower() in AUDIO_SUFFIXES and not name.startswith(TEMP_PREFIX):
                yield here / name


class ScanStep:
    """Крок конвеєра: наповнює план файлами бібліотеки."""

    name = "scan"
    phase = Phase.ANALYSE

    def __init__(self, root: Path, cache: FileCache, managed: ManagedFiles, workers: int) -> None:
        self._root = root
        self._cache = cache
        self._managed = managed
        self._workers = workers

    def run(self, plan: PlanStore, control: JobControl) -> None:
        plan.start(self._root)
        files = audio_files(self._root)
        done = 0
        with ThreadPoolExecutor(self._workers) as pool:
            while batch := list(islice(files, _BATCH)):
                tracks = self._read(batch, pool)
                managed = self._managed.get(track.path for track in tracks)
                plan.save(self._item(track, managed) for track in tracks)
                done += len(tracks)
                control.step(self.name, done)
        self._cache.forget_missing(self._root)

    def _read(self, paths: list[Path], pool: ThreadPoolExecutor) -> list[Track]:
        stats = [s for s in pool.map(_stat, paths) if s]
        known = self._cache.get(stats)
        fresh = [t for t in pool.map(_read, [s[0] for s in stats if s[0] not in known]) if t]
        self._cache.put(fresh)
        known |= {track.path: track for track in fresh}
        return [known[path] for path, _, _ in stats if path in known]

    def _item(self, track: Track, managed: dict[Path, Tags | None]) -> PlannedChange:
        origin = managed.get(track.path)
        # Для файлу в Singles шукати треба за справжнім альбомом, а не за тим, що в тегах.
        tags = restore_origin(track.tags, origin) if origin else forget_singles(track.tags)
        return PlannedChange(
            track=track,
            tags=track.tags,
            hint=complete_hint(tags, track.path.relative_to(self._root)),
            managed=track.path in managed,
            problem=Problem.UNREADABLE if track.error else None,
        )


def _stat(path: Path) -> tuple[Path, int, int] | None:
    """None, якщо файл зник під час сканування."""
    try:
        stat = io_path(path).stat()
    except OSError:
        return None
    return path, stat.st_size, stat.st_mtime_ns


def _read(path: Path) -> Track | None:
    try:
        return read_track(path)
    except OSError:
        return None
