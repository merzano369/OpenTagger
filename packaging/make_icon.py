"""Іконка програми: icon.svg → opentagger/gui/icon.ico. Запускати після зміни малюнка."""

from __future__ import annotations

import struct
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtSvg import QSvgRenderer

SOURCE = Path(__file__).with_name("icon.svg")
TARGET = Path(__file__).parent.parent / "opentagger/gui/icon.ico"
SIZES = (16, 20, 24, 32, 40, 48, 64, 128, 256)


def png(renderer: QSvgRenderer, size: int) -> bytes:
    image = QImage(size, size, QImage.Format.Format_ARGB32)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    renderer.render(painter)
    painter.end()
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data().data())


def main() -> None:
    _application = QGuiApplication([])
    renderer = QSvgRenderer(str(SOURCE))
    images = [png(renderer, size) for size in SIZES]
    # Формат ICO: заголовок, таблиця розмірів, самі PNG. Розмір 256 записують нулем.
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = len(header) + 16 * len(images)
    for size, data in zip(SIZES, images, strict=True):
        side = size % 256
        header += struct.pack("<BBBBHHII", side, side, 0, 0, 1, 32, len(data), offset)
        offset += len(data)
    TARGET.write_bytes(header + b"".join(images))


if __name__ == "__main__":
    main()
