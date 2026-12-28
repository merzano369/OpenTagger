from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import httpx
import pytest

from opentagger.core.control import JobControl
from opentagger.core.service import OpenTagger
from opentagger.db.importer import build_music_db
from opentagger.db.music import MusicDb
from tests.library import Library
from tests.mbdump import Catalog, sample_catalog


@pytest.fixture(autouse=True)
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Жоден тест не торкається справжніх даних користувача."""
    path = tmp_path / "home"
    monkeypatch.setenv("OPENTAGGER_HOME", str(path))
    return path


@pytest.fixture(scope="session")
def catalog() -> Catalog:
    return sample_catalog()


@pytest.fixture(scope="session")
def dump_file(catalog: Catalog, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return catalog.dump.write(tmp_path_factory.mktemp("dump") / "mbdump.tar.bz2")


@pytest.fixture(scope="session")
def music_path(dump_file: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("music") / "music.db"
    build_music_db(dump_file, path, JobControl())
    return path


@pytest.fixture
def music(music_path: Path) -> Iterator[MusicDb]:
    with MusicDb(music_path) as db:
        yield db


@pytest.fixture
def app(music_path: Path, home: Path) -> Iterator[OpenTagger]:
    """Програма з тестовою базою й без мережі."""

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("у тестах мережі нема")

    with OpenTagger(transport=httpx.MockTransport(refuse)) as service:
        service.save_settings(
            replace(service.settings, music_db=str(music_path), workers=2, covers=False)
        )
        yield service


@pytest.fixture
def library(app: OpenTagger, tmp_path: Path) -> Library:
    root = tmp_path / "Музика"
    root.mkdir()
    return Library(app, root)
