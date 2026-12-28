"""Історія операцій із вибором, що скасувати."""

from __future__ import annotations

from collections.abc import Sequence

from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHeaderView,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from opentagger.db.journal import Operation, OperationState
from opentagger.texts import OPERATIONS, UI


class HistoryDialog(QDialog):
    """Якщо вікно прийнято, `chosen` — операція, яку треба скасувати."""

    def __init__(self, operations: Sequence[Operation], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(UI["history"])
        self.resize(720, 400)
        self._operations = operations
        self.chosen: Operation | None = None
        self.table = QTableWidget(len(operations), 4)
        self.table.setHorizontalHeaderLabels(
            [UI["operation"], UI["status"], UI["files"], UI["folder"]]
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().hide()
        for row, o in enumerate(operations):
            for column, text in enumerate((o.started_at, OPERATIONS[o.state], o.done, o.root)):
                self.table.setItem(row, column, QTableWidgetItem(str(text)))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setStretchLastSection(True)
        self.buttons = QDialogButtonBox()
        self.undo = self.buttons.addButton(
            UI["history_undo"], QDialogButtonBox.ButtonRole.AcceptRole
        )
        self.undo.setEnabled(False)
        self.buttons.addButton(UI["close"], QDialogButtonBox.ButtonRole.RejectRole)
        layout = QVBoxLayout(self)
        layout.addWidget(self.table)
        layout.addWidget(self.buttons)
        self.table.itemSelectionChanged.connect(self._select)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)

    def _select(self) -> None:
        row = self.table.currentRow()
        self.chosen = self._operations[row] if row >= 0 else None
        self.undo.setEnabled(
            self.chosen is not None and self.chosen.state is OperationState.APPLIED
        )
