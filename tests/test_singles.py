from __future__ import annotations

from opentagger.core.models import Action
from opentagger.library.singles import LONELY, SINGLES
from tests.library import Library


def test_single_releases_and_lonely_tracks(library: Library) -> None:
    library.album("South", "South")
    library.add("a.mp3", "Moonlight", "The Rockets")
    library.add("b.mp3", "Dark Side", "The Rockets", 20)
    library.add("c.mp3", "Orbit", "The Rockets", 30)
    plan = library.scan()
    for name in ("a.mp3", "b.mp3", "c.mp3"):
        item = plan[name]
        assert item.action is Action.SINGLE
        assert (item.tags.album, item.tags.track, item.tags.disc) == (SINGLES, 1, 1)
        assert item.tags.release_id == ""
    origin = plan["c.mp3"].origin
    assert origin
    assert (origin.album, origin.track, bool(origin.release_id)) == ("First Flight", 3, True)
    assert plan["South/02 Sand.mp3"].action is Action.ARRANGE


def test_switches_are_independent(library: Library) -> None:
    library.add("single.mp3", "Moonlight", "The Rockets")
    library.add("lonely.mp3", "Orbit", "The Rockets", 30)
    library.configure(lonely_tracks=False)
    plan = library.scan()
    assert [plan[n].tags.album for n in ("single.mp3", "lonely.mp3")] == [SINGLES, "First Flight"]
    library.configure(lonely_tracks=True, split_singles=True)
    plan = library.scan()
    assert [plan[n].tags.album for n in ("single.mp3", "lonely.mp3")] == [SINGLES, LONELY]
    library.configure(lonely_tracks=False, single_releases=False)
    plan = library.scan()
    assert [plan[n].tags.album for n in ("single.mp3", "lonely.mp3")] == [
        "Moonlight",
        "First Flight",
    ]


def test_threshold(library: Library) -> None:
    library.album("South", "South", skip="Sand")
    assert {i.action for i in library.scan().values()} == {Action.ARRANGE}
    library.configure(lonely_threshold=2)
    assert {i.action for i in library.scan().values()} == {Action.SINGLE}
    library.album("South", "South")
    assert {i.action for i in library.scan().values()} == {Action.ARRANGE}


def test_copies_do_not_make_an_album(library: Library) -> None:
    library.add("a.mp3", "Orbit", "The Rockets", 30)
    library.add("b.flac", "Orbit", "The Rockets", 30)
    plan = library.scan()
    assert {i.action for i in plan.values()} == {Action.SINGLE, Action.DUPLICATE}


def test_doubtful_neighbours_count_as_album(library: Library) -> None:
    """Решту альбому ще не впізнано, але відривати від нього трек зарано."""
    library.add("x/1.mp3", "Orbit", "The Rockets", 30, album="First Flight", track=3)
    library.add("x/2.mp3", "Unknown Song", "The Rockets", 30, album="First Flight", track=9)
    assert library.scan()["x/1.mp3"].action is Action.ARRANGE


def test_ep_is_an_album(library: Library) -> None:
    library.add("x/1.mp3", "Echo", "Anna Lind", 20, album="Echo EP")
    library.add("x/2.mp3", "Whisper", "Anna Lind", 10, album="Echo EP")
    assert {i.action for i in library.scan().values()} == {Action.ARRANGE}


def test_various_artists_is_inherited(library: Library) -> None:
    old = {"album": SINGLES, "albumartist": "Various Artists", "track": 1, "disc": 1}
    library.add("Singles/old.mp3", "Heat", "Anna Lind", **old)
    library.add("new.mp3", "Orbit", "The Rockets", 30)
    assert library.scan()["new.mp3"].tags.albumartist == "Various Artists"
    library.add("Singles/other.mp3", "Snow", "Anna Lind", **(old | {"albumartist": "Anna Lind"}))
    assert library.scan()["new.mp3"].tags.albumartist == "The Rockets"
