"""Перевірка сумнівних треків за звуком."""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

from opentagger.core.control import JobControl
from opentagger.core.models import Candidate, Match, PlannedChange, Reason, Status, Track
from opentagger.core.parallel import bounded_map
from opentagger.core.pipeline import Phase
from opentagger.core.settings import Settings
from opentagger.db.caches import SoundCache
from opentagger.db.music import MusicDb
from opentagger.db.plan import PlanStore
from opentagger.matching.acoustid import (
    Fingerprint,
    FingerprintError,
    SoundMatches,
    SoundSource,
    SoundUnavailable,
)
from opentagger.matching.filename import check_file_name
from opentagger.matching.recognize import accept
from opentagger.matching.scoring import compare, doubts, same_song
from opentagger.matching.versions import REMASTER

Fingerprinter = Callable[[Path], Fingerprint]
# Нижче цієї впевненості AcoustID може йтися про інший трек.
_SOUND_SCORE = 0.8
# Нижче цієї схожості назва в тегах — уже не помилка в написанні, а інша назва.
_SPELLING = 60
# Ці причини звук спростовує: він доводить, що це саме той запис.
_CLEARED_BY_SOUND = {
    Reason.LOW_SCORE,
    Reason.TITLE_ONLY,
    Reason.WEAK_ARTIST,
    Reason.WEAK_TITLE,
    Reason.NO_DURATION,
    Reason.CLOSE_RIVAL,
    Reason.MBID_CONFLICT,
    Reason.VERSION,
}


def judge_by_sound(
    item: PlannedChange, heard: SoundMatches, music: MusicDb, settings: Settings
) -> Match:
    """Поєднати результат за тегами з тим, що почув AcoustID."""
    match = item.match
    recordings = {
        music.recording_gid(row[0]): score
        for gid, score in heard.items()
        if score >= _SOUND_SCORE and (row := music.recording_by_gid(gid))
    }
    if not recordings:
        return replace(match, reasons=(*match.reasons, Reason.SOUND_UNKNOWN))
    if match.status is Status.SURE and _sounds_like(match.candidates[0], recordings, music):
        return replace(match, reasons=(*match.reasons, Reason.SOUND_CONFIRMED))
    confirmed = [c for c in match.candidates if c.recording_id in recordings]
    if not confirmed or _contradicts(item, confirmed[0], settings):
        return _conflict(item, recordings, music, settings)
    best = confirmed[0]
    rest = tuple(c for c in match.candidates if c is not best)
    reasons = doubts(item.hint, item.track.duration, best, settings)
    left = tuple(reason for reason in reasons if reason not in _CLEARED_BY_SOUND)
    status = Status.DOUBT if left else Status.SURE
    return Match(status, (best, *rest), (*left, Reason.SOUND_CONFIRMED))


def _sounds_like(best: Candidate, recordings: SoundMatches, music: MusicDb) -> bool:
    """Одна пісня має в базі кілька записів, тож MBID не мусить збігатися."""
    if best.recording_id in recordings:
        return True
    ids = [number for gid in recordings for number in music.recording_by_gid(gid)]
    return any(same_song(best, heard) for heard in music.candidates(ids))


def _contradicts(item: PlannedChange, best: Candidate, settings: Settings) -> bool:
    """«Song (Live)» чи зовсім інший виконавець у тегах, а звучить студійний запис."""
    similarity = compare(item.hint, item.track.duration, best, settings.duration_tolerance)
    return (
        bool(similarity.versions - {REMASTER})
        or similarity.title < _SPELLING
        or (similarity.artist is not None and similarity.artist < _SPELLING)
    )


def _conflict(
    item: PlannedChange, recordings: SoundMatches, music: MusicDb, settings: Settings
) -> Match:
    """Показати користувачу і те, що звучить, і те, що написано в тегах."""
    ids = [number for gid in recordings for number in music.recording_by_gid(gid)]
    heard = [
        replace(
            c,
            score=compare(item.hint, item.track.duration, c, settings.duration_tolerance).score,
        )
        for c in music.candidates(ids)
    ]
    heard.sort(key=lambda c: (-recordings[c.recording_id], -c.score, c.date or "9999"))
    known = {(c.recording_id, c.release_id) for c in heard[:5]}
    rest = [c for c in item.match.candidates if (c.recording_id, c.release_id) not in known]
    return Match(Status.DOUBT, (*heard[:5], *rest), (Reason.SOUND_CONFLICT,))


class VerifyStep:
    """Крок конвеєра: перевіряє сумнівні треки, а якщо тегам не довіряють — усі.

    Відбитки рахуються паралельно, запити до AcoustID ідуть по одному.
    """

    name = "verify"
    phase = Phase.ANALYSE

    def __init__(
        self,
        music: Path,
        cache: SoundCache,
        source: SoundSource,
        fingerprinter: Fingerprinter,
        settings: Settings,
    ) -> None:
        self._music = music
        self._cache = cache
        self._source = source
        self._fingerprinter = fingerprinter
        self._settings = settings

    def run(self, plan: PlanStore, control: JobControl) -> None:
        distrust = self._settings.distrust_tags
        statuses = (Status.SURE, Status.DOUBT, Status.MISSING) if distrust else (Status.DOUBT,)
        total, done = sum(plan.count(status) for status in statuses), 0
        workers = self._settings.read_workers
        with MusicDb(self._music) as music, ThreadPoolExecutor(workers) as pool:
            for items in plan.batches(*statuses):
                prints = self._fingerprints([item.track for item in items], pool, control)
                try:
                    for item, fingerprint in zip(items, prints, strict=True):
                        done += 1
                        control.step(self.name, done, total)
                        if fingerprint and (heard := self._listen(fingerprint)) is not None:
                            match = judge_by_sound(item, heard, music, self._settings)
                            accept(item, check_file_name(item, match) if distrust else match)
                except SoundUnavailable as error:
                    # Без мережі чи ключа сумнівні треки просто лишаються на ручний вибір.
                    plan.save(items)
                    control.warn(str(error))
                    return
                plan.save(items)

    def _fingerprints(
        self, tracks: list[Track], pool: ThreadPoolExecutor, control: JobControl
    ) -> list[Fingerprint | None]:
        known = self._cache.fingerprints(tracks)
        missing = [track for track in tracks if track.path not in known]
        limit = self._settings.read_workers * 2
        for track, result in zip(
            missing, bounded_map(pool, self._calculate, missing, limit), strict=True
        ):
            control.checkpoint()
            if result:
                known[track.path] = result
                self._cache.put_fingerprint(track, result)
        return [known.get(track.path) for track in tracks]

    def _calculate(self, track: Track) -> Fingerprint | None:
        try:
            return self._fingerprinter(track.path)
        except FingerprintError:
            return None

    def _listen(self, fingerprint: Fingerprint) -> SoundMatches | None:
        heard = self._cache.matches(fingerprint)
        if heard is None:
            try:
                heard = self._source.lookup(fingerprint)
            except FingerprintError:
                return None
            self._cache.put_matches(fingerprint, heard)
        return heard
