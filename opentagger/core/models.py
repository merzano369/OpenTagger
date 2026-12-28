"""Дані, якими обмінюються всі частини програми."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import StrEnum
from pathlib import Path

AUDIO_SUFFIXES = frozenset({".flac", ".mp3", ".m4a", ".ogg", ".opus"})
LOSSLESS_FORMATS = frozenset({"flac", "alac"})


@dataclass(frozen=True, slots=True)
class Tags:
    """Теги, якими керує програма. Порожній рядок і нуль означають «тега нема»."""

    title: str = ""
    artist: str = ""
    album: str = ""
    albumartist: str = ""
    track: int = 0
    disc: int = 0
    date: str = ""
    genre: str = ""
    recording_id: str = ""
    release_id: str = ""
    isrc: str = ""


@dataclass(frozen=True, slots=True)
class Track:
    """Файл таким, яким він зараз лежить на диску."""

    path: Path
    size: int
    mtime_ns: int
    format: str = ""
    duration: float = 0.0
    bits: int = 0
    sample_rate: int = 0
    bitrate: int = 0
    cover_hash: str = ""
    tags: Tags = field(default_factory=Tags)
    error: str = ""

    @property
    def quality(self) -> tuple[bool, int, int, int]:
        """Що більше, то краще: без втрат, бітність, частота, бітрейт."""
        lossless = self.format in LOSSLESS_FORMATS
        # Бітрейт FLAC залежить від стиснення, а не від якості.
        return (lossless, self.bits, self.sample_rate, 0 if lossless else self.bitrate // 1000)


@dataclass(frozen=True, slots=True)
class Candidate:
    """Запис із бази разом із конкретним місцем на конкретному релізі."""

    recording_id: str
    title: str
    artist: str
    release_id: str
    album: str
    albumartist: str
    track: int
    disc: int
    disc_count: int = 1
    length: float = 0.0
    date: str = ""
    primary_type: str = ""
    secondary_types: tuple[str, ...] = ()
    official: bool = True
    recording_comment: str = ""
    release_comment: str = ""
    score: float = 0.0

    def apply_to(self, tags: Tags) -> Tags:
        """Теги файлу після прийняття цього кандидата; жанр та ISRC лишаються своїми."""
        return replace(
            tags,
            title=self.title,
            artist=self.artist,
            album=self.album,
            albumartist=self.albumartist,
            track=self.track,
            disc=self.disc,
            date=self.date or _safe_date(tags.date),
            recording_id=self.recording_id,
            release_id=self.release_id,
        )


def _safe_date(date: str) -> str:
    """Дату «рік і місяць» ID3v2.3 не зберігає, тому від неї лишається рік."""
    return date if len(date) == 10 else date[:4]


class Status(StrEnum):
    """Наскільки програма впевнена у треку."""

    SURE = "sure"
    DOUBT = "doubt"
    MISSING = "missing"
    KEPT = "kept"


class Reason(StrEnum):
    """Чому трек отримав свій статус."""

    NO_CANDIDATES = "no_candidates"
    LOW_SCORE = "low_score"
    TITLE_ONLY = "title_only"
    WEAK_ARTIST = "weak_artist"
    WEAK_TITLE = "weak_title"
    DURATION = "duration"
    NO_DURATION = "no_duration"
    VERSION = "version"
    ALBUM = "album"
    CLOSE_RIVAL = "close_rival"
    MBID_CONFLICT = "mbid_conflict"
    FILE_NAME = "file_name"
    SOUND_CONFIRMED = "sound_confirmed"
    SOUND_CONFLICT = "sound_conflict"
    SOUND_UNKNOWN = "sound_unknown"
    CHOSEN_BY_USER = "chosen_by_user"


@dataclass(frozen=True, slots=True)
class Match:
    """Результат розпізнавання: статус, причини й кандидати, найкращий перший."""

    status: Status
    candidates: tuple[Candidate, ...] = ()
    reasons: tuple[Reason, ...] = ()

    @property
    def best(self) -> Candidate | None:
        return self.candidates[0] if self.candidates else None


class Action(StrEnum):
    """Що станеться з файлом, крім запису тегів."""

    ARRANGE = "arrange"
    DUPLICATE = "duplicate"
    SINGLE = "single"


class Problem(StrEnum):
    """Чому зміну не можна застосувати."""

    UNREADABLE = "unreadable"
    TARGET_TAKEN = "target_taken"


def is_move(source: Path, target: Path) -> bool:
    """У Windows шляхи рівні незалежно від регістру, але виправити регістр імені теж треба."""
    return source != target or source.name != target.name


@dataclass(slots=True)
class PlannedChange:
    """Один рядок таблиці «Було → Стане»."""

    track: Track
    tags: Tags
    id: int = 0
    # Теги для пошуку: для файлів у Singles тут справжній альбом, а не «Singles».
    hint: Tags = field(default_factory=Tags)
    # Файл уже розкладала програма, тож назва його папки вже нічого не каже про жанр.
    managed: bool = False
    match: Match = field(default_factory=lambda: Match(Status.MISSING))
    candidate: Candidate | None = None
    action: Action = Action.ARRANGE
    target: Path | None = None
    # Справжнє місце на релізі для треку, що їде в Singles.
    origin: Tags | None = None
    cover: str = ""
    problem: Problem | None = None

    @property
    def status(self) -> Status:
        return self.match.status

    @property
    def moves(self) -> bool:
        return self.target is not None and is_move(self.track.path, self.target)

    @property
    def has_changes(self) -> bool:
        """Сумнівні, незнайдені й конфліктні треки програма не чіпає."""
        return (
            self.status is Status.SURE
            and self.problem is None
            and (self.moves or bool(self.cover) or self.tags != self.track.tags)
        )
