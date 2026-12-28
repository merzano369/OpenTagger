"""Прогрес, пауза й зупинка довгих операцій."""

from __future__ import annotations

import threading
from collections.abc import Callable


class Cancelled(Exception):
    """Користувач зупинив операцію."""


class JobControl:
    """Спільний для операції та інтерфейсу. Операція викликає `step`, інтерфейс — решту."""

    def __init__(self, on_progress: Callable[[str, int, int], None] | None = None) -> None:
        self._on_progress = on_progress
        self.warnings: list[str] = []
        self._cancelled = threading.Event()
        self._running = threading.Event()
        self._running.set()

    def step(self, stage: str, done: int = 0, total: int = 0) -> None:
        """Повідомити прогрес (total=0 — обсяг невідомий), зачекати на паузі, перервати."""
        if self._on_progress:
            self._on_progress(stage, done, total)
        self.checkpoint()

    def warn(self, message: str) -> None:
        """Операція триває, але користувачу варто про це знати."""
        if message not in self.warnings:
            self.warnings.append(message)

    def checkpoint(self) -> None:
        # Зупинка сильніша за паузу, у якому б порядку їх не натиснули.
        while not self._cancelled.is_set() and not self._running.wait(0.2):
            pass
        if self._cancelled.is_set():
            raise Cancelled

    def cancel(self) -> None:
        self._cancelled.set()
        self._running.set()

    def pause(self) -> None:
        self._running.clear()

    def resume(self) -> None:
        self._running.set()

    @property
    def paused(self) -> bool:
        return not self._running.is_set()
