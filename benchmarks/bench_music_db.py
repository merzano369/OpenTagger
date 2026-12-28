"""Замір збірки бази та пошуку.

python -m benchmarks.bench_music_db [кількість записів | готова база]
"""

from __future__ import annotations

import os
import random
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from benchmarks.memory import PeakMemory
from benchmarks.synthetic import make_dump
from opentagger.core.control import JobControl
from opentagger.db.importer import build_music_db
from opentagger.db.music import MusicDb

FOLDER = Path("bench-data")


def _percentile(values: list[float], share: float) -> float:
    return sorted(values)[int(len(values) * share)] * 1000


def bench_import(dump: Path, target: Path, workers: int) -> None:
    marks: dict[str, float] = {}
    started = time.perf_counter()

    def progress(stage: str, _done: int, _total: int) -> None:
        marks.setdefault(stage.split(":")[0], time.perf_counter() - started)

    with PeakMemory() as memory:
        build_music_db(dump, target, JobControl(progress), workers)
    total = time.perf_counter() - started
    stages = ", ".join(f"{name} з {at:.0f} с" for name, at in marks.items())
    print(
        f"імпорт, потоків {workers}: {total:.1f} с, пам'ять до {memory.peak_mb:.0f} МБ ({stages})"
    )


def sample(path: Path, count: int) -> list[tuple[str, str, float]]:
    """Випадкові записи бази: назва, виконавець, тривалість."""
    with closing(sqlite3.connect(path)) as db:
        top = db.execute("SELECT max(id) FROM recording").fetchone()[0]
    rng = random.Random(1)
    rows = []
    with MusicDb(path) as music:
        while len(rows) < count:
            # Номери у справжній базі йдуть із пропусками.
            if found := music.candidates([rng.randint(1, top)]):
                rows.append((found[0].title, found[0].artist, found[0].length))
    return rows


def bench_search(path: Path, count: int = 3000) -> None:
    rows = sample(path, count)
    rng = random.Random(2)

    def typo(text: str) -> str:
        at = rng.randrange(len(text))
        return text[:at] + "x" + text[at + 1 :]

    kinds = {
        "точні теги": lambda t, a: (t, a),
        "помилка в назві": lambda t, a: (typo(t), a),
        "помилка у виконавці": lambda t, a: (t, typo(a)),
        "без виконавця": lambda t, a: (t, ""),
    }
    with MusicDb(path) as music:
        for name, change in kinds.items():
            times, hits = [], 0
            for title, artist, length in rows:
                query = change(title, artist)
                started = time.perf_counter()
                found = music.candidates(music.find(*query, seconds=length))
                times.append(time.perf_counter() - started)
                hits += any(c.title == title and c.artist == artist for c in found)
            print(
                f"пошук, {name}: p50 {_percentile(times, 0.5):.2f} мс,"
                f" p95 {_percentile(times, 0.95):.2f} мс, p99 {_percentile(times, 0.99):.2f} мс,"
                f" найгірше {max(times) * 1000:.0f} мс, знайдено {hits / count:.1%}"
            )


def main() -> None:
    if len(sys.argv) > 1 and not sys.argv[1].isdigit():
        bench_search(Path(sys.argv[1]))
        return
    recordings = int(sys.argv[1]) if len(sys.argv) > 1 else 1_000_000
    FOLDER.mkdir(exist_ok=True)
    dump, target = FOLDER / f"dump-{recordings}.tar.bz2", FOLDER / f"music-{recordings}.db"
    if not dump.exists():
        make_dump(dump, recordings)
    print(f"дамп: {recordings} записів, {dump.stat().st_size / 1e6:.0f} МБ")
    cores = max(1, (os.cpu_count() or 2) - 1)
    for workers in (1, cores):
        bench_import(dump, target, workers)
    print(f"база: {target.stat().st_size / 1e6:.0f} МБ")
    bench_search(target)


if __name__ == "__main__":
    main()
