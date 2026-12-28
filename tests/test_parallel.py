from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest

from opentagger.core.control import Cancelled, JobControl
from opentagger.core.parallel import bounded_map


def test_order_is_stable_and_queue_is_bounded() -> None:
    taken = 0

    def source() -> Iterator[int]:
        nonlocal taken
        for number in range(100):
            taken += 1
            yield number

    with ThreadPoolExecutor(4) as pool:
        results = bounded_map(pool, lambda n: n * 2, source(), limit=8)
        assert next(results) == 0
        assert taken <= 9
        assert list(results) == [n * 2 for n in range(1, 100)]


def test_cancel_wakes_paused_job() -> None:
    control = JobControl()
    control.pause()
    stopped = threading.Event()

    def job() -> None:
        with pytest.raises(Cancelled):
            control.step("stage")
        stopped.set()

    thread = threading.Thread(target=job)
    thread.start()
    time.sleep(0.05)
    assert not stopped.is_set()
    control.cancel()
    thread.join(2)
    assert stopped.is_set()


def test_cancel_beats_pause() -> None:
    control = JobControl()
    control.cancel()
    control.pause()
    with pytest.raises(Cancelled):
        control.checkpoint()
