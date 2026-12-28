"""Ті самі дії, що й у вікні, але з командного рядка."""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from dataclasses import asdict
from pathlib import Path

from opentagger import APP_NAME, __version__
from opentagger.core.control import Cancelled, JobControl
from opentagger.core.service import OpenTagger
from opentagger.db.app import NewerDatabaseError
from opentagger.db.download import DownloadFailed
from opentagger.db.importer import ImportFailed
from opentagger.db.music import MusicDbError, MusicDbInfo
from opentagger.texts import stage_text

_EXPECTED = (
    ValueError, OSError, Cancelled, NewerDatabaseError, DownloadFailed, ImportFailed, MusicDbError,
)  # fmt: skip


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parser().parse_args(argv)
    try:
        with OpenTagger() as app:
            result: int = args.run(app, args)
            return result
    except _EXPECTED as error:
        print(f"Помилка: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Зупинено", file=sys.stderr)
        return 130


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=APP_NAME.lower(), description="Локальний тегер музики")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    commands = parser.add_subparsers(required=True, metavar="команда")

    settings = commands.add_parser("settings", help="показати або змінити налаштування")
    settings.add_argument("name", nargs="?")
    settings.add_argument("value", nargs="?")
    settings.set_defaults(run=_settings)

    db = commands.add_parser("db", help="база музики").add_subparsers(required=True)
    build = db.add_parser("build", help="зібрати базу з уже скачаного mbdump.tar.bz2")
    build.add_argument("dump", type=Path)
    build.set_defaults(run=lambda app, args: _info(app.build_music_db(args.dump, _progress())))
    update = db.add_parser("update", help="завантажити свіжий дамп і перебудувати базу")
    update.set_defaults(run=lambda app, args: _info(app.download_music_db(_progress())))
    info = db.add_parser("info", help="стан бази")
    info.set_defaults(run=lambda app, args: _info(app.music_info()))
    return parser


def _progress() -> JobControl:
    """Прогрес у stderr, не частіше двох разів на секунду."""
    last_stage, last_time = "", 0.0

    def show(stage: str, done: int, total: int) -> None:
        nonlocal last_stage, last_time
        now = time.monotonic()
        if stage == last_stage and now - last_time < 0.5:
            return
        last_stage, last_time = stage, now
        share = f" {done / total:.0%}" if total else ""
        print(f"{stage_text(stage)}{share}", file=sys.stderr)

    return JobControl(show)


def _settings(app: OpenTagger, args: argparse.Namespace) -> int:
    if args.value is not None:
        app.save_settings(app.settings.with_value(args.name, args.value))
    for name, value in asdict(app.settings).items():
        if args.name in (None, name):
            print(f"{name} = {value}")
    return 0


def _info(info: MusicDbInfo) -> int:
    print(f"Дамп від {info.dump_time}, зібрано {info.imported_at}")
    print(f"Записів: {info.recordings}, релізів: {info.releases}, {info.size / 1e9:.2f} ГБ")
    return 0
