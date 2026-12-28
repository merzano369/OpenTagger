"""Читання й запис тегів у п'яти форматах.

Чужі теги програма не чіпає. Знімок (`Snapshot`) зберігає всі теги файлу так, щоб їх можна було
повернути; великі картинки лежать у ньому окремо, бо в межах альбому вони однакові.
"""

from __future__ import annotations

import base64
import hashlib
import json
import zlib
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import mutagen
from mutagen.flac import FLAC, Picture
from mutagen.id3 import APIC, ID3, TXXX, UFID, Frames
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4, AtomDataType, MP4Cover, MP4FreeForm

from opentagger.core.models import Tags, Track
from opentagger.files.paths import io_path

_JOIN = "; "
_ID3_FRAMES = {
    "title": "TIT2", "artist": "TPE1", "album": "TALB", "albumartist": "TPE2", "date": "TDRC",
    "genre": "TCON", "isrc": "TSRC", "track": "TRCK", "disc": "TPOS",
}  # fmt: skip
_UFID_OWNER = "http://musicbrainz.org"
_ID3_ALBUM_ID = "MusicBrainz Album Id"
_ITUNES = "----:com.apple.iTunes:"
_MP4_TEXT = {
    "title": "\xa9nam", "artist": "\xa9ART", "album": "\xa9alb", "albumartist": "aART",
    "date": "\xa9day", "genre": "\xa9gen",
}  # fmt: skip
_MP4_NUMBERS = {"track": "trkn", "disc": "disk"}
_MP4_FREE = {
    "recording_id": f"{_ITUNES}MusicBrainz Track Id",
    "release_id": f"{_ITUNES}MusicBrainz Album Id",
    "isrc": f"{_ITUNES}ISRC",
}
_VORBIS = {
    "title": "title", "artist": "artist", "album": "album", "albumartist": "albumartist",
    "date": "date", "genre": "genre", "isrc": "isrc", "track": "tracknumber",
    "disc": "discnumber", "recording_id": "musicbrainz_trackid",
    "release_id": "musicbrainz_albumid",
}  # fmt: skip
_VORBIS_PICTURE = "metadata_block_picture"
_NUMBERS = ("track", "disc")
_FRONT_COVER = 3
# Відображення форматів mutagen на короткі назви.
_FORMATS = {"FLAC": "flac", "MP3": "mp3", "MP4": "m4a", "OggVorbis": "ogg", "OggOpus": "opus"}


class TagError(Exception):
    """Файл пошкоджено або це не той формат, який обіцяє розширення."""


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Усі теги файлу: стиснутий опис і картинки окремо."""

    data: bytes
    pictures: tuple[bytes, ...] = ()


def read_track(path: Path) -> Track:
    """Прочитати теги й властивості звуку. Нечитабельний файл повертається з `error`."""
    stat = io_path(path).stat()
    track = Track(path, stat.st_size, stat.st_mtime_ns)
    try:
        audio = _open(path)
        tags = _read(audio)
        cover = _cover(audio)
    except TagError as error:
        return replace(track, error=str(error))
    info = audio.info
    lossless = isinstance(audio, FLAC) or getattr(info, "codec", "") == "alac"
    kind = _FORMATS[type(audio).__name__]
    seconds = float(info.length)
    return replace(
        track,
        format="alac" if kind == "m4a" and lossless else kind,
        duration=round(seconds, 3),
        # Для стиснених із втратами форматів бітність нічого не каже про якість.
        bits=info.bits_per_sample if lossless else 0,
        # Opus завжди повідомляє 48 кГц незалежно від джерела; вирішує бітрейт.
        sample_rate=getattr(info, "sample_rate", None) or 44_100,
        bitrate=int(getattr(info, "bitrate", 0) or (stat.st_size * 8 / seconds if seconds else 0)),
        cover_hash=cover_hash(cover) if cover else "",
        tags=tags,
    )


def read_tags(path: Path) -> Tags:
    return _read(_open(path))


def cover_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:32]


def write_tags(path: Path, new: Tags, cover: bytes | None = None) -> None:
    """Записати лише ті поля, що відрізняються, і, якщо дано, головну обкладинку."""
    audio = _open(path)
    old = _read(audio)
    changed = {
        name: getattr(new, name)
        for name in Tags.__dataclass_fields__
        if getattr(new, name) != getattr(old, name)
    }
    if audio.tags is None:
        audio.add_tags()
    if isinstance(audio, MP3):
        _write_id3(audio.tags, changed, cover)
    elif isinstance(audio, MP4):
        _write_mp4(audio.tags, changed, cover)
    else:
        _write_vorbis(audio, changed, cover)
    try:
        if isinstance(audio, MP3):
            audio.tags.update_to_v23()
            audio.tags.save(path, v2_version=3)
        else:
            audio.save()
    except mutagen.MutagenError as error:
        raise TagError(str(error)) from error


def take_snapshot(path: Path) -> Snapshot:
    """Запам'ятати всі теги, щоб `restore_snapshot` міг їх повернути."""
    audio = _open(path)
    if isinstance(audio, MP3):
        state, pictures = _dump_id3(path, audio.tags)
    elif isinstance(audio, MP4):
        state, pictures = _dump_mp4(audio.tags)
    else:
        state, pictures = _dump_vorbis(audio)
    return Snapshot(zlib.compress(json.dumps(state).encode()), tuple(pictures))


