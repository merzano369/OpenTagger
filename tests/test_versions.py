from __future__ import annotations

from dataclasses import replace

import pytest

from opentagger.core.models import Match, Reason, Status, Tags
from opentagger.core.settings import Settings
from opentagger.db.music import MusicDb
from opentagger.matching.recognize import recognize_folder
from opentagger.matching.scoring import doubts
from opentagger.matching.versions import core_title, title_version
from tests.mbdump import Catalog


@pytest.mark.parametrize(
    ("title", "markers"),
    [
        ("Live Forever", set()),
        ("Song (Live)", {"live"}),
        ("Song - Live at Wembley", {"live"}),
        ("Song [Remastered 2011]", {"remaster"}),
        ("Song (Night Remix)", {"remix"}),
        ("Song (Instrumental) (sped up)", {"instrumental", "sped up"}),
        ("Пісня (акустична версія)", {"acoustic"}),
        ("Пісня (наживо)", {"live"}),
        ("Song (Album Version)", set()),
    ],
)
def test_markers(title: str, markers: set[str]) -> None:
    assert title_version(title).markers == markers


def test_core_title_keeps_meaningful_brackets() -> None:
    assert core_title("Song (Part 2) (Live)") == "song part 2"
    assert core_title("(Live)") == "live"


def _one(music: MusicDb, tags: Tags, seconds: float) -> Match:
    return recognize_folder([(tags, seconds)], music, Settings())[0]


def test_live_does_not_get_studio_tags(music: MusicDb) -> None:
    """Концертного запису «Falling Star» у базі нема — студійний не підходить."""
    match = _one(music, Tags("Falling Star (Live)", "The Rockets"), 10.5)
    assert match.status is Status.DOUBT
    assert match.reasons == (Reason.VERSION,)


def test_live_finds_live_and_studio_finds_studio(music: MusicDb) -> None:
    live = _one(music, Tags("Orbit (Live)", "The Rockets"), 31)
    assert (live.status, live.best and live.best.album) == (Status.SURE, "Live in Kyiv")
    studio = _one(music, Tags("Orbit", "The Rockets"), 31)
    assert (studio.status, studio.best and studio.best.album) == (Status.SURE, "First Flight")


def test_live_album_without_marks_in_titles(music: MusicDb) -> None:
    match = _one(music, Tags("Orbit", "The Rockets", "Live in Kyiv"), 31)
    assert (match.status, match.best and match.best.album) == (Status.SURE, "Live in Kyiv")


def test_remixes_are_told_apart(music: MusicDb) -> None:
    same = _one(music, Tags("Orbit (Night Remix)", "The Rockets"), 30)
    assert (same.status, same.best and same.best.title) == (Status.SURE, "Orbit (Night remix)")
    other = _one(music, Tags("Orbit (Club Banger Remix)", "The Rockets"), 30)
    assert other.status is Status.DOUBT
    assert Reason.VERSION in other.reasons


def test_remaster_in_title(music: MusicDb, catalog: Catalog) -> None:
    match = _one(music, Tags("Orbit (Remastered 2011)", "The Rockets"), 30.4)
    assert match.status is Status.SURE
    assert match.best
    assert match.best.release_id == catalog.releases["First Flight (remastered)"]
    no_remaster = _one(music, Tags("Snow (Remastered)", "Anna Lind"), 10)
    assert (no_remaster.status, no_remaster.reasons) == (Status.DOUBT, (Reason.VERSION,))


def test_other_number_is_another_piece(music: MusicDb) -> None:
    """Довгі класичні назви різняться лише номером твору."""
    [snow] = music.candidates(music.find("Snow", "Anna Lind"))[:1]
    title = "Symphony no. {} in E-flat major, Hob. I: Andante"
    best = replace(snow, title=title.format(84))
    assert Reason.WEAK_TITLE in doubts(Tags(title.format(91), snow.artist), 10, best, Settings())
    assert doubts(Tags(title.format("084"), snow.artist), 10, best, Settings()) == []
