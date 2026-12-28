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
from opentagger.core.models import Candidate, PlannedChange
from opentagger.core.service import OpenTagger
from opentagger.db.app import NewerDatabaseError
from opentagger.db.download import DownloadFailed
from opentagger.db.importer import ImportFailed
from opentagger.db.music import MusicDbError, MusicDbInfo
from opentagger.db.plan import FILTERS
from opentagger.files.apply import Report
from opentagger.texts import (
    FILTER_NAMES,
    OPERATIONS,
    STATUSES,
    candidate_text,
    explain,
    relative_text,
    stage_text,
    tag_changes,
)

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

    scan = commands.add_parser("scan", help="скласти план змін (файли не змінюються)")
    scan.add_argument("folder", type=Path)
    scan.set_defaults(run=_scan)
    preview = commands.add_parser("preview", help="показати план: було → стане")
    preview.add_argument("--filter", choices=FILTERS, default="all")
    preview.set_defaults(run=_preview)
    show = commands.add_parser("candidates", help="кандидати для рядка плану")
    show.add_argument("row", type=int)
    show.add_argument("--search", metavar="СЛОВА", help="шукати вручну")
    show.set_defaults(run=_candidates)
    choose = commands.add_parser("choose", help="прийняти кандидата для рядка плану")
    choose.add_argument("row", type=int)
    choose.add_argument("number", type=int, help="номер зі списку candidates")
    choose.add_argument("--search", metavar="СЛОВА", help="ті самі слова, що й для candidates")
    choose.set_defaults(run=_choose)
    keep = commands.add_parser("keep", help="лишити файл як є")
    keep.add_argument("row", type=int)
    keep.set_defaults(run=lambda app, args: _summary(app, app.keep(args.row, _progress())))
    apply = commands.add_parser("apply", help="застосувати план")
    apply.set_defaults(run=lambda app, args: _report(app.apply(_progress())))
    undo = commands.add_parser("undo", help="скасувати останню або вибрану операцію")
    undo.add_argument("operation", type=int, nargs="?")
    undo.set_defaults(run=lambda app, args: _report(app.undo(_progress(), args.operation)))
    history = commands.add_parser("history", help="список операцій")
    history.set_defaults(run=_history)
    recover = commands.add_parser("recover", help="довести до кінця операцію, що обірвалася")
    recover.set_defaults(run=lambda app, args: _report(app.resume(_progress())))
    return parser


def _scan(app: OpenTagger, args: argparse.Namespace) -> int:
    control = _progress()
    app.scan(args.folder, control)
    for warning in control.warnings:
        print(f"Увага: {warning}", file=sys.stderr)
    return _summary(app)


def _summary(app: OpenTagger, _: None = None) -> int:
    print(", ".join(f"{FILTER_NAMES[name]}: {app.plan.count(name)}" for name in FILTERS))
    return 0


def _preview(app: OpenTagger, args: argparse.Namespace) -> int:
    root = app.plan.root
    if root is None:
        raise ValueError("Плану ще нема: спершу запустіть scan")
    ids = app.plan.ids(args.filter)
    for start in range(0, len(ids), 500):
        for item in app.plan.get(ids[start : start + 500]):
            _print_item(item, root)
    return 0


def _print_item(item: PlannedChange, root: Path) -> None:
    print(f"[{item.id}] {STATUSES[item.status]}: {item.track.path.relative_to(root)}")
    if explanation := explain(item):
        print(f"    {explanation}")
    if not item.has_changes:
        return
    if item.moves and item.target:
        print(f"    → {relative_text(item.target, root)}")
    for field, old, new in tag_changes(item):
        print(f"    {field}: {old or '—'} → {new or '—'}")


def _listed(app: OpenTagger, args: argparse.Namespace) -> Sequence[Candidate]:
    if args.search:
        return app.search(args.search)
    items = app.plan.get([args.row])
    return items[0].match.candidates if items else ()


def _candidates(app: OpenTagger, args: argparse.Namespace) -> int:
    for number, candidate in enumerate(_listed(app, args), start=1):
        print(f"{number}. {candidate_text(candidate)}")
    return 0


def _choose(app: OpenTagger, args: argparse.Namespace) -> int:
    listed = _listed(app, args)
    if not 1 <= args.number <= len(listed):
        raise ValueError(f"Нема кандидата {args.number}")
    app.choose(args.row, listed[args.number - 1], _progress())
    return _summary(app)


def _history(app: OpenTagger, args: argparse.Namespace) -> int:
    for o in app.history():
        print(f"{o.id}. {o.started_at} {OPERATIONS[o.state]}, змін: {o.done}, {o.root}")
    return 0


def _report(report: Report) -> int:
    print(f"Операція {report.operation}: змін {report.done}, помилок {len(report.errors)}")
    for path, error in report.errors:
        print(f"  {path}: {error}")
    return 1 if report.errors else 0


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
