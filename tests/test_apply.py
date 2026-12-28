from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import mutagen
import pytest

from opentagger.core.control import JobControl
from opentagger.core.models import Tags
from opentagger.core.settings import GenreMode
from opentagger.db.journal import OperationState
from opentagger.files import apply as apply_module
from opentagger.files import operations
from opentagger.library.scan import TEMP_PREFIX
from opentagger.library.tags import read_tags, read_track, take_snapshot
from tests.library import FORMATS, JPEG, Library, make_audio

FLIGHT = "The Rockets/First Flight"


def _apply(library: Library) -> list[tuple[Path, str]]:
    library.scan()
    return library.app.apply(JobControl()).errors


def _state(library: Library) -> dict[str, object]:
    """Усі файли поруч із бібліотекою та в ній: шлях → вміст тегів або байти."""
    top = library.root.parent
    return {
        path.relative_to(top).as_posix(): take_snapshot(path)
        if path.suffix[1:].lower() in FORMATS and not read_track(path).error
        else path.read_bytes()
        for folder in (library.root, library.root.with_name(library.root.name + "_дублікати"))
        for path in folder.rglob("*")
        if path.is_file()
    }


def _folders(library: Library) -> set[Path]:
    return {path for path in library.root.rglob("*") if path.is_dir()}


def _mixed(library: Library) -> None:
    """Трохи всього: альбом, кращий сингл, копії, обкладинки, сумнівний і зламаний файли."""
    library.configure(genre_mode=GenreMode.SUBFOLDERS)
    library.album("Rock/flight", "First Flight", "mp3")
    library.album("Rock/north", "North", "ogg", skip="Harbour")
    library.add("Singles/Orbit.flac", "Orbit", "The Rockets", 30, album="Singles")
    library.add("Rock/flight/04 (1).mp3", "Falling Star", "The Rockets")
    library.add("Pop/x/Moonlight.m4a", "Moonlight", "The Rockets", cover=JPEG)
    library.add("Pop/y/sand.opus", "Sand", "Anna Lind", 20)
    library.add("Pop/doubt.mp3", "Snow", "")
    (library.root / "Rock/flight/cover.jpg").write_bytes(b"cover")
    (library.root / "Rock/flight/Thumbs.db").write_bytes(b"thumbs")
    (library.root / "Pop/x/notes.txt").write_bytes(b"notes")
    (library.root / "Pop/broken.flac").write_bytes(b"junk")


def test_full_cycle(library: Library) -> None:
    _mixed(library)
    before, folders = _state(library), _folders(library)
    assert _apply(library) == []

    root = library.root
    names = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    assert names == {
        f"{FLIGHT}/01 - Lift Off.mp3",
        f"{FLIGHT}/02 - Home.mp3",
        f"{FLIGHT}/03 - Orbit.flac",
        f"{FLIGHT}/04 - Falling Star.mp3",
        f"{FLIGHT}/05 - Return.mp3",
        "Anna Lind/North/01 - Home.ogg",
        "Anna Lind/North/03 - Snow.ogg",
        "Singles/The Rockets - Moonlight.m4a",
        "Singles/Anna Lind - Sand.opus",
        "Pop/doubt.mp3",
        "Pop/broken.flac",
        "Pop/x/notes.txt",
    }
    duplicates = root.with_name("Музика_дублікати")
    assert {p.relative_to(duplicates).as_posix() for p in duplicates.rglob("*") if p.is_file()} == {
        "Rock/flight/03 Orbit.mp3",
        "Rock/flight/04 (1).mp3",
        "Rock/flight/cover.jpg",
        "Rock/flight/Thumbs.db",
    }
    # Жанр пережив переїзд; кращий FLAC отримав альбомні теги разом із жанром папки альбому.
    assert read_tags(root / FLIGHT / "01 - Lift Off.mp3").genre == "Rock"
    orbit = read_tags(root / FLIGHT / "03 - Orbit.flac")
    assert (orbit.album, orbit.track, orbit.genre) == ("First Flight", 3, "Rock")
    assert read_track(root / "Singles/The Rockets - Moonlight.m4a").cover_hash

    # Повторний запуск нічого не змінює.
    plan = library.scan()
    assert not [name for name, item in plan.items() if item.has_changes]
    assert library.app.plan.count("changed") == 0

    report = library.app.undo(JobControl())
    assert report.errors == []
    assert _state(library) == before
    assert _folders(library) == folders
    assert not duplicates.exists()
    assert [o.state for o in library.app.history()] == [OperationState.UNDONE]


