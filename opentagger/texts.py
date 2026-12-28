"""Усі тексти, які бачить користувач. Для перекладу досить замінити цей файл."""

from __future__ import annotations

from pathlib import Path

from opentagger.core.models import Action, Candidate, PlannedChange, Problem, Reason, Status
from opentagger.db.journal import OperationState

STAGES = {
    "download": "Завантаження",
    "download:retry": "З'єднання обірвалося, пробую ще раз",
    "checksum": "Перевірка контрольної суми",
    "table": "Імпорт",
    "dates": "Дати релізів",
    "indexes": "Індекси",
    "search": "Пошуковий індекс",
    "optimize": "Упорядкування індексу",
    "check": "Перевірка бази",
    "scan": "Читання тегів",
    "recognize": "Розпізнавання",
    "genre": "Жанри",
    "verify": "Перевірка за звуком",
    "duplicates": "Дублікати",
    "singles": "Singles",
    "naming": "Нові імена",
    "apply": "Застосування",
    "apply:retry": "Завершення",
}

FIELDS = {
    "title": "назва",
    "artist": "виконавець",
    "album": "альбом",
    "albumartist": "виконавець альбому",
    "track": "номер",
    "disc": "диск",
    "date": "дата",
    "genre": "жанр",
    "recording_id": "MBID запису",
    "release_id": "MBID релізу",
    "isrc": "ISRC",
}

STATUSES = {
    Status.SURE: "впевнено",
    Status.DOUBT: "сумнівно",
    Status.MISSING: "не знайдено",
    Status.KEPT: "лишено як є",
}

REASONS = {
    Reason.NO_CANDIDATES: "у базі нема схожих треків",
    Reason.LOW_SCORE: "замала схожість",
    Reason.TITLE_ONLY: "відома лише назва, а виконавець — ні",
    Reason.WEAK_ARTIST: "виконавець не збігається",
    Reason.WEAK_TITLE: "назва не збігається",
    Reason.DURATION: "тривалість відрізняється",
    Reason.NO_DURATION: "тривалість невідома",
    Reason.VERSION: "інша версія (live, remix, acoustic…)",
    Reason.ALBUM: "альбом не збігається",
    Reason.CLOSE_RIVAL: "є інший такий самий схожий трек",
    Reason.MBID_CONFLICT: "MBID у тегах вказує на інший запис",
    Reason.SOUND_CONFIRMED: "підтверджено за звуком",
    Reason.SOUND_CONFLICT: "звук суперечить тегам",
    Reason.SOUND_UNKNOWN: "звуку нема в AcoustID",
    Reason.CHOSEN_BY_USER: "вибрано вручну",
}

PROBLEMS = {
    Problem.UNREADABLE: "файл не читається",
    Problem.TARGET_TAKEN: "таке ім'я вже зайняте",
}


def stage_text(stage: str) -> str:
    """Назва етапу; уточнення після двокрапки лишається як є."""
    if stage in STAGES:
        return STAGES[stage]
    name, _, detail = stage.partition(":")
    label = STAGES.get(name, name)
    return f"{label}: {detail}" if detail else label


FILTER_NAMES = {
    "all": "усі",
    "sure": "впевнені",
    "doubt": "сумнівні",
    "missing": "не знайдені",
    "duplicates": "дублікати",
    "singles": "Singles",
    "problems": "конфлікти",
    "changed": "буде змінено",
}

OPERATIONS = {
    OperationState.APPLYING: "обірвалася",
    OperationState.APPLIED: "застосовано",
    OperationState.UNDOING: "скасування обірвалося",
    OperationState.UNDONE: "скасовано",
}


def explain(item: PlannedChange) -> str:
    """Чому рядок саме такий: конфлікт, дублікат або причини статусу."""
    parts = []
    if item.problem:
        parts.append(PROBLEMS[item.problem])
        if item.track.error:
            parts.append(item.track.error)
    if item.action is Action.DUPLICATE:
        parts.append("зайва копія")
    parts += [REASONS[reason] for reason in item.match.reasons]
    return "; ".join(parts)


def tag_changes(item: PlannedChange) -> list[tuple[str, str, str]]:
    """Поля, що зміняться: (назва поля, було, стане)."""
    old, new = item.track.tags, item.tags
    changes = [
        (label, str(getattr(old, name) or ""), str(getattr(new, name) or ""))
        for name, label in FIELDS.items()
        if getattr(old, name) != getattr(new, name)
    ]
    if item.cover:
        changes.append(("обкладинка", "є" if item.track.cover_hash else "", "нова"))
    return changes


def candidate_text(c: Candidate) -> str:
    """Кандидат одним рядком."""
    minutes, seconds = divmod(round(c.length), 60)
    kinds = ", ".join(filter(None, (c.primary_type, *c.secondary_types, c.release_comment)))
    place = f"{c.disc}-{c.track}" if c.disc_count > 1 else str(c.track)
    comment = f" [{c.recording_comment}]" if c.recording_comment else ""
    return (
        f"{c.artist} — {c.title}{comment} · {c.album} ({c.date[:4] or '?'}; {kinds}) №{place}"
        f" · {minutes}:{seconds:02} · {c.score:.0f}"
    )


def relative_text(path: Path, root: Path) -> str:
    """Шлях відносно бібліотеки; для папки дублікатів — разом із її назвою."""
    if path.is_relative_to(root):
        return str(path.relative_to(root))
    return str(path.relative_to(root.parent)) if path.is_relative_to(root.parent) else str(path)
