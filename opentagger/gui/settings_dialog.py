"""Вікно налаштувань."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from opentagger.core.settings import COVER_SIZES, Settings
from opentagger.files.naming import FIELDS, PRESETS, preview_name
from opentagger.texts import GENRE_MODES, SETTINGS, THEMES


class _Choice(QComboBox):
    """Список, що пам'ятає самі значення: Qt перетворив би enum на звичайний рядок."""

    def __init__(self, options: dict[Any, str], current: Any) -> None:
        super().__init__()
        self._values = list(options)
        self.addItems(list(options.values()))
        self.setCurrentIndex(self._values.index(current))

    def value(self) -> Any:
        return self._values[self.currentIndex()]


class SettingsDialog(QDialog):
    """Після `exec()` нові значення лежать у `settings`."""

    def __init__(self, settings: Settings, music_path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(SETTINGS["title"])
        self.setMinimumWidth(620)
        self.settings = settings
        s = settings

        self.genre_mode = _Choice(GENRE_MODES, s.genre_mode)
        self.duplicates = _check("duplicates", s.duplicates)
        self.single_releases = _check("single_releases", s.single_releases)
        self.lonely_tracks = _check("lonely_tracks", s.lonely_tracks)
        self.lonely_threshold = QSpinBox(minimum=1, maximum=99, value=s.lonely_threshold)
        self.split_singles = _check("split_singles", s.split_singles)
        self.covers = _check("covers", s.covers)
        self.covers_replace = _check("covers_replace", s.covers_replace)
        self.cover_size = _Choice({size: str(size) for size in COVER_SIZES}, s.cover_size)
        self.template = QLineEdit(s.template)
        self.presets = QComboBox()
        self.presets.addItems(PRESETS)
        self.presets.setCurrentText(s.template)
        self.singles_template = QLineEdit(s.singles_template)
        self.example = QLabel(wordWrap=True)
        self.sure_score = _number(s.sure_score, 100)
        self.missing_score = _number(s.missing_score, 100)
        self.rival_margin = _number(s.rival_margin, 100)
        self.duration_tolerance = _number(s.duration_tolerance, 60)
        self.acoustid_key = QLineEdit(s.acoustid_key)
        self.distrust_tags = _check("distrust_tags", s.distrust_tags)
        self.distrust_warning = QLabel(SETTINGS["distrust_warning"], wordWrap=True)
        self.music_db = QLineEdit(s.music_db, placeholderText=str(music_path))
        self.workers = QSpinBox(minimum=1, maximum=256, value=s.workers)
        self.slow_disk = _check("slow_disk", s.slow_disk)
        self.theme = _Choice(THEMES, s.theme)

        fields = QLabel(SETTINGS["fields"].format(names=", ".join(FIELDS)), wordWrap=True)
        key_link = QLabel(SETTINGS["acoustid_link"], openExternalLinks=True)
        tabs = QTabWidget()
        tabs.addTab(
            self._page(
                "genre_mode", "duplicates", "single_releases", "lonely_tracks",
                "lonely_threshold", "split_singles", "covers", "covers_replace", "cover_size",
            ),
            SETTINGS["library"],
        )  # fmt: skip
        tabs.addTab(
            self._page("presets", "template", "singles_template", fields, self.example),
            SETTINGS["names"],
        )
        tabs.addTab(
            self._page(
                "sure_score", "missing_score", "rival_margin", "duration_tolerance",
                "acoustid_key", key_link, "distrust_tags", self.distrust_warning,
            ),
            SETTINGS["recognition"],
        )  # fmt: skip
        tabs.addTab(self._page("music_db", "workers", "slow_disk", "theme"), SETTINGS["program"])

        self.error = QLabel(wordWrap=True)
        self.error.hide()
        self.buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        layout = QVBoxLayout(self)
        layout.addWidget(tabs)
        layout.addWidget(self.error)
        layout.addWidget(self.buttons)

        self.presets.textActivated.connect(self.template.setText)
        self.template.textChanged.connect(self._show_example)
        self.singles_template.textChanged.connect(self._show_example)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        self.distrust_tags.toggled.connect(self._show_warning)
        self.acoustid_key.textChanged.connect(self._show_warning)
        self._show_example()
        self._show_warning()

    def _show_warning(self) -> None:
        no_key = not self.acoustid_key.text().strip()
        self.distrust_warning.setVisible(self.distrust_tags.isChecked() and no_key)

    def _page(self, *rows: str | QWidget) -> QWidget:
        page = QWidget()
        form = QFormLayout(page)
        for row in rows:
            if isinstance(row, QWidget):
                form.addRow(row)
                continue
            widget = getattr(self, row)
            if isinstance(widget, QCheckBox):
                form.addRow(widget)
            else:
                form.addRow(SETTINGS[row], widget)
        return page

    def _show_example(self) -> None:
        try:
            names = (
                preview_name(self.template.text()),
                "Singles/" + preview_name(self.singles_template.text(), singles=True),
            )
            self.example.setText(SETTINGS["example"].format(name="\n".join(names)))
        except ValueError as error:
            self.example.setText(str(error))

    def _collect(self) -> Settings:
        values: dict[str, Any] = {}
        for name in Settings.__dataclass_fields__:
            widget = getattr(self, name)
            if isinstance(widget, QCheckBox):
                values[name] = widget.isChecked()
            elif isinstance(widget, QLineEdit):
                values[name] = widget.text().strip()
            else:
                values[name] = widget.value()
        # Перевірка тут: помилку в шаблоні краще показати зараз, ніж під час сканування.
        preview_name(values["template"])
        preview_name(values["singles_template"], singles=True)
        return Settings(**values)

    def accept(self) -> None:
        try:
            self.settings = self._collect()
        except ValueError as error:
            self.error.setText(str(error))
            self.error.show()
            return
        super().accept()


def _check(name: str, value: bool) -> QCheckBox:
    box = QCheckBox(SETTINGS[name])
    box.setChecked(value)
    return box


def _number(value: float, maximum: float) -> QDoubleSpinBox:
    return QDoubleSpinBox(minimum=0, maximum=maximum, decimals=1, value=value)
