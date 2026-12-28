"""Фонові операції: вікно не зависає, а результат приходить сигналом."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Signal

from opentagger.core.control import Cancelled, JobControl
from opentagger.core.service import OpenTagger

Work = Callable[[OpenTagger, JobControl], Any]


class JobRunner(QObject):
    """Виконує одну операцію за раз у власному потоці з власним з'єднанням до бази."""

    progress = Signal(str, int, int)
    warned = Signal(str)
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()
    finished = Signal()

    def __init__(self, open_app: Callable[[], OpenTagger], parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._open_app = open_app
        self._thread: threading.Thread | None = None
        self.control = JobControl()

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, work: Work) -> None:
        if self.running:
            raise RuntimeError("попередня операція ще триває")
        self.control = JobControl(self.progress.emit)
        self._thread = threading.Thread(target=self._run, args=(work, self.control))
        self._thread.start()

    def wait(self) -> None:
        if self._thread:
            self._thread.join()

    def stop(self) -> None:
        """Попросити операцію зупинитися й дочекатися її."""
        self.control.cancel()
        self.wait()

    def _run(self, work: Work, control: JobControl) -> None:
        try:
            with self._open_app() as app:
                result = work(app, control)
        except Cancelled:
            self.cancelled.emit()
        except Exception as error:
            # Межа потоку: необроблений виняток тут просто зник би.
            self.failed.emit(str(error) or type(error).__name__)
        else:
            for warning in control.warnings:
                self.warned.emit(warning)
            self.succeeded.emit(result)
        finally:
            self.finished.emit()
