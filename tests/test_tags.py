from __future__ import annotations

import base64
from pathlib import Path

import mutagen
import pytest
from mutagen.flac import Picture
from mutagen.id3 import COMM, ID3, POPM, TIT2, TPE1, TXXX
from mutagen.mp4 import MP4FreeForm

from opentagger.core.models import Tags
from opentagger.library.tags import (
    cover_hash,
    read_tags,
    read_track,
    restore_snapshot,
    take_snapshot,
    write_tags,
)
from tests.library import FORMATS, JPEG, PNG, make_audio

FULL = Tags(
    title="Її пісня",
    artist="AC/DC",
    album="Світанок; частина 1",
    albumartist="Various Artists",
    track=7,
    disc=2,
    date="2001-08-24",
    genre="Hip Hop",
    recording_id="49add228-eac5-4de8-836c-d75cde7369c3",
    release_id="11111111-eac5-4de8-836c-d75cde7369c3",
    isrc="UAAAA9900001",
)


@pytest.mark.parametrize("suffix", FORMATS)
def test_round_trip(tmp_path: Path, suffix: str) -> None:
    path = make_audio(tmp_path / f"a.{suffix}", 20)
    assert read_tags(path) == Tags()
    write_tags(path, FULL, JPEG)
    track = read_track(path)
    assert track.tags == FULL
    assert track.cover_hash == cover_hash(JPEG)
    assert (track.format, track.error) == (suffix, "")
    assert track.duration == pytest.approx(20, abs=0.3)
    write_tags(path, Tags(title="Only"))
    assert read_track(path).tags == Tags(title="Only")
    assert read_track(path).cover_hash == cover_hash(JPEG)


def _add_foreign(path: Path) -> None:
    """Теги, про які програма нічого не знає."""
    audio = mutagen.File(path)
    if path.suffix == ".mp3":
        audio.tags.add(TXXX(encoding=3, desc="mood", text=["тихий"]))
        audio.tags.add(COMM(encoding=3, lang="ukr", desc="", text=["нотатка"]))
        audio.tags.add(POPM(email="me", rating=200, count=5))
    elif path.suffix == ".m4a":
        audio.tags["----:com.apple.iTunes:mood"] = [MP4FreeForm("тихий".encode())]
        audio.tags["cpil"], audio.tags["tmpo"] = True, [120]
        audio.tags["trkn"] = [(3, 12)]
    else:
        audio.tags["mood"] = ["тихий", "сумний"]
        audio.tags["tracknumber"] = ["3/12"]
    audio.save()


def _everything(path: Path) -> object:
    audio = mutagen.File(path)
    pictures = [p.write() for p in getattr(audio, "pictures", [])]
    if path.suffix == ".mp3":
        return sorted(repr(frame) for frame in audio.tags.values())
    return (sorted(map(repr, audio.tags.items())), pictures)


@pytest.mark.parametrize("cover", [None, PNG])
@pytest.mark.parametrize("suffix", FORMATS)
def test_snapshot_restores_everything(tmp_path: Path, suffix: str, cover: bytes | None) -> None:
    path = make_audio(tmp_path / f"a.{suffix}", 10, cover, title="Old", artist="Me", track=3)
    _add_foreign(path)
    before, content = _everything(path), path.read_bytes()
    snapshot = take_snapshot(path)
    assert len(snapshot.data) < 1500
    write_tags(path, FULL, JPEG)
    assert "mood" in str(_everything(path))
    restore_snapshot(path, snapshot)
    assert _everything(path) == before
    if suffix == "mp3":
        assert path.read_bytes() == content


@pytest.mark.parametrize("suffix", FORMATS)
def test_snapshot_of_untagged_file(tmp_path: Path, suffix: str) -> None:
    path = make_audio(tmp_path / f"a.{suffix}")
    snapshot = take_snapshot(path)
    write_tags(path, FULL, JPEG)
    restore_snapshot(path, snapshot)
    track = read_track(path)
    assert (track.tags, track.cover_hash, track.error) == (Tags(), "", "")


def test_mp3_is_saved_as_id3v23_and_restored_as_v24_with_v1(tmp_path: Path) -> None:
    path = make_audio(tmp_path / "a.mp3")
    tags = ID3()
    tags.add(TIT2(encoding=3, text=["Song"]))
    tags.add(TPE1(encoding=3, text=["A", "B"]))
    tags.save(path, v1=2, v2_version=4)
    before = path.read_bytes()
    assert read_tags(path).artist == "A; B"
    snapshot = take_snapshot(path)
    write_tags(path, FULL)
    assert ID3(path).version == (2, 3, 0)
    restore_snapshot(path, snapshot)
    assert path.read_bytes() == before


def test_unchanged_fields_are_not_rewritten(tmp_path: Path) -> None:
    path = make_audio(tmp_path / "a.flac")
    audio = mutagen.File(path)
    audio["artist"], audio["tracknumber"] = ["A", "B"], ["3/12"]
    audio.save()
    old = read_tags(path)
    write_tags(path, Tags(title="New", artist=old.artist, track=3))
    audio = mutagen.File(path)
    assert (audio["artist"], audio["tracknumber"]) == (["A", "B"], ["3/12"])


def test_broken_and_mislabelled_files(tmp_path: Path) -> None:
    junk = tmp_path / "junk.mp3"
    junk.write_bytes(b"not music" * 200)
    empty = tmp_path / "empty.flac"
    empty.touch()
    for path in (junk, empty):
        assert read_track(path).error
    broken = make_audio(tmp_path / "a.ogg", title="Song")
    audio = mutagen.File(broken)
    audio["metadata_block_picture"] = ["%%%", base64.b64encode(Picture().write()).decode()]
    audio.save()
    assert read_track(broken).tags.title == "Song"
