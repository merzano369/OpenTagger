# Бази даних

Програма має два файли SQLite:

- **`music.db`** — база музики, зібрана з дампа MusicBrainz. Лише для читання, перебудовується цілком.
- **`app.db`** — дані програми: налаштування, кеш, план змін, журнал, справжні альбоми. Має міграції.

Версію схеми обидві зберігають у `PRAGMA user_version`.

## База музики

```mermaid
erDiagram
    artist ||--o{ credit_member : "бере участь"
    credit ||--|{ credit_member : "складається з"
    credit ||--o{ release_group : "виконавець"
    credit ||--o{ release : "виконавець"
    credit ||--o{ recording : "виконавець"
    credit ||--o{ track : "виконавець"
    primary_type |o--o{ release_group : "основний тип"
    release_group ||--o{ release_group_secondary_type : ""
    secondary_type ||--o{ release_group_secondary_type : ""
    release_group ||--o{ release : "видання"
    release_status |o--o{ release : "статус"
    release ||--o{ medium : "диски"
    medium ||--o{ track : "доріжки"
    recording ||--o{ track : "звучить у"
    recording ||--o{ isrc : ""
    recording ||--o{ recording_redirect : "старі MBID"
    release ||--o{ release_redirect : "старі MBID"

    artist { int id PK; blob gid UK; text name }
    credit { int id PK }
    credit_member { int credit PK,FK; int position PK; int artist FK; text name; text join_phrase }
    primary_type { int id PK; text name UK }
    secondary_type { int id PK; text name UK }
    release_status { int id PK; text name UK }
    release_group { int id PK; blob gid UK; text name; int credit FK; int primary_type FK }
    release_group_secondary_type { int release_group PK,FK; int secondary_type PK,FK }
    release { int id PK; blob gid UK; text name; int credit FK; int release_group FK; int status FK; text comment; int year; int month; int day }
    medium { int id PK; int release FK; int position }
    recording { int id PK; blob gid UK; text name; int credit FK; int length; text comment }
    track { int id PK; int medium FK; int position; int recording FK; text name; int credit FK; int length }
    isrc { text isrc PK; int recording PK,FK }
    recording_redirect { blob gid PK; int recording FK }
    release_redirect { blob gid PK; int release FK }
    source { text dump_time PK; text imported_at }
```

### Нормальні форми

Залежності нижче — повний мінімальний набір для кожної таблиці. У кожній нетривіальній залежності ліва частина є ключем, тому всі таблиці в **НФБК**.

| Таблиця | Ключі | Функціональні залежності |
|---|---|---|
| `artist` | `id`; `gid` | `id → gid, name`; `gid → id` |
| `credit` | `id` | лише тривіальні |
| `credit_member` | `(credit, position)` | `credit, position → artist, name, join_phrase` |
| `primary_type`, `secondary_type`, `release_status` | `id`; `name` | `id → name`; `name → id` |
| `release_group` | `id`; `gid` | `id → gid, name, credit, primary_type`; `gid → id` |
| `release_group_secondary_type` | `(release_group, secondary_type)` | лише тривіальні |
| `release` | `id`; `gid` | `id → gid, name, credit, release_group, status, comment, year, month, day`; `gid → id` |
| `medium` | `id`; `(release, position)` | `id → release, position`; `release, position → id` |
| `recording` | `id`; `gid` | `id → gid, name, credit, length, comment`; `gid → id` |
| `track` | `id`; `(medium, position)` | `id → medium, position, recording, name, credit, length`; `medium, position → id` |
| `isrc` | `(isrc, recording)` | лише тривіальні: один код буває в кількох записів і навпаки |
| `recording_redirect` | `gid` | `gid → recording` |
| `release_redirect` | `gid` | `gid → release` |
| `source` | `dump_time` | `dump_time → imported_at` |

Місця, які можуть здатися порушенням:

- `track.name` і `track.credit` не залежать від `recording`: на різних релізах той самий запис буває підписаний по-різному.
- `track.length` — тривалість на конкретному диску, `recording.length` — самого запису.
- `credit_member.name` — ім'я, як його надруковано на релізі, воно не визначається виконавцем.
- `release.credit` не залежить від `release_group`: видання буває підписане інакше.
- Повного імені складу (`artist_credit.name` у MusicBrainz) тут нема: воно збирається з `credit_member`.

### Відмінності від схеми MusicBrainz

Нема правок, анотацій, зв'язків, мов, штрихкодів і таблиць дат по країнах: реліз зберігає найранішу дату. Доріжки з даними відкинуто. MBID займає 16 байтів.

### Індекси

| Індекс | Навіщо |
|---|---|
| `artist_gid`, `release_group_gid` | потенційні ключі: захист від дублів у дампі |
| `recording_gid`, `release_gid` | потенційні ключі та пошук за MBID з тегів |
| `medium_place` | потенційний ключ і підрахунок дисків релізу |
| `track_place` | потенційний ключ: одна доріжка на місце |
| `track_recording` | релізи, на яких є запис |

Тест `test_every_query_uses_an_index` перевіряє робочі запити через `EXPLAIN QUERY PLAN`. Індекси `artist_gid`, `release_group_gid` і `track_place` запити не прискорюють, вони лише тримають унікальність.

### Пошуковий індекс

`search` — таблиця FTS5 без копії тексту (`content = ''`), `rowid` дорівнює `recording.id`. Це похідна структура, до неї нормальні форми не застосовуються. Колонки:

- `title`, `artist`, `album` — нормалізовані слова;
- `exact` — ціла назва одним словом з префіксом `t` і цілий виконавець з префіксом `a`. Пошук за одним рідкісним словом швидкий навіть тоді, коли назва складається з дуже частих слів.

Нормалізація в `opentagger/matching/normalize.py` одна й та сама для бази та запиту.

### Цілісність

Під час імпорту зовнішні ключі не перевіряються, після нього виконуються `PRAGMA foreign_key_check` та `PRAGMA integrity_check`. Робочу базу замінює лише файл, що пройшов обидві перевірки.
