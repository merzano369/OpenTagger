"""Шляхи файлів: довгі імена у Windows і вільні імена."""

from __future__ import annotations

import os
from itertools import count
from pathlib import Path

_WINDOWS_LIMIT = 248


def io_path(path: Path) -> Path:
    """Шлях, придатний для файлових операцій, навіть якщо він довший за 260 символів."""
    return path if len(str(path)) < _WINDOWS_LIMIT else unlimited(path)


def unlimited(path: Path) -> Path:
    """Той самий шлях без обмеження довжини — зокрема для обходу папок, глибина яких невідома."""
    text = str(path.absolute())
    if os.name != "nt" or text.startswith("\\\\?\\"):
        return path
    return Path("\\\\?\\UNC" + text[1:] if text.startswith("\\\\") else "\\\\?\\" + text)


def exists(path: Path) -> bool:
    return os.path.lexists(io_path(path))


def free_path(path: Path) -> Path:
    """Сам шлях або «назва (2)», якщо він зайнятий."""
    if not exists(path):
        return path
    return next(
        candidate
        for number in count(2)
        if not exists(candidate := path.with_stem(f"{path.stem} ({number})"))
    )
