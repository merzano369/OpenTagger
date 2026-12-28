"""Панель вибраного рядка: зміни, причини сумніву, кандидати й ручний вибір."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opentagger.core.models import Candidate, PlannedChange, Problem
from opentagger.texts import STATUSES, UI, candidate_text, explain, tag_changes

Search = Callable[[str], Sequence[Candidate]]


class DetailsPanel(QWidget):
    """Сигнали кажуть вікну, що вирішив користувач; сама панель нічого не змінює."""

    accepted = Signal(int, object)
    kept = Signal(int)

    def __init__(self, search: Search) -> None:
        super().__init__()
        self._search = search
        self._item: PlannedChange | None = None
        self._candidates: Sequence[Candidate] = ()

        self.summary = QLabel(UI["empty"], wordWrap=True)
        self.summary.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.changes = QTableWidget(0, 3)
        self.changes.setHorizontalHeaderLabels([UI["field"], UI["before"], UI["after"]])
        self.changes.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.changes.verticalHeader().hide()
        self.changes.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.candidates = QListWidget()
        self.candidates.setWordWrap(True)
        self.candidates.setAlternatingRowColors(True)
        self.query = QLineEdit(placeholderText=UI["search_hint"], clearButtonEnabled=True)
        self.search_button = QPushButton(UI["search"])
        self.accept = QPushButton(UI["accept"])
        self.keep = QPushButton(UI["keep"])

        search_row = QHBoxLayout()
        search_row.addWidget(self.query)
        search_row.addWidget(self.search_button)
        buttons = QHBoxLayout()
        buttons.addWidget(self.accept)
        buttons.addWidget(self.keep)
        layout = QVBoxLayout(self)
        layout.addWidget(self.summary)
        layout.addWidget(QLabel(UI["changes"]))
        layout.addWidget(self.changes, 2)
        layout.addWidget(QLabel(UI["candidates"]))
        layout.addWidget(self.candidates, 3)
        layout.addLayout(search_row)
        layout.addLayout(buttons)

        self.query.returnPressed.connect(self._run_search)
        self.search_button.clicked.connect(self._run_search)
        self.candidates.currentRowChanged.connect(lambda _: self._update_buttons())
        self.candidates.itemDoubleClicked.connect(lambda _: self._accept())
        self.accept.clicked.connect(self._accept)
        self.keep.clicked.connect(lambda: self._item and self.kept.emit(self._item.id))
        self.show_item(None)

    def show_item(self, item: PlannedChange | None) -> None:
        self._item = item
        self.query.clear()
        self.changes.setRowCount(0)
        if item is None:
            self.summary.setText(UI["empty"])
            self._show_candidates(())
            return
        explanation = explain(item)
        status = STATUSES[item.status]
        self.summary.setText(
            f"{item.track.path.name}\n{status}" + (f": {explanation}" if explanation else "")
        )
        for row, texts in enumerate(tag_changes(item) if item.has_changes else ()):
            self.changes.insertRow(row)
            for column, text in enumerate(texts):
                cell = QTableWidgetItem(text)
                cell.setToolTip(text)
                self.changes.setItem(row, column, cell)
        self._show_candidates(item.match.candidates)

    def _show_candidates(self, candidates: Sequence[Candidate]) -> None:
        self._candidates = candidates
        self.candidates.clear()
        self.candidates.addItems([candidate_text(candidate) for candidate in candidates])
        if candidates:
            self.candidates.setCurrentRow(0)
        self._update_buttons()

    def _run_search(self) -> None:
        if not (text := self.query.text().strip()):
            return
        found = self._search(text)
        self._show_candidates(found)
        if not found:
            self.candidates.addItem(UI["nothing_found"])

    def _accept(self) -> None:
        row = self.candidates.currentRow()
        if self._item and self.accept.isEnabled() and 0 <= row < len(self._candidates):
            self.accepted.emit(self._item.id, self._candidates[row])

    def _update_buttons(self) -> None:
        usable = self._item is not None and self._item.problem is not Problem.UNREADABLE
        chosen = 0 <= self.candidates.currentRow() < len(self._candidates)
        self.accept.setEnabled(usable and chosen)
        self.keep.setEnabled(usable)
        self.query.setEnabled(usable)
        self.search_button.setEnabled(usable)
