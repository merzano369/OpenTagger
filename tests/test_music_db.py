from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path
from typing import Any

import httpx
import pytest

from opentagger.cli import main
from opentagger.core.control import Cancelled, JobControl
from opentagger.core.service import OpenTagger
from opentagger.db import importer, music, music_schema
from opentagger.db.copyformat import LAYOUTS, DumpFormatError, parse_chunk, unescape
from opentagger.db.importer import ImportFailed, build_music_db
from opentagger.db.music import MusicDb, MusicDbError
from tests.mbdump import OLD_RECORDING, OLD_RELEASE, Catalog, Dump, Song


def _names(db: MusicDb, ids: list[int]) -> set[tuple[str, str]]:
    return {(c.title, c.artist) for c in db.candidates(ids)}


@pytest.mark.parametrize(
    ("raw", "text"),
    [("a\\tb", "a\tb"), ("a\\\\N", "a\\N"), ("\\101\\x42", "AB"), ("a\\nb\\r", "a\nb\r")],
)
def test_copy_escapes(raw: str, text: str) -> None:
    assert unescape(raw) == text


def test_real_dump_lines_are_parsed() -> None:
    """Рядки взято зі справжнього дампа 20261226-002605, схема 31."""
    line = (
        "371203\t49add228-eac5-4de8-836c-d75cde7369c3\tPete Moutso\tMoutso, Pete\t\\N\t\\N\t\\N"
        "\t\\N\t\\N\t\\N\t1\t\\N\t\\N\t\t0\t\\N\tf\t\\N\t\\N\n"
    )
    [(number, gid, name)] = parse_chunk(LAYOUTS[31]["artist"], line.encode())
    assert (number, name) == (371203, "Pete Moutso")
    assert gid.hex() == "49add228eac54de8836cd75cde7369c3"
    with pytest.raises(DumpFormatError):
        parse_chunk(LAYOUTS[31]["artist"], b"1\t2\n")


@pytest.mark.parametrize(
    ("title", "artist", "found"),
    [
        ("ORBIT", "Rockets", ("Orbit", "The Rockets")),
        ("Echo", "Anna Lind ft. The Rockets", ("Echo", "Anna Lind feat. The Rockets")),
        ("Echo (feat. The Rockets)", "Anna Lind", ("Echo", "Anna Lind feat. The Rockets")),
        ("її  ПІСНЯ", "північний вітер", ("Її пісня", "Північний Вітер")),
        ("Falling Star (Remastered 2011)", "The Rockets", ("Falling Star", "The Rockets")),
        ("Faling Star", "The Rockets", ("Falling Star", "The Rockets")),
        ("Harbour", "Ana Lind", ("Harbour", "Anna Lind")),
        ("Тінь\\Світло Кафе", "Bjork’s Cafe", ("Тінь\\Світло\tКафе", "Björk's Café")),
    ],
)
def test_search(music: MusicDb, title: str, artist: str, found: tuple[str, str]) -> None:
    assert found in _names(music, music.find(title, artist))


def test_search_by_words_and_title_only(music: MusicDb) -> None:
    assert _names(music, music.search_words("lind harbour south")) == {("Harbour", "Anna Lind")}
    assert music.search_words('"*()') == []
    assert {artist for _, artist in _names(music, music.find("Home", ""))} == {
        "The Rockets",
        "Anna Lind",
    }


def test_candidate_details(music: MusicDb, catalog: Catalog) -> None:
    [finale] = music.candidates(music.find("Finale", "The Rockets"))
    assert (finale.album, finale.disc, finale.track, finale.disc_count) == (
        "Double Trouble", 2, 2, 2,
    )  # fmt: skip
    assert (finale.date, finale.length, finale.official) == ("2004-04-04", 30, True)
    orbit = music.candidates(music.recording_by_gid(OLD_RECORDING))
    assert {c.recording_id for c in orbit} == {catalog.recordings["First Flight/Orbit"]}
    assert {c.secondary_types for c in orbit} == {(), ("Compilation",)}
    [echo] = music.candidates(music.find("Echo", "Anna Lind"))
    assert (echo.primary_type, echo.date) == ("EP", "2006")


def test_redirects_and_isrc(music: MusicDb, catalog: Catalog) -> None:
    assert music.current_release_gid(OLD_RELEASE) == catalog.releases["First Flight"]
    assert music.current_release_gid("not-a-gid") == ""
    ids = music.recordings_by_isrc("ua-aaa-99-00001")
    assert _names(music, ids) == {("Falling Star", "The Rockets")}


def test_data_tracks_are_skipped(music: MusicDb) -> None:
    assert music.search_words("data track") == []


def test_every_query_uses_an_index(music_path: Path) -> None:
    db = sqlite3.connect(music_path)
    queries: list[tuple[str, tuple[Any, ...]]] = [
        (music._SEARCH, ('exact : "torbit"', 0, 10)),
        (music._CANDIDATES, ("[1]",)),
        (music._CREDITS, ("[1]",)),
        (music._RECORDING_BY_GID, (b"",)),
        (music._RELEASE_BY_GID, (b"",)),
        ("SELECT recording FROM isrc WHERE isrc = ? LIMIT 40", ("",)),
    ]
    used = ""
    for query, values in queries:
        plan = [row[3] for row in db.execute("EXPLAIN QUERY PLAN " + query, values)]
        used += " ".join(plan)
        scans = [
            step
            for step in plan
            if step.startswith("SCAN") and "VIRTUAL TABLE" not in step and "(subquery" not in step
        ]
        assert not scans, (query, plan)
    for name in ("recording_gid", "release_gid", "medium_place", "track_recording"):
        assert name in used, name
    db.close()


