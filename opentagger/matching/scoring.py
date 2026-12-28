"""Оцінка кандидатів і статус треку. Пороги — у налаштуваннях, ваги — тут."""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz import fuzz

from opentagger.core.models import Candidate, Match, Reason, Status, Tags
from opentagger.core.settings import Settings
from opentagger.matching.normalize import normalize, normalize_artist

_WEIGHTS = {"title": 40, "artist": 30, "duration": 15, "album": 10, "track": 5}
TRACK_WEIGHT = _WEIGHTS["track"]
# Нижче цієї схожості назва чи виконавець уже не той самий, скільки б не важило решта.
_SAME_TEXT = 85
_SAME_ALBUM = 60
# За межами цієї різниці тривалість більше нічого не додає до оцінки.
_DURATION_LIMIT = 15
_BRACKETS = re.compile(r"\s*[(\[][^)\]]*[)\]]")

_clean = lru_cache(maxsize=50_000)(normalize)
_clean_artist = lru_cache(maxsize=50_000)(normalize_artist)


@dataclass(frozen=True, slots=True)
class Similarity:
    """Схожість кожної ознаки від 0 до 100; None — порівняти нема з чим."""

    title: float
    artist: float | None
    duration: float | None
    album: float | None
    track: float | None

    @property
    def score(self) -> float:
        known = {name: value for name in _WEIGHTS if (value := getattr(self, name)) is not None}
        total = sum(_WEIGHTS[name] for name in known)
        return round(sum(_WEIGHTS[name] * value for name, value in known.items()) / total, 2)


def compare(hint: Tags, seconds: float, candidate: Candidate, tolerance: float) -> Similarity:
    """Порівняти підказки про файл із кандидатом."""
    duration = None
    if seconds and candidate.length:
        excess = max(0.0, abs(seconds - candidate.length) - tolerance)
        duration = max(0.0, 100 * (1 - excess / _DURATION_LIMIT))
    track = None
    if hint.track:
        same_disc = not hint.disc or hint.disc == candidate.disc
        track = 100.0 if hint.track == candidate.track and same_disc else 0.0
    return Similarity(
        title=fuzz.ratio(_clean(hint.title), _clean(candidate.title)),
        artist=_artist_similarity(hint.artist, candidate.artist) if hint.artist else None,
        duration=duration,
        album=album_similarity(hint.album, candidate) if hint.album else None,
        track=track,
    )


def _artist_similarity(one: str, two: str) -> float:
    one, two = _clean_artist(one), _clean_artist(two)
    return max(fuzz.ratio(one, two), fuzz.token_sort_ratio(one, two))


def album_similarity(album: str, candidate: Candidate) -> float:
    """Схожість альбому з тегів і альбому кандидата від 0 до 100."""
    exact = fuzz.ratio(_clean(album), _clean(candidate.album))
    # «Альбом (Deluxe Edition)» і «Альбом» — видання однієї роботи.
    base = fuzz.ratio(_base(album), _base(candidate.album))
    return max(exact, base - 5)


def _base(text: str) -> str:
    return _clean(_BRACKETS.sub("", text)) or _clean(text)


def same_song(one: Candidate, two: Candidate) -> bool:
    """Чи дадуть обидва кандидати ті самі назву й виконавця."""
    return _clean(one.title) == _clean(two.title) and _clean_artist(one.artist) == _clean_artist(
        two.artist
    )


def judge(
    hint: Tags, seconds: float, candidates: tuple[Candidate, ...], settings: Settings
) -> Match:
    """Статус для вже впорядкованих кандидатів: перший — обраний."""
    if not candidates:
        return Match(Status.MISSING, (), (Reason.NO_CANDIDATES,))
    best = candidates[0]
    if best.score < settings.missing_score:
        return Match(Status.MISSING, candidates, (Reason.LOW_SCORE,))
    reasons = _doubts(hint, seconds, best, settings)
    rival = max((c.score for c in candidates if not same_song(c, best)), default=0.0)
    if rival > best.score - settings.rival_margin:
        reasons.append(Reason.CLOSE_RIVAL)
    if best.score < settings.sure_score and not reasons:
        reasons.append(Reason.LOW_SCORE)
    return Match(Status.DOUBT if reasons else Status.SURE, candidates, tuple(reasons))


def _doubts(hint: Tags, seconds: float, best: Candidate, settings: Settings) -> list[Reason]:
    similarity = compare(hint, seconds, best, settings.duration_tolerance)
    reasons = []
    if similarity.artist is None:
        reasons.append(Reason.TITLE_ONLY)
    elif similarity.artist < _SAME_TEXT:
        reasons.append(Reason.WEAK_ARTIST)
    if similarity.title < _SAME_TEXT:
        reasons.append(Reason.WEAK_TITLE)
    if similarity.duration is None:
        reasons.append(Reason.NO_DURATION)
    elif abs(seconds - best.length) > settings.duration_tolerance:
        reasons.append(Reason.DURATION)
    if similarity.album is not None and similarity.album < _SAME_ALBUM:
        reasons.append(Reason.ALBUM)
    if hint.recording_id and hint.recording_id != best.recording_id:
        reasons.append(Reason.MBID_CONFLICT)
    return reasons
