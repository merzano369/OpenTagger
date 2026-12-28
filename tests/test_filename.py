from __future__ import annotations

from pathlib import PurePosixPath

import pytest

from opentagger.core.models import Tags
from opentagger.matching.filename import complete_hint, parse_path


@pytest.mark.parametrize(
    ("path", "tags"),
    [
        ("01 - Queen - Flash.mp3", Tags(title="Flash", artist="Queen", track=1)),
        ("Queen - Flash (1).flac", Tags(title="Flash", artist="Queen")),
        ("Queen/Jazz (1978)/03. Bicycle Race.mp3",
         Tags(title="Bicycle Race", artist="Queen", album="Jazz", track=3)),
        ("Queen - Jazz/2-03 Mustapha.ogg",
         Tags(title="Mustapha", artist="Queen", album="Jazz", track=3, disc=2)),
        ("Queen/Live/CD 2/04_Now_I'm_Here.opus",
         Tags(title="Now I'm Here", artist="Queen", album="Live", track=4, disc=2)),
        ("99 Luftballons.mp3", Tags(title="Luftballons", track=99)),
        ("1979.mp3", Tags(title="1979")),
        ("Downloads/Queen - Flash.mp3", Tags(title="Flash", artist="Queen")),
    ],
)  # fmt: skip
def test_parse_path(path: str, tags: Tags) -> None:
    assert parse_path(PurePosixPath(path)) == tags  # type: ignore[arg-type]


def test_tags_win_and_junk_is_ignored() -> None:
    path = PurePosixPath("Queen/Jazz/03 - Dreamers Ball.mp3")
    full = Tags(title="Song", artist="Me", album="Mine", track=9)
    assert complete_hint(full, path) == full  # type: ignore[arg-type]
    junk = Tags(title="Track 03", artist="Unknown Artist", genre="Rock")
    assert complete_hint(junk, path) == Tags(  # type: ignore[arg-type]
        title="Dreamers Ball", artist="Queen", album="Jazz", track=3, genre="Rock"
    )