def restore_snapshot(path: Path, snapshot: Snapshot) -> None:
    """Повернути теги зі знімка."""
    state = json.loads(zlib.decompress(snapshot.data))
    pictures = list(snapshot.pictures)
    audio = _open(path)
    if isinstance(audio, MP3):
        _load_id3(path, state, pictures)
        return
    if isinstance(audio, MP4):
        _load_mp4(audio, state, pictures)
    else:
        _load_vorbis(audio, state, pictures)
    audio.save()


def _open(path: Path) -> Any:
    try:
        audio = mutagen.File(io_path(path))
    except (mutagen.MutagenError, ValueError, IndexError, KeyError) as error:
        raise TagError(str(error)) from error
    if type(audio).__name__ not in _FORMATS:
        raise TagError("невідомий формат")
    return audio


def _read(audio: Any) -> Tags:
    if audio.tags is None:
        return Tags()
    get: Callable[[str], str]
    if isinstance(audio, MP3):
        get = _id3_getter(audio.tags)
    elif isinstance(audio, MP4):
        get = _mp4_getter(audio.tags)
    else:
        tags = audio.tags

        def get(name: str) -> str:
            return _JOIN.join(tags.get(_VORBIS[name], ()))

    values: dict[str, Any] = {name: get(name).strip() for name in Tags.__dataclass_fields__}
    values |= {name: _number(values[name]) for name in _NUMBERS}
    values["date"] = values["date"][:10]
    return Tags(**values)


def _number(text: str) -> int:
    first = text.split("/")[0].strip()
    return int(first) if first.isdecimal() else 0


def _cover(audio: Any) -> bytes | None:
    """Перша вбудована картинка."""
    if isinstance(audio, FLAC):
        return audio.pictures[0].data if audio.pictures else None
    if audio.tags is None:
        return None
    if isinstance(audio, MP3):
        frames = audio.tags.getall("APIC")
        return frames[0].data if frames else None
    if isinstance(audio, MP4):
        covers = audio.tags.get("covr")
        return bytes(covers[0]) if covers else None
    for encoded in audio.tags.get(_VORBIS_PICTURE, ()):
        try:
            picture: bytes = Picture(base64.b64decode(encoded)).data
        except (mutagen.MutagenError, ValueError):
            continue
        return picture
    return None


def _picture(data: bytes) -> Picture:
    picture = Picture()
    picture.type, picture.mime, picture.data = _FRONT_COVER, _mime(data), data
    return picture


