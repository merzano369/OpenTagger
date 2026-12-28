"""Дії з файлами, після збою яких на диску завжди лишається цілий файл."""

from __future__ import annotations

import errno
import filecmp
import os
import shutil
from collections.abc import Callable
from pathlib import Path

from opentagger.files.paths import exists, io_path
from opentagger.library.scan import TEMP_PREFIX

_OTHER_DEVICE = {errno.EXDEV, 17}  # 17 — код помилки Windows ERROR_NOT_SAME_DEVICE
# У Windows перейменування відмовляє, якщо місце зайняте, а в POSIX мовчки затирає ціль.
_RENAME_IS_SAFE = os.name == "nt"
_NO_HARD_LINKS = {errno.EPERM, errno.ENOTSUP, errno.EMLINK, errno.ENOSYS}


def temp_path(path: Path) -> Path:
    """Тимчасовий файл поруч; розширення збережено, бо за ним визначають формат."""
    return path.with_name(TEMP_PREFIX + path.name)


def same_file(one: Path, two: Path) -> bool:
    return exists(one) and exists(two) and io_path(one).samefile(io_path(two))


def two_names(one: Path, two: Path) -> bool:
    """Файл під двома іменами: збій стався між новим посиланням і видаленням старого імені."""
    # Імена, що різняться лише регістром, можуть бути одним записом у папці.
    return str(one).casefold() != str(two).casefold() and same_file(one, two)


def occupied(target: Path, source: Path) -> bool:
    """Чи зайняте місце іншим файлом. Зміна лише регістру імені місця не займає."""
    return exists(target) and not same_file(source, target)


def rewrite(path: Path, change: Callable[[Path], None]) -> None:
    """Змінити копію файлу й одним рухом поставити її на місце оригіналу."""
    source, temp = io_path(path), io_path(temp_path(path))
    try:
        shutil.copy(source, temp)
        change(temp)
        _flush(temp)
        temp.replace(source)
    finally:
        temp.unlink(missing_ok=True)


def move(source: Path, target: Path) -> None:
    """Перенести файл, ніколи не перезаписуючи наявний."""
    source, target = io_path(source), io_path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        _rename(source, target)
    except OSError as error:
        if isinstance(error, FileExistsError):
            raise
        if error.errno not in _OTHER_DEVICE and getattr(error, "winerror", 0) not in _OTHER_DEVICE:
            raise
        _move_between_devices(source, target)


def _rename(source: Path, target: Path) -> None:
    if two_names(source, target):
        source.unlink()
        return
    if _RENAME_IS_SAFE or same_file(source, target):
        source.rename(target)
        return
    try:
        os.link(source, target)
    except OSError as error:
        if error.errno not in _NO_HARD_LINKS:
            raise
        if exists(target):
            raise FileExistsError(errno.EEXIST, "місце зайняте", str(target)) from error
        source.rename(target)
    else:
        source.unlink()


def _move_between_devices(source: Path, target: Path) -> None:
    temp = temp_path(target)
    try:
        shutil.copy2(source, temp)
        _flush(temp)
        if not filecmp.cmp(source, temp, shallow=False):
            raise OSError(errno.EIO, "копія не збігається з оригіналом", str(source))
        _rename(temp, target)
    finally:
        temp.unlink(missing_ok=True)
    source.unlink()


def _flush(path: Path) -> None:
    """Дочекатися запису на диск: інакше після вимкнення світла файл міг би бути порожнім."""
    with path.open("r+b") as file:
        os.fsync(file.fileno())
