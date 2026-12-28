"""Паралельне розпакування bz2 з обмеженою пам'яттю.

Блоки bzip2 незалежні й починаються з однакового маркера, але не на межі байта.
Кожен блок загортаємо в окремий маленький архів, а розпаковує його стандартний bz2.
"""

from __future__ import annotations

import bz2
import io
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import NamedTuple

from opentagger.core.parallel import bounded_map

_BLOCK = 0x314159265359
_END = 0x177245385090
_MARK_BITS = 48
_CRC_BITS = 32
_MARK = (1 << _MARK_BITS) - 1
# Після маркера кінця: контрольна сума, вирівнювання до байта, заголовок наступного потоку.
_MAX_TAIL = _CRC_BITS + 7 + 32
_READ = 8 << 20
# П'ять цілих байтів маркера для кожного з восьми зсувів.
_PATTERNS = [((_BLOCK >> (shift or 8)) & ((1 << 40) - 1)).to_bytes(5, "big") for shift in range(8)]


class _Piece(NamedTuple):
    """Стиснений блок: біти від `start` до `end` у `data`."""

    data: bytes
    start: int
    end: int
    position: int
    last: bool


class Bz2Reader(io.RawIOBase):
    """Послідовне читання; `position` — скільки байтів архіву вже пройдено."""

    def __init__(self, path: Path, workers: int) -> None:
        self.position = 0
        self._file = path.open("rb")
        self._pool = ThreadPoolExecutor(workers)
        self._blocks = bounded_map(self._pool, _unpack, _pieces(self._file), workers * 2)
        self._ready = memoryview(b"")

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: memoryview) -> int:  # type: ignore[override]
        while not self._ready:
            block = next(self._blocks, None)
            if block is None:
                return 0
            self._ready, self.position = memoryview(block[0]), block[1]
        size = min(len(buffer), len(self._ready))
        buffer[:size] = self._ready[:size]
        self._ready = self._ready[size:]
        return size

    def close(self) -> None:
        if not self.closed:
            self._pool.shutdown(cancel_futures=True)
            self._file.close()
        super().close()


def _pieces(file: io.BufferedReader) -> Iterator[_Piece]:
    if not file.peek(3).startswith(b"BZh"):
        raise OSError("це не архів bz2")
    data, offset, scanned = b"", 0, 0
    start: int | None = None
    while chunk := file.read(_READ):
        data += chunk
        for bit in _marks(data, scanned):
            if start is not None:
                yield _cut(data, start, bit, offset, last=False)
            start = bit
        # Маркер міг розірватися між порціями: останні 6 байтів переглядаємо ще раз.
        keep = max(len(data) - 6, 0)
        drop = keep if start is None else min(start // 8, keep)
        scanned = keep - drop
        data, offset = data[drop:], offset + drop
        start = None if start is None else start - drop * 8
    if start is not None:
        yield _cut(data, start, len(data) * 8, offset, last=True)


def _marks(data: bytes, scanned: int) -> list[int]:
    """Біти, з яких починаються блоки, у ще не переглянутій частині."""
    found = []
    for shift, pattern in enumerate(_PATTERNS):
        at = data.find(pattern, scanned)
        while at >= 0:
            # Маркер зі зсувом починається в попередньому байті.
            first = at - 1 if shift else at
            window = data[max(first, 0) : max(first, 0) + 7]
            if first >= 0 and len(window) >= (7 if shift else 6):
                value = int.from_bytes(window.ljust(7, b"\0"), "big")
                if (value >> (8 - shift)) & _MARK == _BLOCK:
                    found.append(first * 8 + shift)
            at = data.find(pattern, at + 1)
    return sorted(found)


def _cut(data: bytes, start: int, end: int, offset: int, *, last: bool) -> _Piece:
    first, stop = start // 8, (end + 7) // 8
    return _Piece(data[first:stop], start - first * 8, end - first * 8, offset + stop, last)


def _unpack(piece: _Piece) -> tuple[bytes, int]:
    size = piece.end - piece.start
    bits = int.from_bytes(piece.data, "big") >> (len(piece.data) * 8 - piece.end)
    bits &= (1 << size) - 1
    ending = bits & ((1 << (_MAX_TAIL + _MARK_BITS)) - 1)
    for tail in range(_CRC_BITS, _MAX_TAIL + 1):
        if (ending >> tail) & _MARK == _END:
            bits >>= tail + _MARK_BITS
            size -= tail + _MARK_BITS
            break
    else:
        if piece.last:
            raise EOFError("архів обірваний")
    # Сума потоку з одного блока дорівнює сумі самого блока, тож bz2 її перевірить.
    crc = (bits >> (size - _MARK_BITS - _CRC_BITS)) & ((1 << _CRC_BITS) - 1)
    bits = (((bits << _MARK_BITS) | _END) << _CRC_BITS) | crc
    size += _MARK_BITS + _CRC_BITS
    padding = -size % 8
    body = (bits << padding).to_bytes((size + padding) // 8, "big")
    return bz2.decompress(b"BZh9" + body), piece.position
