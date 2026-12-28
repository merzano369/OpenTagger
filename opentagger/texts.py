"""Усі тексти, які бачить користувач. Для перекладу досить замінити цей файл."""

from __future__ import annotations

from opentagger.core.models import Problem, Reason, Status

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
    return f"{STAGES[name]}: {detail}" if detail else STAGES[name]
