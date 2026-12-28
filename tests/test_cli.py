from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest

from opentagger.cli import main
from tests.library import FORMATS, make_audio

Run = Callable[..., str]


@pytest.fixture
def run(music_path: Path, capsys: pytest.CaptureFixture[str]) -> Run:
    def call(*args: object, code: int = 0) -> str:
        assert main([str(arg) for arg in args]) == code
        return capsys.readouterr().out

    call("settings", "music_db", music_path)
    call("settings", "covers", "off")
    return call


def test_full_cycle(run: Run, tmp_path: Path) -> None:
    """Сканування, перегляд, ручний вибір, застосування, скасування."""
    root = tmp_path / "Музика"
    songs = [("Lift Off", 10), ("Home", 20), ("Orbit", 30), ("Falling Star", 10), ("Return", 20)]
    for (title, seconds), suffix in zip(songs, FORMATS, strict=True):
        make_audio(root / f"x/{title}.{suffix}", seconds, title=title, artist="The Rockets")
    doubtful = make_audio(root / "x/z.mp3", 10, title="Snow")
    before = {path: path.read_bytes() for path in root.rglob("*.*")}

    assert "усі: 6, впевнені: 5, сумнівні: 1" in run("scan", root)
    assert {path: path.read_bytes() for path in root.rglob("*.*")} == before
    preview = run("preview")
    assert str(Path("The Rockets/First Flight/03 - Orbit.m4a")) in preview
    assert "альбом: — → First Flight" in preview
    row = run("preview", "--filter", "doubt").split("]")[0].strip("[")
    assert "Anna Lind — Snow" in run("candidates", row)
    assert run("candidates", row, "--search", "snow north").startswith("1. Anna Lind — Snow")
    assert "сумнівні: 0" in run("choose", row, 1, "--search", "snow north")
    run("choose", row, 99, code=1)

    assert "помилок 0" in run("apply")
    assert (root / "The Rockets/First Flight/01 - Lift Off.flac").exists()
    assert not doubtful.exists()
    run("apply", code=1)
    assert "застосовано" in run("history")
    assert "буде змінено: 0" in run("scan", root)

    assert "помилок 0" in run("undo")
    assert set(root.rglob("*.*")) == set(before)
    assert doubtful.read_bytes() == before[doubtful]
    run("undo", code=1)
    run("recover", code=1)


def test_keep(run: Run, tmp_path: Path) -> None:
    make_audio(tmp_path / "lib/a.mp3", title="Snow", artist="Anna Lind")
    run("scan", tmp_path / "lib")
    row = run("preview").split("]")[0].strip("[")
    assert "буде змінено: 0" in run("keep", row)


def test_mistakes_are_explained(run: Run, tmp_path: Path) -> None:
    run("scan", tmp_path / "нема", code=1)
    run("preview", code=1)
    run("settings", "music_db", tmp_path / "нема.db")
    make_audio(tmp_path / "lib/a.mp3")
    run("scan", tmp_path / "lib", code=1)
