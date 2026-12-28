"""Головне вікно."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QCloseEvent, QDragEnterEvent, QDropEvent, QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from opentagger import APP_NAME
from opentagger.core.models import Candidate
from opentagger.core.service import OpenTagger
from opentagger.core.settings import Theme
from opentagger.db.journal import Operation, OperationState
from opentagger.db.music import MusicDbError
from opentagger.files.apply import Report
from opentagger.gui.details import DetailsPanel
from opentagger.gui.history_dialog import HistoryDialog
from opentagger.gui.jobs import JobRunner, Work
from opentagger.gui.settings_dialog import SettingsDialog
from opentagger.gui.setup_dialog import SetupDialog
from opentagger.gui.table import PlanModel
from opentagger.gui.welcome_dialog import WelcomeDialog
from opentagger.texts import FILTER_NAMES, UI, stage_text

_WINDOW_FILTERS = ("all", "sure", "doubt", "missing", "duplicates", "singles", "problems")
_SCHEMES = {
    Theme.SYSTEM: Qt.ColorScheme.Unknown,
    Theme.LIGHT: Qt.ColorScheme.Light,
    Theme.DARK: Qt.ColorScheme.Dark,
}


class MainWindow(QMainWindow):
    """Головний потік лише малює й читає план; уся робота йде через JobRunner."""

    def __init__(self, app: OpenTagger, open_app: Callable[[], OpenTagger]) -> None:
        super().__init__()
        self._app = app
        self._open_app = open_app
        self._then: Callable[[object], None] = lambda _: None
        self._kept_row = 0
        self._warnings: list[str] = []
        self.jobs = JobRunner(open_app, self)
        self.setWindowTitle(APP_NAME)
        self.setAcceptDrops(True)
        self.resize(1280, 760)

        self.folder = QLabel(UI["drop"], alignment=Qt.AlignmentFlag.AlignCenter)
        self.folder.setFrameShape(QLabel.Shape.StyledPanel)
        self.folder.setMinimumHeight(56)
        self.choose_folder = QPushButton(UI["choose_folder"])
        self.rescan = QPushButton(UI["rescan"])
        self.settings_button = QPushButton(UI["settings"])
        self.history_button = QPushButton(UI["history"])
        self.database_button = QPushButton(UI["database"])
        self.help_button = QPushButton(UI["help"])
        top = QHBoxLayout()
        top.addWidget(self.folder, 1)
        for button in (
            self.choose_folder, self.rescan, self.history_button, self.database_button,
            self.settings_button, self.help_button,
        ):  # fmt: skip
            top.addWidget(button)

        self.filters = QButtonGroup(self)
        filter_row = QHBoxLayout()
        for number, name in enumerate(_WINDOW_FILTERS):
            button = QPushButton(FILTER_NAMES[name].capitalize())
            button.setCheckable(True)
            self.filters.addButton(button, number)
            filter_row.addWidget(button)
        filter_row.addStretch()
        self.filters.button(0).setChecked(True)

        self.model = PlanModel(app.plan)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.setWordWrap(False)
        # Однакова висота рядків: інакше Qt вимірював би кожен із сотні тисяч.
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setStretchLastSection(True)
        for column, width in enumerate((110, 210, 260, 130)):
            self.table.setColumnWidth(column, width)
        self.details = DetailsPanel(self._search)
        splitter = QSplitter()
        splitter.addWidget(self.table)
        splitter.addWidget(self.details)
        splitter.setSizes([880, 400])

        self.message = QLabel()
        self.counter = QLabel()
        self.bar = QProgressBar()
        self.bar.setMaximumWidth(260)
        self.bar.hide()
        self.stop = QPushButton(UI["stop"])
        self.stop.hide()
        self.undo = QPushButton(UI["undo_last"])
        self.apply = QPushButton(UI["apply"], default=True)
        bottom = QHBoxLayout()
        bottom.addWidget(self.message, 1)
        for widget in (self.bar, self.stop, self.counter, self.undo, self.apply):
            bottom.addWidget(widget)

        page = QWidget()
        layout = QVBoxLayout(page)
        layout.addLayout(top)
        layout.addLayout(filter_row)
        layout.addWidget(splitter, 1)
        layout.addLayout(bottom)
        self.setCentralWidget(page)

        self.choose_folder.clicked.connect(self._choose_folder)
        self.rescan.clicked.connect(self._rescan)
        self.settings_button.clicked.connect(self._open_settings)
        self.history_button.clicked.connect(self._open_history)
        self.database_button.clicked.connect(self.open_setup)
        self.help_button.clicked.connect(lambda: WelcomeDialog(False, self).exec())
        self.filters.idClicked.connect(lambda _: self.refresh())
        self.table.selectionModel().currentRowChanged.connect(self._select)
        self.details.accepted.connect(self._accept)
        self.details.kept.connect(self._keep)
        self.apply.clicked.connect(self._ask_apply)
        self.undo.clicked.connect(self._ask_undo_last)
        self.stop.clicked.connect(lambda: self.jobs.control.cancel())
        self.jobs.progress.connect(self._show_progress)
        self.jobs.succeeded.connect(lambda result: self._then(result))
        self.jobs.warned.connect(self._warnings.append)
        self.jobs.failed.connect(self._show_error)
        self.jobs.cancelled.connect(lambda: self.message.setText(UI["stopped"]))
        self.jobs.finished.connect(self._job_finished)
        self.apply_theme()
        self.refresh()

    # Стан вікна

    @property
    def current_filter(self) -> str:
        return _WINDOW_FILTERS[self.filters.checkedId()]

    def refresh(self, keep_item: int = 0) -> None:
        """Перечитати план: таблицю, лічильники й кнопки."""
        previous = self.table.currentIndex().row()
        self.model.show_rows(self.current_filter)
        for number, name in enumerate(_WINDOW_FILTERS):
            count = self._app.plan.count(name)
            self.filters.button(number).setText(f"{FILTER_NAMES[name].capitalize()} {count}")
        self._update_controls()
        row = self.model.row_of(keep_item) if keep_item else -1
        # Вирішений трек зникає з фільтра «сумнівні» — тоді відкривається наступний.
        if row < 0 and keep_item:
            row = min(previous, self.model.rowCount() - 1)
        if row >= 0:
            self.table.selectRow(row)
        else:
            self.details.show_item(None)

    def _update_controls(self) -> None:
        changed = self._app.plan.count("changed")
        self.counter.setText(UI["will_change"].format(count=changed))
        root = self._app.plan.root
        self.folder.setText(str(root) if root else UI["drop"])
        idle = not self.jobs.running
        self.apply.setEnabled(idle and changed > 0)
        self.rescan.setEnabled(idle and root is not None)
        self.undo.setEnabled(idle and self._last_applied() is not None)
        for widget in (
            self.choose_folder, self.settings_button, self.history_button, self.database_button,
            self.details,
        ):  # fmt: skip
            widget.setEnabled(idle)
        for button in self.filters.buttons():
            button.setEnabled(idle)

    def _last_applied(self) -> Operation | None:
        applied = (o for o in self._app.history() if o.state is OperationState.APPLIED)
        return next(applied, None)

    def _select(self, current: QModelIndex, _previous: QModelIndex) -> None:
        self.details.show_item(self.model.item(current.row()) if current.isValid() else None)

    def apply_theme(self) -> None:
        QGuiApplication.styleHints().setColorScheme(_SCHEMES[self._app.settings.theme])

    # Фонова робота

    def _run(self, work: Work, then: Callable[..., None]) -> None:
        self._then = then
        self.message.clear()
        self._warnings.clear()
        if not self._kept_row:
            self.model.clear()
            self.details.show_item(None)
        self.jobs.start(work)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.stop.show()
        self._update_controls()

    def _show_progress(self, stage: str, done: int, total: int) -> None:
        self.message.setText(stage_text(stage) + (f": {done}" if done else ""))
        self.bar.setRange(0, total)
        self.bar.setValue(done)

    def _job_finished(self) -> None:
        self.jobs.wait()
        self.bar.hide()
        self.stop.hide()
        self.refresh(self._kept_row)
        self._kept_row = 0

    def _show_error(self, text: str) -> None:
        self.message.setText(text)
        QMessageBox.warning(self, UI["error"], text)

    # Дії

    def _choose_folder(self) -> None:
        if folder := QFileDialog.getExistingDirectory(self, UI["choose_folder"]):
            self.scan(Path(folder))

    def _rescan(self) -> None:
        if root := self._app.plan.root:
            self.scan(root)

    def scan(self, root: Path) -> None:
        self.filters.button(0).setChecked(True)
        self._run(lambda app, control: app.scan(root, control), lambda _: self._scanned())

    def _scanned(self) -> None:
        problems = dict.fromkeys([self._app.sound_problem(), *self._warnings])
        self.message.setText(" ".join(filter(None, problems)) or UI["ready"])

    def _search(self, text: str) -> Sequence[Candidate]:
        try:
            return self._app.search(text)
        except MusicDbError as error:
            self._show_error(str(error))
            return ()

    def _accept(self, item_id: int, candidate: Candidate) -> None:
        self._kept_row = item_id
        self._run(lambda app, control: app.choose(item_id, candidate, control), self._decided)

    def _keep(self, item_id: int) -> None:
        self._kept_row = item_id
        self._run(lambda app, control: app.keep(item_id, control), self._decided)

    def _decided(self, _: object) -> None:
        self.message.setText(UI["ready"])

    def _ask_apply(self) -> None:
        text = UI["apply_question"].format(count=self._app.plan.count("changed"))
        if self._confirmed(UI["apply"], text):
            self._run(lambda app, control: app.apply(control), self._applied)

    def _ask_undo_last(self) -> None:
        if operation := self._last_applied():
            self._ask_undo(operation)

    def _ask_undo(self, operation: Operation) -> None:
        text = UI["undo_question"].format(when=operation.started_at, count=operation.done)
        if self._confirmed(UI["undo_last"], text):
            self._run(lambda app, control: app.undo(control, operation.id), self._undone)

    def _confirmed(self, title: str, text: str) -> bool:
        answer = QMessageBox.question(self, title, text)
        return answer == QMessageBox.StandardButton.Yes

    def _applied(self, report: Report) -> None:
        self._show_report(UI["report"], report)

    def _undone(self, report: Report) -> None:
        self._show_report(UI["report_undo"], report)

    def _show_report(self, text: str, report: Report) -> None:
        self.message.setText(text.format(done=report.done))
        if not report.errors:
            return
        box = QMessageBox(QMessageBox.Icon.Warning, APP_NAME, text.format(done=report.done))
        box.setInformativeText(UI["report_errors"].format(count=len(report.errors)))
        box.setDetailedText("\n".join(f"{path}: {error}" for path, error in report.errors))
        box.exec()

    # Вікна

    def welcome(self) -> None:
        """Поки нема бази, програма ще не готова: пояснити, що це, і перейти до бази."""
        if not self._app.music_path.exists() and WelcomeDialog(True, self).exec():
            self.open_setup()

    def open_setup(self) -> None:
        SetupDialog(self._app, self._open_app, self).exec()
        self.refresh()

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self._app.settings, self._app.music_path, self)
        if not dialog.exec():
            return
        old, new = self._app.settings, dialog.settings
        self._app.save_settings(new)
        self.apply_theme()
        # План складено за старими правилами; сама лише тема на нього не впливає.
        if replace(old, theme=new.theme) != new and self._app.plan.count():
            self._rescan()

    def _open_history(self) -> None:
        dialog = HistoryDialog(self._app.history(), self)
        if dialog.exec() and dialog.chosen:
            self._ask_undo(dialog.chosen)

    def offer_recovery(self) -> None:
        """Після збою запитати, що робити з незавершеною операцією."""
        operation = self._app.interrupted()
        if operation is None:
            return
        box = QMessageBox(QMessageBox.Icon.Question, APP_NAME, "")
        box.setText(UI["interrupted"].format(when=operation.started_at))
        finish = box.addButton(UI["finish_it"], QMessageBox.ButtonRole.AcceptRole)
        undo = box.addButton(UI["undo_it"], QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(UI["later"], QMessageBox.ButtonRole.RejectRole)
        box.exec()
        if box.clickedButton() is finish:
            self._run(lambda app, control: app.resume(control), self._applied)
        elif box.clickedButton() is undo:
            self._run(lambda app, control: app.undo(control, operation.id), self._undone)

    # Події Qt

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if not self.jobs.running and _dropped_folder(event):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        if folder := _dropped_folder(event):
            self.scan(folder)

    def closeEvent(self, event: QCloseEvent) -> None:
        self.jobs.stop()
        super().closeEvent(event)


def _dropped_folder(event: QDropEvent) -> Path | None:
    paths = [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]
    return paths[0] if len(paths) == 1 and paths[0].is_dir() else None
