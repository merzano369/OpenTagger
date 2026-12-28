"""Розпізнавання треків за локальною базою, папка за папкою."""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterator, Sequence
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext
from dataclasses import replace
from pathlib import Path

from opentagger.core.control import JobControl
from opentagger.core.models import Candidate, Match, PlannedChange, Status, Tags
from opentagger.core.parallel import bounded_map
from opentagger.core.pipeline import Phase
from opentagger.core.settings import Settings
from opentagger.db.caches import MatchCache
from opentagger.db.music import MusicDb
from opentagger.db.plan import PlanStore
from opentagger.db.records import to_json
from opentagger.matching.filename import check_file_name
from opentagger.matching.scoring import TRACK_WEIGHT, album_similarity, compare, judge, same_song
from opentagger.matching.versions import is_remaster

# Кандидати з майже однаковою оцінкою відрізняються лише виданням, а не самою піснею.
_SAME_RANK = 4.0
_SHOWN = 10
_TYPES = {"Album": 0, "EP": 1, "Single": 2}
# Запуск процесів у Windows коштує близько секунди, для малої бібліотеки це довше за саму роботу.
_POOL_FROM = 300

Query = tuple[Tags, float]


def recognize_folder(queries: Sequence[Query], music: MusicDb, settings: Settings) -> list[Match]:
    """Розпізнати треки однієї папки разом: спільний реліз отримує перевагу."""
    hints = [_with_current_ids(hint, music) for hint, _ in queries]
    ranked = [
        _score(hint, seconds, music, settings)
        for hint, (_, seconds) in zip(hints, queries, strict=True)
    ]
    leaders = [_leaders(hint, group) for hint, group in zip(hints, ranked, strict=True)]
    explained = Counter(
        release for group in leaders for release in {candidate.release_id for candidate in group}
    )
    matches = []
    for hint, (_, seconds), candidates, group in zip(hints, queries, ranked, leaders, strict=True):
        group = sorted(group, key=lambda c, hint=hint: _preference(c, hint, explained))  # type: ignore[misc]
        chosen = set(map(id, group))
        ordered = group + [c for c in candidates if id(c) not in chosen]
        matches.append(judge(hint, seconds, _shown(ordered), settings))
    return matches


def _with_current_ids(hint: Tags, music: MusicDb) -> Tags:
    """MBID з тегів після перенаправлень; невідомі базі MBID відкидаються."""
    if not (hint.recording_id or hint.release_id):
        return hint
    recording = ""
    if found := music.recording_by_gid(hint.recording_id):
        recording = music.recording_gid(found[0])
    return replace(
        hint, recording_id=recording, release_id=music.current_release_gid(hint.release_id)
    )


def _score(hint: Tags, seconds: float, music: MusicDb, settings: Settings) -> list[Candidate]:
    """Усі кандидати з оцінками, найкращі перші."""
    found = music.find(hint.title, hint.artist, hint.album, seconds)
    if hint.recording_id:
        found += music.recording_by_gid(hint.recording_id)
    if hint.isrc:
        found += music.recordings_by_isrc(hint.isrc)
    scored = [
        replace(c, score=compare(hint, seconds, c, settings.duration_tolerance).score)
        for c in music.candidates(dict.fromkeys(found))
    ]
    # Правильний MBID у тегах важить більше за дрібні відмінності в написанні.
    scored.sort(key=lambda c: (-c.score, c.recording_id != hint.recording_id))
    return scored


def _leaders(hint: Tags, candidates: list[Candidate]) -> list[Candidate]:
    """Кандидати на ту саму пісню, між якими обирає вже не оцінка, а видання."""
    if not candidates:
        return []
    best = candidates[0]
    # Номер у назві файлу часто власний, а не з альбому: сам він не робить збірку кращою.
    lowest = best.score - _SAME_RANK - (TRACK_WEIGHT if hint.track else 0)
    return [c for c in candidates if c.score >= lowest and same_song(c, best)]


def _preference(candidate: Candidate, hint: Tags, explained: Counter[str]) -> tuple[object, ...]:
    compilation = "Compilation" in candidate.secondary_types
    wants_remaster = is_remaster(hint.title, hint.album)
    remaster = is_remaster(
        candidate.title, candidate.recording_comment, candidate.album, candidate.release_comment
    )
    # Збірка хітів легко накриває кілька треків з різних альбомів, тому важить удвічі менше.
    coverage = explained[candidate.release_id] * (0.5 if compilation else 1)
    return (
        bool(hint.release_id) and candidate.release_id != hint.release_id,
        bool(hint.recording_id) and candidate.recording_id != hint.recording_id,
        wants_remaster != remaster,
        -album_similarity(hint.album, candidate) if hint.album else 0,
        -coverage,
        not candidate.official,
        compilation,
        bool(candidate.secondary_types),
        _TYPES.get(candidate.primary_type, 3),
        bool(hint.track) and candidate.track != hint.track,
        candidate.date or "9999",
        -candidate.score,
        candidate.release_id,
        candidate.disc,
        candidate.track,
    )


