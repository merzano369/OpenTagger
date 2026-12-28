"""Запуск програми з вікном."""

from __future__ import annotations

import multiprocessing
import sys

from PySide6.QtCore import QLibraryInfo, QTimer, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from opentagger import APP_NAME, __version__
from opentagger.core.service import OpenTagger
from opentagger.db.app import NewerDatabaseError
from opentagger.gui.main_window import MainWindow
from opentagger.gui.welcome_dialog import ICON
from opentagger.matching.acoustid import RateLimiter


def main() -> int:
    multiprocessing.freeze_support()
    application = QApplication(sys.argv)
    application.setApplicationName(APP_NAME)
    application.setApplicationVersion(__version__)
    application.setWindowIcon(QIcon(str(ICON)))
    # Стандартні кнопки «Так» і «Скасувати» перекладає сам Qt.
    translator = QTranslator(application)
    if translator.load("qtbase_uk", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        application.installTranslator(translator)
    limiter = RateLimiter()

    def open_app() -> OpenTagger:
        return OpenTagger(limiter=limiter)

    try:
        app = open_app()
    except (NewerDatabaseError, OSError) as error:
        QMessageBox.critical(None, APP_NAME, str(error))
        return 1
    with app:
        window = MainWindow(app, open_app)
        window.show()
        QTimer.singleShot(0, window.offer_recovery)
        QTimer.singleShot(0, window.welcome)
        return application.exec()


if __name__ == "__main__":
    sys.exit(main())
