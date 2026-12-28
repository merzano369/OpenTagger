"""Імена файлів за шаблоном."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import replace
from pathlib import Path
from string import Formatter
from typing import Any

from opentagger.core.control import JobControl
from opentagger.core.models import Action, PlannedChange, Problem, Status, Tags
from opentagger.core.pipeline import Phase
from opentagger.core.settings import Settings
from opentagger.db.plan import PlanStore, target_key
from opentagger.files.paths import exists
from opentagger.library.singles import singles_folder

FIELDS = ("artist", "albumartist", "album", "title", "track", "disc", "year", "genre")
PRESETS = (
    "{albumartist}/{album}/{track:02} - {title}",
    "{albumartist}/{year} - {album}/{track:02} - {title}",
    "{genre}/{albumartist}/{album}/{track:02} - {title}",
    "{albumartist} - {album}/{track:02}. {artist} - {title}",
)
EXAMPLE = Tags(
    title="Дорога додому", artist="Північний Вітер", album="Світанок",
    albumartist="Північний Вітер", track=2, disc=1, date="2001-08-24", genre="Рок",
)  # fmt: skip
_UNKNOWN = "Невідомо"
_REPLACED = str.maketrans({"/": "-", "\\": "-", "|": "-", ":": " -", '"': "'"})
_FORBIDDEN = re.compile(r"[<>?*\x00-\x1f\x7f]")
_RESERVED = re.compile(r"^(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?=\.|$)", re.IGNORECASE)
# Файлові системи Linux обмежують ім'я 255 байтами, Windows — 255 символами.
_MAX_NAME_BYTES = 200
# Запас до 260 символів, які розуміють старі програми та плеєри.
_MAX_PATH = 245
_MIN_NAME = 20


class Template:
    """Перевірений шаблон; «/» у ньому розділяє папки."""

    def __init__(self, text: str) -> None:
        self._parts = [part.strip() for part in text.replace("\\", "/").split("/")]
        if not all(self._parts):
            raise ValueError("Шаблон має порожню назву папки або файлу")
        self._names: set[str] = set()
        try:
            for _, name, _, conversion in Formatter().parse(text):
                if name is None:
                    continue
                if name not in FIELDS or conversion:
                    raise ValueError(f"Невідоме поле {{{name}}}. Є такі: {', '.join(FIELDS)}")
                self._names.add(name)
            self.render(EXAMPLE)
        except (ValueError, IndexError) as error:
            raise ValueError(f"Неправильний шаблон: {error}") from error
        if "title" not in "".join(self._parts[-1:]):
            raise ValueError("Ім'я файлу в шаблоні має містити {title}")

    def render(self, tags: Tags, discs: int = 1) -> Path:
        """Відносний шлях без розширення."""
        values: dict[str, Any] = {name: getattr(tags, name) for name in FIELDS if name != "year"}
        values["year"] = tags.date[:4]
        values = {k: v if isinstance(v, int) else clean_name(v) for k, v in values.items()}
        parts = [part.format(**values) for part in self._parts]
        if discs > 1 and "disc" not in self._names:
            parts[-1] = f"{tags.disc}-{parts[-1]}"
        return Path(*(clean_name(part) for part in parts))


def clean_name(text: str) -> str:
    """Ім'я, дозволене і у Windows, і в Linux."""
    text = _FORBIDDEN.sub("", unicodedata.normalize("NFC", text).translate(_REPLACED))
    text = _shorten(" ".join(text.split()), _MAX_NAME_BYTES).strip().rstrip(". ")
    return _RESERVED.sub(r"\1_", text) or _UNKNOWN


def _shorten(text: str, size: int) -> str:
    return text.encode("utf-8")[:size].decode("utf-8", "ignore")


def fit_path(root: Path, relative: Path, suffix: str) -> Path:
    """Повний шлях; найдовші частини вкорочуються, поки він не вміститься в межі Windows."""
    parts = list(relative.parts)
    while len(str(root.joinpath(*parts))) + len(suffix) > _MAX_PATH:
        longest = max(range(len(parts)), key=lambda i: len(parts[i]))
        if len(parts[longest]) <= _MIN_NAME:
            break
        parts[longest] = parts[longest][:-1].rstrip(". ")
    return root.joinpath(*parts[:-1], parts[-1] + suffix)


class NamingStep:
    """Крок конвеєра: нові шляхи й пошук конфліктів."""

    name = "naming"
    phase = Phase.ARRANGE

    def __init__(self, root: Path, settings: Settings) -> None:
        self._root = root
        self._split = settings.split_singles
        self._template = Template(settings.template)
        self._singles = Template(settings.singles_template)

    def run(self, plan: PlanStore, control: JobControl) -> None:
        for batch in plan.batches(Status.SURE):
            control.checkpoint()
            items = [item for item in batch if item.action is not Action.DUPLICATE]
            for item in items:
                item.target = self._target(item)
            plan.save(items)
        for group in plan.shared_targets():
            items = plan.get(group)
            # Файл, що вже на місці, лишається; решта показується як конфлікт.
            owner = next((i for i in items if not i.moves), items[0])
            _refuse(plan, [item for item in items if item is not owner])
        # Кожна відмова лишає файл на старому місці, а воно могло бути потрібне іншому.
        while self._refuse_blocked(plan, control):
            pass

    def _target(self, item: PlannedChange) -> Path:
        suffix = item.track.path.suffix.lower()
        if item.action is Action.SINGLE:
            folder = singles_folder(item.tags.album, self._split)
            name = self._singles.render(item.tags)
            return fit_path(self._root, folder / name, suffix)
        discs = item.candidate.disc_count if item.candidate else 1
        return fit_path(self._root, self._template.render(item.tags, discs), suffix)

    def _refuse_blocked(self, plan: PlanStore, control: JobControl) -> bool:
        refused = False
        for batch in plan.batches(Status.SURE):
            control.checkpoint()
            moving = [
                (item, item.target)
                for item in batch
                if item.target
                and item.problem is None
                and target_key(item.target) != target_key(item.track.path)
                and exists(item.target)
            ]
            if not moving:
                continue
            leaving = plan.leaving({target_key(target) for _, target in moving})
            blocked = [item for item, target in moving if target_key(target) not in leaving]
            _refuse(plan, blocked)
            refused = refused or bool(blocked)
        return refused


def _refuse(plan: PlanStore, items: list[PlannedChange]) -> None:
    for item in items:
        item.problem = Problem.TARGET_TAKEN
    plan.save(items)


def preview_name(template: str, singles: bool = False) -> str:
    """Живий приклад для налаштувань."""
    tags = replace(EXAMPLE, album="Singles", track=1) if singles else EXAMPLE
    return Template(template).render(tags).as_posix() + ".flac"
