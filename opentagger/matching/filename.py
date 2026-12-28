"""Підказки з назв файлу й папок для треків без тегів."""

from __future__ import annotations

import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from rapidfuzz import fuzz

from opentagger.core.models import Candidate, Match, PlannedChange, Reason, Status, Tags
from opentagger.matching.normalize import normalize

_COPY_MARK = re.compile(r"\s*\(\d{1,2}\)$")
_NUMBER = re.compile(r"^(?:(?P<disc>\d)[-.])?(?P<track>\d{1,3})(?:\s*[-._)]\s*|\s+)(?=\S)")
_YEAR = re.compile(r"\s*[(\[]?\b(?:19|20)\d\d\b[)\]]?\s*")
_DISC_FOLDER = re.compile(r"^(?:cd|dis[ck]|диск)\s*(\d{1,2})$", re.IGNORECASE)
_DASH = re.compile(r"\s+[-–—]\s+")
_JUNK_TITLE = re.compile(r"^(?:audio\s*track|track|трек|доріжка)\s*\d*$", re.IGNORECASE)
_JUNK_NAMES = {
    "unknown artist", "unknown album", "unknown title", "unknown", "невідомий виконавець",
    "невідомий альбом", "неизвестный исполнитель", "неизвестный альбом",
}  # fmt: skip
# Нижче цієї схожості це вже не помилка в написанні, а інша назва.
_OTHER = 60


def complete_hint(tags: Tags, relative: Path) -> Tags:
    """Теги, в яких порожні та «сміттєві» поля заповнено з відносного шляху файлу."""
    clean: dict[str, Any] = {
        name: ""
        for name in ("title", "artist", "album", "albumartist")
        if getattr(tags, name).casefold() in _JUNK_NAMES
    }
    if _JUNK_TITLE.match(tags.title):
        clean["title"] = ""
    tags = replace(tags, **clean)
    guess = parse_path(relative)
    if tags.title:
        # Назва папки — слабкий доказ: хибний альбом зробив би сумнівним трек із добрими тегами.
        guess = replace(guess, album="")
    missing = {
        name: value
        for name in ("title", "artist", "album", "track", "disc")
        if (value := getattr(guess, name)) and not getattr(tags, name)
    }
    return replace(tags, **missing)


def parse_path(relative: Path) -> Tags:
    """«Виконавець/Альбом (2001)/01 - Назва.mp3» → теги."""
    name = _COPY_MARK.sub("", relative.stem.replace("_", " ").strip())
    track = disc = 0
    if number := _NUMBER.match(name):
        track, disc = int(number["track"]), int(number["disc"] or 0)
        name = name[number.end() :]
    artist, title = _split(name)
    folders = [part.replace("_", " ").strip() for part in relative.parts[:-1]]
    if folders and (match := _DISC_FOLDER.match(folders[-1])):
        disc = int(match[1])
        folders.pop()
    album = folder_artist = ""
    if folders:
        name = folders[-1]
        folder_artist, folder_album = _split(_YEAR.sub(" ", name).strip(" -"))
        in_album_tree = len(folders) > 1 and track > 0
        if not folder_artist and in_album_tree:
            folder_artist = folders[-2]
        # «Завантаження» чи «mp3» — не альбом, тож потрібна хоч одна ознака альбомної папки.
        if folder_artist or _YEAR.search(name):
            album = folder_album
    return Tags(title=title, artist=artist or folder_artist, album=album, track=track, disc=disc)


def check_file_name(item: PlannedChange, match: Match) -> Match:
    """Сумнів, якщо «Виконавець - Назва» чи «01 - Назва» у файлі — явно інша пісня."""
    best = match.best
    if best is None or not _names_other_song(item.track.path, best):
        return match
    status = Status.DOUBT if match.status is Status.SURE else match.status
    return replace(match, status=status, reasons=(*match.reasons, Reason.FILE_NAME))


def _names_other_song(path: Path, best: Candidate) -> bool:
    named = parse_path(Path(path.name))
    # «запис», «Track 05» чи «05» нічого не кажуть про пісню.
    if not (named.artist or named.track) or not re.search(r"[^\W\d_]", named.title):
        return False
    if _JUNK_TITLE.match(named.title):
        return False
    whole = normalize(f"{named.artist} {named.title}")
    if _differs(best.title, whole):
        return True
    # Ліворуч від тире буває не лише виконавець, а й альбом.
    people = (best.artist, best.albumartist, best.album)
    return bool(named.artist) and all(_differs(name, whole) for name in people)


def _differs(expected: str, whole: str) -> bool:
    expected = normalize(expected)
    return fuzz.ratio(expected, whole) < _OTHER and fuzz.partial_ratio(expected, whole) < _OTHER


def _split(text: str) -> tuple[str, str]:
    """«Виконавець - Назва» → пара; без тире виконавець порожній."""
    parts = _DASH.split(text, maxsplit=1)
    return (parts[0].strip(), parts[1].strip()) if len(parts) == 2 else ("", text.strip())
