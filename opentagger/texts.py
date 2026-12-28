"""Усі тексти, які бачить користувач. Для перекладу досить замінити цей файл."""

from __future__ import annotations

from pathlib import Path

from opentagger.core.models import Action, Candidate, PlannedChange, Problem, Reason, Status
from opentagger.core.settings import GenreMode, Theme
from opentagger.db.journal import OperationState

STAGES = {
    "download": "Завантаження",
    "download:retry": "З'єднання обірвалося, пробую ще раз",
    "checksum": "Перевірка контрольної суми",
    "table": "Імпорт",
    "dates": "Дати релізів",
    "indexes": "Індекси",
    "search": "Пошуковий індекс",
    "optimize": "Упорядкування індексу",
    "check": "Перевірка бази",
    "scan": "Читання тегів",
    "recognize": "Розпізнавання",
    "genre": "Жанри",
    "verify": "Перевірка за звуком",
    "duplicates": "Дублікати",
    "singles": "Singles",
    "naming": "Нові імена",
    "covers": "Обкладинки",
    "apply": "Застосування",
    "apply:retry": "Завершення",
}

FIELDS = {
    "title": "назва",
    "artist": "виконавець",
    "album": "альбом",
    "albumartist": "виконавець альбому",
    "track": "номер",
    "disc": "диск",
    "date": "дата",
    "genre": "жанр",
    "recording_id": "MBID запису",
    "release_id": "MBID релізу",
    "isrc": "ISRC",
}

STATUSES = {
    Status.SURE: "впевнено",
    Status.DOUBT: "сумнівно",
    Status.MISSING: "не знайдено",
    Status.KEPT: "лишено як є",
}

REASONS = {
    Reason.NO_CANDIDATES: "у базі нема схожих треків",
    Reason.LOW_SCORE: "замала схожість",
    Reason.TITLE_ONLY: "відома лише назва, а виконавець — ні",
    Reason.WEAK_ARTIST: "виконавець не збігається",
    Reason.WEAK_TITLE: "назва не збігається",
    Reason.DURATION: "тривалість відрізняється",
    Reason.NO_DURATION: "тривалість невідома",
    Reason.VERSION: "інша версія (live, remix, acoustic…)",
    Reason.ALBUM: "альбом не збігається",
    Reason.CLOSE_RIVAL: "є інший такий самий схожий трек",
    Reason.MBID_CONFLICT: "MBID у тегах вказує на інший запис",
    Reason.FILE_NAME: "назва файлу вказує на іншу пісню",
    Reason.SOUND_CONFIRMED: "підтверджено за звуком",
    Reason.SOUND_CONFLICT: "звук суперечить тегам",
    Reason.SOUND_UNKNOWN: "звуку нема в AcoustID",
    Reason.CHOSEN_BY_USER: "вибрано вручну",
}

PROBLEMS = {
    Problem.UNREADABLE: "файл не читається",
    Problem.TARGET_TAKEN: "таке ім'я вже зайняте",
}


def stage_text(stage: str) -> str:
    """Назва етапу; уточнення після двокрапки лишається як є."""
    if stage in STAGES:
        return STAGES[stage]
    name, _, detail = stage.partition(":")
    label = STAGES.get(name, name)
    return f"{label}: {detail}" if detail else label


FILTER_NAMES = {
    "all": "усі",
    "sure": "впевнені",
    "doubt": "сумнівні",
    "missing": "не знайдені",
    "duplicates": "дублікати",
    "singles": "Singles",
    "problems": "конфлікти",
    "changed": "буде змінено",
}

OPERATIONS = {
    OperationState.APPLYING: "обірвалася",
    OperationState.APPLIED: "застосовано",
    OperationState.UNDOING: "скасування обірвалося",
    OperationState.UNDONE: "скасовано",
}


def explain(item: PlannedChange) -> str:
    """Чому рядок саме такий: конфлікт, дублікат або причини статусу."""
    parts = []
    if item.problem:
        parts.append(PROBLEMS[item.problem])
        if item.track.error:
            parts.append(item.track.error)
    if item.action is Action.DUPLICATE:
        parts.append("зайва копія")
    parts += [REASONS[reason] for reason in item.match.reasons]
    return "; ".join(parts)


