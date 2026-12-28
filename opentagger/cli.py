"""Ті самі дії, що й у вікні, але з командного рядка."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from contextlib import closing
from dataclasses import asdict

from opentagger import APP_NAME, __version__
from opentagger.core.paths import data_dir
from opentagger.db.app import SettingsStore, connect


def main(argv: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = _parser().parse_args(argv)
    try:
        result: int = args.run(args)
        return result
    except ValueError as error:
        print(f"Помилка: {error}", file=sys.stderr)
        return 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog=APP_NAME.lower(), description="Локальний тегер музики")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    commands = parser.add_subparsers(required=True, metavar="команда")
    settings = commands.add_parser("settings", help="показати або змінити налаштування")
    settings.add_argument("name", nargs="?")
    settings.add_argument("value", nargs="?")
    settings.set_defaults(run=_settings)
    return parser


def _settings(args: argparse.Namespace) -> int:
    with closing(connect(data_dir() / "app.db")) as db:
        store = SettingsStore(db)
        settings = store.load()
        if args.value is not None:
            settings = settings.with_value(args.name, args.value)
            store.save(settings)
        for name, value in asdict(settings).items():
            if args.name in (None, name):
                print(f"{name} = {value}")
    return 0
