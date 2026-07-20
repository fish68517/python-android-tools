import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from scenario_runner.cli import _redact_args, main


class CliStartupTest(unittest.TestCase):
    def test_no_arguments_shows_help_waits_and_writes_log(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            app_dir = Path(directory)
            scenario_dir = app_dir / "scenarios" / "examples"
            scenario_dir.mkdir(parents=True)
            (scenario_dir / "sample.yaml").write_text(
                "version: 1\nname: sample\nsteps: []\n",
                encoding="utf-8",
            )
            output = io.StringIO()
            with (
                patch("scenario_runner.cli.resolve_app_dir", return_value=app_dir),
                patch("builtins.input", return_value=""),
                redirect_stdout(output),
            ):
                exit_code = main([])

            self.assertEqual(0, exit_code)
            self.assertIn("程序已正常启动", output.getvalue())
            self.assertIn("sample.yaml", output.getvalue())
            log_path = app_dir / "logs" / "ScenarioRunner.log"
            self.assertTrue(log_path.is_file())
            log_text = log_path.read_text(encoding="utf-8")
            self.assertIn("command=double_click_help", log_text)

    def test_sensitive_set_override_is_redacted(self) -> None:
        args = ["run", "--set", "api_token=plain-text", "--set", "delay_ms=20"]

        redacted = _redact_args(args)

        self.assertIn("api_token=***", redacted)
        self.assertIn("delay_ms=20", redacted)

    def test_version_exit_is_logged_as_normal_parser_exit(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            app_dir = Path(directory)
            with (
                patch("scenario_runner.cli.resolve_app_dir", return_value=app_dir),
                redirect_stdout(io.StringIO()),
            ):
                with self.assertRaises(SystemExit) as exit_context:
                    main(["--version"])

            self.assertEqual(0, exit_context.exception.code)
            log_text = (app_dir / "logs" / "ScenarioRunner.log").read_text(
                encoding="utf-8"
            )
            self.assertIn("PARSER_EXIT exit_code=0", log_text)
            self.assertNotIn("ARGUMENT_ERROR", log_text)


if __name__ == "__main__":
    unittest.main()