@pytest.mark.parametrize("suffix", FORMATS)
def test_undo_restores_tags_in_every_format(library: Library, suffix: str) -> None:
    path = library.add(f"x/a.{suffix}", "Snow", "Anna Lind", cover=JPEG, genre="Folk")
    audio = mutagen.File(path)
    if suffix not in ("mp3", "m4a"):
        audio["mood"] = ["calm", "sad"]
        audio.save()
    before = take_snapshot(path)
    assert _apply(library) == []
    assert not path.exists()
    assert library.app.undo(JobControl()).errors == []
    assert take_snapshot(path) == before


def test_lonely_track_returns_when_album_appears(library: Library) -> None:
    library.add("orbit.mp3", "Orbit", "The Rockets", 30)
    assert _apply(library) == []
    single = library.root / "Singles/The Rockets - Orbit.mp3"
    assert (read_tags(single).album, read_tags(single).track) == ("Singles", 1)
    assert not any(item.has_changes for item in library.scan().values())

    library.add("new/a.mp3", "Return", "The Rockets", 20, album="First Flight")
    assert _apply(library) == []
    tags = read_tags(library.root / FLIGHT / "03 - Orbit.mp3")
    assert (tags.album, tags.track, bool(tags.release_id)) == ("First Flight", 3, True)
    assert not (library.root / "Singles").exists()

    # Скасування повертає і файл, і пам'ять про його справжній альбом.
    library.app.undo(JobControl())
    assert single.exists()
    (library.root / "new/a.mp3").unlink()
    assert not any(item.has_changes for item in library.scan().values())


def test_split_singles(library: Library) -> None:
    library.configure(split_singles=True)
    library.add("a.mp3", "Moonlight", "The Rockets")
    library.add("b.mp3", "Orbit", "The Rockets", 30)
    assert _apply(library) == []
    lonely = library.root / "Singles/Окремі треки з альбомів/The Rockets - Orbit.mp3"
    assert read_tags(lonely).album == "Singles (з альбомів)"
    assert (library.root / "Singles/Сингли/The Rockets - Moonlight.mp3").exists()
    assert not any(item.has_changes for item in library.scan().values())


def test_history_undo_of_older_operation(library: Library) -> None:
    library.add("one.mp3", "Snow", "Anna Lind")
    _apply(library)
    library.add("two.mp3", "Orbit", "The Rockets", 30)
    _apply(library)
    newest, oldest = library.app.history()
    assert library.app.undo(JobControl(), oldest.id).errors == []
    assert (library.root / "one.mp3").exists()
    assert (library.root / "Singles/The Rockets - Orbit.mp3").exists()
    assert [o.state for o in library.app.history()] == ["applied", "undone"]
    library.app.undo(JobControl())
    assert (library.root / "two.mp3").exists()
    with pytest.raises(ValueError, match="скасовувати"):
        library.app.undo(JobControl())
    assert newest.id > oldest.id


def test_undo_does_not_touch_files_changed_later(library: Library) -> None:
    library.add("one.mp3", "Snow", "Anna Lind")
    library.add("two.mp3", "Heat", "The Rockets")
    library.add("three.mp3", "Orbit", "The Rockets", 30)
    _apply(library)
    edited = library.root / "Singles/Anna Lind - Snow.mp3"
    make_audio(edited, title="Mine")
    (library.root / "Singles/The Rockets - Orbit.mp3").unlink()
    report = library.app.undo(JobControl())
    assert {path.name: error for path, error in report.errors} == {
        "one.mp3": "теги змінено після операції",
        "three.mp3": "файл зник",
    }
    assert read_tags(edited).title == "Mine"
    assert not (library.root / "one.mp3").exists()


def test_undo_never_overwrites(library: Library) -> None:
    library.add("one.mp3", "Snow", "Anna Lind")
    _apply(library)
    new = library.add("one.mp3", "Something New", "Me")
    report = library.app.undo(JobControl())
    assert [error for _, error in report.errors] == ["місце вже зайняте іншим файлом"]
    assert read_tags(new).title == "Something New"
    new.unlink()
    assert library.app.undo(JobControl()).errors == []
    assert read_tags(new).title == "Snow"