def _mime(data: bytes) -> str:
    return "image/png" if data.startswith(b"\x89PNG") else "image/jpeg"


# MP3


def _id3_getter(tags: ID3) -> Callable[[str], str]:
    def get(name: str) -> str:
        if name == "recording_id":
            frame = tags.get(f"UFID:{_UFID_OWNER}")
            return frame.data.decode("ascii", "replace") if frame else ""
        if name == "release_id":
            return _JOIN.join(getattr(tags.get(f"TXXX:{_ID3_ALBUM_ID}"), "text", ()))
        frame = tags.get(_ID3_FRAMES[name])
        if frame is None:
            return ""
        return _JOIN.join(frame.genres if name == "genre" else map(str, frame.text))

    return get


def _write_id3(tags: ID3, changed: dict[str, Any], cover: bytes | None) -> None:
    for name, value in changed.items():
        if name == "recording_id":
            tags.delall(f"UFID:{_UFID_OWNER}")
            if value:
                tags.add(UFID(owner=_UFID_OWNER, data=value.encode("ascii")))
        elif name == "release_id":
            tags.delall(f"TXXX:{_ID3_ALBUM_ID}")
            if value:
                tags.add(TXXX(encoding=1, desc=_ID3_ALBUM_ID, text=[value]))
        else:
            tags.delall(_ID3_FRAMES[name])
            if value:
                # UTF-16 — єдине кодування Unicode, яке знає ID3v2.3.
                tags.add(Frames[_ID3_FRAMES[name]](encoding=1, text=[str(value)]))
    if cover is not None:
        tags.delall("APIC")
        tags.add(APIC(encoding=0, mime=_mime(cover), type=_FRONT_COVER, desc="", data=cover))


def _dump_id3(path: Path, tags: ID3 | None) -> tuple[dict[str, Any], list[bytes]]:
    """Байти тегів як є, тільки з вийнятими картинками."""
    header, tail = _id3_bytes(path)
    pictures, cuts = [], []
    for frame in tags.getall("APIC") if tags else ():
        at = header.find(frame.data)
        if frame.data and at >= 0:
            header = header[:at] + header[at + len(frame.data) :]
            pictures.append(frame.data)
            cuts.append(at)
    state = {"header": _b64(header), "tail": _b64(tail), "cuts": cuts}
    return state, pictures


def _id3_bytes(path: Path) -> tuple[bytes, bytes]:
    """Початковий блок ID3v2 і кінцевий ID3v1."""
    with io_path(path).open("rb") as file:
        start = file.read(10)
        header = b""
        if start[:3] == b"ID3":
            size = sum(
                byte << shift for byte, shift in zip(start[6:10], (21, 14, 7, 0), strict=True)
            )
            header = start + file.read(size)
        file.seek(0, 2)
        file.seek(max(len(header), file.tell() - 128))
        tail = file.read()
    return header, tail if tail[:3] == b"TAG" else b""


def _load_id3(path: Path, state: dict[str, Any], pictures: list[bytes]) -> None:
    header = base64.b64decode(state["header"])
    for at, picture in reversed(list(zip(state["cuts"], pictures, strict=True))):
        header = header[:at] + picture + header[at:]
    old_header, old_tail = _id3_bytes(path)
    content = path.read_bytes()
    sound = content[len(old_header) : len(content) - len(old_tail)]
    path.write_bytes(header + sound + base64.b64decode(state["tail"]))


# MP4


def _mp4_getter(tags: Any) -> Callable[[str], str]:
    def get(name: str) -> str:
        if name in _MP4_NUMBERS:
            pairs = tags.get(_MP4_NUMBERS[name])
            return str(pairs[0][0]) if pairs else ""
        if name in _MP4_FREE:
            values = tags.get(_MP4_FREE[name], ())
            return _JOIN.join(bytes(value).decode("utf-8", "replace") for value in values)
        return _JOIN.join(tags.get(_MP4_TEXT[name], ()))

    return get


