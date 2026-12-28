"""Збірка бази музики з дампа MusicBrainz."""

from __future__ import annotations

import shutil
import sqlite3
import tarfile
from collections.abc import Iterator
from concurrent.futures import Executor, ProcessPoolExecutor
from contextlib import closing, nullcontext
from datetime import UTC, datetime
from functools import partial
from operator import itemgetter
from pathlib import Path
from typing import IO

import indexed_bzip2

from opentagger.core.control import JobControl
from opentagger.core.parallel import bounded_map
from opentagger.db import music_schema as schema
from opentagger.db.copyformat import (
    LAYOUTS,
    DumpFormatError,
    Row,
    TableLayout,
    parse_chunk,
    read_chunks,
)
from opentagger.matching.normalize import normalize, normalize_artist, squash

_CHUNK = 4 << 20
_SEARCH_BATCH = 5_000
# Готова база плюс тимчасові файли сортування індексів, відносно розміру архіву.
_SPACE_FACTOR = 4
_CACHE_KIB = 1 << 20
# Далі все впирається у запис одним потоком (BENCHMARKS.md).
_MAX_PARSERS = 4


class ImportFailed(Exception):
    """Базу не зібрано; попередня лишилася на місці."""


def space_needed(dump_size: int) -> int:
    """Скільки вільного місця потрібно для збірки бази з архіву такого розміру."""
    return dump_size * _SPACE_FACTOR


def build_music_db(
    dump: Path,
    target: Path,
    control: JobControl,
    workers: int = 1,
) -> None:
    """Зібрати базу в тимчасовому файлі й замінити робочу лише після перевірок."""
    target.parent.mkdir(parents=True, exist_ok=True)
    need, free = space_needed(dump.stat().st_size), shutil.disk_usage(target.parent).free
    if free < need:
        raise ImportFailed(
            f"Замало місця: потрібно {need / 1e9:.1f} ГБ, вільно {free / 1e9:.1f} ГБ"
        )
    building = target.with_name(target.name + ".building")
    building.unlink(missing_ok=True)
    pool_size = min(workers, _MAX_PARSERS)
    try:
        with (
            closing(sqlite3.connect(building, isolation_level=None)) as db,
            ProcessPoolExecutor(pool_size) if pool_size > 1 else nullcontext() as pool,
        ):
            _Builder(db, control, pool, pool_size, workers).build(dump)
        building.replace(target)
    except (tarfile.TarError, DumpFormatError, sqlite3.Error, EOFError, RuntimeError) as error:
        raise ImportFailed(f"Не вдалося зібрати базу: {error}") from error
    finally:
        building.unlink(missing_ok=True)


