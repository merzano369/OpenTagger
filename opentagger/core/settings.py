"""Налаштування програми й перевірка їхніх значень."""

from __future__ import annotations

import os
from dataclasses import dataclass, fields, replace
from enum import StrEnum
from typing import Any, get_type_hints

DEFAULT_TEMPLATE = "{albumartist}/{album}/{track:02} - {title}"
DEFAULT_SINGLES_TEMPLATE = "{artist} - {title}"
COVER_SIZES = (250, 500, 1200)


class GenreMode(StrEnum):
    """Звідки брати жанр: нізвідки, з підпапок верхнього рівня чи з назви самої бібліотеки."""

    OFF = "off"
    SUBFOLDERS = "subfolders"
    SELECTED = "selected"


class Theme(StrEnum):
    SYSTEM = "system"
    LIGHT = "light"
    DARK = "dark"


@dataclass(frozen=True, slots=True)
class Settings:
    """Усі налаштування. Стандартні значення живуть лише тут."""

    genre_mode: GenreMode = GenreMode.OFF
    duplicates: bool = True
    single_releases: bool = True
    lonely_tracks: bool = True
    lonely_threshold: int = 1
    split_singles: bool = False
    template: str = DEFAULT_TEMPLATE
    singles_template: str = DEFAULT_SINGLES_TEMPLATE
    sure_score: float = 90.0
    missing_score: float = 60.0
    rival_margin: float = 5.0
    duration_tolerance: float = 3.0
    acoustid_key: str = ""
    distrust_tags: bool = False
    covers: bool = True
    covers_replace: bool = False
    cover_size: int = 500
    music_db: str = ""
    workers: int = max(1, (os.cpu_count() or 2) - 1)
    slow_disk: bool = False
    theme: Theme = Theme.SYSTEM

    def __post_init__(self) -> None:
        if not 0 <= self.missing_score <= self.sure_score <= 100:
            raise ValueError("Пороги мають іти так: 0 ≤ «не знайдено» ≤ «впевнено» ≤ 100")
        if self.lonely_threshold < 1:
            raise ValueError("Поріг Singles має бути не менший за 1")
        if self.workers < 1:
            raise ValueError("Кількість потоків має бути не менша за 1")
        if self.duration_tolerance < 0 or self.rival_margin < 0:
            raise ValueError("Допуск тривалості й відрив не можуть бути від'ємні")
        if self.cover_size not in COVER_SIZES:
            raise ValueError(f"Розмір обкладинки має бути одним із {COVER_SIZES}")

    @property
    def read_workers(self) -> int:
        """HDD і флешки повільнішають від паралельного читання."""
        return min(2, self.workers) if self.slow_disk else self.workers

    def with_value(self, name: str, raw: str) -> Settings:
        """Копія з одним значенням, заданим текстом (для CLI)."""
        return replace(self, **{name: _parse(name, raw)})

    @classmethod
    def from_stored(cls, stored: dict[str, Any]) -> Settings:
        """Зайві ключі від інших версій програми ігноруються."""
        types = get_type_hints(cls)
        known = {f.name for f in fields(cls)}
        return cls(**{name: types[name](v) for name, v in stored.items() if name in known})


def _parse(name: str, raw: str) -> Any:
    types = get_type_hints(Settings)
    if name not in {f.name for f in fields(Settings)}:
        raise ValueError(f"Невідоме налаштування: {name}")
    if types[name] is bool:
        values = {"1": True, "true": True, "on": True, "0": False, "false": False, "off": False}
        if raw.lower() not in values:
            raise ValueError(f"{name}: очікується on або off")
        return values[raw.lower()]
    try:
        return types[name](raw)
    except ValueError as error:
        raise ValueError(f"{name}: неправильне значення «{raw}»") from error