def tag_changes(item: PlannedChange) -> list[tuple[str, str, str]]:
    """Поля, що зміняться: (назва поля, було, стане)."""
    old, new = item.track.tags, item.tags
    changes = [
        (label, str(getattr(old, name) or ""), str(getattr(new, name) or ""))
        for name, label in FIELDS.items()
        if getattr(old, name) != getattr(new, name)
    ]
    if item.cover:
        changes.append(("обкладинка", "є" if item.track.cover_hash else "", "нова"))
    return changes


def candidate_text(c: Candidate) -> str:
    """Кандидат одним рядком."""
    minutes, seconds = divmod(round(c.length), 60)
    kinds = ", ".join(filter(None, (c.primary_type, *c.secondary_types, c.release_comment)))
    place = f"{c.disc}-{c.track}" if c.disc_count > 1 else str(c.track)
    comment = f" [{c.recording_comment}]" if c.recording_comment else ""
    return (
        f"{c.artist} — {c.title}{comment} · {c.album} ({c.date[:4] or '?'}; {kinds}) №{place}"
        f" · {minutes}:{seconds:02} · {c.score:.0f}"
    )


def relative_text(path: Path, root: Path) -> str:
    """Шлях відносно бібліотеки; для папки дублікатів — разом із її назвою."""
    if path.is_relative_to(root):
        return str(path.relative_to(root))
    return str(path.relative_to(root.parent)) if path.is_relative_to(root.parent) else str(path)


UI = {
    "drop": "Перетягніть сюди папку з музикою",
    "choose_folder": "Вибрати папку…",
    "rescan": "Сканувати знову",
    "settings": "Налаштування",
    "history": "Історія",
    "database": "База музики",
    "help": "Довідка",
    "status": "Статус",
    "before": "Було",
    "after": "Стане",
    "tags": "Теги",
    "why": "Пояснення",
    "no_changes": "без змін",
    "apply": "Застосувати",
    "undo_last": "Скасувати останнє",
    "stop": "Зупинити",
    "pause": "Пауза",
    "resume": "Продовжити",
    "ready": "Готово",
    "stopped": "Зупинено",
    "empty": "Виберіть рядок, щоб побачити зміни й кандидатів",
    "changes": "Зміни в тегах",
    "field": "Поле",
    "candidates": "Кандидати",
    "search_hint": "Ручний пошук: назва, виконавець, альбом",
    "search": "Знайти",
    "nothing_found": "Нічого не знайдено",
    "accept": "Прийняти кандидата",
    "keep": "Лишити як є",
    "will_change": "Буде змінено файлів: {count}",
    "apply_question": "Змінити файлів: {count}? Операцію можна буде скасувати.",
    "undo_question": "Скасувати операцію від {when}? Змінених файлів: {count}.",
    "report": "Змінено файлів: {done}.",
    "report_undo": "Повернуто файлів: {done}.",
    "report_errors": "Не вдалося: {count}",
    "interrupted": "Попередня операція від {when} обірвалася.\nФайли цілі. Що зробити?",
    "finish_it": "Довести до кінця",
    "undo_it": "Скасувати",
    "later": "Пізніше",
    "error": "Помилка",
    "history_undo": "Скасувати вибрану",
    "close": "Закрити",
    "operation": "Операція",
    "files": "Файлів",
    "folder": "Папка",
    "no_acoustid": "Перевірка за звуком вимкнена: ключ AcoustID не введено",
    "distrust": "Теги не перевірено за звуком. {problem}",
    "no_fpcalc": "Перевірка за звуком вимкнена: не знайдено програму fpcalc",
}

WELCOME = {
    "title": "Вітаємо в OpenTagger",
    "intro": "<h2 style='margin: 0'>Вітаємо в OpenTagger</h2>Програма впорядковує музику на вашому"
    " комп'ютері: виправляє назви, виконавців та альбоми, додає обкладинки, прибирає дублікати"
    " й розкладає файли по папках.",
    "safety": "<b>Ваші файли в безпеці.</b> Без кнопки «Застосувати» нічого не змінюється, а кожну"
    " операцію можна скасувати. Дублікати не видаляються, а переїжджають в окрему папку поруч"
    " із бібліотекою. Уперше спробуйте на копії папки з музикою.",
    "to_database": "Далі: база музики",
    "close": "Зрозуміло",
}