def _shown(candidates: list[Candidate]) -> tuple[Candidate, ...]:
    """Перші кандидати без повторів одного запису на одному релізі."""
    unique = {(c.recording_id, c.release_id): c for c in reversed(candidates)}
    kept = set(map(id, unique.values()))
    ordered = [c for c in candidates if id(c) in kept]
    # Суперник з іншою назвою потрібен для статусу, навіть якщо видань однієї пісні багато.
    rivals = [c for c in ordered[_SHOWN:] if not same_song(c, ordered[0])][:1]
    return tuple(ordered[:_SHOWN] + rivals)


_worker: tuple[MusicDb, Settings] | None = None


def _start_worker(path: Path, settings: Settings) -> None:
    global _worker
    _worker = (MusicDb(path), settings)


def _run_worker(queries: Sequence[Query]) -> list[Match]:
    assert _worker is not None
    return recognize_folder(queries, *_worker)


class RecognizeStep:
    """Крок конвеєра: статус, кандидати й нові теги для кожного файлу."""

    name = "recognize"
    phase = Phase.ANALYSE

    def __init__(self, music: Path, cache: MatchCache, settings: Settings) -> None:
        self._music = music
        self._cache = cache
        self._settings = settings

    def run(self, plan: PlanStore, control: JobControl) -> None:
        total, done = plan.count(), 0
        with MusicDb(self._music) as music:
            build = music.build_id
            waiting = []
            for group in plan.folder_groups():
                items = plan.get(group)
                matches = self._cache.get(_paths(items), self._key(build, items))
                if matches is None:
                    waiting.append(group)
                    continue
                self._save(plan, items, matches)
                done += len(items)
                control.step(self.name, done, total)

            def queries() -> Iterator[list[Query]]:
                for group in waiting:
                    yield [(self._hint(item), item.track.duration) for item in plan.get(group)]

            workers = self._settings.workers
            pooled = workers > 1 and sum(map(len, waiting)) >= _POOL_FROM
            with (
                ProcessPoolExecutor(
                    workers, initializer=_start_worker, initargs=(self._music, self._settings)
                )
                if pooled
                else nullcontext()
            ) as pool:
                results = (
                    bounded_map(pool, _run_worker, queries(), workers * 2)
                    if pool
                    else (recognize_folder(q, music, self._settings) for q in queries())
                )
                for group, matches in zip(waiting, results, strict=True):
                    items = plan.get(group)
                    self._save(plan, items, matches)
                    self._cache.put(_paths(items), self._key(build, items), matches)
                    done += len(items)
                    control.step(self.name, done, total)

    def _save(self, plan: PlanStore, items: list[PlannedChange], matches: list[Match]) -> None:
        for item, match in zip(items, matches, strict=True):
            accept(item, check_file_name(item, match) if self._settings.distrust_tags else match)
        plan.save(items)

    def _hint(self, item: PlannedChange) -> Tags:
        """Чужим MBID та ISRC можна не довіряти; ті, що записала сама програма, лишаються."""
        if self._settings.distrust_tags and not item.managed:
            return replace(item.hint, recording_id="", release_id="", isrc="")
        return item.hint

    def _key(self, build: str, items: list[PlannedChange]) -> str:
        """Усе, від чого залежить результат групи: база, пороги та самі файли."""
        s = self._settings
        rules = [s.sure_score, s.missing_score, s.rival_margin, s.duration_tolerance]
        files = [(i.track.path.name, i.track.size, i.track.mtime_ns, self._hint(i)) for i in items]
        return hashlib.sha256(to_json([build, rules, files]).encode()).hexdigest()


def accept(item: PlannedChange, match: Match) -> None:
    """Записати результат у рядок плану. Теги змінює лише статус «Впевнено»."""
    item.match = match
    item.candidate = match.best if match.status is Status.SURE else None
    # Від свого початкового стану: попередній кандидат міг уже підставити свої теги.
    own = replace(item.track.tags, genre=item.tags.genre)
    item.tags = item.candidate.apply_to(own) if item.candidate else own


def _paths(items: Sequence[PlannedChange]) -> list[Path]:
    return [item.track.path for item in items]
