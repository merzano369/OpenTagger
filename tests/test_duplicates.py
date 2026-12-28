from __future__ import annotations

from pathlib import Path

import pytest

from opentagger.core.models import Action, PlannedChange
from tests.library import Library, make_audio


def _duplicates(plan: dict[str, PlannedChange]) -> set[str]:
    return {path for path, item in plan.items() if item.action is Action.DUPLICATE}


def test_best_copy_in_folder_stays(library: Library) -> None:
    library.album("North", "North")
    library.add("North/Snow.flac", "Snow", "Anna Lind")
    library.add("North/Snow (1).flac", "Snow (feat. Someone)", "Anna Lind")
    plan = library.scan()
    assert _duplicates(plan) == {"North/03 Snow.mp3", "North/Snow (1).flac"}
    duplicate = plan["North/03 Snow.mp3"]
    folder = library.root.with_name(f"{library.root.name}_дублікати")
    assert duplicate.target == folder / "North" / "03 Snow.mp3"
    assert duplicate.tags == duplicate.track.tags


def test_bitrate_decides_between_lossy(library: Library) -> None:
    library.album("North", "North", skip="Snow")
    library.add("North/a.mp3", "Snow", "Anna Lind")
    library.add("North/b.ogg", "Snow", "Anna Lind")
    assert _duplicates(library.scan()) == {"North/a.mp3"}


def test_album_beats_singles_when_quality_is_equal(library: Library) -> None:
    library.album("Anna/North", "North")
    library.add("Singles/Anna Lind - Snow.mp3", "Snow", "Anna Lind", album="Singles")
    assert _duplicates(library.scan()) == {"Singles/Anna Lind - Snow.mp3"}


@pytest.mark.parametrize("album", ["Singles", "North"])
def test_better_single_takes_album_place(library: Library, album: str) -> None:
    library.album("Anna/North", "North")
    library.add("Singles/Anna Lind - Snow.flac", "Snow", "Anna Lind", album=album)
    plan = library.scan()
    assert _duplicates(plan) == {"Anna/North/03 Snow.mp3"}
    winner = plan["Singles/Anna Lind - Snow.flac"]
    assert (winner.tags.album, winner.tags.track, winner.action) == ("North", 3, Action.ARRANGE)


def test_better_single_release_takes_album_tags(library: Library) -> None:
    """«Harbour» з North розпізнано як одиночний трек, а повний альбом — South."""
    library.album("South", "South")
    library.add("x/Harbour.flac", "Harbour", "Anna Lind", 30, album="North")
    plan = library.scan()
    assert _duplicates(plan) == {"South/01 Harbour.mp3"}
    assert plan["x/Harbour.flac"].tags.album == "South"
    assert plan["x/Harbour.flac"].tags.track == 1


def test_track_on_two_full_albums_stays(library: Library) -> None:
    library.album("North", "North")
    library.album("South", "South", "flac")
    assert _duplicates(library.scan()) == set()


def test_two_singles_keep_the_best(library: Library) -> None:
    library.add("a/Moonlight.mp3", "Moonlight", "The Rockets")
    library.add("b/Moonlight.flac", "Moonlight", "The Rockets")
    assert _duplicates(library.scan()) == {"a/Moonlight.mp3"}


def test_versions_are_not_duplicates(library: Library) -> None:
    library.add("a.mp3", "Orbit", "The Rockets", 30)
    library.add("b.mp3", "Orbit (Live)", "The Rockets", 30)
    library.add("c.mp3", "Orbit (Night Remix)", "The Rockets", 30)
    assert _duplicates(library.scan()) == set()
    # Концертний запис без «(Live)» у назві — та сама версія, що й b.mp3.
    library.add("d.mp3", "Orbit", "The Rockets", 30, album="Live in Kyiv")
    assert _duplicates(library.scan()) == {"d.mp3"}


def test_doubtful_copies_are_left_alone(library: Library) -> None:
    library.add("a.mp3", "Zzyzx", "Qwfp")
    library.add("b.mp3", "Zzyzx", "Qwfp")
    assert _duplicates(library.scan()) == set()


def test_switch_and_taken_name(library: Library, tmp_path: Path) -> None:
    library.add("Snow.mp3", "Snow", "Anna Lind")
    library.add("Snow.flac", "Snow", "Anna Lind")
    folder = library.root.with_name(f"{library.root.name}_дублікати")
    make_audio(folder / "Snow.mp3")
    assert library.scan()["Snow.mp3"].target == folder / "Snow (2).mp3"
    library.configure(duplicates=False)
    assert _duplicates(library.scan()) == set()


def test_with_in_brackets_is_feat(library: Library) -> None:
    """Як у скрипті remove_duplicates.py: «(with X)» — запрошений виконавець."""
    library.add("a/snow.mp3", "Snow (with Someone)", "Anna Lind")
    library.add("b/snow.flac", "Snow", "Anna Lind")
    plan = library.scan()
    assert plan["a/snow.mp3"].action is Action.DUPLICATE
    assert plan["b/snow.flac"].action is not Action.DUPLICATE
