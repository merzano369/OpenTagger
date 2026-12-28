from __future__ import annotations

import os
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

from opentagger.core.control import JobControl
from opentagger.core.service import OpenTagger
from opentagger.library import covers
from opentagger.library.covers import CoverArtArchive, CoversUnavailable
from opentagger.library.tags import cover_hash, read_track
from opentagger.matching.acoustid import RateLimiter
from tests.library import FORMATS, JPEG, PNG, Library
from tests.mbdump import Catalog


class FakeArchive:
    """Cover Art Archive: обкладинка за MBID релізу."""

    def __init__(self) -> None:
        self.images: dict[str, bytes] = {}
        self.asked: list[str] = []
        self.offline = False

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if self.offline:
            raise httpx.ConnectError("нема мережі")
        assert request.url.host == "coverartarchive.org"
        _, _, release, size = request.url.path.split("/")
        self.asked.append(f"{release}/{size}")
        image = self.images.get(release)
        return httpx.Response(200, content=image) if image else httpx.Response(404)


@pytest.fixture
def archive() -> FakeArchive:
    return FakeArchive()


@pytest.fixture
def library(
    app: OpenTagger, archive: FakeArchive, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Library]:
    monkeypatch.setattr("opentagger.core.service._COVERS_PER_SECOND", 1e6)
    (tmp_path / "lib").mkdir()
    with OpenTagger(app.home, transport=httpx.MockTransport(archive)) as service:
        library = Library(service, tmp_path / "lib")
        library.configure(covers=True)
        yield library


def _hashes(library: Library) -> dict[str, str]:
    return {path.name: read_track(path).cover_hash for path in library.root.rglob("*.*")}


@pytest.mark.parametrize("suffix", FORMATS)
def test_cover_is_added_and_undone(
    library: Library, archive: FakeArchive, catalog: Catalog, suffix: str
) -> None:
    archive.images[catalog.releases["North"]] = JPEG
    library.album("x", "North", suffix)
    library.scan()
    assert archive.asked == [f"{catalog.releases['North']}/front-500"]
    assert library.app.apply(JobControl()).errors == []
    assert set(_hashes(library).values()) == {cover_hash(JPEG)}
    # Другий прохід нічого не змінює й нічого не питає.
    assert not any(item.has_changes for item in library.scan().values())
    assert len(archive.asked) == 1
    assert library.app.undo(JobControl()).errors == []
    assert set(_hashes(library).values()) == {""}


def test_existing_cover_needs_permission(
    library: Library, archive: FakeArchive, catalog: Catalog
) -> None:
    archive.images[catalog.releases["North"]] = JPEG
    library.add("a.mp3", "Snow", "Anna Lind", cover=PNG)
    assert not library.scan()["a.mp3"].cover
    assert archive.asked == []
    library.configure(covers_replace=True, cover_size=1200)
    assert library.scan()["a.mp3"].cover
    assert archive.asked == [f"{catalog.releases['North']}/front-1200"]
    assert library.app.apply(JobControl()).errors == []
    assert set(_hashes(library).values()) == {cover_hash(JPEG)}
    assert not any(item.has_changes for item in library.scan().values())


def test_missing_cover_is_not_an_error(library: Library, archive: FakeArchive) -> None:
    library.album("x", "North")
    control = JobControl()
    library.app.scan(library.root, control)
    library.scan()
    assert control.warnings == []
    assert len(archive.asked) == 1
    # За місяць програма запитає знову.
    [empty] = (library.app.home / "covers").iterdir()
    old = time.time() - 31 * 24 * 3600
    os.utime(empty, (old, old))
    library.scan()
    assert len(archive.asked) == 2


def test_offline_scan_works(library: Library, archive: FakeArchive) -> None:
    archive.offline = True
    library.album("x", "North")
    control = JobControl()
    library.app.scan(library.root, control)
    assert library.app.plan.count("changed") == 3
    assert ["Обкладинки недоступні" in warning for warning in control.warnings] == [True]


def test_off_means_no_requests(library: Library, archive: FakeArchive) -> None:
    library.configure(covers=False)
    library.album("x", "North")
    library.scan()
    assert archive.asked == []


def test_doubtful_and_duplicates_are_skipped(library: Library, archive: FakeArchive) -> None:
    library.add("a.mp3", "Snow", "")
    library.scan()
    assert archive.asked == []


def _archive(folder: Path, *answers: httpx.Response | Exception) -> CoverArtArchive:
    queue = list(answers)

    def handler(_: httpx.Request) -> httpx.Response:
        answer = queue.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    client = httpx.Client(transport=httpx.MockTransport(handler))
    return CoverArtArchive(client, folder, 500, RateLimiter(1e6), retry_delay=0)


def test_busy_server_is_given_time(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    naps: list[float] = []
    monkeypatch.setattr(covers.time, "sleep", naps.append)
    busy = httpx.Response(429, headers={"Retry-After": "7"})
    source = _archive(tmp_path, busy, httpx.ReadTimeout("довго"), httpx.Response(200, content=JPEG))
    found = source.find("a")
    assert found
    assert found.read_bytes() == JPEG
    assert naps == [7, 0]
    with pytest.raises(CoversUnavailable, match="503"):
        _archive(tmp_path, *[httpx.Response(503)] * 4).find("b")
    # Невдача — не «обкладинки нема»: наступного разу її треба питати знову.
    assert not (tmp_path / "b-500").exists()


def test_not_an_image_is_ignored(tmp_path: Path) -> None:
    page = httpx.Response(200, content=b"<html>")
    assert _archive(tmp_path, page).find("a") is None
