"""Замір конвеєра: python -m benchmarks.bench_pipeline [розміри…] [--music база] [--no-apply].

Аудіофайли — справжні FLAC із заголовком і тегами, але майже без звуку: сто тисяч повних пісень
не вмістилися б на диск, а конвеєр сам звук і не читає.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import sqlite3
import time
from dataclasses import replace
from pathlib import Path

from mutagen.flac import FLAC

from benchmarks.memory import PeakMemory
from opentagger.core.control import JobControl
from opentagger.core.service import OpenTagger
from opentagger.files.naming import clean_name

FOLDER = Path("bench-data")
TEMPLATE = Path("tests/audio/10.flac")
_TRACKS = """
SELECT release.id, release.name, artist.name, track.position, track.name, track.length
FROM (SELECT id FROM release WHERE id % ? = 0 ORDER BY id LIMIT ?) wanted
CROSS JOIN release ON release.id = wanted.id
JOIN medium ON medium.release = release.id
JOIN track ON track.medium = medium.id
JOIN (SELECT credit, name FROM credit_member GROUP BY credit HAVING count(*) = 1) artist
    ON artist.credit = track.credit
WHERE track.length BETWEEN 30000 AND 1200000 AND track.name <> '' AND NOT release.credit IS NULL
"""


def silent_flac(seconds: float) -> bytes:
    """Заголовок FLAC потрібної тривалості та один кадр зі справжнього файлу."""
    data = bytearray(TEMPLATE.read_bytes())
    rate = int.from_bytes(data[18:21], "big") >> 4
    samples = round(seconds * rate)
    data[21] = (data[21] & 0xF0) | (samples >> 32 & 0x0F)
    data[22:26] = (samples & 0xFFFFFFFF).to_bytes(4, "big")
    # Блоки метаданих після STREAMINFO не потрібні: теги запишуться заново.
    sound = data.index(b"\xff\xf8", 42)
    data[4] |= 0x80
    return bytes(data[:42] + data[sound : sound + 600])


def make_library(root: Path, music: Path, tracks: int) -> None:
    """Альбоми з бази. Кожен десятий трек — без виконавця, кожен двадцятий — без тегів."""
    db = sqlite3.connect(music)
    step = max(1, db.execute("SELECT max(id) FROM release").fetchone()[0] // (tracks // 3 + 1))
    made = 0
    for release, album, artist, number, title, length in db.execute(_TRACKS, (step, tracks * 3)):
        folder = root / f"{clean_name(artist)[:60]} - {clean_name(album)[:60]} {release}"
        path = folder / f"{number:02} - {clean_name(title)[:80]} {made}.flac"
        folder.mkdir(parents=True, exist_ok=True)
        path.write_bytes(silent_flac(length / 1000))
        if made % 20:
            audio = FLAC(path)
            audio["title"], audio["album"], audio["tracknumber"] = title, album, str(number)
            if made % 10:
                audio["artist"] = artist
            audio.save(padding=lambda _: 512)
        made += 1
        if made == tracks:
            break
    db.close()
    if made < tracks:
        raise SystemExit(f"у базі вистачило лише {made} треків")


def timed_scan(app: OpenTagger, root: Path) -> tuple[float, float, dict[str, float]]:
    """Час, пікова пам'ять і тривалість кожного кроку."""
    marks: list[tuple[str, float]] = []

    def progress(stage: str, _done: int, _total: int) -> None:
        if not marks or marks[-1][0] != stage:
            marks.append((stage, time.perf_counter()))

    started = time.perf_counter()
    with PeakMemory() as memory:
        app.scan(root, JobControl(progress))
    total = time.perf_counter() - started
    ends = [at for _, at in marks[1:]] + [started + total]
    steps = {name: end - at for (name, at), end in zip(marks, ends, strict=True)}
    return total, memory.peak_mb, steps


def digest(app: OpenTagger) -> str:
    """Контрольна сума плану: самі плани зіпсували б замір пам'яті."""
    total = hashlib.sha256()
    ids = app.plan.ids()
    for start in range(0, len(ids), 1000):
        for item in app.plan.get(ids[start : start + 1000]):
            total.update(repr((item.track.path, item.tags, item.status, item.target)).encode())
    return total.hexdigest()


def bench(tracks: int, music: Path, workers: list[int], apply: bool) -> None:
    root, home = FOLDER / f"library-{tracks}" / "Музика", FOLDER / f"library-{tracks}" / "home"
    shutil.rmtree(root.parent, ignore_errors=True)
    make_library(root, music, tracks)
    plans = []
    for count in workers:
        shutil.rmtree(home, ignore_errors=True)
        with OpenTagger(home) as app:
            settings = replace(app.settings, workers=count, covers=False)
            app.save_settings(replace(settings, music_db=str(music.absolute())))
            total, memory, steps = timed_scan(app, root)
            detail = ", ".join(f"{name} {spent:.1f}" for name, spent in steps.items())
            print(
                f"{tracks} треків, потоків {count}: {total:.1f} с, {memory:.0f} МБ ({detail})",
                flush=True,
            )
            again, _, _ = timed_scan(app, root)
            print(f"  повторно: {again:.1f} с", flush=True)
            plans.append(digest(app))
            if count != workers[-1]:
                continue
            counts = {name: app.plan.count(name) for name in ("sure", "doubt", "missing")}
            print(f"  статуси: {counts}, змін: {app.plan.count('changed')}", flush=True)
            if apply:
                for name, act in (("застосування", app.apply), ("скасування", app.undo)):
                    started = time.perf_counter()
                    with PeakMemory() as memory_watch:
                        report = act(JobControl())
                    spent = time.perf_counter() - started
                    print(
                        f"  {name}: {spent:.1f} с, {memory_watch.peak_mb:.0f} МБ,"
                        f" змін {report.done}, помилок {len(report.errors)}",
                        flush=True,
                    )
    print(f"  результат не залежить від потоків: {all(p == plans[0] for p in plans)}", flush=True)
    shutil.rmtree(root.parent, ignore_errors=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("sizes", type=int, nargs="*", default=[1_000, 10_000, 100_000])
    parser.add_argument("--music", type=Path, default=FOLDER / "music-1000000.db")
    parser.add_argument("--no-apply", action="store_true")
    args = parser.parse_args()
    for size in args.sizes:
        cores = max(1, (os.cpu_count() or 2) - 1)
        bench(size, args.music, [1, cores], not args.no_apply)


if __name__ == "__main__":
    main()