WELCOME_STEPS = (
    (
        "Підготуйте базу музики",
        "Це довідник MusicBrainz, з яким програма звіряє треки. Його збирають один раз,"
        " далі він працює без інтернету.",
    ),
    (
        "Виберіть папку з музикою",
        "Перетягніть її у вікно. Програма прочитає файли й покаже список змін: як було і як стане.",
    ),
    (
        "Перегляньте сумнівні треки",
        "«Впевнені» готові до змін. Для «Сумнівних» виберіть праворуч правильний варіант"
        " або лишіть файл як є. Без вашого рішення програма їх не чіпає.",
    ),
    (
        "Натисніть «Застосувати»",
        "Файли отримають нові теги, імена й папки. Передумали — натисніть «Скасувати останнє»"
        " або відкрийте «Історію».",
    ),
    (
        "За бажанням увімкніть перевірку за звуком",
        "Введіть безплатний ключ AcoustID у налаштуваннях, і програма впізнаватиме сумнівні"
        " треки за самим звуком.",
    ),
)

SETUP = {
    "title": "База музики",
    "intro": "Для роботи потрібна локальна база MusicBrainz. Її можна завантажити зараз або"
    " зібрати з уже скачаного файлу mbdump.tar.bz2.\nНа час збірки потрібно близько 32 ГБ,"
    " готова база займе близько 13 ГБ.\nЯкщо база вже зібрана, натисніть «Змінити…»"
    " й виберіть папку з файлом music.db.",
    "place": "Місце для бази",
    "browse": "Змінити…",
    "free": "Вільно: {free:.1f} ГБ",
    "current": "Зараз: дамп від {date}, записів {recordings}, розмір {size:.2f} ГБ",
    "none": "Бази ще нема",
    "download": "Завантажити й зібрати",
    "update": "Оновити базу",
    "from_file": "Взяти готовий файл…",
    "done": "Базу зібрано: записів {recordings}, розмір {size:.2f} ГБ",
    "cancelled": "Зупинено. Завантажену частину збережено, її можна докачати.",
    "file_filter": "Дамп MusicBrainz (*.tar.bz2)",
}

SETTINGS = {
    "title": "Налаштування",
    "library": "Бібліотека",
    "names": "Імена",
    "recognition": "Розпізнавання",
    "program": "Програма",
    "genre_mode": "Жанр з папки",
    "duplicates": "Прибирати дублікати",
    "single_releases": "Сингли — в одну папку Singles",
    "lonely_tracks": "Одиночні треки з альбомів — теж у Singles",
    "lonely_threshold": "Скільки треків альбому ще вважати одиночними",
    "split_singles": "Ділити Singles на «Сингли» та «Окремі треки з альбомів»",
    "covers": "Додавати обкладинки",
    "covers_replace": "Замінювати наявні обкладинки",
    "cover_size": "Розмір обкладинки, пікселів",
    "template": "Шаблон для альбомів",
    "singles_template": "Шаблон для Singles",
    "presets": "Готові шаблони",
    "fields": "Поля: {names}. Номер із нулем: {{track:02}}",
    "example": "Приклад: {name}",
    "sure_score": "«Впевнено» від",
    "missing_score": "«Не знайдено» нижче",
    "rival_margin": "Відрив від другого кандидата",
    "duration_tolerance": "Допустима різниця тривалості, с",
    "acoustid_key": "Ключ AcoustID",
    "distrust_tags": "Не довіряти наявним тегам: перевіряти за звуком усі треки",
    "distrust_warning": "Без ключа AcoustID звук не перевіряється: програма звірятиме теги лише"
    " з базою та назвою файлу.",
    "acoustid_link": '<a href="https://acoustid.org/new-application">Отримати ключ</a>',
    "music_db": "Файл бази музики",
    "workers": "Кількість потоків",
    "slow_disk": "Повільний диск (HDD або флешка)",
    "theme": "Тема",
}

GENRE_MODES = {
    GenreMode.OFF: "Не чіпати жанр",
    GenreMode.SUBFOLDERS: "Назва папки верхнього рівня",
    GenreMode.SELECTED: "Назва вибраної папки",
}

THEMES = {Theme.SYSTEM: "Як у системі", Theme.LIGHT: "Світла", Theme.DARK: "Темна"}
