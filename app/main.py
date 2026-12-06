"""Uygulamayı başlatır."""

import sys
import traceback

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QMessageBox

from app import APP_NAME
from app.data.db import Database
from app.paths import data_dir, db_path
from app.ui.main_window import MainWindow


def _excepthook(exc_type, exc, tb):
    text = "".join(traceback.format_exception(exc_type, exc, tb))
    try:
        (data_dir() / "hata.log").open("a", encoding="utf-8").write(text + "\n")
    except Exception:
        pass
    QMessageBox.critical(None, APP_NAME, f"Beklenmeyen bir hata oldu:\n{exc}\n\nAyrıntı: {data_dir() / 'hata.log'}")


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    sys.excepthook = _excepthook
    db = Database(db_path())
    win = MainWindow(db)
    win.show()
    QTimer.singleShot(400, win.startup)
    code = app.exec()
    db.close()
    sys.exit(code)


if __name__ == "__main__":
    main()
