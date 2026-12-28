"""Усі дії програми. Командний рядок і вікно користуються лише цим класом."""

from __future__ import annotations

from functools import partial
from pathlib import Path

import httpx

from opentagger import APP_NAME, __version__
from opentagger.core.control import JobControl
from opentagger.core.paths import data_dir
from opentagger.core.pipeline import Pipeline, Step
from opentagger.core.settings import GenreMode, Settings
from opentagger.db.app import SettingsStore, connect
from opentagger.db.caches import FileCache, MatchCache, SoundCache
from opentagger.db.download import DumpDownloader
from opentagger.db.importer import build_music_db
from opentagger.db.managed import ManagedFiles
from opentagger.db.music import MusicDb, MusicDbInfo
from opentagger.db.plan import PlanStore
from opentagger.library.duplicates import DuplicatesStep
from opentagger.library.genre import GenreStep
from opentagger.library.scan import ScanStep
from opentagger.library.singles import SinglesStep
from opentagger.matching.acoustid import AcoustId, RateLimiter, calculate_fingerprint, find_fpcalc
from opentagger.matching.recognize import RecognizeStep
from opentagger.matching.verify import Fingerprinter, VerifyStep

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
        return Pipeline(self.plan, steps)


def _default_fingerprinter() -> Fingerprinter | None:
    fpcalc = find_fpcalc()
    return partial(calculate_fingerprint, fpcalc) if fpcalc else None
