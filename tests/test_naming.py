from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from opentagger.core.models import Problem, Tags
from opentagger.files.naming import (
    EXAMPLE,
    PRESETS,
    Template,
    clean_name,
    fit_path,
    preview_name,
)
from tests.library import Library


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("AC/DC", "AC-DC"),
        ("What? <Yes>*", "What Yes"),
        ('Say "Hi": Part 1', "Say 'Hi' - Part 1"),
        ("Dots...", "Dots"),
        ("  a   b . ", "a b"),
        ("CON", "CON_"),
        ("nul.txt", "nul_.txt"),
        ("Console", "Console"),
        ("???", "Невідомо"),
        ("й", "й"),
        ("a\x00\tb", "ab"),
    ],
)
def test_clean_name(raw: str, clean: str) -> None:
    assert clean_name(raw) == clean


def test_long_names() -> None:
    assert len(clean_name("ї" * 500).encode()) <= 200
    path = fit_path(Path("/music"), Path("а" * 95, "б" * 95, "в" * 95), ".flac")
    assert len(str(path)) <= 245
    assert path.suffix == ".flac"
    assert len(path.parts) == 5


def test_template() -> None:
    assert Template(PRESETS[0]).render(EXAMPLE).as_posix() == (
        "Північний Вітер/Світанок/02 - Дорога додому"
    )
    tricky = replace(EXAMPLE, albumartist="../..", title="a/b{title}", date="")
    assert Template("{albumartist}/{year}/{title}").render(tricky) == Path(
        "..-..".rstrip("."), "Невідомо", "a-b{title}"
    )
    two = replace(EXAMPLE, disc=2)
    assert Template(PRESETS[0]).render(two, discs=2).name == "2-02 - Дорога додому"
    assert Template("{disc}.{track:02} {title}").render(two, discs=2).name == ("2.02 Дорога додому")
    assert all(preview_name(preset) for preset in PRESETS)
    assert preview_name("{artist} - {title}", singles=True).endswith("додому.flac")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{album}//{title}",
        "{nope}/{title}",
        "{title.__class__}",
        "{title!r}",
        "{title",
        "{album}",
        "{title:02d}",
    ],
)
def test_bad_templates(text: str) -> None:
    with pytest.raises(ValueError):
        Template(text)


def test_multi_disc_album(library: Library) -> None:
    library.add("a.mp3", "Opening", "The Rockets", album="Double Trouble")
    library.add("b.mp3", "Second Opening", "The Rockets", album="Double Trouble")
    targets = {i.target.relative_to(library.root).as_posix() for i in library.scan().values()}  # type: ignore[union-attr]
    assert targets == {
        "The Rockets/Double Trouble/1-01 - Opening.mp3",
        "The Rockets/Double Trouble/2-01 - Second Opening.mp3",
    }


def test_conflicts_are_shown_and_not_resolved(library: Library) -> None:
    """Файл із потрібним іменем у Singles сумнівний, тож він лишається, а новий чекає."""
    library.add("Singles/Anna Lind - Snow.mp3", "Zzyzx", "Qwfp")
    library.add("x/Snow.mp3", "Snow", "Anna Lind")
    plan = library.scan()
    assert plan["x/Snow.mp3"].problem is Problem.TARGET_TAKEN
    assert not plan["x/Snow.mp3"].has_changes


def test_same_target_is_a_conflict(library: Library) -> None:
    library.configure(duplicates=False)
    library.add("a.mp3", "Snow", "Anna Lind")
    library.add("b.mp3", "Snow", "Anna Lind")
    plan = library.scan()
    assert plan["a.mp3"].problem is None
    assert plan["b.mp3"].problem is Problem.TARGET_TAKEN


def test_blocked_file_blocks_the_next_one(library: Library) -> None:
    """a чекає на місце b, а b нікуди не їде, бо його місце зайняв сумнівний файл."""
    library.configure(singles_template="{title}")
    library.add("Singles/Heat.mp3", "Zzyzx", "Qwfp")
    library.add("Singles/Snow.mp3", "Heat", "Anna Lind")
    library.add("a.mp3", "Snow", "Anna Lind")
    plan = library.scan()
    assert plan["Singles/Snow.mp3"].problem is Problem.TARGET_TAKEN
    assert plan["a.mp3"].problem is Problem.TARGET_TAKEN


def test_bad_template_in_settings_is_reported(library: Library) -> None:
    library.configure(template="{oops}")
    library.add("a.mp3", "Snow", "Anna Lind")
    with pytest.raises(ValueError, match="oops"):
        library.scan()


def test_example_has_every_field() -> None:
    assert all(getattr(EXAMPLE, name) for name in ("title", "artist", "album", "genre", "date"))
    assert Tags() != EXAMPLE
