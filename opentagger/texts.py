"""Усі тексти, які бачить користувач. Для перекладу досить замінити цей файл."""

from __future__ import annotations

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
}


def stage_text(stage: str) -> str:
    """Назва етапу; уточнення після двокрапки лишається як є."""
    if stage in STAGES:
        return STAGES[stage]
    name, _, detail = stage.partition(":")
    return f"{STAGES[name]}: {detail}" if detail else STAGES[name]
