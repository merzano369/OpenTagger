"""Розбір рядків PostgreSQL COPY і порядок колонок у дампі MusicBrainz."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import IO, Any

Row = tuple[Any, ...]

_ESCAPE = re.compile(r"\\([0-7]{1,3}|x[0-9A-Fa-f]{1,2}|.)", re.DOTALL)
_SIMPLE = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}


class DumpFormatError(Exception):
    """Дамп має не той формат, на який розрахована програма."""


def unescape(field: str) -> str:
    """Розкрити екранування COPY в одному полі."""
    if "\\" not in field:
        return field
    return _ESCAPE.sub(_unescape_one, field)


def _unescape_one(match: re.Match[str]) -> str:
    code = match[1]
    if code in _SIMPLE:
        return _SIMPLE[code]
    if code[0] == "x" and len(code) > 1:
        return chr(int(code[1:], 16))
    if code[0] in "01234567":
        return chr(int(code, 8) & 0xFF)
    return code


def _uuid(field: str) -> bytes:
    return bytes.fromhex(field.replace("-", ""))


INT, TEXT, UUID, BOOL = int, unescape, _uuid, "t".__eq__


@dataclass(frozen=True, slots=True)
class TableLayout:
    """Усі колонки таблиці в порядку дампа та ті з них, що потрібні програмі."""

    columns: str
    wanted: tuple[tuple[str, Callable[[str], Any]], ...]


_TYPE = TableLayout("id name parent child_order description gid", (("id", INT), ("name", TEXT)))
_DATES = (("release", INT), ("date_year", INT), ("date_month", INT), ("date_day", INT))

# Порядок колонок звірено з CreateTables.sql сервера MusicBrainz для кожної версії схеми.
LAYOUTS: dict[int, dict[str, TableLayout]] = {
    31: {
        "artist": TableLayout(
            "id gid name sort_name begin_date_year begin_date_month begin_date_day end_date_year"
            " end_date_month end_date_day type area gender comment edits_pending last_updated"
            " ended begin_area end_area",
            (("id", INT), ("gid", UUID), ("name", TEXT)),
        ),
        "artist_credit": TableLayout(
            "id name artist_count ref_count created edits_pending gid", (("id", INT),)
        ),
        "artist_credit_name": TableLayout(
            "artist_credit position artist name join_phrase",
            (
                ("artist_credit", INT),
                ("position", INT),
                ("artist", INT),
                ("name", TEXT),
                ("join_phrase", TEXT),
            ),
        ),
        "release_group_primary_type": _TYPE,
        "release_group_secondary_type": _TYPE,
        "release_status": _TYPE,
        "release_group": TableLayout(
            "id gid name artist_credit type comment edits_pending last_updated",
            (("id", INT), ("gid", UUID), ("name", TEXT), ("artist_credit", INT), ("type", INT)),
        ),
        "release_group_secondary_type_join": TableLayout(
            "release_group secondary_type created",
            (("release_group", INT), ("secondary_type", INT)),
        ),
        "release": TableLayout(
            "id gid name artist_credit release_group status packaging language script barcode"
            " comment edits_pending quality last_updated",
            (
                ("id", INT),
                ("gid", UUID),
                ("name", TEXT),
                ("artist_credit", INT),
                ("release_group", INT),
                ("status", INT),
                ("comment", TEXT),
            ),
        ),
        "release_country": TableLayout("release country date_year date_month date_day", _DATES),
        "release_unknown_country": TableLayout("release date_year date_month date_day", _DATES),
        "medium": TableLayout(
            "id release position format name edits_pending last_updated track_count gid",
            (("id", INT), ("release", INT), ("position", INT)),
        ),
        "recording": TableLayout(
            "id gid name artist_credit length comment edits_pending last_updated video",
            (
                ("id", INT),
                ("gid", UUID),
                ("name", TEXT),
                ("artist_credit", INT),
                ("length", INT),
                ("comment", TEXT),
            ),
        ),
        "track": TableLayout(
            "id gid recording medium position number name artist_credit length edits_pending"
            " last_updated is_data_track",
            (
                ("id", INT),
                ("medium", INT),
                ("position", INT),
                ("recording", INT),
                ("name", TEXT),
                ("artist_credit", INT),
                ("length", INT),
                ("is_data_track", BOOL),
            ),
        ),
        "isrc": TableLayout(
            "id recording isrc edits_pending created", (("isrc", TEXT), ("recording", INT))
        ),
        "recording_gid_redirect": TableLayout(
            "gid new_id created", (("gid", UUID), ("new_id", INT))
        ),
        "release_gid_redirect": TableLayout("gid new_id created", (("gid", UUID), ("new_id", INT))),
    }
}


def parse_chunk(layout: TableLayout, chunk: bytes) -> list[Row]:
    """Розібрати цілі рядки таблиці й лишити тільки потрібні колонки."""
    names = layout.columns.split()
    width = len(names)
    wanted = [(names.index(name), convert) for name, convert in layout.wanted]
    rows: list[Row] = []
    try:
        for line in chunk.decode("utf-8").split("\n"):
            if not line:
                continue
            fields = line.split("\t")
            if len(fields) != width:
                raise DumpFormatError(f"очікувалося {width} колонок, а в рядку {len(fields)}")
            rows.append(
                tuple(
                    None if (field := fields[index]) == "\\N" else convert(field)
                    for index, convert in wanted
                )
            )
    except ValueError as error:
        raise DumpFormatError(str(error)) from error
    return rows


def read_chunks(stream: IO[bytes], size: int) -> Iterator[bytes]:
    """Нарізати потік на шматки, що закінчуються цілим рядком."""
    tail = b""
    while data := stream.read(size):
        cut = data.rfind(b"\n") + 1
        if cut:
            yield tail + data[:cut]
            tail = data[cut:]
        else:
            tail += data
    if tail:
        yield tail
