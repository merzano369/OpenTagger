"""Паралельне розпакування має давати те саме, що й стандартний bz2."""

from __future__ import annotations

import bz2
import io
import random
from contextlib import closing
from pathlib import Path

import pytest

from opentagger.db import bzip
from opentagger.db.bzip import Bz2Reader


def unpack(path: Path, workers: int = 3) -> bytes:
    with closing(Bz2Reader(path, workers)) as raw:
        return io.BufferedReader(raw, 1 << 16).read()


@pytest.fixture
def text() -> bytes:
    rng = random.Random(1)
    return b"\n".join(b"%d\t%d" % (n, rng.getrandbits(60)) for n in range(60_000))


# Малі порції читання розривають маркери на всіх можливих межах.
@pytest.mark.parametrize("read", [7, 1000, 1 << 20])
def test_same_as_standard(
    tmp_path: Path, text: bytes, read: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(bzip, "_READ", read)
    path = tmp_path / "x.bz2"
    data = text if read > 7 else text[:120_000]
    path.write_bytes(bz2.compress(data, 1))
    assert unpack(path) == data


def test_several_streams(tmp_path: Path) -> None:
    """Архіватори на кшталт pbzip2 склеюють багато окремих потоків."""
    parts = [bytes([n]) * (n * 37) for n in range(1, 60)]
    path = tmp_path / "x.bz2"
    path.write_bytes(b"".join(bz2.compress(part) for part in parts))
    assert unpack(path) == b"".join(parts)


def test_damage_is_noticed(tmp_path: Path, text: bytes) -> None:
    packed = bz2.compress(text, 1)
    path = tmp_path / "x.bz2"
    for broken in (packed[:-20], packed[: len(packed) // 2], b"not an archive"):
        path.write_bytes(broken)
        with pytest.raises((OSError, EOFError, ValueError)):
            unpack(path)
    flipped = bytearray(packed)
    flipped[len(packed) // 2] ^= 4
    path.write_bytes(flipped)
    with pytest.raises((OSError, ValueError)):
        unpack(path)
