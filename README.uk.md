<div align="center">

<img src="packaging/icon.svg" width="112" alt="Іконка OpenTagger">

# OpenTagger

**Наводить лад у музичній бібліотеці: виправляє теги, перейменовує й розкладає файли, відкладає дублікати.<br>Кожну зміну видно заздалегідь, і її можна скасувати.**

[English](README.md) · **Українська**

[![Download](https://img.shields.io/github/v/release/merzano369/OpenTagger?label=download&color=f26a1b)](https://github.com/merzano369/OpenTagger/releases/latest)
[![Tests](https://github.com/merzano369/OpenTagger/actions/workflows/ci.yml/badge.svg)](https://github.com/merzano369/OpenTagger/actions/workflows/ci.yml)
[![Installer](https://github.com/merzano369/OpenTagger/actions/workflows/build.yml/badge.svg)](https://github.com/merzano369/OpenTagger/actions/workflows/build.yml)
[![License: GPL v3](https://img.shields.io/badge/license-GPL--3.0--or--later-blue)](LICENSE)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/main-dark.png">
  <img src="docs/screenshots/main-light.png" alt="Головне вікно: список файлів зі статусом, старим і новим шляхом">
</picture>

<sub>Для кожного файлу видно статус, теперішній і новий шлях. Панель праворуч допомагає із сумнівними треками.</sub>

</div>

## Що вона робить

OpenTagger — безплатна програма для Windows з відкритим кодом, розрахована на великі змішані папки з музикою. Вона звіряє файли з копією бази [MusicBrainz](https://musicbrainz.org/), що лежить на вашому комп'ютері.

- **Виправляє теги**: назву, виконавця, альбом, номер треку, рік і обкладинку.
- **Перейменовує й розкладає файли** за вибраним шаблоном, наприклад `Виконавець/Альбом/01 - Назва`.
- **Знаходить дублікати**, лишає найякіснішу копію, а решту переносить в окрему папку.
- **Збирає сингли** та одиночні треки з альбомів у папку `Singles`. Коли з'являється решта альбому, повертає їх назад.
- **Перевіряє сумнівні треки за звуком** через [AcoustID](https://acoustid.org/) (за бажанням, потрібен безплатний ключ).
- **Може брати жанр** із назв папок.

Формати: FLAC, MP3, M4A, OGG, OPUS.

## Файли в безпеці

- До натискання «Застосувати» нічого не змінюється.
- Сумнівні треки програма не чіпає, доки ви не вирішите.
- Теги, обкладинки, імена й папки можна повернути навіть після перезапуску.
- Дублікати переїжджають, а не видаляються.
- Якщо комп'ютер вимкнувся посеред роботи, програма запропонує довести справу до кінця або все повернути.

Програма ще нова, тож спершу спробуйте її на **копії** бібліотеки.

## Переваги й недоліки

| 👍 Переваги | 👎 Недоліки |
|---|---|
| Локальна база: не треба чекати на сервер для кожного треку | База займає близько 13 ГБ, а на час збірки потрібно ще більше місця |
| Увесь список змін видно до того, як зміниться хоч один файл | Інтерфейс лише українською |
| Операцію можна скасувати цілком, навіть після перезапуску | Новий проєкт, ще не перевірений на багатьох справжніх бібліотеках |
| Знаходить дублікати й лишає найкращу копію | Лише п'ять форматів |
| Коли не впевнена, питає вас | Нема ручного редактора тегів: ви вибираєте зі знайдених варіантів |
| Безплатна, з відкритим кодом, має вікно й командний рядок | Інсталятор не підписаний, тож Windows може показати попередження |

## Порівняння з іншими

| | OpenTagger | [MusicBrainz Picard](https://picard.musicbrainz.org/) | [beets](https://beets.io/) | [Mp3tag](https://www.mp3tag.de/en/) |
|---|---|---|---|---|
| **Для чого найкраща** | Навести лад у великій змішаній бібліотеці | Ретельно тегувати альбом за альбомом | Для тих, хто любить командний рядок | Редагувати теги вручну |
| **Інтерфейс** | Вікно й командний рядок | Вікно | Командний рядок | Вікно |
| **Пошук у MusicBrainz** | Локальна база | Онлайн, [близько 1 запиту на секунду](https://musicbrainz.org/doc/MusicBrainz_API/Rate_Limiting) | Онлайн, [типово 1 запит на секунду](https://beets.readthedocs.io/en/stable/plugins/musicbrainz.html) | Онлайн |
| **Скасування збережених змін** | Так, навіть після перезапуску | Вбудованого не знайдено | Вбудованого не знайдено | Так, але [не після перезапуску](https://community.mp3tag.de/t/where-is-undo-data-stored/69239) |
| **Дублікати** | Лишає найкращу копію, решту переносить | [Не призначена для цього](https://picard-docs.musicbrainz.org/en/v3.0/about_picard/introduction.html) | [Плагін](https://beets.readthedocs.io/en/stable/plugins/duplicates.html) | Окремого засобу не знайдено |
| **Розпізнавання за звуком** | Так, із безплатним ключем | Так | [Плагін](https://beets.readthedocs.io/en/stable/plugins/chroma.html) | Не вбудоване |
| **Місце для даних** | Близько 13 ГБ | Мало | Мало | Мало |
| **Зрілість** | Нова | Перевірена часом | Перевірена часом | Перевірена часом |

<sub>За офіційною документацією та форумами користувачів, грудень 2026. Помітили помилку? Напишіть в Issues.</sub>

**Краще взяти іншу програму, якщо** ви хочете редагувати теги вручну (Mp3tag), вам важливе точне видання кожного альбому (Picard) або потрібно багато плагінів і скриптів (beets).

## Швидкість

Заміри на Ryzen 5 5600G з диском NVMe:

| Робота | Результат |
|---|---|
| Сканування 1 000 треків | 4 секунди |
| Сканування 100 000 треків (синтетичні дані) | 4 хв 21 с |
| Пошук у повній базі на 41,6 млн записів | 95% пошуків швидші за 10 мс |
| Збірка бази (один раз) | 45 хвилин |

Тестові файли були майже без звуку, тому застосування змін до справжньої музики триває довше. Усі цифри — у [BENCHMARKS.md](BENCHMARKS.md).

## Встановлення

Потрібна 64-бітна Windows і близько 32 ГБ вільного місця на перше налаштування: 8 ГБ на завантаження й 24 ГБ на збірку. Готова база займає близько 13 ГБ.

1. Завантажте `OpenTagger-…-setup.exe` з [останнього випуску](https://github.com/merzano369/OpenTagger/releases/latest).
2. Запустіть інсталятор. Якщо з'явиться SmartScreen, натисніть «Докладніше» → «Виконати в будь-якому разі».

<details>
<summary><b>Запуск із вихідного коду</b> (Python 3.11 або новіший)</summary>

```
git clone https://github.com/merzano369/OpenTagger.git
cd OpenTagger
pip install .
opentagger-gui
```

Для перевірки за звуком покладіть `fpcalc` ([Chromaprint](https://acoustid.org/chromaprint)) у `PATH`. В інсталяторі він уже є.

</details>

## Перші кроки

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/welcome-dark.png">
  <img align="right" width="380" src="docs/screenshots/welcome-light.png" alt="Вікно вітання з п'ятьма кроками">
</picture>

1. **Зберіть базу.** Програма завантажить дані MusicBrainz і підготує їх. Це робиться один раз, завантаження можна призупинити.
2. **Перетягніть папку з музикою** у вікно.
3. **Перегляньте список.** Для сумнівних треків виберіть праворуч правильний варіант або лишіть файл як є.
4. **Натисніть «Застосувати».**
5. **Передумали?** Натисніть «Скасувати останнє».

<br clear="right">

### Багато неправильних тегів?

Додайте в налаштуваннях безплатний [ключ AcoustID](https://acoustid.org/new-application) і ввімкніть «Не довіряти наявним тегам». Програма перевірить за звуком усі треки. AcoustID дозволяє 3 запити на секунду, тому 10 000 треків уперше перевіряються близько години.

<details>
<summary><b>Вікна налаштувань і бази</b></summary>
<br>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/settings-dark.png">
  <img src="docs/screenshots/settings-light.png" alt="Вікно налаштувань">
</picture>

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/setup-dark.png">
  <img src="docs/screenshots/setup-light.png" alt="Вікно бази музики">
</picture>

</details>

<details>
<summary><b>Командний рядок</b></summary>
<br>

У встановленій версії це `opentagger-cli.exe`.

```
opentagger db build mbdump.tar.bz2     зібрати базу з готового файлу
opentagger db update                   завантажити свіжий дамп і зібрати базу
opentagger scan "D:\Музика"            скласти план, нічого не змінюючи
opentagger preview --filter doubt      показати сумнівні треки
opentagger candidates 15               кандидати для рядка 15
opentagger candidates 15 --search "виконавець назва"
opentagger choose 15 2                 прийняти кандидата 2
opentagger keep 15                     лишити файл як є
opentagger apply                       застосувати план
opentagger history                     список операцій
opentagger undo                        скасувати останню операцію (або undo НОМЕР)
opentagger recover                     довести до кінця операцію, що обірвалася
opentagger settings                    показати або змінити налаштування
```

Дані програми лежать у папці, яку можна змінити змінною `OPENTAGGER_HOME`.

</details>

## Для розробників

```
pip install -e .[dev,build]
ruff check . && mypy && pytest
```

- [PLAN.md](PLAN.md) — вимоги; [DECISIONS.md](DECISIONS.md) — рішення та список неперевіреного.
- [docs/database.md](docs/database.md) — схеми обох баз.
- [BENCHMARKS.md](BENCHMARKS.md) — заміри, їх можна повторити з папки `benchmarks/`.
- Новий крок обробки — це клас із методом `run` і рядок у `OpenTagger._pipeline`. Приклад є в `tests/test_extension.py`.
- Іконка: `packaging/icon.svg`, після зміни запустіть `python packaging/make_icon.py`.
- Інсталятор: `python packaging/fetch_fpcalc.py`, `pyinstaller packaging/opentagger.spec`, далі Inno Setup із `packaging/installer.iss`.

## Ліцензія

GPL-3.0-or-later. Сторонні компоненти перелічено в [THIRD_PARTY.md](THIRD_PARTY.md).
