"""Перетворення даних програми на JSON і назад для зберігання в app.db."""

from __future__ import annotations

import json
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import Any

from opentagger.core.models import Candidate, Match, Reason, Status, Tags, Track


def to_json(value: Any) -> str:
    """Поля зі стандартними значеннями пропускаються: рядок коротший, читання швидше."""
    return json.dumps(value, ensure_ascii=False, default=_encode)


def _encode(value: Any) -> Any:
    if is_dataclass(value):
        return {
            f.name: item for f in fields(value) if (item := getattr(value, f.name)) != f.default
        }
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
