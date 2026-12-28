from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QGuiApplication, QIcon
from PySide6.QtWidgets import QFileDialog, QMessageBox
from pytestqt.qtbot import QtBot

from opentagger.core.control import JobControl
from opentagger.core.models import Status, Tags
from opentagger.core.service import OpenTagger
from opentagger.core.settings import GenreMode, Theme
from opentagger.files import apply as apply_module
from opentagger.gui import app as gui_app
from opentagger.gui.history_dialog import HistoryDialog
from opentagger.gui.jobs import JobRunner
from opentagger.gui.main_window import MainWindow
from opentagger.gui.settings_dialog import SettingsDialog
from opentagger.gui.setup_dialog import SetupDialog
from opentagger.gui.table import PlanModel
from opentagger.gui.welcome_dialog import ICON, WelcomeDialog
from opentagger.texts import SETUP, UI, WELCOME
from tests.library import Library
from tests.test_apply import PowerCut


@pytest.fixture
def open_app(app: OpenTagger) -> Callable[[], OpenTagger]:
    return lambda: OpenTagger(app.home, transport=app._transport)


@pytest.fixture
def window(
    qtbot: QtBot,
    app: OpenTagger,
    open_app: Callable[[], OpenTagger],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[MainWindow]:
    """Головне вікно; на всі запитання відповідь «Так», попередження — провал тесту."""
    yes = QMessageBox.StandardButton.Yes
    monkeypatch.setattr(QMessageBox, "question", lambda *_: yes)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: pytest.fail(args[-1]))
    window = MainWindow(app, open_app)
    qtbot.addWidget(window)
    window.show()
    yield window
    QGuiApplication.styleHints().setColorScheme(Qt.ColorScheme.Unknown)


def _wait(qtbot: QtBot, window: MainWindow) -> None:
    qtbot.waitUntil(lambda: not window.stop.isVisible(), timeout=20_000)


def _filter(window: MainWindow, name: str) -> int:
    names = ["all", "sure", "doubt", "missing", "duplicates", "singles", "problems"]
    window.filters.button(names.index(name)).click()
    return window.model.rowCount()


def _fill(library: Library) -> None:
    library.album("нове/flight", "First Flight", "flac")
    library.album("нове/north", "North", "mp3")
    library.add("Singles/orbit.mp3", "Orbit", "The Rockets", 30)
    library.add("різне/moonlight.m4a", "Moonlight", "The Rockets")
    library.add("різне/запис 3.mp3", "Heat", "")
    library.add("різне/demo.ogg", "Zzyzx", "Qwfp")


