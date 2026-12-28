"""Усі дії програми. Командний рядок і вікно користуються лише цим класом."""

from __future__ import annotations

from functools import partial
from pathlib import Path

import httpx

from opentagger import APP_NAME, __version__
from opentagger.core.control import JobControl
from opentagger.core.models import Candidate, Match, PlannedChange, Problem, Reason, Status
from opentagger.core.paths import data_dir
from opentagger.core.pipeline import Pipeline, Step
from opentagger.core.settings import GenreMode, Settings
from opentagger.db.app import SettingsStore, connect
from opentagger.db.caches import FileCache, MatchCache, SoundCache
from opentagger.db.download import DumpDownloader
from opentagger.db.importer import build_music_db
from opentagger.db.journal import Journal, Operation, OperationState
from opentagger.db.managed import ManagedFiles
from opentagger.db.music import MusicDb, MusicDbInfo
from opentagger.db.plan import PlanStore
from opentagger.files.apply import Applier, Report
from opentagger.files.naming import NamingStep
from opentagger.library.covers import CoverArtArchive, CoverStep
from opentagger.library.duplicates import DuplicatesStep
from opentagger.library.genre import GenreStep
from opentagger.library.scan import ScanStep
from opentagger.library.singles import SinglesStep
from opentagger.matching.acoustid import AcoustId, RateLimiter, calculate_fingerprint, find_fpcalc
from opentagger.matching.recognize import RecognizeStep, accept
from opentagger.matching.verify import Fingerprinter, VerifyStep
from opentagger.texts import UI

_COVERS_PER_SECOND = 1
_TIMEOUT = httpx.Timeout(20, connect=10)


