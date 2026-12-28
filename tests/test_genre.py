from __future__ import annotations

from opentagger.core.settings import GenreMode
from tests.library import Library


def test_genre_is_top_level_folder(library: Library) -> None:
    library.configure(genre_mode=GenreMode.SUBFOLDERS)
    library.add("Hip Hop/Album/a.mp3", "Snow", "Anna Lind")
    library.add("Rock/b.flac", "Orbit", "The Rockets", 30, genre="Pop")
    library.add("loose.mp3", "Lift Off", "The Rockets", genre="Own")
    plan = library.scan()
    assert plan["Hip Hop/Album/a.mp3"].tags.genre == "Hip Hop"
    assert plan["Rock/b.flac"].tags.genre == "Rock"
    assert plan["loose.mp3"].tags.genre == "Own"


def test_selected_folder_is_the_genre(library: Library) -> None:
    library.configure(genre_mode=GenreMode.SELECTED)
    library.add("Album/a.mp3", "Snow", "Anna Lind")
    assert library.scan()["Album/a.mp3"].tags.genre == library.root.name


def test_switched_off_keeps_genre(library: Library) -> None:
    library.add("Rock/a.mp3", "Snow", "Anna Lind", genre="Pop")
    library.add("Rock/b.mp3", "Heat", "Anna Lind")
    plan = library.scan()
    assert [item.tags.genre for item in plan.values()] == ["Pop", ""]


def test_artist_folder_is_not_a_genre(library: Library) -> None:
    library.configure(genre_mode=GenreMode.SUBFOLDERS)
    library.add("Anna Lind/North/a.mp3", "Snow", "Anna Lind", genre="Folk")
    assert library.scan()["Anna Lind/North/a.mp3"].tags.genre == "Folk"


def test_doubtful_track_is_not_changed(library: Library) -> None:
    library.configure(genre_mode=GenreMode.SUBFOLDERS)
    library.add("Rock/a.mp3", "Zzyzx", "Qwfp")
    assert not library.scan()["Rock/a.mp3"].has_changes