def test_full_cycle_and_screenshots(qtbot: QtBot, window: MainWindow, library: Library) -> None:
    _fill(library)
    before = {path: path.read_bytes() for path in library.root.rglob("*.*")}
    assert not window.apply.isEnabled()

    # Папку кинули у вікно мишею; окремий файл вікно не приймає.
    data = QMimeData()
    for path in (library.root / "різне/demo.ogg", library.root):
        data.setUrls([QUrl.fromLocalFile(str(path))])
        enter = QDragEnterEvent(
            QPointF(5, 5),
            Qt.DropAction.CopyAction,
            data,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        enter.ignore()
        window.dragEnterEvent(enter)
        assert enter.isAccepted() == path.is_dir()
    window.dropEvent(
        QDropEvent(
            QPointF(5, 5),
            Qt.DropAction.CopyAction,
            data,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
    )
    assert window.stop.isVisible()
    assert not window.apply.isEnabled()
    _wait(qtbot, window)
    assert {path: path.read_bytes() for path in library.root.rglob("*.*")} == before
    assert window.model.rowCount() == 12
    assert window.message.text() == UI["no_acoustid"]
    assert _filter(window, "duplicates") == 1
    assert _filter(window, "missing") == 1
    assert _filter(window, "singles") == 1
    assert _filter(window, "doubt") == 1

    # Сумнівний трек: причина, кандидати, ручний пошук, вибір.
    window.table.selectRow(0)
    details = window.details
    assert details.candidates.count() > 0
    assert "сумнівно" in details.summary.text()
    _filter(window, "all")
    window.table.selectRow(window.model.row_of(_row_id(window, "запис 3.mp3")))
    folder = os.environ.get("OPENTAGGER_SCREENSHOTS")
    if folder:
        for theme in (Theme.LIGHT, Theme.DARK):
            window._app.save_settings(replace(window._app.settings, theme=theme))
            window.apply_theme()
            qtbot.wait(50)
            assert window.grab().save(str(Path(folder) / f"main-{theme}.png"))
    details.query.setText("anna lind heat")
    details.search_button.click()
    assert details.candidates.item(0).text().startswith("Anna Lind — Heat")
    details.accept.click()
    _wait(qtbot, window)
    assert _filter(window, "doubt") == 0

    window.apply.click()
    _wait(qtbot, window)
    assert (library.root / "The Rockets/First Flight/03 - Orbit.flac").exists()
    assert window.message.text().startswith("Змінено файлів: 11")
    assert window.model.rowCount() == 0

    window.undo.click()
    _wait(qtbot, window)
    assert set(library.root.rglob("*.*")) == set(before)
    assert not window.undo.isEnabled()


def _row_id(window: MainWindow, name: str) -> int:
    items = (window.model.item(row) for row in range(window.model.rowCount()))
    return next(item.id for item in items if item.track.path.name == name)


def test_keep_and_next_doubtful(qtbot: QtBot, window: MainWindow, library: Library) -> None:
    library.add("a.mp3", "Snow", "")
    library.add("b.mp3", "Heat", "")
    window.scan(library.root)
    _wait(qtbot, window)
    assert _filter(window, "doubt") == 2
    window.table.selectRow(0)
    window.details.keep.click()
    _wait(qtbot, window)
    assert window.model.rowCount() == 1
    assert window.details.summary.text().startswith("b.mp3")
    window.details.query.setText("qqqq zzzz")
    window.details.search_button.click()
    assert window.details.candidates.item(0).text() == UI["nothing_found"]
    assert not window.details.accept.isEnabled()


def test_long_job_can_be_stopped(qtbot: QtBot, window: MainWindow) -> None:
    def endless(_: OpenTagger, control: JobControl) -> None:
        while True:
            control.checkpoint()

    window._run(endless, lambda _: None)
    assert window.jobs.running
    window.stop.click()
    _wait(qtbot, window)
    assert window.message.text() == UI["stopped"]
    window._run(endless, lambda _: None)
    window.close()
    assert not window.jobs.running


def test_errors_reach_the_user(
    qtbot: QtBot, window: MainWindow, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: shown.append(args[-1]))
    window.scan(library.root / "нема")
    _wait(qtbot, window)
    assert "Папки нема" in shown[0]


def test_report_with_errors(
    qtbot: QtBot, window: MainWindow, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    details: list[str] = []
    monkeypatch.setattr(QMessageBox, "exec", lambda box: details.append(box.detailedText()))
    path = library.add("a.mp3", "Snow", "Anna Lind")
    window.scan(library.root)
    _wait(qtbot, window)
    path.unlink()
    window.apply.click()
    _wait(qtbot, window)
    assert "a.mp3" in details[0]


@pytest.mark.parametrize("answer", ["finish_it", "undo_it", "later"])
def test_recovery_after_crash(
    qtbot: QtBot,
    window: MainWindow,
    library: Library,
    monkeypatch: pytest.MonkeyPatch,
    answer: str,
) -> None:
    library.add("a.mp3", "Snow", "Anna Lind")
    library.scan()

    def crash(*_: object) -> None:
        raise PowerCut

    with monkeypatch.context() as patch, pytest.raises(PowerCut):
        patch.setattr(apply_module, "move", crash)
        library.app.apply(JobControl())

    monkeypatch.setattr(QMessageBox, "exec", lambda _: 0)
    monkeypatch.setattr(
        QMessageBox,
        "clickedButton",
        lambda box: next(b for b in box.buttons() if b.text() == UI[answer]),
    )
    window.offer_recovery()
    _wait(qtbot, window)
    done = library.root / "Singles/Anna Lind - Snow.mp3"
    assert done.exists() == (answer == "finish_it")
    assert (library.app.interrupted() is None) == (answer != "later")


def test_settings_dialog(qtbot: QtBot, app: OpenTagger) -> None:
    dialog = SettingsDialog(app.settings, app.music_path)
    qtbot.addWidget(dialog)
    dialog.accept()
    assert dialog.settings == app.settings
    assert dialog.settings.genre_mode is GenreMode.OFF
    dialog.template.setText("{album}/{title}")
    assert "Світанок/Дорога додому.flac" in dialog.example.text()
    dialog.presets.textActivated.emit(dialog.presets.itemText(1))
    assert dialog.template.text() == dialog.presets.itemText(1)
    dialog.lonely_threshold.setValue(3)
    dialog.covers.setChecked(False)
    dialog.acoustid_key.setText("  key ")
    dialog.accept()
    changed = dialog.settings
    assert (changed.lonely_threshold, changed.covers, changed.acoustid_key) == (3, False, "key")
    dialog.distrust_tags.setChecked(True)
    assert dialog.distrust_warning.isHidden()
    dialog.acoustid_key.clear()
    assert not dialog.distrust_warning.isHidden()
    dialog.template.setText("{oops}")
    assert "oops" in dialog.example.text()
    dialog.accept()
    assert not dialog.error.isHidden()
    assert dialog.settings == changed


def test_new_settings_rescan_the_library(
    qtbot: QtBot, window: MainWindow, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    library.add("a.mp3", "Snow", "Anna Lind")
    window.scan(library.root)
    _wait(qtbot, window)

    def change(dialog: SettingsDialog) -> int:
        dialog.singles_template.setText("{title}")
        dialog.theme.setCurrentIndex(2)
        dialog.accept()
        return 1

    monkeypatch.setattr(SettingsDialog, "exec", change)
    window.settings_button.click()
    _wait(qtbot, window)
    assert window.model.item(0).target == library.root / "Singles/Snow.mp3"
    assert window._app.settings.theme is Theme.DARK


def test_history_dialog(qtbot: QtBot, window: MainWindow, library: Library) -> None:
    for title in ("Snow", "Heat"):
        library.add(f"{title}.mp3", title, "Anna Lind")
        library.scan()
        library.app.apply(JobControl())
    dialog = HistoryDialog(library.app.history())
    qtbot.addWidget(dialog)
    assert not dialog.undo.isEnabled()
    dialog.table.selectRow(1)
    dialog.undo.click()
    assert dialog.chosen
    window._ask_undo(dialog.chosen)
    _wait(qtbot, window)
    assert (library.root / "Snow.mp3").exists()
    assert not (library.root / "Heat.mp3").exists()


def test_first_run_builds_database(
    qtbot: QtBot,
    app: OpenTagger,
    open_app: Callable[[], OpenTagger],
    dump_file: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dialog = SetupDialog(app, open_app)
    qtbot.addWidget(dialog)
    dialog.show()
    place = tmp_path / "база"
    place.mkdir()
    monkeypatch.setattr(QFileDialog, "getExistingDirectory", lambda *_: str(place))
    dialog.browse.click()
    assert dialog.state.text() == SETUP["none"]
    assert "ГБ" in dialog.free.text()

    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *_: (str(dump_file), ""))
    dialog.from_file.click()
    dialog.pause.click()
    assert dialog.jobs.control.paused
    assert dialog.pause.text() == UI["resume"]
    dialog.reject()
    assert dialog.isVisible()
    dialog.pause.click()
    qtbot.waitUntil(lambda: dialog.done_button.isEnabled(), timeout=20_000)
    assert dialog.state.text().startswith("Базу зібрано")
    assert (place / "music.db").exists()
    assert dialog.download.text() == SETUP["update"]

    # Мережі в тестах нема: помилка показується, а готова база лишається.
    monkeypatch.setattr("opentagger.db.download.time.sleep", lambda _: None)
    dialog.download.click()
    qtbot.waitUntil(lambda: dialog.done_button.isEnabled(), timeout=20_000)
    assert not dialog.state.text().startswith("Базу зібрано")
    assert app.music_info().recordings > 0


def test_welcome_leads_to_database_once(
    window: MainWindow, app: OpenTagger, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    shown: list[str] = []

    def answer(dialog: WelcomeDialog) -> int:
        shown.append(dialog.next.text())
        dialog.next.click()
        return dialog.result()

    monkeypatch.setattr(WelcomeDialog, "exec", answer)
    monkeypatch.setattr(SetupDialog, "exec", lambda _: shown.append("база"))
    # База вже є: вітання не заважає, але довідка під рукою.
    window.welcome()
    assert shown == []
    window.help_button.click()
    assert shown == [WELCOME["close"]]

    app.save_settings(replace(app.settings, music_db=str(tmp_path / "нема.db")))
    window.welcome()
    assert shown[1:] == [WELCOME["to_database"], "база"]
    assert not QIcon(str(ICON)).isNull()


def test_cancelled_build(
    qtbot: QtBot, app: OpenTagger, open_app: Callable[[], OpenTagger], dump_file: Path
) -> None:
    dialog = SetupDialog(app, open_app)
    qtbot.addWidget(dialog)
    dialog.jobs.progress.connect(lambda *_: None)
    dialog.build_from(dump_file)
    dialog.jobs.control.pause()
    dialog.cancel.click()
    qtbot.waitUntil(lambda: dialog.done_button.isEnabled(), timeout=20_000)
    assert dialog.state.text() == SETUP["cancelled"]


def test_big_table_reads_only_visible_pages(qtbot: QtBot, library: Library) -> None:
    library.add("a.mp3", "Snow", "Anna Lind")
    [item] = library.scan().values()
    plan = library.app.plan
    plan.start(library.root)
    plan.save(
        [
            replace(
                item,
                id=0,
                track=replace(item.track, path=library.root / f"{n:06}.mp3"),
                tags=Tags(title=str(n)),
            )
            for n in range(30_000)
        ]
    )
    model = PlanModel(plan)
    model.show_rows("all")
    assert model.rowCount() == 30_000
    assert model.data(model.index(29_999, 1)) == "029999.mp3"
    assert model.data(model.index(0, 0)).endswith("впевнено")
    assert model._page.cache_info().currsize == 2
    assert model.item(5).status is Status.SURE


def test_jobs_do_not_overlap(qtbot: QtBot, open_app: Callable[[], OpenTagger]) -> None:
    jobs = JobRunner(open_app)
    with qtbot.waitSignal(jobs.finished):
        jobs.start(lambda _app, control: control.pause() or control.checkpoint())
        with pytest.raises(RuntimeError):
            jobs.start(lambda *_: None)
        jobs.control.resume()
        jobs.control.cancel()
    jobs.wait()


def test_program_starts(qtbot: QtBot, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Точка входу: створюється вікно, а без бази — вітання й перший запуск."""
    opened: list[str] = []
    monkeypatch.setattr(gui_app, "QApplication", lambda _: QGuiApplication.instance())
    monkeypatch.setattr(WelcomeDialog, "exec", lambda _: not opened.append("welcome"))
    monkeypatch.setattr(SetupDialog, "exec", lambda _: opened.append("setup"))

    def spin() -> int:
        qtbot.waitUntil(lambda: "setup" in opened)
        return 0

    monkeypatch.setattr(QGuiApplication.instance(), "exec", spin, raising=False)
    assert gui_app.main() == 0
    assert opened == ["welcome", "setup"]
    assert (home / "app.db").exists()
