from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtWidgets import QApplication

from workbench.main_window import MainWindow


def application_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow(application_root())
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
