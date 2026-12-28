"""Тестова бібліотека: справжні аудіофайли з потрібними тегами."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

from opentagger.core.models import Tags
from opentagger.library.tags import write_tags

AUDIO = Path(__file__).parent / "audio"
FORMATS = ("flac", "mp3", "m4a", "ogg", "opus")
JPEG = b"\xff\xd8\xff\xe0" + b"cover" * 500
PNG = b"\x89PNG\r\n\x1a\n" + b"cover" * 500


def make_audio(path: Path, seconds: int = 10, cover: bytes | None = None, **tags: Any) -> Path:
    """Файл у форматі, який задає розширення; тривалість 10, 20 або 30 секунд."""
    path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(AUDIO / f"{seconds}{path.suffix}", path)
    if tags or cover:
        write_tags(path, Tags(**tags), cover)
    return path
