"""Вітання новому користувачеві; те саме вікно відкриває кнопка «Довідка»."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from opentagger.texts import WELCOME, WELCOME_STEPS

ICON = Path(__file__).with_name("icon.ico")
_WIDTH = 620
_ICON_SIZE = 72
_ACCENT = "#f26a1b"


class WelcomeDialog(QDialog):
    """Для чого програма і що робити крок за кроком."""

    def __init__(self, first_run: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(WELCOME["title"])

        icon = QLabel()
        icon.setPixmap(QIcon(str(ICON)).pixmap(_ICON_SIZE))
        header = QHBoxLayout()
        header.setSpacing(16)
        header.addWidget(icon)
        header.addWidget(QLabel(WELCOME["intro"], wordWrap=True), 1)

        steps = QGridLayout()
        steps.setHorizontalSpacing(16)
        steps.setVerticalSpacing(14)
        steps.setColumnStretch(1, 1)
        for row, (name, text) in enumerate(WELCOME_STEPS):
            number = QLabel(str(row + 1), alignment=Qt.AlignmentFlag.AlignCenter)
            number.setFixedSize(32, 32)
            number.setStyleSheet(
                f"background: {_ACCENT}; color: white; border-radius: 16px; font-weight: bold"
            )
            steps.addWidget(number, row, 0, Qt.AlignmentFlag.AlignTop)
            steps.addWidget(QLabel(f"<b>{name}</b><br>{text}", wordWrap=True), row, 1)

        self.next = QPushButton(WELCOME["to_database" if first_run else "close"], default=True)
        self.next.clicked.connect(self.accept)
        bottom = QHBoxLayout()
        bottom.addStretch()
        bottom.addWidget(self.next)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 24, 24, 20)
        layout.setSpacing(20)
        layout.addLayout(header)
        layout.addLayout(steps)
        layout.addWidget(QLabel(WELCOME["safety"], wordWrap=True))
        layout.addLayout(bottom)
        # Висоту тексту з перенесенням Qt сам оцінює із запасом, і між блоками лишаються діри.
        self.setFixedSize(_WIDTH, layout.totalHeightForWidth(_WIDTH))
