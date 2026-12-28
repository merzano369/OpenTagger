"""Обкладинки з Cover Art Archive."""

from __future__ import annotations

import time
from pathlib import Path
from typing import Protocol

import httpx

from opentagger.core.control import JobControl
from opentagger.core.models import Action, PlannedChange, Status
from opentagger.core.pipeline import Phase
from opentagger.db.plan import PlanStore
from opentagger.library.tags import cover_hash
from opentagger.matching.acoustid import RateLimiter

ARCHIVE_URL = "https://coverartarchive.org"
_IMAGES = (b"\xff\xd8\xff", b"\x89PNG")
_ATTEMPTS = 4
_LONGEST_PAUSE = 60
# Обкладинку, якої нема сьогодні, хтось може додати згодом.
_ASK_AGAIN = 30 * 24 * 3600


class CoversUnavailable(Exception):
    """Сервер не відповідає: решту обкладинок зараз питати марно."""


class CoverSource(Protocol):
    """Звідки беруться обкладинки."""

    def find(self, release_id: str) -> Path | None:
        """Файл із головною обкладинкою релізу або None, якщо її нема."""


class CoverArtArchive:
    """Качає обкладинки в кеш на диску. Відсутність обкладинки теж запам'ятовується."""

    def __init__(
        self,
        client: httpx.Client,
        folder: Path,
        size: int,
        limiter: RateLimiter,
        retry_delay: float = 5,
    ) -> None:
        self._client = client
        self._folder = folder
        self._size = size
        self._limiter = limiter
        self._retry_delay = retry_delay

    def find(self, release_id: str) -> Path | None:
        path = self._folder / f"{release_id}-{self._size}"
        if path.exists():
            if path.stat().st_size:
                return path
            if time.time() - path.stat().st_mtime < _ASK_AGAIN:
                return None
        image = self._download(release_id)
        self._folder.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        part.write_bytes(image)
        part.replace(path)
        return path if image else None

    def _download(self, release_id: str) -> bytes:
        """Картинка або порожні байти, якщо її в архіві нема."""
        problem = ""
        for attempt in range(1, _ATTEMPTS + 1):
            self._limiter.wait()
            pause = self._retry_delay * attempt
            try:
                response = self._client.get(
                    f"{ARCHIVE_URL}/release/{release_id}/front-{self._size}"
                )
            except httpx.ConnectError as error:
                raise CoversUnavailable(f"Обкладинки недоступні: {error}") from error
            except httpx.HTTPError as error:
                problem = str(error) or type(error).__name__
            else:
                if response.is_success:
                    return response.content if response.content.startswith(_IMAGES) else b""
                if response.is_client_error and response.status_code != 429:
                    return b""
                problem = f"відповідь {response.status_code}"
                asked = response.headers.get("Retry-After", "")
                pause = min(int(asked), _LONGEST_PAUSE) if asked.isdecimal() else pause
            if attempt < _ATTEMPTS:
                time.sleep(pause)
        raise CoversUnavailable(f"Обкладинки недоступні: {problem}")


class CoverStep:
    """Крок конвеєра: додає обкладинку впевненим трекам, у яких її нема."""

    name = "covers"
    phase = Phase.ARRANGE

    def __init__(self, source: CoverSource, replace_existing: bool) -> None:
        self._source = source
        self._replace = replace_existing
        self._hashes: dict[Path, str] = {}

    def run(self, plan: PlanStore, control: JobControl) -> None:
        total, done = plan.count(Status.SURE), 0
        for batch in plan.batches(Status.SURE):
            found = []
            try:
                for item in batch:
                    done += 1
                    control.step(self.name, done, total)
                    if self._wanted(item) and (cover := self._cover(item)):
                        item.cover = str(cover)
                        found.append(item)
            except CoversUnavailable as error:
                # Без інтернету решта програми працює, а обкладинки додасть наступне сканування.
                control.warn(str(error))
                return
            finally:
                plan.save(found)

    def _wanted(self, item: PlannedChange) -> bool:
        return (
            item.candidate is not None
            and item.action is not Action.DUPLICATE
            and item.problem is None
            and (self._replace or not item.track.cover_hash)
        )

    def _cover(self, item: PlannedChange) -> Path | None:
        assert item.candidate is not None
        path = self._source.find(item.candidate.release_id)
        if path is None:
            return None
        if path not in self._hashes:
            self._hashes[path] = cover_hash(path.read_bytes())
        return path if self._hashes[path] != item.track.cover_hash else None
