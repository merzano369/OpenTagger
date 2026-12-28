from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from opentagger.core.control import JobControl
from opentagger.core.models import PlannedChange, Problem, Status
from opentagger.core.service import OpenTagger
from opentagger.library import scan
from opentagger.matching import recognize
from tests.library import make_audio


@pytest.fixture
def app(music_path: Path, home: Path):  # type: ignore[no-untyped-def]
    with OpenTagger() as service:
        service.save_settings(replace(service.settings, music_db=str(music_path), workers=2))
        yield service


def rows(app: OpenTagger) -> list[PlannedChange]:
    return app.plan.get(app.plan.ids())


def test_scan_reads_library_without_touching_it(app: OpenTagger, tmp_path: Path) -> None:
    root = tmp_path / "Музика"
    make_audio(root / "a" / "01 - Orbit.flac", 30, title="Orbit", artist="The Rockets")
    make_audio(root / "b" / "Anna Lind - Snow.mp3", 10)
    (root / "b" / "broken.mp3").write_bytes(b"junk")
    (root / "b" / "cover.jpg").touch()
    make_audio(tmp_path / "Музика_дублікати" / "old.mp3")
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    app.scan(root, JobControl())
    orbit, snow, broken = rows(app)
    assert (orbit.status, orbit.tags.album) == (Status.SURE, "First Flight")
    assert (snow.status, snow.tags.artist) == (Status.SURE, "Anna Lind")
    assert broken.problem is Problem.UNREADABLE
    assert not broken.has_changes
    assert {p: p.stat().st_mtime_ns for p in root.rglob("*")} == before


def test_second_scan_uses_cache(
    app: OpenTagger, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "lib"
    make_audio(root / "one" / "x.mp3", 30, title="Orbit", artist="The Rockets")
    changed = make_audio(root / "two" / "y.mp3", 10, title="Snow", artist="Anna Lind")
    app.scan(root, JobControl())
    first = rows(app)

    read: list[Path] = []
    recognized: list[int] = []
    real_read, real_recognize = scan.read_track, recognize.recognize_folder
    monkeypatch.setattr(scan, "read_track", lambda p: read.append(p) or real_read(p))
    monkeypatch.setattr(
        recognize,
        "recognize_folder",
        lambda q, *rest: recognized.append(len(q)) or real_recognize(q, *rest),
    )
    app.scan(root, JobControl())
    assert (read, recognized, rows(app)) == ([], [], first)

    make_audio(changed, 20, title="Heat", artist="Anna Lind")
    app.scan(root, JobControl())
    assert (read, recognized) == ([changed], [1])


def test_threads_do_not_change_result(
    app: OpenTagger, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "lib"
    for number, title in enumerate(["Orbit", "Home", "Return", "Snow", "Harbour", "Nope"]):
        for artist in ("The Rockets", "Anna Lind"):
            make_audio(root / artist / f"{number}.flac", 20, title=title, artist=artist)
    monkeypatch.setattr(recognize, "_POOL_FROM", 0)
    results = []
    for workers in (1, 6):
        app.save_settings(replace(app.settings, workers=workers))
        app._db.execute("DELETE FROM file_cache")
        app.scan(root, JobControl())
        results.append(rows(app))
    assert results[0] == results[1]
    assert {item.status for item in results[0]} == set(Status) - {Status.KEPT}
