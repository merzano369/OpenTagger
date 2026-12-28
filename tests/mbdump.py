"""Генератор тестового дампа у справжньому форматі mbdump.tar.bz2."""

from __future__ import annotations

import bz2
import io
import tarfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

from opentagger.db.copyformat import LAYOUTS

STAMP = "2026-12-26 00:26:05.985275+00"
PRIMARY = {"Album": 1, "Single": 2, "EP": 3, "Other": 11, "Broadcast": 12}
SECONDARY = {"Compilation": 1, "Soundtrack": 2, "Live": 6, "Remix": 7}
STATUS = {"Official": 1, "Promotion": 2, "Bootleg": 3}


def gid(table: str, key: object) -> str:
    return str(uuid5(NAMESPACE_URL, f"{table}/{key}"))


def _escape(value: Any) -> str:
    if value is None:
        return "\\N"
    if isinstance(value, bool):
        return "t" if value else "f"
    text = str(value)
    for raw, code in (("\\", "\\\\"), ("\t", "\\t"), ("\n", "\\n"), ("\r", "\\r")):
        text = text.replace(raw, code)
    return text


@dataclass
class Song:
    """Доріжка релізу: або новий запис, або вже наявний (recording)."""

    title: str
    credit: int = 0
    seconds: float | None = 10
    recording: int = 0


@dataclass
class Dump:
    """Рядки дампа в пам'яті; методи повертають id, як це робила б база."""

    version: int = 31
    rows: dict[str, list[tuple[Any, ...]]] = field(default_factory=lambda: defaultdict(list))

    def _add(self, table: str, *values: Any) -> int:
        self.rows[table].append(values)
        return len(self.rows[table])

    def _next(self, table: str) -> int:
        return len(self.rows[table]) + 1

    def artist(self, name: str) -> int:
        n = self._next("artist")
        nulls = (None,) * 9
        return self._add(
            "artist", n, gid("artist", n), name, name, *nulls, "", 0, STAMP, False, None, None
        )

    def credit(self, *members: tuple[int, str, str]) -> int:
        """Учасники: (виконавець, як записаний, з'єднувальна фраза)."""
        n = self._next("artist_credit")
        name = "".join(text + join for _, text, join in members)
        self._add("artist_credit", n, name, len(members), 1, STAMP, 0, gid("credit", n))
        for position, (artist, text, join) in enumerate(members):
            self._add("artist_credit_name", n, position, artist, text, join)
        return n

    def solo(self, name: str) -> int:
        return self.credit((self.artist(name), name, ""))

    def recording(self, title: str, credit: int, seconds: float | None, comment: str = "") -> int:
        n = self._next("recording")
        length = None if seconds is None else int(seconds * 1000)
        return self._add(
            "recording", n, gid("recording", n), title, credit, length, comment, 0, STAMP, False
        )

    def group(self, name: str, credit: int, primary: str = "Album", *secondary: str) -> int:
        n = self._next("release_group")
        self._add(
            "release_group", n, gid("release_group", n), name, credit, PRIMARY[primary], "", 0, None
        )
        for kind in secondary:
            self._add("release_group_secondary_type_join", n, SECONDARY[kind], STAMP)
        return n

    def release(
        self,
        group: int,
        *discs: list[Song],
        date: tuple[int | None, int | None, int | None] = (2000, 1, 1),
        status: str = "Official",
        comment: str = "",
        name: str = "",
        recording_comment: str = "",
    ) -> int:
        """Реліз у групі; записи для пісень без recording створюються тут же."""
        n = self._next("release")
        _, _, group_name, credit, *_ = self.rows["release_group"][group - 1]
        self._add(
            "release", n, gid("release", n), name or group_name, credit, group, STATUS[status],
            None, 120, 28, None, comment, 0, -1, STAMP,
        )  # fmt: skip
        self._add("release_country", n, 222, *date)
        self._add("release_country", n, 221, (date[0] or 2000) + 1, None, None)
        for disc, songs in enumerate(discs, start=1):
            medium = self._next("medium")
            self._add("medium", medium, n, disc, 1, "", 0, STAMP, len(songs), gid("medium", medium))
            for position, song in enumerate(songs, start=1):
                song.credit = song.credit or credit
                if not song.recording:
                    song.recording = self.recording(
                        song.title, song.credit, song.seconds, recording_comment
                    )
                self.track(medium, position, song)
        return n

    def track(self, medium: int, position: int, song: Song, data: bool = False) -> None:
        n = self._next("track")
        length = None if song.seconds is None else int(song.seconds * 1000)
        self._add(
            "track", n, gid("track", n), song.recording, medium, position, str(position),
            song.title, song.credit, length, 0, STAMP, data,
        )  # fmt: skip

    def write(self, path: Path) -> Path:
        """Записати архів із тими самими службовими файлами, що й справжній дамп."""
        for table, kinds in (
            ("release_group_primary_type", PRIMARY),
            ("release_group_secondary_type", SECONDARY),
            ("release_status", STATUS),
        ):
            self.rows[table] = [(i, n, None, 0, None, gid(table, i)) for n, i in kinds.items()]
        self.rows["area"] = [(1, gid("area", 1), "Ukraine", 1)]
        with (
            bz2.open(path, "wb", compresslevel=1) as packed,
            tarfile.open(fileobj=packed, mode="w|") as archive,
        ):
            _add_file(archive, "TIMESTAMP", f"{STAMP}\n".encode())
            _add_file(archive, "SCHEMA_SEQUENCE", f"{self.version}\n".encode())
            for table in sorted({"area", *LAYOUTS[31]}):
                lines = ("\t".join(map(_escape, row)) + "\n" for row in self.rows[table])
                _add_file(archive, f"mbdump/{table}", "".join(lines).encode())
        return path


