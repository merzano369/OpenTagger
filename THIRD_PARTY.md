# Сторонній код і дані

Код Picard і скриптів користувача дослівно не копіювався: поведінку написано заново за описом у [PLAN.md](PLAN.md).

## Входить до інсталятора

| Компонент | Ліцензія | Навіщо |
|---|---|---|
| [Python](https://www.python.org/) | PSF-2.0 | середовище виконання |
| [SQLite](https://sqlite.org/) | суспільне надбання | бази даних і повнотекстовий пошук |
| [PySide6, Qt](https://www.qt.io/qt-for-python) | LGPL-3.0 | інтерфейс |
| [mutagen](https://github.com/quodlibet/mutagen) | GPL-2.0-or-later | теги |
| [RapidFuzz](https://github.com/rapidfuzz/RapidFuzz) | MIT | нечітке порівняння |
| [indexed_bzip2](https://github.com/mxmlnkn/indexed_bzip2) | MIT або Apache-2.0 | паралельне розпакування дампа |
| [httpx](https://github.com/encode/httpx), [httpcore](https://github.com/encode/httpcore) | BSD-3-Clause | мережа |
| [h11](https://github.com/python-hyper/h11), [anyio](https://github.com/agronholm/anyio) | MIT | залежності httpx |
| [idna](https://github.com/kjd/idna) | BSD-3-Clause | залежність httpx |
| [certifi](https://github.com/certifi/python-certifi) | MPL-2.0 | кореневі сертифікати |
| [Chromaprint `fpcalc` 1.6.2](https://github.com/acoustid/chromaprint) | LGPL-2.1-or-later | відбиток звуку, окремий виконуваний файл із бібліотеками FFmpeg (LGPL-2.1-or-later) |
| [PyInstaller](https://pyinstaller.org/) (завантажувач) | GPL-2.0-or-later з винятком для зібраних програм | запуск зібраної програми |

## Дані та сервіси

| Джерело | Умови |
|---|---|
| [MusicBrainz, ядро бази](https://musicbrainz.org/doc/About/Data_License) | CC0 |
| [AcoustID](https://acoustid.org/webservice) | безплатно для некомерційного використання, до 3 запитів на секунду, потрібен власний ключ |
| [Cover Art Archive](https://coverartarchive.org/) | обкладинки належать їхнім правовласникам |
