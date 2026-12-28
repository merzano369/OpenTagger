from __future__ import annotations

from dataclasses import replace

import pytest

from opentagger.core.models import Match, Reason, Status, Tags
from opentagger.core.settings import Settings
from opentagger.db.music import MusicDb
from opentagger.matching.recognize import recognize_folder
from tests.mbdump import OLD_RECORDING, OLD_RELEASE, Catalog


@pytest.fixture
def recognize(music: MusicDb):  # type: ignore[no-untyped-def]
    def run(*queries: tuple[Tags, float], settings: Settings | None = None) -> list[Match]:
        return recognize_folder(queries, music, settings or Settings())

    return run


def test_good_tags_are_sure(recognize) -> None:  # type: ignore[no-untyped-def]
    [match] = recognize((Tags("Falling Star", "Rockets", "First Flight", track=4), 10.2))
    assert (match.status, match.reasons) == (Status.SURE, ())
    assert match.best.title == "Falling Star"
    assert match.best.score == 100


def test_title_alone_is_never_sure(recognize) -> None:  # type: ignore[no-untyped-def]
    [match] = recognize((Tags("Falling Star"), 10.5))
    assert match.status is Status.DOUBT
    assert Reason.TITLE_ONLY in match.reasons


@pytest.mark.parametrize(
    ("artist", "album"), [("The Rockets", "First Flight"), ("Anna Lind", "North")]
)
def test_same_title_of_different_artists(recognize, artist: str, album: str) -> None:  # type: ignore[no-untyped-def]
    [match] = recognize((Tags("Home", artist), 20))
    assert match.status is Status.SURE
    assert (match.best.artist, match.best.album) == (artist, album)


def test_unknown_artist_with_known_title_is_not_sure(recognize) -> None:  # type: ignore[no-untyped-def]
    [match] = recognize((Tags("Home", "Completely Different"), 20))
    assert match.status is not Status.SURE


def test_duration_gap_is_doubtful(recognize) -> None:  # type: ignore[no-untyped-def]
    [match] = recognize((Tags("Falling Star", "The Rockets"), 14))
    assert (match.status, match.reasons) == (Status.DOUBT, (Reason.DURATION,))
    [match] = recognize((Tags("Intro", "Anna Lind"), 10))
    assert match.reasons == (Reason.NO_DURATION,)


def test_nothing_similar_is_missing(recognize) -> None:  # type: ignore[no-untyped-def]
    results = recognize((Tags("Zzyzx", "Qwfp"), 10), (Tags(), 10))
    assert [m.status for m in results] == [Status.MISSING] * 2


def test_compilation_does_not_beat_album(recognize) -> None:  # type: ignore[no-untyped-def]
    """Збірка вийшла раніше й накриває обидва треки, але альбом важливіший."""
    results = recognize((Tags("Orbit", "The Rockets"), 30.4), (Tags("Lift Off", "The Rockets"), 10))
    assert {m.best.album for m in results} == {"First Flight"}
    [numbered] = recognize((Tags("Orbit", "The Rockets", track=1), 30.4))
    assert numbered.best.album == "First Flight"
    [asked] = recognize((Tags("Orbit", "The Rockets", "Greatest Hits"), 30.4))
    assert (asked.status, asked.best.album) == (Status.SURE, "Greatest Hits")


def test_original_beats_remaster_unless_asked(recognize, catalog: Catalog) -> None:  # type: ignore[no-untyped-def]
    [plain] = recognize((Tags("Orbit", "The Rockets", "First Flight"), 30.4))
    assert plain.best.release_id == catalog.releases["First Flight"]
    [asked] = recognize((Tags("Orbit", "The Rockets", "First Flight (Remastered)"), 30.4))
    assert asked.best.release_id == catalog.releases["First Flight (remastered)"]
    assert asked.status is Status.SURE


def test_release_that_explains_folder_wins(recognize) -> None:  # type: ignore[no-untyped-def]
    """«Harbour» є на двох альбомах; сусіди в папці підказують, на якому саме."""
    alone = Tags("Harbour", "Anna Lind")
    [match] = recognize((alone, 30))
    assert match.best.album == "North"
    results = recognize(
        (alone, 30), (Tags("Sand", "Anna Lind"), 20), (Tags("Heat", "Anna Lind"), 10)
    )
    assert [m.best.album for m in results] == ["South"] * 3


def test_mbids_follow_redirects(recognize, catalog: Catalog) -> None:  # type: ignore[no-untyped-def]
    tags = Tags("Orbit", "The Rockets", recording_id=OLD_RECORDING, release_id=OLD_RELEASE)
    [match] = recognize((tags, 30.4))
    assert match.status is Status.SURE
    assert match.best.recording_id == catalog.recordings["First Flight/Orbit"]
    assert match.best.release_id == catalog.releases["First Flight"]


def test_wrong_mbid_is_reported(recognize, catalog: Catalog) -> None:  # type: ignore[no-untyped-def]
    wrong = Tags("Orbit", "The Rockets", recording_id=catalog.recordings["North/Snow"])
    [match] = recognize((wrong, 30.4))
    assert (match.status, match.reasons) == (Status.DOUBT, (Reason.MBID_CONFLICT,))


def test_foreign_album_is_doubtful(recognize) -> None:  # type: ignore[no-untyped-def]
    [match] = recognize((Tags("Snow", "Anna Lind", "Some Bootleg Tape"), 10))
    assert match.reasons == (Reason.ALBUM,)


def test_isrc_finds_track_with_misspelt_title(recognize) -> None:  # type: ignore[no-untyped-def]
    [match] = recognize((Tags("Star", "Someone", isrc="UAAAA9900001"), 10.5))
    assert "Falling Star" in {c.title for c in match.candidates}


def test_thresholds_come_from_settings(recognize) -> None:  # type: ignore[no-untyped-def]
    query = (Tags("Falling Stars", "The Rockets"), 10.5)
    assert recognize(query)[0].status is Status.SURE
    strict = replace(Settings(), sure_score=99)
    assert recognize(query, settings=strict)[0].reasons == (Reason.LOW_SCORE,)


def test_result_is_stable_after_tagging(recognize) -> None:  # type: ignore[no-untyped-def]
    for title, artist, seconds in (("Orbit", "The Rockets", 30.4), ("Harbour", "Anna Lind", 30)):
        [first] = recognize((Tags(title, artist), seconds))
        tags = first.best.apply_to(Tags())
        [second] = recognize((tags, seconds))
        assert second.best.apply_to(tags) == tags
