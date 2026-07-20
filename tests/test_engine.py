import json
import tempfile
import unittest
from pathlib import Path

from scenario_runner.engine import ScenarioEngine, _evaluate_log_assertion, _order_failure


class ScenarioEngineTest(unittest.TestCase):
    def test_dry_run_writes_reports_and_artifact(self) -> None:
        scenario = {
            "version": 1,
            "name": "engine_smoke",
            "_scenario_path": "memory.yaml",
            "_profile_name": "default",
            "_profile": {},
            "variables": {"wait_ms": 1},
            "adapters": {
                "android": {"type": "adb_shell"},
                "logcat": {"type": "adb_logcat"},
            },
            "steps": [
                {"action": "wait", "ms": "${variables.wait_ms}"},
                {
                    "action": "adb",
                    "adapter": "android",
                    "command": ["shell", "echo", "ok"],
                },
            ],
            "assertions": [
                {
                    "action": "assert_log",
                    "adapter": "logcat",
                    "contains": ["unused in dry-run"],
                }
            ],
            "teardown": [
                {
                    "action": "collect_artifacts",
                    "adapter": "android",
                    "artifacts": [
                        {"name": "state.txt", "command": ["shell", "dumpsys"]}
                    ],
                }
            ],
        }
        with tempfile.TemporaryDirectory() as directory:
            result = ScenarioEngine(
                scenario,
                reports_root=directory,
                dry_run=True,
                echo=False,
            ).run()
            report_dir = Path(result.report_dir)

            self.assertEqual("PASS", result.status)
            self.assertTrue((report_dir / "result.json").is_file())
            self.assertTrue((report_dir / "result.html").is_file())
            self.assertTrue((report_dir / "runner.log").is_file())
            self.assertTrue((report_dir / "artifacts" / "state.txt").is_file())
            payload = json.loads((report_dir / "result.json").read_text(encoding="utf-8"))
            self.assertEqual("SKIPPED", payload["steps"][2]["status"])
            self.assertIn("runner.log", payload["artifacts"])
            self.assertIn("device.logcat", payload["artifacts"])

    def test_log_assertion_checks_positive_negative_regex_and_count(self) -> None:
        text = "first owner=RestMode\nsecond result=APPLIED\nsecond result=APPLIED\n"

        failures = _evaluate_log_assertion(
            text,
            {
                "contains": ["owner=RestMode"],
                "not_contains": ["result=REJECTED"],
                "regex": [r"owner=\w+"],
                "count": {"text": "result=APPLIED", "equals": 2},
            },
        )

        self.assertEqual([], failures)

    def test_order_failure_detects_reversed_events(self) -> None:
        failure = _order_failure("second\nfirst\n", ["first", "second"])

        self.assertIn("was not found", failure)


if __name__ == "__main__":
    unittest.main()