def test_errors_do_not_stop_the_rest(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    library.add("a.mp3", "Snow", "Anna Lind")
    changed = library.add("b.mp3", "Heat", "Anna Lind")
    library.add("c.mp3", "Orbit", "The Rockets", 30)
    library.scan()
    make_audio(changed, 20, title="Other")
    real = apply_module.write_tags

    def fail(path: Path, new: Tags, cover: bytes | None) -> None:
        if new.title == "Orbit":
            path.write_bytes(b"half")
            raise OSError("диск відвалився")
        real(path, new, cover)

    monkeypatch.setattr(apply_module, "write_tags", fail)
    report = library.app.apply(JobControl())
    assert {path.name: error for path, error in report.errors} == {
        "b.mp3": "файл змінився після сканування",
        "c.mp3": "диск відвалився",
    }
    assert read_track(library.root / "c.mp3").tags.title == "Orbit"
    assert (library.root / "Singles/Anna Lind - Snow.mp3").exists()
    assert not list(library.root.rglob(f"{TEMP_PREFIX}*"))


def test_write_is_verified(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    path = library.add("a.mp3", "Snow", "Anna Lind")
    before = path.read_bytes()
    monkeypatch.setattr(apply_module, "write_tags", lambda *_: None)
    [(_, error)] = _apply(library)
    assert "не збіглися" in error
    assert path.read_bytes() == before


def test_chain_of_names(library: Library) -> None:
    """Кожен файл їде на місце наступного; ніхто нікого не перезаписує."""
    library.configure(singles_template="{title}")
    library.add("Singles/Heat.mp3", "Orbit", "The Rockets", 30)
    library.add("Singles/Snow.mp3", "Heat", "Anna Lind")
    library.add("a.mp3", "Snow", "Anna Lind")
    assert _apply(library) == []
    names = {p.stem: read_tags(p).title for p in (library.root / "Singles").iterdir()}
    assert names == {"Orbit": "Orbit", "Heat": "Heat", "Snow": "Snow"}
    assert library.app.undo(JobControl()).errors == []
    assert read_tags(library.root / "Singles/Heat.mp3").title == "Orbit"


def test_swapped_names_are_reported(library: Library) -> None:
    library.configure(singles_template="{title}")
    library.add("Singles/Heat.mp3", "Snow", "Anna Lind")
    library.add("Singles/Snow.mp3", "Heat", "Anna Lind")
    assert {error for _, error in _apply(library)} == {"місце вже зайняте іншим файлом"}
    assert read_tags(library.root / "Singles/Heat.mp3").title == "Snow"


def test_case_only_rename(library: Library) -> None:
    library.add("singles/anna lind - snow.MP3", "Snow", "Anna Lind")
    assert _apply(library) == []
    names = [p.name for p in library.root.rglob("*") if p.is_file()]
    assert names == ["Anna Lind - Snow.mp3"]
    # Папка singles у Windows — та сама, що й Singles, тож програма й далі знає цей файл.
    [item] = library.scan().values()
    assert item.managed
    assert not item.has_changes


def test_stop_leaves_consistent_state(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(apply_module, "_CHUNK", 1)
    library.album("x", "First Flight")
    before = _state(library)
    library.scan()
    control = JobControl(
        lambda stage, done, _: control.cancel() if (stage, done) == ("apply", 2) else None
    )
    report = library.app.apply(control)
    assert (report.done, report.errors) == (2, [])
    assert library.app.interrupted() is None
    library.app.undo(JobControl())
    assert _state(library) == before


class PowerCut(BaseException):
    """Не Exception: програма не має шансу її обробити, як і справжнього вимкнення."""


def _crash_after(calls: int) -> Callable[..., None]:
    left = calls

    def check(*_: object) -> None:
        nonlocal left
        left -= 1
        if left < 0:
            raise PowerCut

    return check


@pytest.mark.parametrize("finish", ["resume", "undo"])
@pytest.mark.parametrize("point", ["_perform", "write_tags", "_after_write", "move", "_after_move"])
@pytest.mark.parametrize("calls", [0, 2, 5])
def test_crash_loses_nothing(
    library: Library, monkeypatch: pytest.MonkeyPatch, point: str, calls: int, finish: str
) -> None:
    _mixed(library)
    before = _state(library)
    library.scan()
    crash = _crash_after(calls)
    after = point.startswith("_after_")
    name = {"_after_write": "rewrite", "_after_move": "move"}.get(point, point)
    real = getattr(apply_module, name)

    def broken(*args: object) -> object:
        if not after:
            crash()
        result = real(*args)
        if after:
            crash()
        return result

    with monkeypatch.context() as patch, pytest.raises(PowerCut):
        patch.setattr(apply_module, name, broken)
        # Після справжнього збою ніхто не встигає записати, чим усе закінчилося.
        patch.setattr(library.app._journal, "settle", lambda changes: None)
        library.app.apply(JobControl())

    operation = library.app.interrupted()
    assert operation
    assert operation.state is OperationState.APPLYING
    with pytest.raises(ValueError, match="обірвалася"):
        library.scan()
    if finish == "resume":
        assert library.app.resume(JobControl()).errors == []
        assert (library.root / FLIGHT / "03 - Orbit.flac").exists()
        assert not any(item.has_changes for item in library.scan().values())
    assert library.app.undo(JobControl()).errors == []
    assert library.app.interrupted() is None
    assert _state(library) == before


def test_crash_during_undo_can_be_finished(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    _mixed(library)
    before = _state(library)
    _apply(library)
    crash, real = _crash_after(3), apply_module.move
    with monkeypatch.context() as patch, pytest.raises(PowerCut):
        patch.setattr(apply_module, "move", lambda *a: (crash(), real(*a)))
        library.app.undo(JobControl())
    operation = library.app.interrupted()
    assert operation
    assert operation.state is OperationState.UNDOING
    assert library.app.resume(JobControl()).errors == []
    assert _state(library) == before


def test_killed_process(library: Library) -> None:
    """Справжнє вбивство процесу посеред роботи, а не виняток."""
    library.album("x", "First Flight", "flac")
    library.album("y", "North", "mp3")
    before = _state(library)
    library.scan()
    code = (
        "import os\n"
        "from opentagger.core.control import JobControl\n"
        "from opentagger.core.service import OpenTagger\n"
        "from opentagger.files import apply\n"
        "real, left = apply.move, [4]\n"
        "def move(a, b):\n"
        "    real(a, b)\n"
        "    left[0] -= 1\n"
        "    left[0] or os._exit(9)\n"
        "apply.move = move\n"
        "OpenTagger().apply(JobControl())\n"
    )
    done = subprocess.run([sys.executable, "-c", code], env=os.environ, check=False)
    assert done.returncode == 9
    assert library.app.interrupted()
    assert library.app.resume(JobControl()).errors == []
    assert library.app.undo(JobControl()).errors == []
    assert _state(library) == before


def test_long_paths(library: Library) -> None:
    deep = Path(*["дуже довга назва папки " * 2] * 6)
    source = library.root / deep / "a.mp3"
    small = make_audio(library.root / "a.mp3", title="Snow", artist="Anna Lind")
    operations.move(small, source)
    assert len(str(source)) > 260
    assert _apply(library) == []
    assert (library.root / "Singles/Anna Lind - Snow.mp3").exists()
    assert library.app.undo(JobControl()).errors == []
    assert read_tags(operations.io_path(source)).title == "Snow"


def test_move_refuses_to_overwrite(tmp_path: Path) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    one.write_text("1")
    two.write_text("2")
    with pytest.raises(FileExistsError):
        operations.move(one, two)
    assert (one.read_text(), two.read_text()) == ("1", "2")
    operations._move_between_devices(one, tmp_path / "three")
    assert (one.exists(), (tmp_path / "three").read_text()) == (False, "1")
    with pytest.raises(FileExistsError):
        operations._move_between_devices(tmp_path / "three", two)
    assert (tmp_path / "three").exists()


def test_user_choice_and_keep(library: Library) -> None:
    library.add("a.mp3", "Snow", "")
    library.add("b.mp3", "Orbit", "The Rockets", 30)
    plan = library.scan()
    [snow] = [c for c in plan["a.mp3"].match.candidates if c.album == "North"]
    library.app.choose(plan["a.mp3"].id, snow, JobControl())
    library.app.keep(plan["b.mp3"].id, JobControl())
    assert library.app.apply(JobControl()).errors == []
    assert read_tags(library.root / "Singles/Anna Lind - Snow.mp3").artist == "Anna Lind"
    assert (library.root / "b.mp3").exists()
    assert "Harbour" in {c.title for c in library.app.search("lind harbour")}
