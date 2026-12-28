"""Пікова пам'ять процесу разом із дочірніми."""

from __future__ import annotations

import threading

import psutil


class PeakMemory:
    """Опитує пам'ять у фоні, поки відкритий контекст."""

    def __init__(self, interval: float = 0.05) -> None:
        self._interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._watch, daemon=True)
        self.peak_mb = 0.0

    def _watch(self) -> None:
        root = psutil.Process()
        while not self._stop.wait(self._interval):
            total = 0
            for process in [root, *root.children(recursive=True)]:
                try:
                    # Приватна пам'ять: сторінки файлу бази, показані через mmap, не рахуються.
                    info = process.memory_info()
                    total += getattr(info, "private", info.rss)
                except psutil.Error:
                    continue
            self.peak_mb = max(self.peak_mb, total / 1e6)

    def __enter__(self) -> PeakMemory:
        self._thread.start()
        return self

    def __exit__(self, *_: object) -> None:
        self._stop.set()
        self._thread.join()