def _add_file(archive: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size = len(data)
    archive.addfile(info, io.BytesIO(data))


@dataclass
class Catalog:
    """Тестовий каталог; поля — MBID, на які спираються тести."""

    dump: Dump
    recordings: dict[str, str] = field(default_factory=dict)
    releases: dict[str, str] = field(default_factory=dict)


OLD_RECORDING = gid("old", "recording")
OLD_RELEASE = gid("old", "release")


def sample_catalog() -> Catalog:
    """Альбоми, сингли, EP, збірки, ремастери, live, кілька дисків, кирилиця, перенаправлення."""
    d = Dump()
    catalog = Catalog(d)
    rockets, anna, wind, various = (
        d.artist("The Rockets"),
        d.artist("Anna Lind"),
        d.artist("Північний Вітер"),
        d.artist("Various Artists"),
    )
    rockets_c = d.credit((rockets, "The Rockets", ""))
    anna_c = d.credit((anna, "Anna Lind", ""))
    wind_c = d.credit((wind, "Північний Вітер", ""))
    various_c = d.credit((various, "Various Artists", ""))
    duet = d.credit((anna, "Anna Lind", " feat. "), (rockets, "The Rockets", ""))
    bjork = d.solo("Björk's Café")

    def keep(name: str, release: int, songs: list[Song]) -> None:
        catalog.releases[name] = gid("release", release)
        for song in songs:
            catalog.recordings.setdefault(f"{name}/{song.title}", gid("recording", song.recording))

    # Студійний альбом, його ремастер і концерт з майже такими самими тривалостями.
    first = [
        Song("Lift Off", seconds=10),
        Song("Home", seconds=20),
        Song("Orbit", seconds=30.4),
        Song("Falling Star", seconds=10.5),
        Song("Return", seconds=20.2),
    ]
    group = d.group("First Flight", rockets_c)
    keep("First Flight", d.release(group, first, date=(1999, 5, 17)), first)
    again = [Song(s.title, seconds=s.seconds, recording=s.recording) for s in first]
    remaster = d.release(group, again, date=(2011, 3, 1), comment="remastered")
    keep("First Flight (remastered)", remaster, again)

    live = [Song("Orbit", seconds=31), Song("Lift Off", seconds=11), Song("Return", seconds=20)]
    live_group = d.group("Live in Kyiv", rockets_c, "Album", "Live")
    keep(
        "Live in Kyiv",
        d.release(live_group, live, date=(2003, 1, 1), recording_comment="live, 2003: Kyiv"),
        live,
    )
    remixes = [Song("Orbit (Night remix)", seconds=30)]
    remix_group = d.group("Orbit Remixes", rockets_c, "Single", "Remix")
    keep("Orbit Remixes", d.release(remix_group, remixes, date=(2000, 2, 2)), remixes)

    hits = [Song(s.title, seconds=s.seconds, recording=s.recording) for s in (first[2], first[0])]
    hits_group = d.group("Greatest Hits", rockets_c, "Album", "Compilation")
    keep("Greatest Hits", d.release(hits_group, hits, date=(1998, 1, 1)), hits)

    single = [Song("Moonlight", seconds=10), Song("Dark Side", seconds=20)]
    single_group = d.group("Moonlight", rockets_c, "Single")
    keep("Moonlight", d.release(single_group, single, date=(2002, 7, 1)), single)

    # Та сама назва й тривалість в іншої виконавиці, спільний трек на двох альбомах, дует.
    north = [Song("Home", seconds=20), Song("Harbour", seconds=30), Song("Snow", seconds=10)]
    keep("North", d.release(d.group("North", anna_c), north, date=(2005, 1, 20)), north)
    south = [
        Song("Harbour", seconds=30, recording=north[1].recording),
        Song("Sand", seconds=20),
        Song("Heat", seconds=10),
    ]
    keep("South", d.release(d.group("South", anna_c), south, date=(2008, 6, 5)), south)
    ep = [Song("Echo", duet, 20), Song("Whisper", seconds=10), Song("Intro", seconds=None)]
    keep("Echo EP", d.release(d.group("Echo EP", anna_c, "EP"), ep, date=(2006, 9, None)), ep)

    dawn = [
        Song("Світанок", seconds=10),
        Song("Дорога додому", seconds=20),
        Song("Її пісня", seconds=30),
    ]
    keep("Світанок", d.release(d.group("Світанок", wind_c), dawn, date=(2001, 8, 24)), dawn)

    one = [Song("Opening", seconds=10), Song("Middle", seconds=20)]
    two = [Song("Second Opening", seconds=10), Song("Finale", seconds=30)]
    double = d.release(d.group("Double Trouble", rockets_c), one, two, date=(2004, 4, 4))
    keep("Double Trouble", double, one + two)
    d.track(d._next("medium") - 1, 3, Song("[data track]", rockets_c, 10, 1), data=True)

    mix = [
        Song("Moonlight", rockets_c, 10, single[0].recording),
        Song("Snow", anna_c, 10, north[2].recording),
        Song("Тінь\\Світло\tКафе", bjork, 20),
    ]
    mix_group = d.group("Hits of the Year", various_c, "Album", "Compilation")
    keep("Hits of the Year", d.release(mix_group, mix, date=(2002, 12, 1)), mix)

    d._add("recording_gid_redirect", OLD_RECORDING, first[2].recording, STAMP)
    d._add("release_gid_redirect", OLD_RELEASE, 1, STAMP)
    d._add("isrc", 1, first[3].recording, "UAAAA9900001", 0, STAMP)
    return catalog
