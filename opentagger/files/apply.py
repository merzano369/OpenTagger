"""Застосування плану, скасування та відновлення після збою."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, fields
from pathlib import Path

from opentagger.core.control import Cancelled, JobControl
from opentagger.core.models import Action, PlannedChange, Tags, is_move
from opentagger.db.journal import Change, ChangeState, Journal, OperationState, Placement
from opentagger.db.managed import ManagedFiles
from opentagger.db.plan import PlanStore
from opentagger.files.operations import move, occupied, rewrite, temp_path, two_names
from opentagger.files.paths import exists, free_path, io_path
from opentagger.library.scan import duplicates_dir
from opentagger.library.tags import (
    TagError,
    cover_hash,
    read_tags,
    read_track,
    restore_snapshot,
    take_snapshot,
    write_tags,
)

_CHUNK = 50
_SERVICE_FILES = re.compile(
    r"^((cover|folder|front|albumart\w*)\.(jpe?g|png)|thumbs\.db|desktop\.ini|\.ds_store)$",
    re.IGNORECASE,
)


class ApplyError(Exception):
    """Один файл не можна змінити безпечно; решта продовжується."""


class TargetTaken(Exception):
    """Місце зайняте. Можливо, його звільнить інша зміна цієї ж операції."""


_EXPECTED = (ApplyError, TagError, OSError)


@dataclass(frozen=True, slots=True)
class Report:
    """Підсумок застосування або скасування."""

    operation: int
    done: int
    errors: list[tuple[Path, str]]


class Applier:
    """Змінює файли по одному. Намір спершу записується в журнал."""

    def __init__(self, journal: Journal, managed: ManagedFiles) -> None:
        self._journal = journal
        self._managed = managed

    # Застосування

    def apply(self, root: Path, plan: PlanStore, control: JobControl) -> Report:
        """Виконати план. Зупинка лишає вже зроблене, його можна скасувати."""
        operation = self._journal.start(root)
        self._finish_plan(operation, plan, control)
        return self._complete(operation, root)

    def _finish_plan(self, operation: int, plan: PlanStore, control: JobControl) -> None:
        """Виконати все, чого операція ще не торкалася, і те, що чекає на звільнення місця."""
        ids = plan.ids("changed")
        begun = self._journal.sources(operation)
        duplicates = set(plan.ids("duplicates"))
        # Дублікати звільняють імена, на які чекають файли, що лишаються.
        ids.sort(key=lambda item_id: item_id not in duplicates)
        done = 0
        try:
            for chunk in _chunks(ids):
                control.step("apply", done, len(ids))
                items = plan.get(chunk)
                self._run(operation, self._prepare([i for i in items if i.track.path not in begun]))
                done += len(chunk)
            self._retry(operation, _perform, control, ChangeState.PENDING)
        except Cancelled:
            self._journal.drop_pending(operation)

    def _prepare(self, items: list[PlannedChange]) -> list[Change]:
        """Наміри разом зі старими тегами та місцями файлів."""
        known = self._managed.get(item.track.path for item in items)
        changes = []
        for item in items:
            path = item.track.path
            change = Change(
                source=path,
                target=item.target or path,
                before=Placement(path in known, known.get(path)),
                after=Placement(item.action is not Action.DUPLICATE, item.origin),
            )
            try:
                _remember_tags(change, item)
            except _EXPECTED as error:
                change.state, change.error = ChangeState.FAILED, str(error)
            changes.append(change)
        return changes

    def _run(self, operation: int, changes: list[Change]) -> None:
        self._journal.add(operation, changes)
        self._execute([c for c in changes if c.state is ChangeState.PENDING], _perform)

    def _execute(self, changes: list[Change], action: Callable[[Change], None]) -> int:
        """Виконати пакет; повертає, скільки змін завершено. Решта чекає на звільнення місця."""
        settled = []
        try:
            for change in changes:
                try:
                    action(change)
                except TargetTaken:
                    continue
                except _EXPECTED as error:
                    _fail(change, action, str(error) or type(error).__name__)
                settled.append(change)
        finally:
            self._journal.settle(settled)
        return len(settled)

    def _retry(
        self,
        operation: int,
        action: Callable[[Change], None],
        control: JobControl,
        *states: ChangeState,
    ) -> None:
        """Повторювати зміни, що чекають на звільнення місця, поки є поступ."""
        newest_first = action is _revert
        progress = True
        while progress:
            progress = False
            for changes in self._journal.changes(operation, *states, newest_first=newest_first):
                control.step("apply:retry")
                todo = [c for c in changes if not c.error]
                progress |= bool(self._execute(todo, action))
        for changes in self._journal.changes(operation, *states):
            stuck = [c for c in changes if not c.error]
            for change in stuck:
                _fail(change, action, "місце вже зайняте іншим файлом")
            self._journal.settle(stuck)

    def _complete(self, operation: int, root: Path) -> Report:
        self._clean_folders(operation, root)
        errors = self._journal.errors(operation, ChangeState.FAILED)
        done = self._journal.count(operation, ChangeState.DONE)
        self._journal.finish(operation)
        return Report(operation, done, errors)

    def _clean_folders(self, operation: int, root: Path) -> None:
        """Прибрати папки, де після перенесення не лишилося нічого, крім службових файлів."""
        target = duplicates_dir(root)
        folders = self._journal.folders(operation, "source", ChangeState.DONE)
        for folder in _deepest_first(folders, root):
            entries = _entries(folder)
            if entries is None or not all(
                entry.is_file() and _SERVICE_FILES.match(entry.name) for entry in entries
            ):
                continue
            moves = [
                Change(folder / e.name, free_path(target / folder.relative_to(root) / e.name))
                for e in entries
            ]
            self._run(operation, moves)
            _remove_if_empty(folder)

    # Скасування

    def undo(self, operation: int, root: Path, control: JobControl) -> Report:
        """Повернути теги, імена й розташування, від останньої зміни до першої."""
        self._journal.set_state(operation, OperationState.UNDOING)
        states = (ChangeState.DONE, ChangeState.PENDING)
        self._journal.clear_errors(operation, *states)
        stopped = False
        try:
            self._retry(operation, _revert, control, *states)
        except Cancelled:
            stopped = True
        folders = self._journal.folders(operation, "target", ChangeState.UNDONE)
        for top in (root, duplicates_dir(root)):
            for folder in _deepest_first(folders, top):
                _remove_if_empty(folder)
        _remove_if_empty(duplicates_dir(root))
        errors = self._journal.errors(operation, *states)
        complete = not errors and not stopped
        self._journal.set_state(
            operation, OperationState.UNDONE if complete else OperationState.APPLIED
        )
        done = self._journal.count(operation, ChangeState.UNDONE)
        return Report(operation, done, errors)

    # Відновлення

    def resume(self, operation: int, root: Path, plan: PlanStore, control: JobControl) -> Report:
        """Довести до кінця застосування, яке обірвалося. План після збою лишився в базі."""
        for changes in self._journal.changes(operation, ChangeState.PENDING):
            for change in changes:
                io_path(temp_path(change.source)).unlink(missing_ok=True)
        self._finish_plan(operation, plan, control)
        return self._complete(operation, root)


def _remember_tags(change: Change, item: PlannedChange) -> None:
    """Файл, змінений після сканування, не чіпається: план для нього вже застарів."""
    track = item.track
    stat = io_path(track.path).stat()
    if (stat.st_size, stat.st_mtime_ns) != (track.size, track.mtime_ns):
        raise ApplyError("файл змінився після сканування")
    if item.tags != track.tags or item.cover:
        change.old = take_snapshot(io_path(track.path))
        change.new, change.cover = item.tags, item.cover


def _fail(change: Change, action: Callable[[Change], None], error: str) -> None:
    """Невдале скасування лишає стан зміни, щоб його можна було повторити."""
    change.error = error
    if action is _perform:
        change.state = ChangeState.FAILED


def _perform(change: Change) -> None:
    """Застосувати зміну. Повторний виклик після збою нічого не псує."""
    source, target = change.source, change.target
    if exists(source):
        if occupied(target, source):
            raise TargetTaken
        if change.new is not None:
            change.new = _write(source, change.new, change.cover)
        if is_move(source, target):
            move(source, target)
    elif not exists(target):
        raise ApplyError("файл зник")
    # Інакше перенесення вже відбулося перед збоєм, а теги пишуться ще до нього.
    change.state = ChangeState.DONE


def _write(path: Path, new: Tags, cover_file: str) -> Tags:
    """Записати й перечитати. Повертає теги, які справді опинилися у файлі."""
    before = read_track(io_path(path))
    cover = Path(cover_file).read_bytes() if cover_file else None
    if before.tags == new and (cover is None or before.cover_hash == cover_hash(cover)):
        return before.tags

    def change(temp: Path) -> None:
        write_tags(temp, new, cover)
        after = read_track(temp)
        # Незмінені поля ID3v2.3 може записати інакше: кілька жанрів — одним рядком.
        wrong = _differs(before.tags, new) & _differs(after.tags, new)
        if after.error or wrong:
            raise ApplyError(
                f"після запису теги не збіглися: {after.error or ', '.join(sorted(wrong))}"
            )
        if abs(after.duration - before.duration) > 0.5:
            raise ApplyError("після запису змінилася тривалість")
        if cover is not None and after.cover_hash != cover_hash(cover):
            raise ApplyError("після запису обкладинка не збіглася")

    rewrite(path, change)
    return read_tags(io_path(path))


def _differs(one: Tags, two: Tags) -> set[str]:
    return {f.name for f in fields(Tags) if getattr(one, f.name) != getattr(two, f.name)}


def _revert(change: Change) -> None:
    """Повернути файл, як було."""
    source, target = change.source, change.target
    interrupted = change.state is ChangeState.PENDING
    if interrupted:
        io_path(temp_path(source)).unlink(missing_ok=True)
        if two_names(source, target):
            io_path(target).unlink()
    moved = exists(target) and not (interrupted and exists(source) and source != target)
    here = target if moved else source
    if not exists(here):
        raise ApplyError("файл зник")
    if not interrupted and not moved:
        if change.old is None or take_snapshot(io_path(source)) == change.old:
            # Скасування обірвалося одразу після перенесення: файл уже такий, як був.
            change.state = ChangeState.UNDONE
            return
        raise ApplyError("файл перенесено після операції")
    if occupied(source, here):
        raise TargetTaken
    if change.old is not None:
        old = change.old
        current = take_snapshot(io_path(here))
        if current != old:
            if not interrupted and change.new and read_tags(io_path(here)) != change.new:
                raise ApplyError("теги змінено після операції")
            rewrite(here, lambda temp: restore_snapshot(temp, old))
    if is_move(here, source):
        move(here, source)
    change.state = ChangeState.UNDONE


def _chunks(ids: list[int]) -> Iterator[tuple[int, ...]]:
    for start in range(0, len(ids), _CHUNK):
        yield tuple(ids[start : start + _CHUNK])


def _deepest_first(folders: Iterable[Path], top: Path) -> list[Path]:
    """Папки разом із батьківськими всередині `top`, без нього самого."""
    found = {
        parent
        for folder in folders
        for parent in (folder, *folder.parents)
        if parent != top and parent.is_relative_to(top)
    }
    return sorted(found, key=lambda path: (-len(path.parts), str(path)))


def _entries(folder: Path) -> list[Path] | None:
    try:
        return sorted(io_path(folder).iterdir())
    except OSError:
        return None


def _remove_if_empty(folder: Path) -> None:
    try:
        if _entries(folder) == []:
            io_path(folder).rmdir()
    except OSError:
        return  # Папку тримає інша програма: порожня папка нічому не шкодить.
