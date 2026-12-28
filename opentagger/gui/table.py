"""Модель таблиці «Було → Стане». У пам'яті лише номери рядків і кілька видимих сторінок."""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from PySide6.QtCore import QAbstractTableModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QColor, QGuiApplication

from opentagger.core.models import PlannedChange, Status
from opentagger.db.plan import PlanStore
from opentagger.texts import STATUSES, UI, explain, relative_text, tag_changes

_PAGE = 200
COLUMNS = ("status", "before", "after", "tags", "why")
_LIGHT = {"sure": "#1a7f37", "doubt": "#9a6700", "missing": "#cf222e", "kept": "#6e7781"}
_DARK = {"sure": "#56d364", "doubt": "#e3b341", "missing": "#ff7b72", "kept": "#9198a1"}
_Index = QModelIndex | QPersistentModelIndex


class PlanModel(QAbstractTableModel):
    """Показує рядки плану за вибраним фільтром."""

    def __init__(self, plan: PlanStore) -> None:
        super().__init__()
        self._plan = plan
        self._ids: list[int] = []
        self._page = lru_cache(maxsize=8)(self._load_page)

    def show_rows(self, where: str) -> None:
        """Перечитати план із фільтром."""
        self.beginResetModel()
        self._ids = self._plan.ids(where)
        self._page.cache_clear()
        self.endResetModel()

    def clear(self) -> None:
        """Сховати рядки, поки фонова операція переписує план."""
        self.beginResetModel()
        self._ids = []
        self._page.cache_clear()
        self.endResetModel()

    def item(self, row: int) -> PlannedChange:
        return self._page(row // _PAGE)[row % _PAGE]

    def row_of(self, item_id: int) -> int:
        """Рядок із цим номером або -1, якщо фільтр його ховає."""
        return self._ids.index(item_id) if item_id in self._ids else -1

    def _load_page(self, page: int) -> list[PlannedChange]:
        return self._plan.get(self._ids[page * _PAGE : (page + 1) * _PAGE])

    def rowCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self._ids)

    def columnCount(self, parent: _Index = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(COLUMNS)

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if orientation is Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return UI[COLUMNS[section]]
        return None

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            return self._text(self.item(index.row()), COLUMNS[index.column()])
        if role == Qt.ItemDataRole.ForegroundRole and COLUMNS[index.column()] == "status":
            return QColor(status_color(self.item(index.row()).status))
        return None

    def _text(self, item: PlannedChange, column: str) -> str:
        root = self._plan.root or item.track.path.parent
        if column == "status":
            return f"● {STATUSES[item.status]}"
        if column == "before":
            return relative_text(item.track.path, root)
        if column == "why":
            return explain(item)
        if not item.has_changes:
            return UI["no_changes"] if column == "after" else ""
        if column == "after":
            return relative_text(item.target or item.track.path, root)
        return ", ".join(label for label, _, _ in tag_changes(item))


def status_color(status: Status) -> str:
    dark = QGuiApplication.styleHints().colorScheme() is Qt.ColorScheme.Dark
    return (_DARK if dark else _LIGHT)[status]
