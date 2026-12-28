"""Режим «Не довіряти наявним тегам»."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from opentagger.core.control import JobControl
from opentagger.core.models import Candidate, Match, PlannedChange, Reason, Status, Tags, Track
from opentagger.core.service import OpenTagger
from opentagger.db.music import MusicDb
from opentagger.matching.filename import check_file_name
from opentagger.matching.verify import judge_by_sound
from tests.library import Library, make_audio
from tests.mbdump import Catalog
from tests.test_verify import FakeAcoustId, app, scan, sound

__all__ = ["app", "scan", "sound"]


@pytest.fixture
def careful(app: OpenTagger) -> Iterator[OpenTagger]:
    app.save_settings(replace(app.settings, distrust_tags=True))
    yield app


def _scan(app: OpenTagger, root: Path) -> dict[str, PlannedChange]:
    app.scan(root, JobControl())
    return {item.track.path.stem: item for item in app.plan.get(app.plan.ids())}


def test_every_track_is_heard(
    careful: OpenTagger, sound: FakeAcoustId, catalog: Catalog, tmp_path: Path
) -> None:
    snow, sand = catalog.recordings["North/Snow"], catalog.recordings["South/Sand"]
    sound.heard = {"good": [(snow, 0.95)], "lying": [(sand, 0.95)], "lost": [(snow, 0.95)]}
    make_audio(tmp_path / "good.mp3", 10, title="Snow", artist="Anna Lind")
    make_audio(tmp_path / "lying.mp3", 10, title="Snow", artist="Anna Lind", album="My Mix")
    make_audio(tmp_path / "lost.mp3", 10, title="Zzyzx", artist="Qwfp")
    make_audio(tmp_path / "unknown.mp3", 10, title="Heat", artist="Anna Lind")
    plan = _scan(careful, tmp_path)
    assert sorted(sound.requests) == ["good", "lost", "lying", "unknown"]

    assert (plan["good"].status, plan["good"].match.reasons) == (
        Status.SURE,
        (Reason.SOUND_CONFIRMED,),
    )
    assert (plan["lying"].status, plan["lying"].match.reasons) == (
        Status.DOUBT,
        (Reason.SOUND_CONFLICT,),
    )
    # Теги кандидата, якому звук заперечив, у плані не лишаються.
    assert plan["lying"].tags == plan["lying"].track.tags
    assert not plan["lying"].has_changes
    assert plan["lost"].status is Status.DOUBT
    assert plan["lost"].match.best
    assert plan["lost"].match.best.title == "Snow"
    assert plan["unknown"].status is Status.SURE
    assert plan["unknown"].match.reasons == (Reason.SOUND_UNKNOWN,)


def test_same_song_under_another_mbid_is_not_a_conflict(
    careful: OpenTagger, music: MusicDb, catalog: Catalog, tmp_path: Path
) -> None:
    """AcoustID міг прив'язати звук до іншого запису тієї самої пісні."""
    [snow] = music.candidates(music.recording_by_gid(catalog.recordings["North/Snow"]))[:1]
    match = Match(Status.SURE, (replace(snow, recording_id="інший запис"),))
    item = PlannedChange(Track(tmp_path / "a.mp3", 1, 1, duration=10), Tags(), match=match)
    judged = judge_by_sound(item, {snow.recording_id: 0.95}, music, careful.settings)
    assert judged == replace(match, reasons=(Reason.SOUND_CONFIRMED,))


def test_mbid_from_tags_has_no_advantage(app: OpenTagger, tmp_path: Path, catalog: Catalog) -> None:
    """MBID веде на іншу пісню: зазвичай це сумнів, а в цьому режимі він просто не враховується."""
    make_audio(
        tmp_path / "a.mp3",
        10,
        title="Snow",
        artist="Anna Lind",
        recording_id=catalog.recordings["North/Harbour"],
    )
    trusting = _scan(app, tmp_path)["a"]
    assert Reason.MBID_CONFLICT in trusting.match.reasons
    app.save_settings(replace(app.settings, distrust_tags=True))
    item = _scan(app, tmp_path)["a"]
    assert item.status is Status.SURE
    assert item.tags.recording_id == catalog.recordings["North/Snow"]


def test_file_name_against_tags(careful: OpenTagger, sound: FakeAcoustId, tmp_path: Path) -> None:
    names = {
        "Metallica - Nothing Else Matters": False,
        "07 - Harbour": False,
        "U2 - Snow": False,
        "03 - Snow": True,
        "Anna Lind - Snow (1)": True,
        "Snow - Anna Lind": True,
        "Anna Lind - 03 - Snow": True,
        "North - Snow": True,
        "Track 07": True,
        "07": True,
        "запис": True,
    }
    careful.save_settings(replace(careful.settings, duplicates=False))
    for name in names:
        make_audio(tmp_path / name / f"{name}.mp3", 10, title="Snow", artist="Anna Lind")
    plan = _scan(careful, tmp_path)
    assert {name: item.status is Status.SURE for name, item in plan.items()} == names
    assert Reason.FILE_NAME in plan["07 - Harbour"].match.reasons
    careful.save_settings(replace(careful.settings, distrust_tags=False))
    assert {item.status for item in _scan(careful, tmp_path).values()} == {Status.SURE}


def test_sound_does_not_overrule_file_name(
    careful: OpenTagger, sound: FakeAcoustId, catalog: Catalog, tmp_path: Path
) -> None:
    sound.heard["07 - Harbour"] = [(catalog.recordings["North/Snow"], 0.95)]
    make_audio(tmp_path / "07 - Harbour.mp3", 10, title="Snow", artist="Anna Lind")
    item = _scan(careful, tmp_path)["07 - Harbour"]
    assert item.status is Status.DOUBT
    assert item.match.reasons == (Reason.SOUND_CONFIRMED, Reason.FILE_NAME)


def test_no_match_is_left_alone() -> None:
    track = Track(Path("01 - A.mp3"), 1, 1)
    item = PlannedChange(track, Tags())
    empty = Match(Status.MISSING)
    assert check_file_name(item, empty) is empty
    far = Match(Status.MISSING, (Candidate("", "Other", "B", "", "C", "B", 1, 1),))
    assert check_file_name(item, far).status is Status.MISSING


def test_without_key_the_user_is_warned(
    careful: OpenTagger, sound: FakeAcoustId, tmp_path: Path
) -> None:
    make_audio(tmp_path / "a.mp3", 10, title="Snow", artist="Anna Lind")
    control = JobControl()
    careful.scan(tmp_path, control)
    assert control.warnings == []
    careful.save_settings(replace(careful.settings, acoustid_key=""))
    careful.scan(tmp_path, control)
    [warning] = control.warnings
    assert "AcoustID" in warning
    assert "не перевірено за звуком" in warning


def test_second_run_changes_nothing(
    careful: OpenTagger, sound: FakeAcoustId, tmp_path: Path
) -> None:
    root = tmp_path / "lib"
    root.mkdir()
    library = Library(careful, root)
    library.album("x", "First Flight")
    library.add("y/z.mp3", "Snow", "Anna Lind")
    first = library.scan()
    assert all(item.status is Status.SURE for item in first.values())
    assert careful.apply(JobControl()).errors == []
    assert not any(item.has_changes for item in library.scan().values())
