"""Усі дії програми. Командний рядок і вікно користуються лише цим класом."""

from __future__ import annotations

from pathlib import Path

import httpx

from opentagger import APP_NAME, __version__
from opentagger.core.control import JobControl
from opentagger.core.paths import data_dir
from opentagger.core.pipeline import Pipeline
from opentagger.core.settings import Settings
from opentagger.db.app import SettingsStore, connect
from opentagger.db.caches import FileCache, MatchCache
from opentagger.db.download import DumpDownloader
from opentagger.db.importer import build_music_db
from opentagger.db.music import MusicDb, MusicDbInfo
from opentagger.db.plan import PlanStore
from opentagger.library.scan import ScanStep
from opentagger.matching.recognize import RecognizeStep

_TIMEOUT = httpx.Timeout(20, connect=10)


class OpenTagger:
    """Один екземпляр на потік: з'єднання з базами між потоками не передаються."""

    def __init__(self, home: Path | None = None, transport: httpx.BaseTransport | None = None):
        self.home = home or data_dir()
        self._transport = transport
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
        self._pipeline(root).run(control)

    def _pipeline(self, root: Path) -> Pipeline:
        """Новий крок додається одним рядком у цьому списку."""
        return Pipeline(
            self.plan,
            [
                ScanStep(root, FileCache(self._db), self.settings.read_workers),
                RecognizeStep(self.music_path, MatchCache(self._db), self.settings),
            ],
        )
