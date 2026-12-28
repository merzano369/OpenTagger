"""Завантаження свіжого дампа MusicBrainz з докачуванням."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import httpx

from opentagger.core.control import JobControl

DUMPS_URL = "https://data.metabrainz.org/pub/musicbrainz/data/fullexport"
DUMP_FILE = "mbdump.tar.bz2"
_BLOCK = 1 << 20


class DownloadFailed(Exception):
    """Дамп не завантажено; уже скачана частина лишається для докачування."""


class DumpDownloader:
    """Качає останній дамп у вказану папку."""

    def __init__(
        self, client: httpx.Client, folder: Path, base_url: str = DUMPS_URL, retry_delay: float = 5
    ) -> None:
        self._client = client
        self._folder = folder
        self._base_url = base_url
        self._retry_delay = retry_delay

    def download(self, control: JobControl, attempts: int = 5) -> Path:
        """Повернути шлях до архіву з перевіреною контрольною сумою."""
        self._folder.mkdir(parents=True, exist_ok=True)
        for attempt in range(1, attempts + 1):
            try:
                return self._download(control)
            except httpx.HTTPError as error:
                if attempt == attempts:
                    raise DownloadFailed(f"Не вдалося завантажити базу: {error}") from error
                for _ in range(10):
                    control.step("download:retry", attempt, attempts)
                    time.sleep(self._retry_delay * attempt / 10)
        raise AssertionError("цикл завжди завершується поверненням або помилкою")

    def _download(self, control: JobControl) -> Path:
        name = self._text("LATEST").strip()
        checksum = self._checksum(name)
        ready = self._folder / f"{name}-{DUMP_FILE}"
        if ready.exists():
            return ready
        part = ready.with_name(ready.name + ".part")
        for stale in self._folder.glob(f"*-{DUMP_FILE}.part"):
            if stale != part:
                stale.unlink()
        self._fetch(f"{self._base_url}/{name}/{DUMP_FILE}", part, control)
        if _sha256(part, control) != checksum:
            part.unlink()
            raise DownloadFailed("Контрольна сума архіву не збігається. Спробуйте ще раз.")
        part.replace(ready)
        return ready

    def _text(self, name: str) -> str:
        return self._client.get(f"{self._base_url}/{name}").raise_for_status().text

    def _checksum(self, name: str) -> str:
        for line in self._text(f"{name}/SHA256SUMS").splitlines():
            digest, _, file_name = line.partition(" ")
            if file_name.strip(" *") == DUMP_FILE:
                return digest.lower()
        raise DownloadFailed("На сервері нема контрольної суми для архіву")

    def _fetch(self, url: str, part: Path, control: JobControl) -> None:
        have = part.stat().st_size if part.exists() else 0
        headers = {"Range": f"bytes={have}-"} if have else {}
        with self._client.stream("GET", url, headers=headers) as response:
            if response.status_code == httpx.codes.REQUESTED_RANGE_NOT_SATISFIABLE:
                return
            response.raise_for_status()
            if response.status_code != httpx.codes.PARTIAL_CONTENT:
                have = 0
            total = have + int(response.headers.get("Content-Length", 0))
            with part.open("ab" if have else "wb") as file:
                for block in response.iter_bytes(_BLOCK):
                    file.write(block)
                    have += len(block)
                    control.step("download", have, total)


def _sha256(path: Path, control: JobControl) -> str:
    digest, total, done = hashlib.sha256(), path.stat().st_size, 0
    with path.open("rb") as file:
        while block := file.read(_BLOCK):
            digest.update(block)
            done += len(block)
            control.step("checksum", done, total)
    return digest.hexdigest()
