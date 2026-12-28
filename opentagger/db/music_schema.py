"""Схема бази музики. Опис нормальних форм — у docs/database.md."""

SCHEMA_VERSION = 1

TABLES = """
CREATE TABLE source (
    dump_time   TEXT PRIMARY KEY,
    imported_at TEXT NOT NULL
) STRICT;
CREATE TABLE artist (
    id   INTEGER PRIMARY KEY,
    gid  BLOB NOT NULL CHECK (length(gid) = 16),
    name TEXT NOT NULL
) STRICT;
CREATE TABLE credit (
    id INTEGER PRIMARY KEY
) STRICT;
CREATE TABLE credit_member (
    credit      INTEGER NOT NULL REFERENCES credit,
    position    INTEGER NOT NULL CHECK (position >= 0),
    artist      INTEGER NOT NULL REFERENCES artist,
    name        TEXT NOT NULL,
    join_phrase TEXT NOT NULL,
    PRIMARY KEY (credit, position)
) STRICT, WITHOUT ROWID;
CREATE TABLE primary_type (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
) STRICT;
CREATE TABLE secondary_type (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
) STRICT;
CREATE TABLE release_status (
    id   INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
) STRICT;
CREATE TABLE release_group (
    id           INTEGER PRIMARY KEY,
    gid          BLOB NOT NULL CHECK (length(gid) = 16),
    name         TEXT NOT NULL,
    credit       INTEGER NOT NULL REFERENCES credit,
    primary_type INTEGER REFERENCES primary_type
) STRICT;
CREATE TABLE release_group_secondary_type (
    release_group  INTEGER NOT NULL REFERENCES release_group,
    secondary_type INTEGER NOT NULL REFERENCES secondary_type,
    PRIMARY KEY (release_group, secondary_type)
) STRICT, WITHOUT ROWID;
CREATE TABLE release (
    id            INTEGER PRIMARY KEY,
    gid           BLOB NOT NULL CHECK (length(gid) = 16),
    name          TEXT NOT NULL,
    credit        INTEGER NOT NULL REFERENCES credit,
    release_group INTEGER NOT NULL REFERENCES release_group,
    status        INTEGER REFERENCES release_status,
    comment       TEXT NOT NULL,
    year          INTEGER,
    month         INTEGER CHECK (month BETWEEN 1 AND 12),
    day           INTEGER CHECK (day BETWEEN 1 AND 31)
) STRICT;
CREATE TABLE medium (
    id       INTEGER PRIMARY KEY,
    release  INTEGER NOT NULL REFERENCES release,
    position INTEGER NOT NULL CHECK (position >= 0)
) STRICT;
CREATE TABLE recording (
    id      INTEGER PRIMARY KEY,
    gid     BLOB NOT NULL CHECK (length(gid) = 16),
    name    TEXT NOT NULL,
    credit  INTEGER NOT NULL REFERENCES credit,
    length  INTEGER CHECK (length > 0),
    comment TEXT NOT NULL
) STRICT;
CREATE TABLE track (
    id        INTEGER PRIMARY KEY,
    medium    INTEGER NOT NULL REFERENCES medium,
    position  INTEGER NOT NULL CHECK (position >= 0),
    recording INTEGER NOT NULL REFERENCES recording,
    name      TEXT NOT NULL,
    credit    INTEGER NOT NULL REFERENCES credit,
    length    INTEGER CHECK (length > 0)
) STRICT;
CREATE TABLE isrc (
    isrc      TEXT NOT NULL CHECK (length(isrc) = 12),
    recording INTEGER NOT NULL REFERENCES recording,
    PRIMARY KEY (isrc, recording)
) STRICT, WITHOUT ROWID;
CREATE TABLE recording_redirect (
    gid       BLOB PRIMARY KEY CHECK (length(gid) = 16),
    recording INTEGER NOT NULL REFERENCES recording
) STRICT, WITHOUT ROWID;
CREATE TABLE release_redirect (
    gid     BLOB PRIMARY KEY CHECK (length(gid) = 16),
    release INTEGER NOT NULL REFERENCES release
) STRICT, WITHOUT ROWID;
CREATE TEMP TABLE release_event (release INTEGER, year INTEGER, month INTEGER, day INTEGER);
"""

