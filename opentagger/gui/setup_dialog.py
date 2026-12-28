"""Збірка бази музики: перший запуск і оновлення."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from opentagger.core.service import OpenTagger
from opentagger.db.music import MusicDbError, MusicDbInfo
from opentagger.gui.jobs import JobRunner, Work
from opentagger.texts import SETUP, UI, stage_text

_DB_NAME = "music.db"


class SetupDialog(QDialog):
    """Місце для бази, вільне місце, завантаження чи готовий файл, прогрес і пауза."""

    def __init__(
        self,
        app: OpenTagger,
        open_app: Callable[[], OpenTagger],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._app = app
        self.setWindowTitle(SETUP["title"])
        self.setMinimumWidth(560)
        self.jobs = JobRunner(open_app, self)

        self.place = QLineEdit(str(app.music_path), readOnly=True)
        self.browse = QPushButton(SETUP["browse"])
        self.free = QLabel()
        self.state = QLabel(wordWrap=True)
        self.download = QPushButton()
        self.from_file = QPushButton(SETUP["from_file"])
        self.bar = QProgressBar()
        self.pause = QPushButton(UI["pause"])
        self.cancel = QPushButton(UI["stop"])
        self.done_button = QPushButton(UI["close"])

        place_row = QHBoxLayout()
        place_row.addWidget(self.place)
        place_row.addWidget(self.browse)
        start_row = QHBoxLayout()
        start_row.addWidget(self.download)
        start_row.addWidget(self.from_file)
        bottom = QHBoxLayout()
        bottom.addWidget(self.pause)
        bottom.addWidget(self.cancel)
        bottom.addStretch()
        bottom.addWidget(self.done_button)
        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(SETUP["intro"], wordWrap=True))
        layout.addWidget(QLabel(SETUP["place"]))
        layout.addLayout(place_row)
        layout.addWidget(self.free)
        layout.addLayout(start_row)
        layout.addWidget(self.bar)
        layout.addWidget(self.state)
        layout.addLayout(bottom)

        self.browse.clicked.connect(self._choose_place)
        self.download.clicked.connect(
            lambda: self._start(lambda app, control: app.download_music_db(control))
        )
        self.from_file.clicked.connect(self._choose_file)
        self.pause.clicked.connect(self._toggle_pause)
        self.cancel.clicked.connect(lambda: self.jobs.control.cancel())
        self.done_button.clicked.connect(self.close)
        self.jobs.progress.connect(self._show_progress)
        self.jobs.succeeded.connect(self._show_result)
        self.jobs.failed.connect(self.state.setText)
        self.jobs.cancelled.connect(lambda: self.state.setText(SETUP["cancelled"]))
        self.jobs.finished.connect(self._finished)
        self._set_running(False)
        self._refresh()

    def _refresh(self) -> None:
        folder = self._app.music_path.parent
        while not folder.exists():
            folder = folder.parent
        self.free.setText(SETUP["free"].format(free=shutil.disk_usage(folder).free / 1e9))
        self.place.setText(str(self._app.music_path))
        try:
            info = self._app.music_info()
        except MusicDbError as error:
            missing = not self._app.music_path.exists()
            self.state.setText(SETUP["none"] if missing else str(error))
            self.download.setText(SETUP["download"])
            return
        self.download.setText(SETUP["update"])
        self.state.setText(
            SETUP["current"].format(
                date=info.dump_time[:10], recordings=info.recordings, size=info.size / 1e9
            )
        )

    def _choose_place(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, SETUP["place"], self.place.text())
        if folder:
            self.set_place(Path(folder))

    def set_place(self, folder: Path) -> None:
        self._app.save_settings(replace(self._app.settings, music_db=str(folder / _DB_NAME)))
        self._refresh()

    def _choose_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, SETUP["from_file"], "", SETUP["file_filter"])
        if name:
            self.build_from(Path(name))

    def build_from(self, dump: Path) -> None:
        self._start(lambda app, control: app.build_music_db(dump, control))

    def _start(self, work: Work) -> None:
        self._set_running(True)
        self.jobs.start(work)

    def _set_running(self, running: bool) -> None:
        for widget in (self.browse, self.download, self.from_file, self.done_button):
            widget.setEnabled(not running)
        self.pause.setEnabled(running)
        self.cancel.setEnabled(running)
        self.pause.setText(UI["pause"])
        self.bar.setVisible(running)

    def _finished(self) -> None:
        self.jobs.wait()
        self._set_running(False)

    def _toggle_pause(self) -> None:
        control = self.jobs.control
        if control.paused:
            control.resume()
        else:
            control.pause()
        self.pause.setText(UI["resume"] if control.paused else UI["pause"])

    def _show_progress(self, stage: str, done: int, total: int) -> None:
        self.state.setText(stage_text(stage))
        # Кілобайти: розмір дампа в байтах не вміщається в int, який приймає QProgressBar.
        self.bar.setRange(0, total // 1024 if total > 1 << 30 else total)
        self.bar.setValue(done // 1024 if total > 1 << 30 else done)

    def _show_result(self, info: MusicDbInfo) -> None:
        self._refresh()
        self.state.setText(SETUP["done"].format(recordings=info.recordings, size=info.size / 1e9))

    def closeEvent(self, event: QCloseEvent) -> None:
        self.jobs.stop()
        super().closeEvent(event)

    def reject(self) -> None:
        """Esc не має ховати вікно, поки триває збірка."""
        if not self.jobs.running:
            super().reject()
