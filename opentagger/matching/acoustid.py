"""Відбиток звуку (fpcalc) і пошук за ним в AcoustID."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import httpx

LOOKUP_URL = "https://api.acoustid.org/v2/lookup"
REQUESTS_PER_SECOND = 3
_ATTEMPTS = 3
_FPCALC_TIMEOUT = 120
_RATE_LIMITED = 14
_BAD_KEY = {4, 6}


class SoundUnavailable(Exception):
    """AcoustID недоступний: нема ключа, мережі чи програми fpcalc."""


class FingerprintError(Exception):
    """Для одного файлу відбиток не вдалося зробити."""


@dataclass(frozen=True, slots=True)
class Fingerprint:
    duration: int
    value: str


# MBID запису → впевненість AcoustID від 0 до 1.
SoundMatches = dict[str, float]


class SoundSource(Protocol):
    """Пошук записів за відбитком. У тестах підміняється."""

    def lookup(self, fingerprint: Fingerprint) -> SoundMatches: ...


class RateLimiter:
    """Один на програму: рівномірно розставляє запити з усіх потоків."""

    def __init__(
        self,
        per_second: float = REQUESTS_PER_SECOND,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = 1 / per_second
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()
        self._next = 0.0

    def wait(self) -> None:
        with self._lock:
            now = self._clock()
            start = max(now, self._next)
            self._next = start + self._interval
        if start > now:
            self._sleep(start - now)


class AcoustId:
    """Клієнт AcoustID з обмеженням частоти та повторами."""

    def __init__(
        self, client: httpx.Client, key: str, limiter: RateLimiter, retry_delay: float = 2
    ) -> None:
        self._client = client
        self._key = key
        self._limiter = limiter
        self._retry_delay = retry_delay

    def lookup(self, fingerprint: Fingerprint) -> SoundMatches:
        form = {
            "client": self._key,
            "meta": "recordingids",
            "duration": str(fingerprint.duration),
            "fingerprint": fingerprint.value,
        }
        problem = ""
        for attempt in range(_ATTEMPTS):
            if attempt:
                time.sleep(self._retry_delay * attempt)
            self._limiter.wait()
            try:
                response = self._client.post(LOOKUP_URL, data=form)
                answer = response.json()
            except (httpx.HTTPError, json.JSONDecodeError) as error:
                problem = str(error)
                continue
            if answer.get("status") == "ok":
                return _matches(answer)
            refusal = answer.get("error", {})
            problem = str(refusal.get("message", response.status_code))
            if refusal.get("code") in _BAD_KEY:
                raise SoundUnavailable(f"AcoustID відхилив ключ: {problem}")
            if response.is_client_error and refusal.get("code") != _RATE_LIMITED:
                raise FingerprintError(problem)
        raise SoundUnavailable(f"AcoustID недоступний: {problem}")


def _matches(answer: dict[str, Any]) -> SoundMatches:
    found: SoundMatches = {}
    for result in answer.get("results", ()):
        for recording in result.get("recordings", ()):
            score = max(found.get(recording["id"], 0.0), float(result["score"]))
            found[recording["id"]] = score
    return found


def find_fpcalc() -> Path | None:
    """fpcalc із комплекту програми або з PATH."""
    name = "fpcalc.exe" if os.name == "nt" else "fpcalc"
    bundled = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent)) / name
    if bundled.is_file():
        return bundled
    found = shutil.which(name)
    return Path(found) if found else None


def calculate_fingerprint(fpcalc: Path, path: Path) -> Fingerprint:
    """Запустити fpcalc для одного файлу."""
    try:
        done = subprocess.run(
            [fpcalc, "-json", path],
            capture_output=True,
            timeout=_FPCALC_TIMEOUT,
            check=True,
            # Без цього у Windows на кожен файл блимало б вікно консолі.
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        data = json.loads(done.stdout)
        return Fingerprint(int(data["duration"]), data["fingerprint"])
    except (OSError, subprocess.SubprocessError, ValueError, KeyError) as error:
        raise FingerprintError(str(error)) from error