# Таблиця дампа → вставка колонок у порядку TableLayout.wanted.
INSERTS = {
    "artist": "INSERT INTO artist VALUES (?, ?, ?)",
    "artist_credit": "INSERT INTO credit VALUES (?)",
    "artist_credit_name": "INSERT INTO credit_member VALUES (?, ?, ?, ?, ?)",
    "release_group_primary_type": "INSERT INTO primary_type VALUES (?, ?)",
    "release_group_secondary_type": "INSERT INTO secondary_type VALUES (?, ?)",
    "release_status": "INSERT INTO release_status VALUES (?, ?)",
    "release_group": "INSERT INTO release_group VALUES (?, ?, ?, ?, ?)",
    "release_group_secondary_type_join": "INSERT INTO release_group_secondary_type VALUES (?, ?)",
    "release": "INSERT INTO release (id, gid, name, credit, release_group, status, comment)"
    " VALUES (?, ?, ?, ?, ?, ?, ?)",
    "release_country": "INSERT INTO release_event SELECT ?1, ?2, ?3, ?4 WHERE ?2 IS NOT NULL",
    "release_unknown_country": "INSERT INTO release_event"
    " SELECT ?1, ?2, ?3, ?4 WHERE ?2 IS NOT NULL",
    "medium": "INSERT INTO medium VALUES (?, ?, ?)",
    "recording": "INSERT INTO recording VALUES (?, ?, ?, ?, ?, ?)",
    # Доріжки з даними — не музика.
    "track": "INSERT INTO track SELECT ?1, ?2, ?3, ?4, ?5, ?6, ?7 WHERE NOT ?8",
    "isrc": "INSERT OR IGNORE INTO isrc VALUES (?, ?)",
    "recording_gid_redirect": "INSERT OR IGNORE INTO recording_redirect VALUES (?, ?)",
    "release_gid_redirect": "INSERT OR IGNORE INTO release_redirect VALUES (?, ?)",
}

# Унікальні індекси оголошують решту потенційних ключів. Створюються після вставки: так швидше.
INDEXES = (
    "CREATE UNIQUE INDEX artist_gid ON artist (gid)",
    "CREATE UNIQUE INDEX release_group_gid ON release_group (gid)",
    "CREATE UNIQUE INDEX release_gid ON release (gid)",
    "CREATE UNIQUE INDEX recording_gid ON recording (gid)",
    "CREATE UNIQUE INDEX medium_place ON medium (release, position)",
    "CREATE UNIQUE INDEX track_place ON track (medium, position)",
    "CREATE INDEX track_recording ON track (recording)",
)

# Реліз зберігає найранішу з дат, з якими він виходив у різних країнах.
FILL_DATES = """
CREATE INDEX temp.release_event_release ON release_event (release);
UPDATE release SET (year, month, day) = (
    SELECT year, month, day FROM release_event WHERE release = release.id
    ORDER BY year, coalesce(month, 13), coalesce(day, 32) LIMIT 1
);
DROP TABLE release_event;
"""

SEARCH_TABLE = """
CREATE VIRTUAL TABLE search USING fts5 (
    title, artist, album, exact,
    content = '', columnsize = 0, detail = column, tokenize = 'ascii'
)
"""

# char(31) розділяє кілька назв одного запису, щоб кожну нормалізувати окремо.
SEARCH_SOURCE = """
SELECT r.id,
    (SELECT group_concat(name, char(31)) FROM (
        SELECT r.name UNION SELECT t.name FROM track t WHERE t.recording = r.id)),
    (SELECT group_concat(name || join_phrase, '') FROM (
        SELECT name, join_phrase FROM credit_member WHERE credit = r.credit ORDER BY position)),
    (SELECT group_concat(name, char(31)) FROM credit_member WHERE credit = r.credit),
    (SELECT group_concat(name, char(31)) FROM (
        SELECT DISTINCT release.name
        FROM track t JOIN medium ON medium.id = t.medium JOIN release ON release.id = medium.release
        WHERE t.recording = r.id))
FROM recording r ORDER BY r.id
"""
SEARCH_INSERT = "INSERT INTO search (rowid, title, artist, album, exact) VALUES (?, ?, ?, ?, ?)"