class _Builder:
    """Одна збірка: читання архіву, вставка, індекси, пошук, перевірки."""

    def __init__(
        self,
        db: sqlite3.Connection,
        control: JobControl,
        pool: Executor | None,
        pool_size: int,
        unpack_workers: int,
    ) -> None:
        self._db = db
        self._control = control
        self._pool = pool
        self._queue = pool_size * 2
        self._unpack_workers = unpack_workers

    def build(self, dump: Path) -> None:
        # Файл тимчасовий, після збою його видаляють, тож журнал SQLite лише сповільнював би.
        for pragma in ("journal_mode = OFF", "synchronous = OFF", "locking_mode = EXCLUSIVE"):
            self._db.execute(f"PRAGMA {pragma}")
        self._db.execute(f"PRAGMA cache_size = -{_CACHE_KIB}")
        self._db.execute(f"PRAGMA threads = {self._unpack_workers}")
        self._db.executescript(schema.TABLES)
        self._load(dump)
        self._control.step("dates")
        self._db.executescript(schema.FILL_DATES)
        for done, statement in enumerate(schema.INDEXES):
            self._control.step("indexes", done, len(schema.INDEXES))
            self._db.execute(statement)
        self._fill_search()
        self._control.step("check")
        self._db.execute("PRAGMA analysis_limit = 1000")
        self._db.execute("ANALYZE")
        self._check()
        self._db.execute(f"PRAGMA user_version = {schema.SCHEMA_VERSION}")

    def _load(self, dump: Path) -> None:
        total = dump.stat().st_size
        layouts: dict[str, TableLayout] | None = None
        dump_time = ""
        missing = set(schema.INSERTS)
        with (
            closing(indexed_bzip2.open(str(dump), parallelization=self._unpack_workers)) as raw,
            tarfile.open(fileobj=raw, mode="r|") as archive,
        ):
            position = raw.raw.bz2reader.tell_compressed  # у бітах
            for member in archive:
                stream = archive.extractfile(member)
                if stream is None:
                    continue
                if member.name == "SCHEMA_SEQUENCE":
                    layouts = _layouts_for(stream.read())
                elif member.name == "TIMESTAMP":
                    dump_time = stream.read().decode().strip()
                table = member.name.removeprefix("mbdump/")
                if table not in missing or table == member.name:
                    self._control.checkpoint()
                    continue
                if layouts is None:
                    raise DumpFormatError("в архіві нема SCHEMA_SEQUENCE перед таблицями")
                for rows in self._parsed(layouts[table], stream):
                    self._control.step(f"table:{table}", position() // 8, total)
                    self._insert(schema.INSERTS[table], rows)
                missing.discard(table)
        if missing:
            raise DumpFormatError("в архіві нема таблиць: " + ", ".join(sorted(missing)))
        self._db.execute(
            "INSERT INTO source VALUES (?, ?)",
            (dump_time, datetime.now(UTC).isoformat(timespec="seconds")),
        )

    def _parsed(self, layout: TableLayout, stream: IO[bytes]) -> Iterator[list[Row]]:
        parse = partial(parse_chunk, layout)
        return bounded_map(self._pool, parse, read_chunks(stream, _CHUNK), self._queue)

    def _insert(self, statement: str, rows: list[Row]) -> None:
        # Дамп іде не за порядком id; сортування пакета зменшує стрибки по дереву таблиці.
        rows.sort(key=itemgetter(0))
        self._db.execute("BEGIN")
        self._db.executemany(statement, rows)
        self._db.execute("COMMIT")

    def _fill_search(self) -> None:
        self._db.execute(schema.SEARCH_TABLE)
        total = self._db.execute("SELECT count(*) FROM recording").fetchone()[0]
        source = self._db.execute(schema.SEARCH_SOURCE)
        batches = iter(lambda: source.fetchmany(_SEARCH_BATCH), [])
        done = 0
        for rows in bounded_map(self._pool, search_rows, batches, self._queue):
            self._insert(schema.SEARCH_INSERT, rows)
            done += len(rows)
            self._control.step("search", done, total)
        self._control.step("optimize")
        self._db.execute("INSERT INTO search (search) VALUES ('optimize')")

    def _check(self) -> None:
        if broken := self._db.execute("PRAGMA foreign_key_check").fetchone():
            raise DumpFormatError(f"порушено зв'язок між таблицями {broken[0]} і {broken[2]}")
        result = self._db.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise DumpFormatError(f"перевірка цілісності: {result}")
        if not self._db.execute("SELECT 1 FROM track LIMIT 1").fetchone():
            raise DumpFormatError("у дампі нема жодного треку")


def _layouts_for(raw_version: bytes) -> dict[str, TableLayout]:
    version = int(raw_version)
    if version not in LAYOUTS:
        known = ", ".join(map(str, sorted(LAYOUTS)))
        raise DumpFormatError(
            f"версія схеми дампа {version} невідома, підтримуються: {known}. Оновіть програму."
        )
    return LAYOUTS[version]


def search_rows(batch: list[Row]) -> list[Row]:
    """Рядки пошукового індексу: нормалізовані слова й цілі назви одним словом."""
    result: list[Row] = []
    for recording, titles, credit, members, albums in batch:
        names = [normalize(title) for title in titles.split("\x1f")]
        artist = normalize_artist(credit)
        people = dict.fromkeys([artist, *map(normalize_artist, members.split("\x1f"))])
        exact = [f"t{squash(name)}" for name in dict.fromkeys(names)]
        exact += [f"a{squash(name)}" for name in people]
        result.append(
            (
                recording,
                _unique_words(names),
                _unique_words([normalize(credit), *people]),
                _unique_words([normalize(album) for album in (albums or "").split("\x1f")]),
                " ".join(exact),
            )
        )
    return result


def _unique_words(texts: list[str]) -> str:
    return " ".join(dict.fromkeys(" ".join(texts).split()))
