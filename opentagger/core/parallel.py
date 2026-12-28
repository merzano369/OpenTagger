"""Паралельне виконання з обмеженою чергою та сталим порядком результатів."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Executor, Future
from typing import TypeVar

T = TypeVar("T")
R = TypeVar("R")


def bounded_map(
    executor: Executor | None, function: Callable[[T], R], items: Iterable[T], limit: int
) -> Iterator[R]:
    """Як `map`, але в черзі не більше `limit` завдань. Без виконавця працює послідовно."""
    if executor is None:
        yield from map(function, items)
        return
    pending: deque[Future[R]] = deque()
    try:
        for item in items:
            pending.append(executor.submit(function, item))
            if len(pending) >= limit:
                yield pending.popleft().result()
        while pending:
            yield pending.popleft().result()
    finally:
        for future in pending:
            future.cancel()