def test_schema_has_keys_and_passes_checks(music_path: Path) -> None:
    db = sqlite3.connect(music_path)
    assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    tables = db.execute(
        "SELECT name FROM pragma_table_list WHERE schema = 'main' AND type = 'table'"
        " AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    for (table,) in tables:
        assert db.execute("SELECT 1 FROM pragma_table_info(?) WHERE pk", (table,)).fetchone()
    db.close()


def _tiny(version: int = 31) -> Dump:
    dump = Dump(version)
    dump.release(dump.group("Album", dump.solo("Artist")), [Song("Song")])
    return dump


def test_unknown_schema_version_is_refused(tmp_path: Path) -> None:
    dump = _tiny(version=99).write(tmp_path / "dump.tar.bz2")
    with pytest.raises(ImportFailed, match="99"):
        build_music_db(dump, tmp_path / "music.db", JobControl())
    assert list(tmp_path.iterdir()) == [dump]


def _break_link(dump: Dump) -> None:
    dump.rows["medium"][0] = (1, 777, *dump.rows["medium"][0][2:])


def _drop_tracks(dump: Dump) -> None:
    dump.rows["track"].clear()


@pytest.mark.parametrize("damage", [_break_link, _drop_tracks])
def test_bad_dump_keeps_old_database(tmp_path: Path, damage: Any) -> None:
    target = tmp_path / "music.db"
    build_music_db(_tiny().write(tmp_path / "good.tar.bz2"), target, JobControl())
    before = target.read_bytes()
    bad = _tiny()
    damage(bad)
    with pytest.raises(ImportFailed):
        build_music_db(bad.write(tmp_path / "bad.tar.bz2"), target, JobControl())
    assert target.read_bytes() == before


def test_interrupted_import_keeps_old_database(tmp_path: Path, dump_file: Path) -> None:
    target = tmp_path / "music.db"
    build_music_db(_tiny().write(tmp_path / "good.tar.bz2"), target, JobControl())
    before = target.read_bytes()

    truncated = tmp_path / "cut.tar.bz2"
    truncated.write_bytes(dump_file.read_bytes()[: dump_file.stat().st_size // 2])
    with pytest.raises(ImportFailed):
        build_music_db(truncated, target, JobControl())

    control = JobControl(lambda stage, *_: control.cancel() if stage == "search" else None)
    with pytest.raises(Cancelled):
        build_music_db(dump_file, target, control)
    assert target.read_bytes() == before
    assert not list(tmp_path.glob("*.building"))


def test_no_space(tmp_path: Path, dump_file: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(importer, "_SPACE_FACTOR", 10**12)
    with pytest.raises(ImportFailed, match="місця"):
        build_music_db(dump_file, tmp_path / "music.db", JobControl())


def test_parallel_import_gives_same_database(
    tmp_path: Path, dump_file: Path, music_path: Path
) -> None:
    build_music_db(dump_file, tmp_path / "music.db", JobControl(), workers=4)
    contents = []
    for path in (music_path, tmp_path / "music.db"):
        db = sqlite3.connect(path)
        # Тіньові таблиці search_* — це весь вміст пошукового індексу.
        names = db.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'"
            " AND name NOT IN ('source', 'search') ORDER BY name"
        ).fetchall()
        contents.append({n: db.execute(f"SELECT * FROM {n}").fetchall() for (n,) in names})
        db.close()
    assert contents[0] == contents[1]


def test_missing_and_foreign_files(tmp_path: Path) -> None:
    with pytest.raises(MusicDbError):
        MusicDb(tmp_path / "none.db")
    (tmp_path / "junk.db").write_bytes(b"not a database at all" * 100)
    with pytest.raises(MusicDbError):
        MusicDb(tmp_path / "junk.db")
    old = sqlite3.connect(tmp_path / "old.db")
    old.execute(f"PRAGMA user_version = {music_schema.SCHEMA_VERSION + 1}")
    old.close()
    with pytest.raises(MusicDbError):
        MusicDb(tmp_path / "old.db")


def test_cli_builds_database(dump_file: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["db", "info"]) == 1
    assert main(["db", "build", str(dump_file)]) == 0
    assert dump_file.exists()
    assert main(["db", "info"]) == 0
    assert "2026-12-26" in capsys.readouterr().out


def test_update_replaces_database(dump_file: Path, home: Path) -> None:
    data = dump_file.read_bytes()

    def server(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("LATEST"):
            return httpx.Response(200, text="20261226-002605\n")
        if request.url.path.endswith("SHA256SUMS"):
            return httpx.Response(200, text=f"{hashlib.sha256(data).hexdigest()} *mbdump.tar.bz2\n")
        return httpx.Response(200, content=data)

    with OpenTagger(transport=httpx.MockTransport(server)) as app:
        assert app.download_music_db(JobControl()).recordings > 0
    assert not list(home.rglob("*.bz2*"))
