"""Перетворення даних програми на JSON і назад для зберігання в app.db."""

from __future__ import annotations

import json
from dataclasses import fields, is_dataclass
from functools import cache
from pathlib import Path
from typing import Any

from opentagger.core.models import Candidate, Match, Reason, Status, Tags, Track


def to_json(value: Any) -> str:
    """Поля зі стандартними значеннями пропускаються: рядок коротший, читання швидше."""
    return json.dumps(value, ensure_ascii=False, default=_encode)


@cache
def _defaults(kind: Any) -> tuple[tuple[str, Any], ...]:
    """Поля dataclass і їхні стандартні значення; для інших типів порожньо."""
    return tuple((f.name, f.default) for f in fields(kind)) if is_dataclass(kind) else ()


def _encode(value: Any) -> Any:
    if known := _defaults(type(value)):
        return {name: item for name, default in known if (item := getattr(value, name)) != default}
    if isinstance(value, Path):
        return str(value)
    raise TypeError(type(value).__name__)


def tags_from(text: str) -> Tags:
    return Tags(**json.loads(text))


def track_from(text: str) -> Track:
    data = json.loads(text)
    data["path"] = Path(data["path"])
    data["tags"] = Tags(**data["tags"])
    return Track(**data)


def candidate_from(text: str | None) -> Candidate | None:
    return _candidate(json.loads(text)) if text else None


def match_from(text: str) -> Match:
    data = json.loads(text)
    return Match(
        Status(data["status"]),
        tuple(_candidate(c) for c in data.get("candidates", ())),
        tuple(Reason(r) for r in data.get("reasons", ())),
    )


def _candidate(data: dict[str, Any]) -> Candidate:
    data["secondary_types"] = tuple(data.get("secondary_types", ()))
    return Candidate(**data)
