"""Позначки версій: live, remix, acoustic та інші. Єдине місце, де вони перелічені."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz import fuzz

from opentagger.core.models import Candidate, Tags
from opentagger.matching.normalize import normalize

REMASTER = "remaster"
_REMIX = "remix"
_MARKERS = {
    "live": r"live|unplugged|concert|наживо|концерт\w*",
    _REMIX: r"\w*remix\w*|rmx|mix|bootleg|mashup|ремікс\w*|ремикс\w*",
    "acoustic": r"acoustic|акустик\w*|акустичн\w*",
    "instrumental": r"instrumental|інструментал\w*|инструментал\w*|minus|мінус",
    REMASTER: r"remaster\w*",
    "sped up": r"sped up|speed up|nightcore|прискорен\w*",
    "slowed": r"slowed|сповільнен\w*",
    "karaoke": r"karaoke|караоке",
    "demo": r"demo|демо",
}
_PATTERNS = {name: re.compile(rf"\b(?:{words})\b") for name, words in _MARKERS.items()}
# Позначкою слово є лише в дужках або після тире: «Live Forever» — не концертний запис.
_NOTES = re.compile(r"[(\[]([^)\]]*)[)\]]|\s[-–—]\s+(.+)$")
_SECONDARY = {"Live": "live", "Remix": _REMIX, "Demo": "demo"}
_SAME_REMIX = 85
_PLAIN_MIX = re.compile(r"\bmix\b")


@dataclass(frozen=True, slots=True)
class Version:
    """Позначки та автор реміксу, якщо це ремікс."""

    markers: frozenset[str] = frozenset()
    remix: str = ""


@lru_cache(maxsize=50_000)
def title_version(title: str) -> Version:
    """Версія за самою назвою: «Orbit (Night Remix)»."""
    notes = [normalize(one or two) for one, two in _NOTES.findall(title)]
    remix = next((note for note in notes if _PATTERNS[_REMIX].search(note)), "")
    return Version(_find(" | ".join(notes)), remix)


@lru_cache(maxsize=50_000)
def core_title(title: str) -> str:
    """Нормалізована назва без приміток про версію: їх порівнюють окремо."""
    core = _NOTES.sub(lambda note: "" if title_version(note[0]).markers else note[0], title)
    return normalize(core) or normalize(title)


def candidate_version(candidate: Candidate) -> Version:
    """Версія за назвою, приміткою до запису й типом групи релізів."""
    title = title_version(candidate.title)
    # «2009 stereo mix» у примітці — звичайне зведення, а не ремікс.
    comment = _PLAIN_MIX.sub("", normalize(candidate.recording_comment))
    markers = title.markers | _find(comment)
    markers |= {_SECONDARY[kind] for kind in candidate.secondary_types if kind in _SECONDARY}
    return Version(frozenset(markers), title.remix)


def song_key(candidate: Candidate) -> str:
    """Однаковий для копій однієї пісні й різний для ремікса, концерту та інших версій."""
    version = candidate_version(candidate)
    return "|".join([core_title(candidate.title), *sorted(version.markers), version.remix])


def is_remaster(*texts: str) -> bool:
    return any(REMASTER in _find(normalize(text)) for text in texts)


def version_conflict(hint: Tags, candidate: Candidate, same_album: bool) -> frozenset[str]:
    """Позначки, у яких файл і кандидат розходяться.

    На концертному альбомі назви треків часто без «(live)». Якщо в тегах саме цей альбом
    (`same_album`), зайві позначки кандидата — не розбіжність.
    """
    mine, other = title_version(hint.title), candidate_version(candidate)
    conflict = mine.markers - other.markers
    if REMASTER in conflict and is_remaster(candidate.album, candidate.release_comment):
        conflict -= {REMASTER}
    if not same_album:
        conflict |= other.markers - mine.markers
    if mine.remix and other.remix and fuzz.ratio(mine.remix, other.remix) < _SAME_REMIX:
        conflict |= {_REMIX}
    return conflict


def _find(text: str) -> frozenset[str]:
    return frozenset(name for name, pattern in _PATTERNS.items() if pattern.search(text))
