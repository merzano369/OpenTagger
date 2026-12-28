from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from opentagger.core.control import Cancelled, JobControl
from opentagger.db.download import DownloadFailed, DumpDownloader

DATA = bytes(range(256)) * 20_000
NAME = "20261226-002605"


class FakeServer:
    """Сервер дампів, що рве з'єднання після `cut` байтів."""

    def __init__(self, cut: int | None = None, checksum: str = "") -> None:
        self.cut = cut
        self.checksum = checksum or hashlib.sha256(DATA).hexdigest()
        self.ranges: list[str | None] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("LATEST"):
            return httpx.Response(200, text=NAME + "\n")
        if request.url.path.endswith("SHA256SUMS"):
            return httpx.Response(200, text=f"00 *other\n{self.checksum} *mbdump.tar.bz2\n")
        header = request.headers.get("Range")
        self.ranges.append(header)
        start = int(header.removeprefix("bytes=").rstrip("-")) if header else 0
        if self.cut is not None:
            cut, self.cut = self.cut, None
            return httpx.Response(200, content=self._broken(DATA[:cut]))
        if start >= len(DATA):
            return httpx.Response(416)
        return httpx.Response(206 if start else 200, content=DATA[start:])

    @staticmethod
    def _broken(data: bytes):  # type: ignore[no-untyped-def]
        yield data
        raise httpx.ReadError("обрив")


@pytest.fixture
def downloader(tmp_path: Path) -> Callable[[FakeServer], DumpDownloader]:
    def make(server: FakeServer) -> DumpDownloader:
        client = httpx.Client(transport=httpx.MockTransport(server))
        return DumpDownloader(client, tmp_path, "https://dumps", retry_delay=0)

    return make


def test_resumes_after_break(downloader: Callable[[FakeServer], DumpDownloader]) -> None:
    server = FakeServer(cut=3_000_000)
    path = downloader(server).download(JobControl())
    assert path.read_bytes() == DATA
    # Неповний останній блок качається заново.
    assert server.ranges == [None, "bytes=2097152-"]


def test_cancel_keeps_downloaded_part(
    downloader: Callable[[FakeServer], DumpDownloader], tmp_path: Path
) -> None:
    server = FakeServer()
    control = JobControl(lambda stage, *_: control.cancel() if stage == "download" else None)
    with pytest.raises(Cancelled):
        downloader(server).download(control)
    [part] = tmp_path.glob("*.part")
    have = part.stat().st_size
    assert 0 < have < len(DATA)
    assert downloader(server).download(JobControl()).read_bytes() == DATA
    assert server.ranges[-1] == f"bytes={have}-"


def test_wrong_checksum(downloader: Callable[[FakeServer], DumpDownloader], tmp_path: Path) -> None:
    with pytest.raises(DownloadFailed, match="сума"):
        downloader(FakeServer(checksum="ab" * 32)).download(JobControl())
    assert not list(tmp_path.glob("*.bz2*"))


def test_no_network(tmp_path: Path) -> None:
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("нема мережі")

    client = httpx.Client(transport=httpx.MockTransport(refuse))
    with pytest.raises(DownloadFailed):
        DumpDownloader(client, tmp_path, "https://dumps", retry_delay=0).download(JobControl())
