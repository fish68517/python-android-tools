from __future__ import annotations

import sys
import traceback

from PySide6.QtWidgets import QApplication, QMessageBox

from scenario_runner import __version__
from scenario_runner.app_logging import (
    close_app_logging,
    configure_app_logging,
    resolve_app_dir,
)
from scenario_runner.gui.main_window import MainWindow


def main() -> int:
    app_dir = resolve_app_dir()
    logger, log_path = configure_app_logging(
        app_dir,
        log_filename="ScenarioRunnerGUI.log",
    )
    logger.info(
        "GUI_START version=%s executable=%s app_dir=%s",
        __version__,
        sys.executable,
        app_dir,
    )
    application = QApplication.instance() or QApplication(sys.argv)
    application.setApplicationName("CanTestRunner")
    application.setApplicationVersion(__version__)
    application.setOrganizationName("CanTestRunner")

    def handle_exception(error_type, error, tb) -> None:
        detail = "".join(traceback.format_exception(error_type, error, tb))
        logger.error("GUI_UNHANDLED_EXCEPTION\n%s", detail)
        QMessageBox.critical(
            None,
            "CanTestRunner 未处理异常",
            f"{error_type.__name__}: {error}\n\n详细信息已写入：\n{log_path}",
        )

    sys.excepthook = handle_exception
    window = MainWindow(
        app_dir=app_dir,
        gui_log_path=log_path,
        logger=logger,
    )
    window.show()
    exit_code = application.exec()
    logger.info("GUI_END exit_code=%s", exit_code)
    close_app_logging(logger)
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
