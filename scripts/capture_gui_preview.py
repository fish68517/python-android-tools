from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication

from scenario_runner.gui.main_window import MainWindow


def main() -> int:
    project_root = Path(__file__).resolve().parents[1]
    output_path = project_root / "doc" / "images" / "gui-preview.png"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    application = QApplication.instance() or QApplication(sys.argv)
    settings = QSettings(
        str(project_root / "build" / "gui-preview-settings.ini"),
        QSettings.Format.IniFormat,
    )
    logger = logging.getLogger("CanTestRunnerGuiPreview")
    logger.addHandler(logging.NullHandler())
    window = MainWindow(
        app_dir=project_root,
        gui_log_path=project_root / "logs" / "ScenarioRunnerGUI.log",
        logger=logger,
        settings=settings,
    )
    window.resize(1440, 860)
    window.show()
    application.processEvents()
    if not window.grab().save(str(output_path), "PNG"):
        return 1
    print(output_path)
    window.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