class OpenTagger:
    """Один екземпляр на потік: з'єднання з базами між потоками не передаються."""

    def __init__(
        self,
        home: Path | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        limiter: RateLimiter | None = None,
        fingerprinter: Fingerprinter | None = None,
    ) -> None:
        """`limiter` спільний для всіх екземплярів; решта параметрів потрібна тестам."""
        self.home = home or data_dir()
        self._transport = transport
        self._limiter = limiter or RateLimiter()
        self._fingerprinter = fingerprinter or _default_fingerprinter()
        self._db = connect(self.home / "app.db")
        self._settings_store = SettingsStore(self._db)
        self.settings = self._settings_store.load()
        self.plan = PlanStore(self._db)
        self._journal = Journal(self._db)
        self._applier = Applier(self._journal, ManagedFiles(self._db))

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> OpenTagger:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _client(self) -> httpx.Client:
        return httpx.Client(
            transport=self._transport,
            timeout=_TIMEOUT,
            follow_redirects=True,
            headers={"User-Agent": f"{APP_NAME}/{__version__}"},
        )

    def save_settings(self, settings: Settings) -> None:
        self._settings_store.save(settings)
        self.settings = settings

    # База музики

    @property
    def music_path(self) -> Path:
        return Path(self.settings.music_db) if self.settings.music_db else self.home / "music.db"

    def music_info(self) -> MusicDbInfo:
        with MusicDb(self.music_path) as music:
            return music.info()

    def build_music_db(self, dump: Path, control: JobControl) -> MusicDbInfo:
        """Зібрати базу з уже скачаного архіву."""
        build_music_db(dump, self.music_path, control, self.settings.workers)
        return self.music_info()

    def download_music_db(self, control: JobControl) -> MusicDbInfo:
        """Завантажити свіжий дамп і перебудувати базу. Архів після цього не потрібен."""
        with self._client() as client:
            downloader = DumpDownloader(client, self.music_path.parent / "download")
            dump = downloader.download(control)
        info = self.build_music_db(dump, control)
        dump.unlink()
        return info

    # Бібліотека

    def scan(self, root: Path, control: JobControl) -> None:
        """Скласти план змін для бібліотеки. Файли при цьому не змінюються."""
        root = root.absolute()
        if not root.is_dir():
            raise NotADirectoryError(f"Папки нема: {root}")
        self._refuse_if_interrupted()
        if self.settings.distrust_tags and (problem := self.sound_problem()):
            control.warn(problem)
        with self._client() as client:
            self._pipeline(root, client).run(control)

    def _pipeline(self, root: Path, client: httpx.Client) -> Pipeline:
        """Новий крок додається одним рядком у цьому списку."""
        s, db = self.settings, self._db
        steps: list[Step] = [ScanStep(root, FileCache(db), ManagedFiles(db), s.read_workers)]
        if s.genre_mode is not GenreMode.OFF:
            steps.append(GenreStep(root, s.genre_mode))
        steps.append(RecognizeStep(self.music_path, MatchCache(db), s))
        if s.acoustid_key and self._fingerprinter:
            source = AcoustId(client, s.acoustid_key, self._limiter)
            steps.append(
                VerifyStep(self.music_path, SoundCache(db), source, self._fingerprinter, s)
            )
        if s.duplicates:
            steps.append(DuplicatesStep(root, s))
        if s.single_releases or s.lonely_tracks:
            steps.append(SinglesStep(root, s))
        steps.append(NamingStep(root, s))
        if s.covers:
            archive = CoverArtArchive(
                client, self.home / "covers", s.cover_size, RateLimiter(_COVERS_PER_SECOND)
            )
            steps.append(CoverStep(archive, s.covers_replace))
        return Pipeline(self.plan, steps)

    def sound_problem(self) -> str:
        """Чому треки не перевіряються за звуком; порожньо, якщо все гаразд."""
        if self.settings.acoustid_key and self._fingerprinter:
            return ""
        problem = UI["no_fpcalc" if self.settings.acoustid_key else "no_acoustid"]
        return UI["distrust"].format(problem=problem) if self.settings.distrust_tags else problem

    # Ручний вибір

    def search(self, text: str) -> list[Candidate]:
        """Ручний пошук кандидатів для сумнівного треку."""
        with MusicDb(self.music_path) as music:
            return music.candidates(music.search_words(text))

    def choose(self, item_id: int, candidate: Candidate, control: JobControl) -> None:
        """Прийняти кандидата, якого вибрав користувач."""
        item = self._item(item_id)
        others = tuple(c for c in item.match.candidates if c != candidate)
        reasons = (Reason.CHOSEN_BY_USER,)
        accept(item, Match(Status.SURE, (candidate, *others), reasons))
        self._decide(item, control)

    def keep(self, item_id: int, control: JobControl) -> None:
        """Лишити файл як є."""
        item = self._item(item_id)
        accept(item, Match(Status.KEPT, item.match.candidates, item.match.reasons))
        item.tags = item.track.tags
        self._decide(item, control)

    def _item(self, item_id: int) -> PlannedChange:
        items = self.plan.get([item_id])
        if not items:
            raise ValueError(f"У плані нема рядка {item_id}")
        if items[0].problem is Problem.UNREADABLE:
            raise ValueError("Файл не читається, змінити його не можна")
        return items[0]

    def _decide(self, item: PlannedChange, control: JobControl) -> None:
        self.plan.save([item])
        self.plan.remember_analysis(item.id)
        root = self.plan.root
        assert root is not None  # Рядок плану існує лише разом із планом.
        with self._client() as client:
            self._pipeline(root, client).rearrange(control)

    # Застосування й скасування

    def apply(self, control: JobControl) -> Report:
        """Застосувати план. Після цього він застарілий, тож очищується."""
        root = self.plan.root
        if root is None or not self.plan.count("changed"):
            raise ValueError("Нема чого застосовувати: спершу проскануйте бібліотеку")
        self._refuse_if_interrupted()
        try:
            return self._applier.apply(root, self.plan, control)
        finally:
            self.plan.clear()

    def history(self) -> list[Operation]:
        return self._journal.operations()

    def undo(self, control: JobControl, operation_id: int | None = None) -> Report:
        """Скасувати вибрану операцію або останню нескасовану."""
        states = {OperationState.APPLIED, OperationState.UNDOING, OperationState.APPLYING}
        found = [o for o in self.history() if o.state in states and operation_id in (None, o.id)]
        if not found:
            raise ValueError("Нема що скасовувати")
        self.plan.clear()
        return self._applier.undo(found[0].id, found[0].root, control)

    def interrupted(self) -> Operation | None:
        """Операція, під час якої програма впала."""
        states = {OperationState.APPLYING, OperationState.UNDOING}
        return next((o for o in self.history() if o.state in states), None)

    def resume(self, control: JobControl) -> Report:
        """Довести перервану операцію до кінця: застосування чи скасування."""
        operation = self.interrupted()
        if operation is None:
            raise ValueError("Перерваних операцій нема")
        try:
            if operation.state is OperationState.UNDOING:
                return self._applier.undo(operation.id, operation.root, control)
            return self._applier.resume(operation.id, operation.root, self.plan, control)
        finally:
            self.plan.clear()

    def _refuse_if_interrupted(self) -> None:
        if self.interrupted():
            raise ValueError("Попередня операція обірвалася: спершу продовжте або скасуйте її")


def _default_fingerprinter() -> Fingerprinter | None:
    fpcalc = find_fpcalc()
    return partial(calculate_fingerprint, fpcalc) if fpcalc else None
