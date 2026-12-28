"""Синтетичний дамп на мільйон записів із частотами слів, близькими до природних."""

from __future__ import annotations

import random
import string
from pathlib import Path

from tests.mbdump import Dump, Song


def vocabulary(rng: random.Random, size: int) -> list[str]:
    alphabets = (string.ascii_lowercase, "абвгдежзиклмнопрстуфхцчшюяії")
    words = {"love", "the", "night", "home", "intro"}
    while len(words) < size:
        letters = alphabets[rng.random() < 0.15]
        words.add("".join(rng.choices(letters, k=rng.randint(2, 9))))
    result = sorted(words)
    rng.shuffle(result)
    return result


def make_dump(path: Path, recordings: int, seed: int = 7) -> Path:
    """Альбоми по 10 треків; кожен шостий реліз — збірка вже наявних записів."""
    rng = random.Random(seed)
    words = vocabulary(rng, 30_000)
    # Закон Ципфа: кілька слів трапляються дуже часто, решта — рідко.
    weights = [1 / (rank + 3) for rank in range(len(words))]
    pool = iter(rng.choices(words, weights, k=recordings * 4 + 500_000))

    def phrase(low: int, high: int) -> str:
        return " ".join(next(pool) for _ in range(rng.randint(low, high))).title()

    dump = Dump()
    credits = [dump.solo(phrase(1, 3)) for _ in range(recordings // 20)]
    songs: list[Song] = []
    while len(songs) < recordings:
        credit = rng.choice(credits)
        disc = [Song(phrase(1, 4), credit, rng.randint(90, 420)) for _ in range(10)]
        year = (rng.randint(1960, 2025), rng.randint(1, 12), rng.randint(1, 28))
        dump.release(dump.group(phrase(1, 4), credit), disc, date=year)
        songs += disc
        if len(songs) % 60 == 0:
            hits = [
                Song(s.title, s.credit, s.seconds, s.recording) for s in rng.choices(songs, k=10)
            ]
            dump.release(dump.group(phrase(1, 4), credit, "Album", "Compilation"), hits, date=year)
    return dump.write(path)
