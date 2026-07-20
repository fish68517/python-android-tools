import logging
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QSettings, QTimer
from PySide6.QtWidgets import QApplication

from scenario_runner.gui.main_window import MainWindow
from scenario_runner.gui.scenario_view import flatten_variables, scan_scenarios


class GuiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.application = QApplication.instance() or QApplication([])

    def test_scan_and_flatten_scenario_data(self) -> None:
        root = Path(__file__).resolve().parents[1] / "scenarios"

        summaries, errors = scan_scenarios(root)
        variables = flatten_variables(
            {
                "display_id": 0,
                "timing": {"delay_ms": 100},
                "jitter": {"random": {"min": 0, "max": 10}},
            }
        )

        self.assertEqual(3, len(summaries))
        self.assertEqual([], errors)
        self.assertIn(("display_id", "0"), variables)
        self.assertIn(("timing.delay_ms", "100"), variables)
        self.assertTrue(any(name == "jitter" for name, _ in variables))

    def test_window_loads_scenario_profile_and_variables(self) -> None:
        project_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as directory:
            settings = QSettings(
                str(Path(directory) / "settings.ini"),
                QSettings.Format.IniFormat,
            )
            window = MainWindow(
                app_dir=project_root,
                gui_log_path=project_root / "logs" / "ScenarioRunnerGUI.log",
                logger=_test_logger(),
                settings=settings,
            )

            self.assertEqual(3, window.scenario_list.count())
            self.assertGreater(window.profile_combo.count(), 0)
            self.assertGreater(window.variables_table.rowCount(), 0)
            self.assertTrue(window.run_button.isEnabled())
            window.close()
            settings.sync()

    def test_gui_validate_command_uses_cli_and_streams_output(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            app_dir = Path(directory)
            scenario_dir = app_dir / "scenarios"
            scenario_dir.mkdir()
            scenario_path = scenario_dir / "gui_validate.yaml"
            scenario_path.write_text(
                "\n".join(
                    [
                        "version: 1",
                        "name: gui_validate",
                        "variables:",
                        "  delay_ms: 1",
                        "adapters: {}",
                        "steps:",
                        "  - action: wait",
                        "    ms: ${variables.delay_ms}",
                    ]
                ),
                encoding="utf-8",
            )
            settings = QSettings(
                str(app_dir / "settings.ini"),
                QSettings.Format.IniFormat,
            )
            window = MainWindow(
                app_dir=app_dir,
                gui_log_path=app_dir / "logs" / "ScenarioRunnerGUI.log",
                logger=_test_logger(),
                settings=settings,
            )
            loop = QEventLoop()
            timeout = QTimer()
            timeout.setSingleShot(True)
            timeout.timeout.connect(loop.quit)
            window.process.finished.connect(loop.quit)

            window._start_command("validate")
            timeout.start(15000)
            loop.exec()

            if window.process.state() != window.process.ProcessState.NotRunning:
                window.process.kill()
                window.process.waitForFinished(2000)
                self.fail("GUI validate command did not finish within 15 seconds")
            self.assertIn("VALID:", window.output_edit.toPlainText())
            self.assertIn("退出码=0", window.output_edit.toPlainText())
            window.close()
            settings.sync()


def _test_logger() -> logging.Logger:
    logger = logging.getLogger("CanTestRunnerGuiTest")
    if not logger.handlers:
        logger.addHandler(logging.NullHandler())
    return logger


if __name__ == "__main__":
    unittest.main()