def _write_mp4(tags: Any, changed: dict[str, Any], cover: bytes | None) -> None:
    for name, value in changed.items():
        key = _MP4_NUMBERS.get(name) or _MP4_FREE.get(name) or _MP4_TEXT[name]
        if not value:
            tags.pop(key, None)
        elif name in _MP4_NUMBERS:
            tags[key] = [(value, 0)]
        elif name in _MP4_FREE:
            tags[key] = [MP4FreeForm(value.encode(), AtomDataType.UTF8)]
        else:
            tags[key] = [value]
    if cover is not None:
        png = _mime(cover) == "image/png"
        tags["covr"] = [MP4Cover(cover, MP4Cover.FORMAT_PNG if png else MP4Cover.FORMAT_JPEG)]


def _dump_mp4(tags: Any) -> tuple[dict[str, Any], list[bytes]]:
    atoms: dict[str, Any] = {}
    pictures: list[bytes] = []
    for key, value in (tags or {}).items():
        if key == "covr":
            pictures = [bytes(cover) for cover in value]
            atoms[key] = [int(cover.imageformat) for cover in value]
        elif isinstance(value, list) and value and isinstance(value[0], MP4FreeForm):
            atoms[key] = {
                "free": [[_b64(bytes(v)), int(v.dataformat), int(v.version)] for v in value]
            }
        elif isinstance(value, list) and value and isinstance(value[0], bytes):
            atoms[key] = {"bytes": [_b64(v) for v in value]}
        else:
            atoms[key] = value
    return {"tags": tags is not None, "atoms": atoms}, pictures


def _load_mp4(audio: Any, state: dict[str, Any], pictures: list[bytes]) -> None:
    if audio.tags is None:
        audio.add_tags()
    audio.tags.clear()
    for key, value in state["atoms"].items():
        if key == "covr":
            value = [MP4Cover(d, f) for d, f in zip(pictures, value, strict=True)]
        elif isinstance(value, dict) and "free" in value:
            value = [MP4FreeForm(base64.b64decode(d), f, v) for d, f, v in value["free"]]
        elif isinstance(value, dict):
            value = [base64.b64decode(v) for v in value["bytes"]]
        elif isinstance(value, list):
            value = [tuple(v) if isinstance(v, list) else v for v in value]
        audio.tags[key] = value


# FLAC, OGG, OPUS


def _write_vorbis(audio: Any, changed: dict[str, Any], cover: bytes | None) -> None:
    for name, value in changed.items():
        if value:
            audio.tags[_VORBIS[name]] = [str(value)]
        elif _VORBIS[name] in audio.tags:
            del audio.tags[_VORBIS[name]]
    if cover is None:
        return
    if isinstance(audio, FLAC):
        audio.clear_pictures()
        audio.add_picture(_picture(cover))
    else:
        audio.tags[_VORBIS_PICTURE] = [_b64(_picture(cover).write())]


def _dump_vorbis(audio: Any) -> tuple[dict[str, Any], list[bytes]]:
    entries = [[key, value] for key, value in (audio.tags or ())]
    if isinstance(audio, FLAC):
        return {"tags": audio.tags is not None, "entries": entries}, [
            picture.write() for picture in audio.pictures
        ]
    pictures = [value.encode() for key, value in entries if key.lower() == _VORBIS_PICTURE]
    entries = [entry for entry in entries if entry[0].lower() != _VORBIS_PICTURE]
    return {"tags": True, "entries": entries}, pictures


def _load_vorbis(audio: Any, state: dict[str, Any], pictures: list[bytes]) -> None:
    if audio.tags is None:
        audio.add_tags()
    audio.tags.clear()
    audio.tags.extend((key, value) for key, value in state["entries"])
    if isinstance(audio, FLAC):
        audio.clear_pictures()
        for picture in pictures:
            audio.add_picture(Picture(picture))
    else:
        audio.tags.extend((_VORBIS_PICTURE, picture.decode()) for picture in pictures)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")
