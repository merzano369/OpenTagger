"""Тестова бібліотека: справжні аудіофайли з потрібними тегами."""

from __future__ import annotations

import shutil
from dataclasses import replace
from pathlib import Path
from typing import Any

from opentagger.core.control import JobControl
from opentagger.core.models import PlannedChange, Tags
from opentagger.core.service import OpenTagger
from opentagger.library.tags import write_tags

AUDIO = Path(__file__).parent / "audio"
FORMATS = ("flac", "mp3", "m4a", "ogg", "opus")
JPEG = b"\xff\xd8\xff\xe0" + b"cover" * 500
PNG = b"\x89PNG\r\n\x1a\n" + b"cover" * 500


def make_audio(path: Path, seconds: int = 10, cover: bytes | None = None, **tags: Any) -> Path:
    """Файл у форматі, який задає розширення; тривалість 10, 20 або 30 секунд."""
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(AUDIO / f"{seconds}{path.suffix.lower()}", path)
    if tags or cover:
        write_tags(path, Tags(**tags), cover)
    return path


def rows(app: OpenTagger) -> list[PlannedChange]:
    return app.plan.get(app.plan.ids())


class Library:
    """Бібліотека на диску плюс програма, що з нею працює."""

    def __init__(self, app: OpenTagger, root: Path) -> None:
        self.app = app
        self.root = root

    def add(self, path: str, title: str, artist: str, seconds: int = 10, **tags: Any) -> Path:
        return make_audio(self.root / path, seconds, title=title, artist=artist, **tags)

    def album(self, folder: str, name: str, suffix: str = "mp3", skip: str = "") -> None:
        """Цілий альбом із тестового каталогу, крім треку `skip`."""
        artist, songs = ALBUMS[name]
        for number, (title, seconds) in enumerate(songs, start=1):
            if title != skip:
                path = f"{folder}/{number:02} {title}.{suffix}"
                self.add(path, title, artist, seconds, album=name, track=number)

    def configure(self, **changes: Any) -> None:
        self.app.save_settings(replace(self.app.settings, **changes))

    def scan(self) -> dict[str, PlannedChange]:
        """План: відносний шлях → рядок."""
        self.app.scan(self.root, JobControl())
        return {i.track.path.relative_to(self.root).as_posix(): i for i in rows(self.app)}


ALBUMS = {
    "First Flight": (
        "The Rockets",
        [("Lift Off", 10), ("Home", 20), ("Orbit", 30), ("Falling Star", 10), ("Return", 20)],
    ),
    "North": ("Anna Lind", [("Home", 20), ("Harbour", 30), ("Snow", 10)]),
    "South": ("Anna Lind", [("Harbour", 30), ("Sand", 20), ("Heat", 10)]),
}
