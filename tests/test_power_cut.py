"""Живлення зникає перед кожною дією з диском чи журналом — по черзі, без пропусків."""

from __future__ import annotations

import os
import shutil
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from opentagger.core.control import JobControl
from opentagger.core.service import OpenTagger
from opentagger.db.journal import Journal
from opentagger.db.plan import PlanStore
from opentagger.files import apply as apply_module
from opentagger.files import operations
from tests.library import JPEG, Library
from tests.test_apply import PowerCut, _state


class Power:
    """Рахує дії й «вимикає світло» перед потрібною. Після цього не працює вже жодна."""

    def __init__(self, patch: pytest.MonkeyPatch, cut_at: int = -1) -> None:
        self.log: list[str] = []
        self._cut_at = cut_at
        for name in ("replace", "rename", "unlink", "rmdir", "mkdir"):
            self._watch(patch, Path, name)
        for name in ("start", "add", "settle", "set_state", "finish"):
            self._watch(patch, Journal, name)
        self._watch(patch, PlanStore, "clear")
        self._watch(patch, shutil, "copy")
        self._watch(patch, operations.os, "link")
        self._watch(patch, operations, "_flush")
        self._watch(patch, apply_module, "write_tags", self._tear)
        self._watch(patch, apply_module, "restore_snapshot", self._tear)

    def _watch(
        self,
        patch: pytest.MonkeyPatch,
        owner: Any,
        name: str,
        on_cut: Callable[..., None] = lambda *_: None,
    ) -> None:
        real = getattr(owner, name)

        def watched(*args: Any, **kwargs: Any) -> Any:
            if len(self.log) == self._cut_at:
                on_cut(*args)
                self._cut_at = -2
            if self._cut_at == -2:
                raise PowerCut
            self.log.append(name)
            return real(*args, **kwargs)

        patch.setattr(owner, name, watched)

    @staticmethod
    def _tear(path: Path, *_: object) -> None:
        """Запис тегів обірвався на півдорозі."""
        with path.open("r+b") as file:
            file.truncate(100)


@pytest.fixture
def prepared(library: Library, tmp_path: Path) -> Callable[[], None]:
    """Невелика бібліотека з усіма видами змін. Виклик повертає її до початкового стану."""
    library.album("x/flight", "First Flight", skip="Home")
    library.add("Singles/Orbit.flac", "Orbit", "The Rockets", 30, cover=JPEG)
    library.add("y/snow.m4a", "Snow", "Anna Lind")
    (library.root / "x/flight/cover.jpg").write_bytes(b"cover")
    library.scan()
    library.app.close()
    # Поруч із бібліотекою, а не всередині, лежать і папка дублікатів, і копія.
    home, saved = library.app.home, tmp_path / "saved"
    shutil.copytree(library.root, saved / "library")
    shutil.copytree(home, saved / "home")

    def restore() -> None:
        library.app.close()
        for path in (library.root, home, library.root.with_name("Музика_дублікати")):
            shutil.rmtree(path, ignore_errors=True)
        shutil.copytree(saved / "library", library.root)
        shutil.copytree(saved / "home", home)
        library.app = OpenTagger(home)

    return restore


def _with_cut(library: Library, cut_at: int, act: Callable[[], object]) -> list[str]:
    """Виконати дію з обривом і перезапустити програму."""
    with pytest.MonkeyPatch.context() as patch:
        power = Power(patch, cut_at)
        try:
            act()
        except PowerCut:
            pass
        else:
            assert cut_at < 0 or len(power.log) <= cut_at
    library.app.close()
    library.app = OpenTagger(library.app.home)
    return power.log


def _songs_on_disk(library: Library) -> int:
    folders = (library.root, library.root.with_name("Музика_дублікати"))
    # Посеред перенесення файл може мати два імені, але це один файл.
    files = {
        path.stat().st_ino
        for folder in folders
        for path in folder.rglob("*.*")
        if path.is_file() and not path.name.startswith(".opentagger-")
    }
    return len(files)


@pytest.mark.parametrize("safe_rename", [True, False])
@pytest.mark.parametrize("finish", ["resume", "undo"])
def test_cut_before_every_step_of_apply(
    library: Library,
    prepared: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
    finish: str,
    safe_rename: bool,
) -> None:
    """`safe_rename=False` — шлях через жорсткі посилання, яким програма йде в Linux."""
    if safe_rename and os.name != "nt":
        pytest.skip("rename у POSIX затирає ціль")
    monkeypatch.setattr(operations, "_RENAME_IS_SAFE", safe_rename)
    monkeypatch.setattr(apply_module, "_CHUNK", 2)
    prepared()
    before = _state(library)
    steps = _with_cut(library, -1, lambda: library.app.apply(JobControl()))
    wanted = _state(library)
    assert {"write_tags", "copy", "replace", "add", "settle", "finish"} <= set(steps)

    for cut_at in range(len(steps)):
        prepared()
        _with_cut(library, cut_at, lambda: library.app.apply(JobControl()))
        where = f"обрив перед дією {cut_at} ({steps[cut_at]})"
        assert _songs_on_disk(library) == len(before), where
        if library.app.interrupted() is None:
            # Або нічого не почалося, або журнал уже закрито.
            finished = bool(library.app.history())
            assert _state(library) == (wanted if finished else before), where
            continue
        if finish == "resume":
            assert library.app.resume(JobControl()).errors == [], where
            assert _state(library) == wanted, where
        assert library.app.undo(JobControl()).errors == [], where
        assert _state(library) == before, where
        assert library.app.interrupted() is None, where


@pytest.mark.parametrize("safe_rename", [True, False])
def test_cut_before_every_step_of_undo(
    library: Library,
    prepared: Callable[[], None],
    monkeypatch: pytest.MonkeyPatch,
    safe_rename: bool,
) -> None:
    if safe_rename and os.name != "nt":
        pytest.skip("rename у POSIX затирає ціль")
    monkeypatch.setattr(operations, "_RENAME_IS_SAFE", safe_rename)
    prepared()
    before = _state(library)

    def applied() -> None:
        prepared()
        assert library.app.apply(JobControl()).errors == []

    applied()
    steps = _with_cut(library, -1, lambda: library.app.undo(JobControl()))
    assert _state(library) == before
    for cut_at in range(len(steps)):
        applied()
        _with_cut(library, cut_at, lambda: library.app.undo(JobControl()))
        where = f"обрив перед дією {cut_at} ({steps[cut_at]})"
        assert _songs_on_disk(library) == len(before), where
        if library.app.interrupted():
            assert library.app.resume(JobControl()).errors == [], where
        elif any(operation.state == "applied" for operation in library.app.history()):
            assert library.app.undo(JobControl()).errors == [], where
        assert _state(library) == before, where
